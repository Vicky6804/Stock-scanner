"""Executable multi-asset research templates: rotation / cross-sectional momentum, funding carry, order-flow imbalance.

Research simulations only; nothing places orders. Every decision at bar t uses data completed by t and
executes no earlier than the next bar (open for candles; next completed close where only closes exist).
Costs (fee, slippage, half the quoted spread) are charged on every fill. Results describe one sample
of a fixed, user-chosen current universe: survivorship and selection bias remain.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import math
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,model_validator

from app.quant.api import candles,quant_router
from app.quant.labs_api import _slots
from app.quant.market_data import Candle,CandleQuery,INTERVAL_MS,encoded,utc_ms

ENGINE='multi-asset-research/1'


def _cost(bps):return bps/10000


def bars_fingerprint(series):
    """SHA-256 of the exact bars used (time, OHLC, volumes); stable across requests made at different instants."""
    rows={s:[(b.open_time,b.end_time,str(b.open),str(b.high),str(b.low),str(b.close),str(b.base_volume),str(b.taker_buy_base)) for b in v] for s,v in sorted(series.items())}
    return hashlib.sha256(encoded(rows).encode()).hexdigest()


def max_drawdown(equity):
    peak=-math.inf;worst=0.0
    for v in equity:
        peak=max(peak,v);worst=min(worst,v/peak-1 if peak>0 else 0)
    return 100*worst


def simulate_rotation(aligned,settings,benchmark=None):
    """Rebalance to equal weights in the top-k ranked symbols at the next open.

    Score at close t: trailing return over `lookback` bars ending `skip` bars before t; in
    relative-strength mode minus the benchmark's return over the same window. With `absolute_filter`
    only positive scores are held, otherwise the slot stays in cash.
    """
    symbols=sorted(aligned);n=len(aligned[symbols[0]])
    lb,skip,every,k=settings['lookback'],settings['skip'],settings['rebalance_every'],settings['top_k']
    unit=_cost(settings['fee_bps']+settings['slippage_bps']+settings['spread_bps']/2)
    cash=float(settings['initial_cash']);units={s:0.0 for s in symbols}
    equity=[];rebalances=[];turnover=0.0;costs=0.0;start=lb+skip
    def close(s,i):return float(aligned[s][i].close)
    def score(s,i):
        a,b=close(s,i-skip-lb),close(s,i-skip);r=b/a-1
        if settings['mode']=='relative_strength':
            if benchmark is None:return None
            r-=float(benchmark[i-skip].close)/float(benchmark[i-skip-lb].close)-1
        return r
    for i in range(start,n-1):
        if (i-start)%every==0:
            scores={s:score(s,i) for s in symbols}
            ranked=sorted((s for s in symbols if scores[s] is not None),key=lambda s:-scores[s])[:k]
            picks=[s for s in ranked if not settings['absolute_filter'] or scores[s]>0]
            o={s:float(aligned[s][i+1].open) for s in symbols}
            value=cash+sum(units[s]*o[s] for s in symbols)
            target={s:(value/k if s in picks else 0.0) for s in symbols}
            traded=sum(abs(target[s]-units[s]*o[s]) for s in symbols);fee=traded*unit
            # Pay costs out of the rebalanced portfolio, pro rata, so weights stay equal.
            scale=(value-fee)/value if value>0 else 0
            units={s:target[s]*scale/o[s] for s in symbols};cash=(value-sum(target.values()))*scale
            turnover+=traded/value if value>0 else 0;costs+=fee
            rebalances.append(dict(decision_time=aligned[symbols[0]][i].end_time,execution_time=aligned[symbols[0]][i+1].open_time,
                picks=picks,scores={s:scores[s] for s in ranked},traded_notional=traded,cost=fee))
        equity.append(dict(time=aligned[symbols[0]][i+1].end_time,equity=cash+sum(units[s]*close(s,i+1) for s in symbols)))
    # Benchmark: equal-weight buy and hold of the whole universe from the first execution open, one entry cost.
    first=start+1
    bh=[dict(time=e['time'],equity=float(settings['initial_cash'])*(1-unit)*sum(close(s,first+j)/float(aligned[s][first].open) for s in symbols)/len(symbols))
        for j,e in enumerate(equity)]
    final=equity[-1]['equity'] if equity else None
    return dict(equity=equity,buy_and_hold=bh,rebalances=rebalances,
        summary=dict(final_equity=final,total_return_pct=None if final is None else 100*(final/settings['initial_cash']-1),
            buy_and_hold_return_pct=None if not bh else 100*(bh[-1]['equity']/settings['initial_cash']-1),
            max_drawdown_pct=max_drawdown([e['equity'] for e in equity]) if equity else None,
            rebalance_count=len(rebalances),turnover=turnover,total_costs=costs,bars=len(equity)))


def simulate_carry(perp,spot,funding,settings):
    """Long spot + short perpetual, equal notional, while trailing settled funding is high.

    Inputs are completed-close series aligned on end_time. A decision at close t (using funding settled
    at or before t) fills at the next completed close. Short perpetual receives rate x position value at
    each settlement while held. Margin, borrow and liquidation are not modeled.
    """
    times=[p['end_time'] for p in perp]
    sp={s['end_time']:s['close'] for s in spot}
    hours=settings['funding_interval_hours'];per_year=365*24/hours if hours else None
    unit=_cost(settings['fee_bps']+settings['slippage_bps']+settings['spread_bps']/2)
    notional=float(settings['notional']);held=None;pnl=0.0;trades=[];curve=[];fi=0;last_rate=None;funding_total=0.0
    for i,t in enumerate(times):
        # Settlements up to and including t are known at close t.
        received=0.0
        while fi<len(funding) and funding[fi]['time']<=t:
            rate=funding[fi]['rate']
            if rate is not None:
                last_rate=rate
                if held and funding[fi]['time']>held['entry_time']:
                    received+=rate*held['perp_units']*perp[i]['close']
            fi+=1
        if held:held['funding']+=received;funding_total+=received
        annual=None if last_rate is None or per_year is None else 100*last_rate*per_year
        s=sp.get(t)
        mark=pnl+(0 if not held or s is None else held['spot_units']*(s-held['spot_entry'])+held['perp_units']*(held['perp_entry']-perp[i]['close'])+held['funding']-held['entry_cost'])
        curve.append(dict(time=t,pnl=mark,annualized_funding_pct=annual))
        if i==len(times)-1 or s is None:continue
        nxt=times[i+1];s1=sp.get(nxt);p1=perp[i+1]['close']
        if s1 is None:continue
        if held is None and annual is not None and annual>=settings['enter_annualized_pct']:
            held=dict(entry_time=nxt,spot_entry=s1,perp_entry=p1,spot_units=notional/s1,perp_units=notional/p1,funding=0.0,entry_cost=2*notional*unit,bars=0)
        elif held is not None:
            held['bars']+=1
            if (annual is not None and annual<settings['exit_annualized_pct']) or held['bars']>=settings['max_holding_bars']:
                exit_cost=unit*(held['spot_units']*s1+held['perp_units']*p1)
                basis=held['spot_units']*(s1-held['spot_entry'])+held['perp_units']*(held['perp_entry']-p1)
                net=basis+held['funding']-held['entry_cost']-exit_cost;pnl+=net
                trades.append(dict(entry_time=held['entry_time'],exit_time=nxt,funding=held['funding'],basis_pnl=basis,costs=held['entry_cost']+exit_cost,net=net,
                    reason='funding below exit' if held['bars']<settings['max_holding_bars'] else 'max holding'))
                held=None
    return dict(curve=curve,trades=trades,open_position=held is not None,summary=dict(trades=len(trades),net_pnl=pnl,funding_received=funding_total,
        mean_net_per_trade=pnl/len(trades) if trades else None,positive_trades=sum(t['net']>0 for t in trades),
        return_on_notional_pct=100*pnl/(2*notional),max_drawdown_quote=min([0.0]+[c['pnl']-max(x['pnl'] for x in curve[:j+1]) for j,c in enumerate(curve)])))


def simulate_imbalance(bars,rows,settings):
    """Enter at the next open after |delta z| crosses the threshold, in its direction (or long only); exit after N bars at the open."""
    unit=_cost(settings['fee_bps']+settings['slippage_bps']+settings['spread_bps']/2)
    trades=[];i=0;n=len(bars)
    while i<n-1:
        z=rows[i]['delta_zscore']
        side=None
        if z is not None and z>=settings['entry_z']:side=1
        elif z is not None and z<=-settings['entry_z'] and settings['direction']=='both':side=-1
        if side is None:i+=1;continue
        e=i+1;x=min(n-1,e+settings['hold_bars'])
        if x==e:break
        entry=float(bars[e].open);exit_=float(bars[x].open)
        gross=side*(exit_/entry-1);net=gross-2*unit
        trades.append(dict(truncated=x<e+settings['hold_bars'],signal_time=bars[i].end_time,entry_time=bars[e].open_time,exit_time=bars[x].open_time,side='long' if side>0 else 'short',zscore=z,gross_pct=100*gross,net_pct=100*net))
        i=x
    nets=[t['net_pct'] for t in trades];equity=1.0;curve=[]
    for t in trades:equity*=1+t['net_pct']/100;curve.append(dict(time=t['exit_time'],equity=equity))
    return dict(trades=trades,curve=curve,summary=dict(trades=len(trades),mean_net_pct=sum(nets)/len(nets) if nets else None,
        positive_fraction=sum(v>0 for v in nets)/len(nets) if nets else None,compounded_return_pct=100*(equity-1),
        max_drawdown_pct=max_drawdown([1.0]+[c['equity'] for c in curve])))


class Costs(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    fee_bps:float=Field(default=10,ge=0,le=200)
    slippage_bps:float=Field(default=5,ge=0,le=500)
    spread_bps:float=Field(default=2,ge=0,le=500)


class RotationRequest(Costs):
    symbols:list[str]=Field(min_length=3,max_length=20)
    product:Literal['spot','perpetual','nse']='spot'
    interval:Literal['1h','4h','1d']='4h'  # NSE: 1d only
    limit:int=Field(default=1000,ge=100,le=1000,strict=True)
    mode:Literal['cross_sectional','relative_strength']='cross_sectional'
    benchmark:str=Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    lookback:int=Field(default=42,ge=2,le=500,strict=True)
    skip:int=Field(default=1,ge=0,le=50,strict=True)
    rebalance_every:int=Field(default=6,ge=1,le=500,strict=True)
    top_k:int=Field(default=2,ge=1,le=10,strict=True)
    absolute_filter:bool=True
    initial_cash:float=Field(default=10000,gt=0,le=1e12)
    refresh:bool=False

    @model_validator(mode='after')
    def check(self):
        import re
        self.symbols=list(dict.fromkeys(s.strip().upper() for s in self.symbols))
        if any(not re.fullmatch(r'[A-Z0-9]{2,30}',s) for s in self.symbols):raise ValueError('Invalid symbol')
        if len(self.symbols)<3:raise ValueError('At least three distinct symbols')
        if self.top_k>=len(self.symbols):raise ValueError('top_k must be smaller than the universe')
        if self.product=='nse' and self.interval!='1d':raise ValueError('NSE rotation uses daily candles (1d)')
        if self.lookback+self.skip+10>self.limit:raise ValueError('Lookback and skip leave too few bars')
        return self


def _load(request,symbols):
    out={};errors={}
    def one(s):
        try:return s,candles(CandleQuery(product=request.product,symbol=s,interval=request.interval,limit=request.limit,closed_only=True,refresh=request.refresh)),None
        except HTTPException as error:return s,None,error.detail
    with ThreadPoolExecutor(max_workers=3) as pool:
        for s,d,e in pool.map(one,symbols):
            if d is None:errors[s]=e
            else:out[s]=d
    return out,errors


def _align(datasets):
    data={s:[Candle.model_validate(c) for c in d['bars']] for s,d in datasets.items()}
    common=sorted(set.intersection(*(set(b.open_time for b in v) for v in data.values())))
    index={s:{b.open_time:b for b in v} for s,v in data.items()}
    return {s:[index[s][t] for t in common] for s in data},common


@quant_router.post('/labs/rotation')
def rotation_lab(request:RotationRequest):
    from app.quant.market_data import use_calendar;use_calendar(request.product)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        needed=list(dict.fromkeys([*request.symbols,*( [request.benchmark] if request.mode=='relative_strength' else [])]))
        datasets,errors=_load(request,needed)
        if request.mode=='relative_strength' and request.benchmark not in datasets:raise HTTPException(422,'Benchmark data unavailable')
        universe={s:datasets[s] for s in request.symbols if s in datasets}
        if len(universe)<3:raise HTTPException(422,'Fewer than three symbols returned data')
        aligned,common=_align({**universe,**({request.benchmark:datasets[request.benchmark]} if request.mode=='relative_strength' else {})})
        duration=INTERVAL_MS[request.interval]
        if len(common)<request.lookback+request.skip+10:raise HTTPException(422,'Too few common bars')
        from app.quant.nse_data import has_gaps  # NSE: nights, weekends and holidays are not gaps
        if has_gaps(common,request.interval,request.product):raise HTTPException(422,'Common timeline has gaps; rotation requires contiguous aligned bars')
        bench=aligned.pop(request.benchmark) if request.mode=='relative_strength' and request.benchmark not in request.symbols else aligned.get(request.benchmark)
        result=simulate_rotation({s:aligned[s] for s in universe},request.model_dump(),bench)
        used={**{s:aligned[s] for s in universe},**({'benchmark:'+request.benchmark:bench} if bench is not None else {})}
        identity=dict(engine=ENGINE,kind='rotation',settings=request.model_dump(mode='json',exclude={'refresh'}),bars=bars_fingerprint(used))
        return dict(engine=ENGINE,kind='rotation',status='partial' if errors else 'ok',calculated_at=utc_ms(),analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            settings=request.model_dump(mode='json'),bars_hash=identity['bars'],dataset_hashes={s:d['dataset_hash'] for s,d in datasets.items()},errors=errors,
            window=dict(start=common[0],end=common[-1]+duration,bars=len(common)),research=result,methods=[
                'Score at a completed close: trailing return over the lookback ending `skip` bars earlier (cross-sectional), or that minus the benchmark return over the same window (relative strength).',
                'Top-k by score, equal weight; with the absolute filter, non-positive scores stay in cash. Rebalance fills at the next open; fee, slippage and half the spread are charged on traded notional.',
                'Benchmark: equal-weight buy and hold of the same universe from the first execution open, with one entry cost.',
                'Fixed current universe (survivorship and selection bias); one sample and one parameter set, no multiple-testing adjustment; long-only spot, no borrow or funding.'])
    finally:_slots.release()


class CarryRequest(Costs):
    symbol:str=Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    interval:Literal['1h','4h']='1h'
    limit:int=Field(default=500,ge=50,le=500,strict=True)
    enter_annualized_pct:float=Field(default=10,ge=-100,le=1000)
    exit_annualized_pct:float=Field(default=3,ge=-100,le=1000)
    max_holding_bars:int=Field(default=168,ge=1,le=500,strict=True)
    notional:float=Field(default=10000,gt=0,le=1e12)
    refresh:bool=False

    @model_validator(mode='after')
    def check(self):
        if self.exit_annualized_pct>self.enter_annualized_pct:raise ValueError('Exit threshold must not exceed entry threshold')
        return self


@quant_router.post('/labs/funding-carry')
def funding_carry_lab(request:CarryRequest):
    from app.quant.derivatives import DerivativesRequest,collect,funding_interval_hours
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        data,errors,hashes,(start,end)=collect(DerivativesRequest(symbol=request.symbol,interval=request.interval,limit=request.limit,refresh=request.refresh))
        if not data['perp'] or not data['spot'] or not data['funding']:raise HTTPException(422,'Perpetual, spot and funding history are all required: '+'; '.join(f'{k}: {v}' for k,v in errors.items()))
        hours=funding_interval_hours([f['time'] for f in data['funding']])
        settings=dict(request.model_dump(),funding_interval_hours=hours)
        result=simulate_carry(data['perp'],data['spot'],data['funding'],settings)
        identity=dict(engine=ENGINE,kind='funding-carry',settings=request.model_dump(mode='json',exclude={'refresh'}),window=[start,end],perp=data['perp'],spot=data['spot'],funding=data['funding'])
        return dict(engine=ENGINE,kind='funding-carry',status='partial' if errors else 'ok',calculated_at=utc_ms(),analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            settings=settings,window=dict(start=start,end=end),errors=errors,research=result,methods=[
                'Position: long spot and short perpetual with equal entry notional. Entry when the latest settled funding rate, annualized by the observed settlement interval, is at or above the entry threshold; exit below the exit threshold or after the maximum holding bars.',
                'Decisions at a completed close use only funding settled by then and fill at the next completed close (only closes are available for both legs); fee, slippage and half the spread are charged on all four fills.',
                'The short perpetual receives rate x position value at each settlement while held (negative funding is paid). Basis P&L is marked on both legs.',
                'Not modeled: perpetual margin and liquidation, spot financing, transfer delays and venue risk. Funding history is venue-specific. Descriptive research, not a yield promise.'])
    finally:_slots.release()


class ImbalanceRequest(Costs):
    symbol:str=Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    product:Literal['spot','perpetual']='spot'
    interval:Literal['5m','15m','30m','1h','4h']='15m'
    limit:int=Field(default=1000,ge=100,le=1000,strict=True)
    window:int=Field(default=50,ge=10,le=500,strict=True)
    entry_z:float=Field(default=2.0,gt=0,le=10)
    hold_bars:int=Field(default=4,ge=1,le=100,strict=True)
    direction:Literal['long','both']='both'
    refresh:bool=False


@quant_router.post('/labs/orderflow-imbalance')
def imbalance_lab(request:ImbalanceRequest):
    from app.quant.orderflow import bar_flow
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        dataset=candles(CandleQuery(product=request.product,symbol=request.symbol,interval=request.interval,limit=request.limit,closed_only=True,refresh=request.refresh))
        bars=[Candle.model_validate(b) for b in dataset['bars']]
        if len(bars)<request.window+20:raise HTTPException(422,'Too few completed candles')
        result=simulate_imbalance(bars,bar_flow(bars,request.window),request.model_dump())
        identity=dict(engine=ENGINE,kind='orderflow-imbalance',settings=request.model_dump(mode='json',exclude={'refresh'}),bars=bars_fingerprint({request.symbol:bars}))
        return dict(engine=ENGINE,kind='orderflow-imbalance',calculated_at=utc_ms(),analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            settings=request.model_dump(mode='json'),dataset_hash=dataset['dataset_hash'],window=dict(start=dataset['start'],end=dataset['end']),research=result,methods=[
                'Signal: delta z-score of a completed bar (taker buy minus sell volume versus the prior window only) at or beyond the threshold; enter in its direction at the next open, exit at the open after the holding bars. No overlapping positions.',
                'Fee, slippage and half the spread on both fills. Kline taker volumes only: no historical order book, queue position or latency, so execution-sensitive effects are not captured.',
                'Venue-specific flow; one sample and one parameter set.'])
    finally:_slots.release()
