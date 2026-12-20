"""Derivatives Lab: funding, open interest, positioning, basis and mark/last divergence.

Binance USD-M public data only. Exchange-specific positioning is never presented as global
market positioning. Liquidation history has no public historical REST source here, so it is
reported as unavailable rather than inferred. Every derived value at a bar uses only
observations timestamped at or before that bar's close (as-of join).
"""
from bisect import bisect_right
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

ENGINE='derivatives-research/1'
RATIO_PERIODS=('5m','15m','30m','1h','2h','4h','6h','12h','1d')
DAY=86400000


# ---------------------------------------------------------------- pure calculations
def trailing_stats(values,window):
    """Causal percentile (share of prior values <= current) and z-score vs the prior window."""
    out=[]
    for i,v in enumerate(values):
        prior=[x for x in values[max(0,i-window):i] if x is not None]
        if v is None or len(prior)<max(5,window//4):out.append(dict(percentile=None,zscore=None,observations=len(prior)));continue
        sd=stdev(prior)
        out.append(dict(percentile=100*sum(1 for x in prior if x<=v)/len(prior),
            zscore=(v-mean(prior))/sd if sd>0 else None,observations=len(prior)))
    return out


def funding_interval_hours(times):
    """Most common spacing between funding settlements, in hours (venue intervals vary by symbol)."""
    gaps=[b-a for a,b in zip(times,times[1:]) if b>a]
    if not gaps:return None
    common=max(set(gaps),key=gaps.count)
    return common/3600000


def asof(series,times,value_key):
    """For each time, the latest observation with time <= t (None before the first)."""
    keys=[s['time'] for s in series];out=[]
    for t in times:
        i=bisect_right(keys,t)-1
        out.append(series[i][value_key] if i>=0 else None)
    return out


def pct_change(values,k):
    return [None if i<k or values[i] is None or not values[i-k] else 100*(values[i]/values[i-k]-1) for i in range(len(values))]


def bps(a,b):return None if a is None or b is None or b<=0 else 10000*(a/b-1)


def price_oi_regime(price_change,oi_change,threshold=0.0):
    """Descriptive quadrant. It does not claim who opened or closed positions."""
    if price_change is None or oi_change is None:return None
    p='price up' if price_change>threshold else 'price down' if price_change<-threshold else 'price flat'
    o='OI up' if oi_change>threshold else 'OI down' if oi_change<-threshold else 'OI flat'
    return f'{p} / {o}'


def crowding(funding_pct,oi_change_pct_rank,ratio_pct,high=90.0,low=10.0):
    """Heuristic leverage-crowding flag from exchange-specific evidence; requires all three inputs."""
    if None in (funding_pct,oi_change_pct_rank,ratio_pct):return None
    if funding_pct>=high and oi_change_pct_rank>=high and ratio_pct>=high:return 'crowded long risk'
    if funding_pct<=low and oi_change_pct_rank>=high and ratio_pct<=low:return 'crowded short risk'
    return 'no extreme'


def conditional_outcomes(rows,horizon,fee_bps):
    """Forward net log return of the perpetual last price by causal label, versus the same-sample baseline.

    Outcome for bar t: log(last[t+h]/last[t]) in percent minus a round-trip fee, starting at the
    labeled bar's close. Funding paid while holding is excluded. Overlapping outcomes are dependent;
    this is descriptive, not a trading rule.
    """
    out=[]
    for i,r in enumerate(rows[:-horizon] if horizon<len(rows) else []):
        a,b=r['last'],rows[i+horizon]['last']
        if a and b and a>0 and b>0:out.append((r,100*math.log(b/a)-2*fee_bps/100))
    def describe(values):
        if not values:return dict(count=0,mean_net_pct=None,positive_fraction=None)
        return dict(count=len(values),mean_net_pct=mean(values),positive_fraction=sum(v>0 for v in values)/len(values))
    groups=lambda key:{label:describe([v for r,v in out if r[key]==label]) for label in sorted({r[key] for r,_ in out if r[key]})}
    return dict(horizon_bars=horizon,fee_bps_per_side=fee_bps,baseline=describe([v for _,v in out]),by_price_oi=groups('price_oi'),by_crowding=groups('crowding'),
        method='Close-to-close perpetual last-price log return from the labeled bar over the horizon, minus a round-trip fee; funding excluded; overlapping outcomes are dependent; labels use only data known at the bar close.')


def build_study(perp,spot,mark,index,funding,oi,ratios,window,oi_change_bars,horizon=4,fee_bps=5.0):
    """Join every source onto perpetual bar closes with causal as-of semantics."""
    times=[b['end_time'] for b in perp]
    last=[b['close'] for b in perp]
    spot_close={b['end_time']:b['close'] for b in spot}
    mark_close={b['end_time']:b['close'] for b in mark};index_close={b['end_time']:b['close'] for b in index}
    funding_rates=[f['rate'] for f in funding]
    fstats=trailing_stats(funding_rates,window)
    funding_rows=[dict(time=f['time'],rate=f['rate'],**s) for f,s in zip(funding,fstats)]
    f_at=asof(funding_rows,times,'rate');fpct_at=asof(funding_rows,times,'percentile');fz_at=asof(funding_rows,times,'zscore')
    oi_at=asof(oi,times,'value');oi_chg=pct_change(oi_at,oi_change_bars);price_chg=pct_change(last,oi_change_bars)
    oi_rank=[s['percentile'] for s in trailing_stats(oi_chg,window)]
    ratio_at={name:asof(series,times,'value') for name,series in ratios.items()}
    acct=ratio_at.get('global_account_long_short');acct_rank=[s['percentile'] for s in trailing_stats(acct,window)] if acct else [None]*len(times)
    rows=[]
    for i,t in enumerate(times):
        rows.append(dict(time=t,last=last[i],spot=spot_close.get(t),mark=mark_close.get(t),index=index_close.get(t),
            basis_bps=bps(last[i],spot_close.get(t)),mark_last_bps=bps(last[i],mark_close.get(t)),premium_bps=bps(mark_close.get(t),index_close.get(t)),
            funding_rate=f_at[i],funding_percentile=fpct_at[i],funding_zscore=fz_at[i],open_interest=oi_at[i],oi_change_pct=oi_chg[i],
            price_change_pct=price_chg[i],price_oi=price_oi_regime(price_chg[i],oi_chg[i]),
            **{name:values[i] for name,values in ratio_at.items()},
            crowding=crowding(fpct_at[i],oi_rank[i],acct_rank[i])))
    hours=funding_interval_hours([f['time'] for f in funding])
    def summary(key):
        values=[r[key] for r in rows if r[key] is not None]
        return dict(count=len(values),latest=values[-1] if values else None,mean=mean(values) if values else None,
            minimum=min(values) if values else None,maximum=max(values) if values else None)
    return dict(rows=rows,funding=funding_rows,funding_interval_hours=hours,
        latest_funding_annualized_pct=funding_rates[-1]*100*24/hours*365 if funding_rates and hours else None,
        summaries={k:summary(k) for k in ('basis_bps','mark_last_bps','premium_bps','funding_rate','oi_change_pct')},
        price_oi_counts={label:sum(1 for r in rows if r['price_oi']==label) for label in sorted({r['price_oi'] for r in rows if r['price_oi']})},
        crowding_counts={label:sum(1 for r in rows if r['crowding']==label) for label in ('crowded long risk','crowded short risk','no extreme')},
        conditional_outcomes=conditional_outcomes(rows,horizon,fee_bps),
        coverage={k:sum(1 for r in rows if r[k] is not None) for k in ('spot','mark','index','funding_rate','open_interest',*ratios.keys())})


# ---------------------------------------------------------------- provider collection
def _number(value):
    v=float(value)
    if not math.isfinite(v):raise ValueError('Nonfinite provider value')
    return v


class FuturesData:
    """Public USD-M endpoints with shared rate-limit state; absolute paths below the host."""
    def __init__(self,provider=None):
        self.provider=provider or BinancePublic('perpetual');self.provider.prefix=''

    def funding(self,symbol,start,end):
        out=[];cursor=start
        while cursor<end and len(out)<5000:
            page=self.provider.get('/fapi/v1/fundingRate',symbol=symbol,startTime=cursor,endTime=end,limit=1000)
            if not page:break
            out+=[dict(time=int(r['fundingTime']),rate=_number(r['fundingRate'])) for r in page]
            if len(page)<1000:break
            cursor=out[-1]['time']+1
        return sorted({r['time']:r for r in out}.values(),key=lambda r:r['time'])

    def kline_closes(self,path,start,end,interval,**params):
        rows=self.provider.get(path,interval=interval,startTime=start,endTime=end-1,limit=1000,**params)
        return [dict(end_time=int(r[6])+1,close=_number(r[4])) for r in rows if int(r[6])+1<=end]

    def period_series(self,path,symbol,period,start,end,key):
        # Binance keeps only ~30 days of these statistics.
        start=max(start,end-30*DAY+INTERVAL_MS[period])
        rows=self.provider.get(path,symbol=symbol,period=period,startTime=start,endTime=end,limit=500)
        return sorted(({'time':int(r['timestamp']),'value':_number(r[key])} for r in rows),key=lambda r:r['time'])


class DerivativesRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    symbol:str=Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    interval:Literal[RATIO_PERIODS]='1h'
    limit:int=Field(default=500,ge=50,le=500,strict=True)
    end:int|None=Field(default=None,gt=0)
    window:int=Field(default=90,ge=20,le=500,strict=True)
    oi_change_bars:int=Field(default=4,ge=1,le=100,strict=True)
    horizon:int=Field(default=4,ge=1,le=100,strict=True)
    fee_bps:float=Field(default=5,ge=0,le=200)
    refresh:bool=False


def collect(request,futures=None,candle_source=None):
    candle_source=candle_source or candles;futures=futures or FuturesData()
    duration=INTERVAL_MS[request.interval];end=request.end or (utc_ms()//duration)*duration;start=end-request.limit*duration
    errors={};data={}
    query=CandleQuery(product='perpetual',symbol=request.symbol,interval=request.interval,start=start,end=end,limit=request.limit,closed_only=True,refresh=request.refresh)
    perp=candle_source(query)
    data['perp']=[dict(end_time=c['end_time'],close=float(c['close'])) for c in perp['bars']]
    hashes=dict(perpetual=perp.get('dataset_hash'))
    tasks=dict(
        spot=lambda:[dict(end_time=c['end_time'],close=float(c['close'])) for c in candle_source(query.model_copy(update={'product':'spot'}))['bars']],
        mark=lambda:futures.kline_closes('/fapi/v1/markPriceKlines',start,end,request.interval,symbol=request.symbol),
        index=lambda:futures.kline_closes('/fapi/v1/indexPriceKlines',start,end,request.interval,pair=request.symbol),
        funding=lambda:futures.funding(request.symbol,start-request.window*8*3600000,end),
        oi=lambda:futures.period_series('/futures/data/openInterestHist',request.symbol,request.interval,start,end,'sumOpenInterestValue'),
        global_account_long_short=lambda:futures.period_series('/futures/data/globalLongShortAccountRatio',request.symbol,request.interval,start,end,'longShortRatio'),
        top_trader_position_long_short=lambda:futures.period_series('/futures/data/topLongShortPositionRatio',request.symbol,request.interval,start,end,'longShortRatio'),
        taker_buy_sell=lambda:futures.period_series('/futures/data/takerlongshortRatio',request.symbol,request.interval,start,end,'buySellRatio'))
    def run(item):
        name,task=item
        try:return name,task(),None
        except (ProviderError,HTTPException,ValueError,KeyError,TypeError,IndexError) as error:
            return name,[],getattr(error,'detail',None) or str(error) or type(error).__name__
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name,value,error in pool.map(run,tasks.items()):
            data[name]=value
            if error:errors[name]=error
    return data,errors,hashes,(start,end)


@quant_router.post('/labs/derivatives')
def derivatives_lab(request:DerivativesRequest):
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        data,errors,hashes,(start,end)=collect(request)
        if len(data['perp'])<request.oi_change_bars+5:raise HTTPException(422,'Too few completed perpetual candles')
        ratios={k:data[k] for k in ('global_account_long_short','top_trader_position_long_short','taker_buy_sell')}
        research=build_study(data['perp'],data['spot'],data['mark'],data['index'],data['funding'],data['oi'],ratios,request.window,request.oi_change_bars,request.horizon,request.fee_bps)
        identity=dict(engine=ENGINE,settings=request.model_dump(mode='json'),start=start,end=end,
            source_hash=hashlib.sha256(encoded({k:v for k,v in data.items()}).encode()).hexdigest())
        return dict(engine=ENGINE,status='partial' if errors else 'ok',calculated_at=utc_ms(),window=dict(start=start,end=end),
            analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),settings=request.model_dump(mode='json'),
            dataset_hashes=hashes,source_data=data,errors=errors,research=research,
            unavailable=dict(liquidations='No public historical liquidation REST source is used; liquidation activity is unavailable, not zero.'),
            methods=[
                'Source: Binance USD-M public endpoints only. Positioning ratios (global accounts, top traders, taker buy/sell) are venue-specific and are not global market positioning.',
                'Every value at a bar is an as-of join: the latest observation timestamped at or before the bar close. Binance retains roughly 30 days of OI and ratio statistics; earlier bars show unavailable.',
                'Funding percentile is the share of the prior N settlements at or below the current rate; z-score uses the prior N mean and sample standard deviation. Settlement interval is inferred from timestamps and annualization uses it.',
                'Basis = perpetual last close / spot close - 1; mark/last = last / mark - 1; premium = mark / index - 1, all in basis points at identical bar closes.',
                'Price/OI quadrants are descriptive; they do not identify who opened or closed positions.',
                'Crowding is a heuristic flag requiring funding percentile, OI-change percentile and account long/short percentile all >= 90 (long) or funding and ratio <= 10 with OI-change >= 90 (short). It is not a probability or a trade signal.',
                'No funding payments, margin, leverage or liquidation engine is simulated here.'])
    finally:_slots.release()
