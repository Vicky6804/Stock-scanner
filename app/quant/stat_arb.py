"""Statistical arbitrage (pairs) research: cointegration, causal spreads and both-leg simulation.

Research only. Nothing here places orders. Correlation is reported separately and is never
treated as cointegration. Every spread statistic at bar ``t`` uses only bars completed by
``t``; simulated orders execute no earlier than the following open.
"""
from decimal import Decimal,localcontext
import itertools
import math
import warnings

import numpy as np
from statsmodels.tsa.stattools import adfuller,coint

ENGINE='pairs-research/1'


def _ols(y,x):
    """y = alpha + beta x by OLS; None when x is (numerically) constant."""
    xc=x-x.mean();den=float(xc@xc)
    if den<=np.finfo(float).eps*len(x)*max(1.0,float(np.abs(x).max())**2):return None
    beta=float(xc@(y-y.mean()))/den
    return float(y.mean()-beta*x.mean()),beta


def half_life(residuals):
    """AR(1) half-life in bars of a residual series; None unless 0 < phi < 1."""
    r=np.asarray(residuals,dtype=float)
    if len(r)<10:return None
    fit=_ols(r[1:],r[:-1])
    if fit is None:return None
    phi=fit[1]
    return -math.log(2)/math.log(phi) if 0<phi<1 and not math.isclose(phi,1,abs_tol=1e-12) else None


def _returns_correlation(a,b):
    ra,rb=np.diff(a),np.diff(b)
    if len(ra)<3 or ra.std()==0 or rb.std()==0:return None
    return float(np.corrcoef(ra,rb)[0,1])


def pair_statistics(log_a,log_b,stability_windows=4,alpha=0.05):
    """Descriptive in-sample relationship statistics for one aligned pair of log prices."""
    a=np.asarray(log_a,dtype=float);b=np.asarray(log_b,dtype=float)
    out=dict(observations=len(a),return_correlation=_returns_correlation(a,b),hedge_ratio=None,intercept=None,
        coint_statistic=None,coint_pvalue=None,residual_adf_pvalue=None,half_life_bars=None,residual_std=None,
        beta_stability=None,reason=None)
    if len(a)!=len(b):raise ValueError('Pair series must be aligned')
    if len(a)<40:out['reason']='At least 40 aligned bars are required';return out
    fit=_ols(a,b)
    if fit is None:out['reason']='Constant reference leg; hedge ratio undefined';return out
    out['intercept'],out['hedge_ratio']=fit
    residual=a-fit[0]-fit[1]*b;out['residual_std']=float(residual.std(ddof=1))
    out['half_life_bars']=half_life(residual)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            # Engle-Granger uses MacKinnon critical values for an *estimated* hedge ratio,
            # unlike a plain ADF on residuals, which overstates significance.
            stat,pvalue,_=coint(a,b,trend='c',autolag=None,maxlag=1)
            adf_p=adfuller(residual,maxlag=1,regression='c',autolag=None)[1]
        if math.isfinite(stat) and math.isfinite(pvalue):out.update(coint_statistic=float(stat),coint_pvalue=float(pvalue),residual_adf_pvalue=float(adf_p))
    except (ValueError,np.linalg.LinAlgError):out['reason']='Singular cointegration regression'
    # Stability: hedge ratios and cointegration on consecutive non-overlapping segments.
    size=len(a)//stability_windows;segments=[]
    if size>=20:
        for i in range(stability_windows):
            s=slice(i*size,(i+1)*size);seg=_ols(a[s],b[s])
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore');p=float(coint(a[s],b[s],trend='c',autolag=None,maxlag=1)[1])
            except (ValueError,np.linalg.LinAlgError):p=None
            segments.append(dict(start_index=i*size,beta=seg[1] if seg else None,coint_pvalue=p))
        betas=[x['beta'] for x in segments if x['beta'] is not None]
        out['beta_stability']=dict(segments=segments,beta_min=min(betas) if betas else None,beta_max=max(betas) if betas else None,
            sign_changes=sum(1 for x,y in zip(betas,betas[1:]) if x*y<0),
            segments_cointegrated=sum(1 for x in segments if x['coint_pvalue'] is not None and x['coint_pvalue']<alpha))
    return out


def adjust_pvalues(pvalues):
    """Holm (family-wise) and Benjamini-Hochberg (false discovery) adjusted p-values."""
    items=[(p,i) for i,p in enumerate(pvalues) if p is not None];m=len(items)
    holm=[None]*len(pvalues);bh=[None]*len(pvalues)
    ordered=sorted(items);running=0.0
    for rank,(p,i) in enumerate(ordered):
        running=max(running,min(1.0,(m-rank)*p));holm[i]=running
    running=1.0
    for rank,(p,i) in reversed(list(enumerate(ordered))):
        running=min(running,min(1.0,p*m/(rank+1)));bh[i]=running
    return holm,bh


def select_pairs(log_prices,alpha=0.05):
    """Screen every pair in a fixed universe; adjusted p-values control repeated testing."""
    symbols=sorted(log_prices);rows=[]
    for x,y in itertools.combinations(symbols,2):
        stats=pair_statistics(log_prices[x],log_prices[y])
        rows.append(dict(leg_a=x,leg_b=y,**{k:v for k,v in stats.items() if k!='beta_stability'},
            stable_segments=(stats['beta_stability'] or {}).get('segments_cointegrated')))
    holm,bh=adjust_pvalues([r['coint_pvalue'] for r in rows])
    for r,h,q in zip(rows,holm,bh):
        r.update(holm_pvalue=h,bh_qvalue=q,
            classification='unavailable' if r['coint_pvalue'] is None else
            'cointegrated (BH)' if q is not None and q<alpha else
            'correlated, not cointegrated' if r['return_correlation'] is not None and r['return_correlation']>=0.7 else 'not cointegrated')
    rows.sort(key=lambda r:(r['coint_pvalue'] is None,r['coint_pvalue'] or 1,r['leg_a'],r['leg_b']))
    return dict(pairs=rows,tested=len(rows),alpha=alpha)


def rolling_spread(log_a,log_b,window):
    """Causal spread: hedge ratio and residual moments from the trailing window ending at t."""
    a=np.asarray(log_a,dtype=float);b=np.asarray(log_b,dtype=float);rows=[]
    for t in range(len(a)):
        if t+1<window:rows.append(dict(beta=None,residual=None,zscore=None,reason='warm-up'));continue
        s=slice(t+1-window,t+1);fit=_ols(a[s],b[s])
        if fit is None:rows.append(dict(beta=None,residual=None,zscore=None,reason='constant reference leg'));continue
        resid=a[s]-fit[0]-fit[1]*b[s];sd=float(resid.std(ddof=1))
        if sd<=0 or not math.isfinite(sd):rows.append(dict(beta=fit[1],residual=float(resid[-1]),zscore=None,reason='constant residual'));continue
        rows.append(dict(beta=fit[1],residual=float(resid[-1]),zscore=float((resid[-1]-resid.mean())/sd),reason=None))
    return rows


def D(value):return Decimal(str(value)) if not isinstance(value,Decimal) else value


def simulate_pair(bars_a,bars_b,spreads,settings):
    """Both-leg event simulation with Decimal accounting.

    Signals use the spread at a completed close; both legs execute at the next open with
    per-leg adverse costs. ``leg_execution='second_leg_close'`` models legging risk: the
    second leg fills at that bar's close instead of the open. Capacity is a participation
    cap on each leg's bar quote volume; both legs scale to the smaller capacity so the
    position stays hedged, and an entry below ``min_notional`` is skipped, not partly filled.
    """
    with localcontext() as ctx:
        ctx.prec=40
        cost=(D(settings['fee_bps'])+D(settings['slippage_bps'])+D(settings['spread_bps'])/2)/10000
        entry_z,exit_z,stop_z=float(settings['entry_z']),float(settings['exit_z']),float(settings['stop_z'])
        notional=D(settings['leg_notional']);cap=D(settings['max_participation_pct'])/100;minimum=D(settings['min_notional'])
        cash=D(settings['initial_cash']);position=None;trades=[];skipped=[];curve=[]
        def fill(price,side):return price*(1+cost) if side>0 else price*(1-cost)
        for t in range(len(bars_a)-1):
            nxt=t+1;ba,bb=bars_a[nxt],bars_b[nxt];z=spreads[t]['zscore']
            if position is not None:
                held=nxt-position['entry_index']
                reason=('spread undefined' if z is None else 'stop: |z| beyond stop' if abs(z)>=stop_z else
                    'reverted: |z| within exit' if abs(z)<=exit_z else 'maximum holding' if held>=settings['max_holding_bars'] else None)
                if reason:
                    pa=fill(D(ba.open),-position['side_a']);second=D(bb.close if settings['leg_execution']=='second_leg_close' else bb.open)
                    pb=fill(second,-position['side_b'])
                    pnl_a=position['qty_a']*(pa-position['price_a'])*position['side_a'];pnl_b=position['qty_b']*(pb-position['price_b'])*position['side_b']
                    cash+=pnl_a+pnl_b
                    trades.append(dict(entry_time=position['time'],exit_time=ba.open_time,direction=position['direction'],entry_z=position['z'],
                        exit_z=z,exit_reason=reason,holding_bars=held,notional_a=str(position['notional_a']),notional_b=str(position['notional_b']),
                        pnl_a=str(pnl_a),pnl_b=str(pnl_b),net_pnl=str(pnl_a+pnl_b)))
                    position=None
            elif z is not None and abs(z)>=entry_z and spreads[t]['beta'] is not None and spreads[t]['beta']>0:
                beta=D(spreads[t]['beta']);side_a=-1 if z>0 else 1;side_b=-side_a
                want_a=notional;want_b=notional*beta
                room=min(D(ba.quote_volume)*cap/want_a if want_a else 0,D(bb.quote_volume)*cap/want_b if want_b else 0,D(1))
                na,nb=want_a*room,want_b*room
                if min(na,nb)<minimum:
                    skipped.append(dict(time=ba.open_time,z=z,reason='Hedged size below minimum notional after both-leg capacity'))
                else:
                    pa=fill(D(ba.open),side_a);second=D(bb.close if settings['leg_execution']=='second_leg_close' else bb.open)
                    pb=fill(second,side_b)
                    position=dict(entry_index=nxt,time=ba.open_time,z=z,side_a=side_a,side_b=side_b,qty_a=na/D(ba.open),qty_b=nb/second,
                        price_a=pa,price_b=pb,notional_a=na,notional_b=nb,direction='short A / long B' if side_a<0 else 'long A / short B')
            mark=cash
            if position is not None:
                mark+=position['qty_a']*(D(ba.close)-position['price_a'])*position['side_a']+position['qty_b']*(D(bb.close)-position['price_b'])*position['side_b']
            curve.append(dict(time=ba.end_time,equity=str(mark),open_position=position is not None))
        nets=[D(t['net_pnl']) for t in trades];wins=[n for n in nets if n>0]
        return dict(trades=trades,skipped_entries=skipped,equity_curve=curve,open_position_at_end=position is not None,
            summary=dict(trades=len(trades),net_realized_pnl=str(sum(nets,Decimal(0))),final_equity=curve[-1]['equity'] if curve else str(cash),
                win_rate_pct=str(D(100)*len(wins)/len(nets)) if nets else None,
                average_holding_bars=sum(t['holding_bars'] for t in trades)/len(trades) if trades else None,
                stop_exits=sum(1 for t in trades if t['exit_reason'].startswith('stop')),skipped_entries=len(skipped)))


# ---------------------------------------------------------------- API
from concurrent.futures import ThreadPoolExecutor
import hashlib
from typing import Annotated,Literal

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,model_validator

from app.quant.api import candles,quant_router
from app.quant.labs_api import _slots
from app.quant.market_data import Candle,CandleQuery,INTERVAL_MS,encoded,utc_ms


class PairsRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    dataset:CandleQuery=Field(default_factory=lambda:CandleQuery(interval='1h',limit=1000))
    symbols:list[Annotated[str,Field(pattern=r'^[A-Z0-9]{2,30}$')]]=Field(default_factory=lambda:['BTCUSDT','ETHUSDT','SOLUSDT'],min_length=2,max_length=8)
    formation_fraction:Decimal=Field(default=Decimal('0.5'),ge=Decimal('0.2'),le=Decimal('0.8'))
    pair:list[Annotated[str,Field(pattern=r'^[A-Z0-9]{2,30}$')]]|None=Field(default=None,min_length=2,max_length=2)
    alpha:Decimal=Field(default=Decimal('0.05'),gt=0,lt=1)
    window:int=Field(default=120,ge=30,le=500,strict=True)
    entry_z:Decimal=Field(default=Decimal('2'),gt=0,le=10)
    exit_z:Decimal=Field(default=Decimal('0.5'),ge=0,le=10)
    stop_z:Decimal=Field(default=Decimal('4'),gt=0,le=20)
    max_holding_bars:int=Field(default=100,ge=1,le=1000,strict=True)
    leg_notional:Decimal=Field(default=Decimal('1000'),gt=0,le=Decimal('1e9'))
    initial_cash:Decimal=Field(default=Decimal('10000'),gt=0,le=Decimal('1e12'))
    min_notional:Decimal=Field(default=Decimal('10'),ge=0,le=Decimal('1e9'))
    max_participation_pct:Decimal=Field(default=Decimal('1'),gt=0,le=100)
    fee_bps:Decimal=Field(default=Decimal('10'),ge=0,le=200)
    slippage_bps:Decimal=Field(default=Decimal('5'),ge=0,le=1000)
    spread_bps:Decimal=Field(default=Decimal('5'),ge=0,le=1000)
    leg_execution:Literal['same_open','second_leg_close']='same_open'

    @model_validator(mode='after')
    def bounds(self):
        if not self.dataset.closed_only or self.dataset.limit>1000:raise ValueError('Pairs studies require closed candles and at most 1000 bars')
        if len(set(self.symbols))!=len(self.symbols):raise ValueError('Universe symbols must be unique')
        if self.pair and (self.pair[0]==self.pair[1] or not set(self.pair)<=set(self.symbols)):raise ValueError('Chosen pair must be two distinct universe symbols')
        if not self.exit_z<self.entry_z<self.stop_z:raise ValueError('Require exit z < entry z < stop z')
        return self


def pairs_study(data,request):
    """Align, select on the formation segment, simulate only on the later segment."""
    common=sorted(set.intersection(*(set(b.open_time for b in series) for series in data.values())))
    duration=INTERVAL_MS[request.dataset.interval]
    if len(common)<80:raise ValueError('Fewer than 80 common completed bars across the universe')
    from app.quant.nse_data import has_gaps  # NSE: nights, weekends and holidays are not gaps
    if has_gaps(common,request.dataset.interval,request.dataset.product):raise ValueError('Common timeline has gaps; pairs studies require contiguous aligned bars')
    index={s:{b.open_time:b for b in series} for s,series in data.items()}
    aligned={s:[index[s][t] for t in common] for s in data}
    dropped={s:len(series)-len(common) for s,series in data.items()}
    logs={s:np.log([float(b.close) for b in bars]) for s,bars in aligned.items()}
    split=int(len(common)*float(request.formation_fraction))
    if split<40 or len(common)-split<request.window//2:raise ValueError('Formation or evaluation segment too short for the chosen window')
    selection=select_pairs({s:v[:split] for s,v in logs.items()},float(request.alpha))
    if request.pair:leg_a,leg_b=sorted(request.pair);chosen='user-specified before evaluation'
    else:
        best=next((r for r in selection['pairs'] if r['coint_pvalue'] is not None),None)
        if best is None:raise ValueError('No pair has a defined cointegration statistic in the formation segment')
        leg_a,leg_b=best['leg_a'],best['leg_b'];chosen='lowest formation-segment Engle-Granger p-value'
    spreads=rolling_spread(logs[leg_a],logs[leg_b],request.window)
    settings=dict(fee_bps=request.fee_bps,slippage_bps=request.slippage_bps,spread_bps=request.spread_bps,entry_z=request.entry_z,
        exit_z=request.exit_z,stop_z=request.stop_z,leg_notional=request.leg_notional,max_participation_pct=request.max_participation_pct,
        min_notional=request.min_notional,initial_cash=request.initial_cash,max_holding_bars=request.max_holding_bars,leg_execution=request.leg_execution)
    # Evaluation starts at the split; earlier bars only warm up the trailing estimates.
    simulation=simulate_pair(aligned[leg_a][split:],aligned[leg_b][split:],spreads[split:],settings)
    evaluation=pair_statistics(logs[leg_a][split:],logs[leg_b][split:])
    return dict(bars=len(common),formation_bars=split,evaluation_bars=len(common)-split,dropped_unaligned=dropped,
        selection=selection,chosen_pair=dict(leg_a=leg_a,leg_b=leg_b,rule=chosen,
            formation=next(r for r in selection['pairs'] if (r['leg_a'],r['leg_b'])==(leg_a,leg_b)),evaluation=evaluation),
        spread=[dict(time=aligned[leg_a][i].end_time,**{k:v for k,v in spreads[i].items()}) for i in range(split,len(common))],
        simulation=simulation)


@quant_router.post('/labs/pairs')
def pairs_lab(request:PairsRequest):
    from app.quant.market_data import use_calendar;use_calendar(request.dataset.product)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        try:start,end=request.dataset.bounds(utc_ms())
        except ValueError as error:raise HTTPException(422,str(error)) from None
        query=request.dataset.model_copy(update={'start':start,'end':end})
        datasets={};errors={}
        def collect(symbol):
            try:return symbol,candles(query.model_copy(update={'symbol':symbol})),None
            except HTTPException as error:return symbol,None,dict(status=error.status_code,detail=error.detail)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for symbol,dataset,error in pool.map(collect,request.symbols):
                if dataset is not None:datasets[symbol]=dataset
                else:errors[symbol]=error
        if len(datasets)<2:raise HTTPException(422,'Fewer than two symbols returned data')
        data={s:[Candle.model_validate(c) for c in d['bars']] for s,d in datasets.items()}
        effective=request.model_copy(update={'dataset':query.model_copy(update={'refresh':False})})
        try:research=pairs_study(data,effective)
        except ValueError as error:raise HTTPException(422,str(error)) from None
        identity=dict(engine=ENGINE,settings=effective.model_dump(mode='json'),datasets={s:d['dataset_hash'] for s,d in sorted(datasets.items())},unavailable=sorted(errors))
        return dict(engine=ENGINE,status='partial' if errors else 'ok',calculated_at=utc_ms(),
            analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),settings=effective.model_dump(mode='json'),
            dataset_hashes={s:d['dataset_hash'] for s,d in datasets.items()},errors=errors,research=research,methods=[
                'Fixed user-selected universe, not historical membership; survivorship and selection bias remain.',
                'Hedge ratio: OLS of log(A) on log(B). Cointegration: Engle-Granger with MacKinnon critical values for an estimated hedge ratio. Return correlation is reported separately and is not cointegration.',
                'Pair screening tests every pair; Holm and Benjamini-Hochberg adjusted p-values account for repeated testing. Selection uses only the formation segment; simulation uses only the later evaluation segment.',
                'Spread z-score at each bar uses a trailing window of completed bars: rolling hedge ratio, residual mean and sample standard deviation. Half-life is ln(2)/-ln(phi) from AR(1) on residuals, only when 0<phi<1.',
                'Signals at a completed close execute both legs at the next open with per-leg fee, slippage and half the full spread, all adverse. Leg B notional is hedge ratio times leg A notional (log-price hedge).',
                'Both legs scale to the smaller participation-capped quote-volume capacity so the position stays hedged; entries below minimum notional are skipped. "second_leg_close" models legging risk by filling leg B at that bar\'s close.',
                'Short legs assume borrow (spot) or a perpetual contract is available; borrow fees, funding, margin and liquidation are not modeled. OHLC cannot prove simultaneous fills. Past cointegration may break.'])
    finally:_slots.release()
