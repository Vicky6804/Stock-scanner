"""Order Flow Lab: aggressive buy/sell volume, cumulative volume delta and tick-level confirmation.

Bar-level flow uses the exchange-reported taker-buy base volume of each completed kline, which
is actual aggressor classification aggregated by the venue, not a price-direction heuristic.
Recent tick-level aggregate trades (``isBuyerMaker`` flag) are bucketed independently and
reconciled against the klines. Historical order-book depth is not available, so book-based
order-flow backtests remain disabled.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import math
from statistics import mean,stdev
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field

from app.quant.api import candles,quant_router
from app.quant.labs_api import _slots
from app.quant.market_data import BinancePublic,Candle,CandleQuery,INTERVAL_MS,ProviderError,encoded,utc_ms

ENGINE='order-flow-research/1'
HOUR=3600000


def bar_flow(bars,window=50,divergence_lookback=20):
    """Per-bar taker buy/sell, delta, CVD, taker ratio, causal delta z-score and divergence flags."""
    rows=[];cvd=0.0;deltas=[]
    for i,b in enumerate(bars):
        buy=float(b.taker_buy_base);vol=float(b.base_volume);sell=vol-buy;delta=buy-sell;cvd+=delta
        prior=deltas[-window:]
        z=None
        if len(prior)>=max(10,window//2):
            sd=stdev(prior);z=(delta-mean(prior))/sd if sd>0 else None
        deltas.append(delta)
        rows.append(dict(time=b.end_time,close=float(b.close),buy=buy,sell=sell,delta=delta,cvd=cvd,
            delta_pct=100*delta/vol if vol>0 else None,taker_ratio=buy/sell if sell>0 else None,trades=b.trades,
            avg_trade_size=vol/b.trades if b.trades else None,delta_zscore=z))
    # Divergence: price makes a new trailing high (low) while CVD does not, using completed bars only.
    for i,r in enumerate(rows):
        r['divergence']=None
        if i>=divergence_lookback:
            past=rows[i-divergence_lookback:i]
            if r['close']>max(p['close'] for p in past) and r['cvd']<max(p['cvd'] for p in past):r['divergence']='bearish (price high, CVD lower)'
            elif r['close']<min(p['close'] for p in past) and r['cvd']>min(p['cvd'] for p in past):r['divergence']='bullish (price low, CVD higher)'
    return rows


def forward_by_delta(rows,horizon=1,fee_bps=0.0):
    """Mean next-``horizon`` close-to-close return (net of round-trip fee) by delta z-score quintile.

    Descriptive only: the signal at bar t uses data up to t; the outcome starts at t's close.
    """
    pairs=[(r['delta_zscore'],math.log(rows[i+horizon]['close']/r['close'])*100-2*fee_bps/100)
        for i,r in enumerate(rows[:-horizon]) if r['delta_zscore'] is not None]
    if len(pairs)<25:return dict(available=False,reason='Fewer than 25 bars with a defined delta z-score and outcome',buckets=[])
    pairs.sort(key=lambda p:p[0]);n=len(pairs);out=[]
    for q in range(5):
        chunk=pairs[q*n//5:(q+1)*n//5];rets=[r for _,r in chunk]
        out.append(dict(quintile=q+1,observations=len(chunk),z_min=chunk[0][0],z_max=chunk[-1][0],mean_forward_pct=mean(rets),
            hit_rate_pct=100*sum(1 for r in rets if r>0)/len(rets)))
    allr=[r for _,r in pairs]
    return dict(available=True,horizon_bars=horizon,unconditional_mean_pct=mean(allr),buckets=out)


def bucket_trades(trades,interval_ms):
    """Aggregate tick-level trades: ``m`` True means the buyer was the maker, so the aggressor sold."""
    buckets={}
    for t in trades:
        start=t['T']//interval_ms*interval_ms;b=buckets.setdefault(start,dict(start=start,buy=0.0,sell=0.0,count=0,largest=0.0))
        q=float(t['q']);b['count']+=1;b['largest']=max(b['largest'],q)
        if t['m']:b['sell']+=q
        else:b['buy']+=q
    return [dict(b,delta=b['buy']-b['sell']) for _,b in sorted(buckets.items())]


def fetch_agg_trades(provider,symbol,start,end,max_requests=60):
    """Collect aggregate trades in [start, end): first page by time, then by aggregate ID.

    Paging by ID (``fromId``) never skips trades that share a millisecond with a page boundary.
    Stops at the request budget and reports truncation.
    """
    out=[];requests=0;truncated=False
    page=provider.get('/aggTrades',symbol=symbol,startTime=start,endTime=min(end,start+HOUR)-1,limit=1000);requests+=1
    while page:
        out+=[t for t in page if t['T']<end]
        if page[-1]['T']>=end:break
        if requests>=max_requests:truncated=True;break
        nxt=provider.get('/aggTrades',symbol=symbol,fromId=page[-1]['a']+1,limit=1000);requests+=1
        if not nxt:break
        page=nxt
    unique={t['a']:t for t in out}
    return [unique[k] for k in sorted(unique)],requests,truncated


class OrderFlowRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    product:Literal['spot','perpetual']='spot'
    symbol:str=Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    interval:Literal['1m','5m','15m','30m','1h','4h']='5m'
    limit:int=Field(default=500,ge=60,le=1000,strict=True)
    window:int=Field(default=50,ge=20,le=500,strict=True)
    divergence_lookback:int=Field(default=20,ge=5,le=200,strict=True)
    horizon:int=Field(default=3,ge=1,le=100,strict=True)
    fee_bps:float=Field(default=10,ge=0,le=200)
    tick_hours:int=Field(default=1,ge=0,le=3,strict=True)
    refresh:bool=False


@quant_router.post('/labs/orderflow')
def orderflow_lab(request:OrderFlowRequest):
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        dataset=candles(CandleQuery(product=request.product,symbol=request.symbol,interval=request.interval,limit=request.limit,closed_only=True,refresh=request.refresh))
        bars=[Candle.model_validate(b) for b in dataset['bars']]
        if len(bars)<60:raise HTTPException(422,'Too few completed candles')
        rows=bar_flow(bars,request.window,request.divergence_lookback)
        research=dict(rows=rows,forward=forward_by_delta(rows,request.horizon,request.fee_bps),
            divergences=sum(1 for r in rows if r['divergence']),final_cvd=rows[-1]['cvd'])
        tick=dict(available=False,reason='Tick-level window disabled (0 hours)')
        if request.tick_hours:
            duration=INTERVAL_MS[request.interval];end=bars[-1].end_time;start=max(bars[0].open_time,end-request.tick_hours*HOUR)
            try:
                trades,calls,truncated=fetch_agg_trades(BinancePublic(request.product),request.symbol,start,end)
                buckets=bucket_trades(trades,duration);by_time={b.open_time:b for b in bars}
                recon=[]
                for bk in buckets:
                    k=by_time.get(bk['start'])
                    if k is not None:recon.append(dict(start=bk['start'],tick_buy=bk['buy'],kline_taker_buy=float(k.taker_buy_base),
                        tick_volume=bk['buy']+bk['sell'],kline_volume=float(k.base_volume),
                        relative_difference_pct=None if not float(k.base_volume) else 100*abs(bk['buy']+bk['sell']-float(k.base_volume))/float(k.base_volume)))
                tick=dict(available=True,trades=len(trades),requests=calls,truncated=truncated,buckets=buckets,reconciliation=recon,
                    max_volume_difference_pct=max((r['relative_difference_pct'] or 0 for r in recon),default=None),
                    note='Truncated windows are incomplete; their buckets undercount and are flagged.' if truncated else 'Complete for the requested window.')
            except ProviderError as error:tick=dict(available=False,reason=str(error))
        identity=dict(engine=ENGINE,settings=request.model_dump(mode='json'),dataset=dataset['dataset_hash'])
        return dict(engine=ENGINE,calculated_at=utc_ms(),analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            settings=request.model_dump(mode='json'),dataset_hash=dataset['dataset_hash'],window=dict(start=dataset['start'],end=dataset['end']),
            research=research,tick_level=tick,unavailable=dict(historical_order_book='No synchronized historical depth is stored; book-based order-flow backtests stay disabled.'),
            methods=['Aggressive buy volume = exchange-reported taker-buy base volume per completed kline; sell = total base volume - taker buy. Delta = buy - sell; CVD is its running sum over the window (starting at zero).',
                'Delta z-score compares each bar with the prior N deltas only. Divergence: a completed close above (below) the prior lookback range while CVD is not.',
                'Forward table: mean log return from the signal close over the next horizon, minus a round-trip fee, by delta z-score quintile. Overlapping outcomes; descriptive, not a trading rule.',
                'Tick-level: /aggTrades isBuyerMaker=true means the aggressor sold. Buckets are reconciled to kline volumes for the same interval.',
                'Venue-specific flow; not consolidated across exchanges.'])
    finally:_slots.release()
