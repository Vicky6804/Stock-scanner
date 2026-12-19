"""Portfolio Manager: multi-strategy allocation, correlation and risk contribution research.

Combines immutable saved backtests. Weights are estimated on an earlier estimation segment
only and then applied, without look-ahead, to the later holding segment. Capital is split
once: each strategy receives weight x capital, the weights sum to at most one, so no two
strategies can allocate the same capital. Each sleeve is held without rebalancing, scaling
its own simulated equity exactly, so no rebalancing trades or costs are invented.
"""
from contextlib import closing
from decimal import Decimal,localcontext
import hashlib
import json
from typing import Annotated,Literal

import numpy as np
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,model_validator

from app.quant.api import quant_router
from app.quant.market_data import encoded,utc_ms

ENGINE='multi-strategy-portfolio/1'
METHODS=('equal','fixed','inverse_volatility','risk_budget')


def equal_weights(n):return np.full(n,1.0/n)


def inverse_volatility(cov):
    vol=np.sqrt(np.diag(cov))
    if np.any(vol<=0):raise ValueError('A strategy has zero return volatility in the estimation segment; inverse-volatility weights are undefined')
    w=1/vol;return w/w.sum()


def risk_budget_weights(cov,budgets,tolerance=1e-12,iterations=10000):
    """Long-only weights whose risk contributions match the budgets (Spinu fixed-point iteration)."""
    b=np.asarray(budgets,dtype=float);b=b/b.sum();w=b/np.sqrt(np.diag(cov))
    if not np.all(np.isfinite(w)):raise ValueError('Risk-budget weights need positive volatility for every strategy')
    w=w/w.sum()
    for _ in range(iterations):
        marginal=cov@w;sigma=float(np.sqrt(w@marginal))
        if sigma<=0:raise ValueError('Portfolio volatility is zero; risk budgets are undefined')
        new=b*sigma/marginal;new=new/new.sum()
        if np.max(np.abs(new-w))<tolerance:return new
        w=0.5*w+0.5*new
    raise ValueError('Risk-budget solver did not converge')


def risk_contributions(weights,cov):
    """Component contributions w_i (Σw)_i / σ; they sum to portfolio volatility."""
    w=np.asarray(weights,dtype=float);marginal=cov@w;sigma=float(np.sqrt(w@marginal))
    if sigma<=0:return None,[None]*len(w),[None]*len(w)
    component=w*marginal/sigma
    return sigma,(marginal/sigma).tolist(),component.tolist()


def correlation(cov):
    vol=np.sqrt(np.diag(cov));out=[]
    for i in range(len(vol)):
        out.append([None if vol[i]==0 or vol[j]==0 else float(cov[i,j]/(vol[i]*vol[j])) for j in range(len(vol))])
    return out


def concentration(values):
    v=np.asarray([x for x in values if x is not None],dtype=float)
    if not len(v) or v.sum()<=0:return dict(hhi=None,effective_n=None)
    s=v/v.sum();h=float((s**2).sum());return dict(hhi=h,effective_n=1/h)


def max_drawdown(equity):
    peak=None;worst=Decimal(0)
    for e in equity:
        peak=e if peak is None or e>peak else peak
        if peak>0:worst=max(worst,(peak-e)/peak)
    return worst


def combine(curves,initial,fees,settings,exposures=None,fee_paths=None):
    """Pure allocation study. ``curves``: name -> [(time, equity Decimal)], ``initial``: name -> Decimal.

    Optional ``exposures``/``fee_paths``: name -> {time: Decimal} gross exposure and cumulative fees
    from the same runs; sleeves scale them by the identical buy-and-hold factor as equity.
    """
    names=sorted(curves)
    common=sorted(set.intersection(*(set(t for t,_ in curves[n]) for n in names)))
    if len(common)<30:raise ValueError('Fewer than 30 common equity timestamps across the selected backtests')
    eq={n:dict(curves[n]) for n in names}
    matrix=np.array([[float(eq[n][t]) for n in names] for t in common])
    if np.any(matrix<=0):raise ValueError('Non-positive equity prevents return calculation')
    returns=matrix[1:]/matrix[:-1]-1
    split=int(len(returns)*float(settings['estimation_fraction']))
    if split<20 or len(returns)-split<10:raise ValueError('Estimation or holding segment too short')
    est=returns[:split]
    cov=np.cov(est,rowvar=False,ddof=1).reshape(len(names),len(names))
    method=settings['method']
    if method=='equal':w=equal_weights(len(names))
    elif method=='inverse_volatility':w=inverse_volatility(cov)
    elif method=='risk_budget':w=risk_budget_weights(cov,[settings['budgets'].get(n,1) for n in names])
    else:
        fixed=np.array([float(settings['weights'].get(n,0)) for n in names]);w=fixed/fixed.sum()
    invested=Decimal(str(settings['invested_fraction']))
    with localcontext() as ctx:
        ctx.prec=40
        capital=Decimal(str(settings['capital']))
        weights=[Decimal(repr(float(x))) for x in w];total=sum(weights)
        weights=[x/total*invested for x in weights]
        allocated={n:capital*weights[i] for i,n in enumerate(names)}
        cash=capital-sum(allocated.values())
        start=common[split]  # holding begins at the first timestamp after the estimation segment
        hold=[t for t in common if t>=start]
        sleeves={n:[allocated[n]*eq[n][t]/eq[n][start] for t in hold] for n in names}
        portfolio=[cash+sum(sleeves[n][i] for n in names) for i in range(len(hold))]
        cost={n:fees[n]*allocated[n]/initial[n] for n in names}
        scale={n:allocated[n]/eq[n][start] for n in names}
        usage=None
        if exposures is not None and fee_paths is not None:
            gross=[sum(scale[n]*exposures[n][t] for n in names) for t in hold]
            util=[g/v if v>0 else None for g,v in zip(gross,portfolio)]
            window_fees={n:scale[n]*(fee_paths[n][hold[-1]]-fee_paths[n][start]) for n in names}
            peak=portfolio[0];dd=[]
            for v in portfolio:
                peak=max(peak,v);dd.append((v/peak-1)*100)
            usage=dict(gross_exposure=[str(g) for g in gross],utilization_pct=[None if u is None else str(100*u) for u in util],
                max_utilization_pct=str(100*max(u for u in util if u is not None)),mean_utilization_pct=str(100*sum(u for u in util if u is not None)/len([u for u in util if u is not None])),
                max_leverage=str(max(u for u in util if u is not None)),holding_fees_by_strategy={n:str(v) for n,v in window_fees.items()},
                holding_fees_total=str(sum(window_fees.values())),fees_pct_of_capital=str(100*sum(window_fees.values())/capital),
                drawdown_pct=[str(x) for x in dd],
                method='Sleeve exposure and fees scale by allocated capital / sleeve equity at the holding start (the same factor as equity). Fees are the exact cumulative-fee change inside the holding window. Leverage = gross exposure / portfolio equity; spot long sleeves cannot exceed 1.')
    hold_returns=returns[split:]
    hold_cov=np.cov(hold_returns,rowvar=False,ddof=1).reshape(len(names),len(names))
    sigma,marginal,component=risk_contributions(w*float(invested),cov)
    hsigma,_,hcomponent=risk_contributions(w*float(invested),hold_cov)
    return dict(strategies=names,common_points=len(common),estimation_returns=split,holding_points=len(hold),
        holding_start=start,holding_end=hold[-1],method=method,
        weights={n:str(weights[i]) for i,n in enumerate(names)},allocated_capital={n:str(v) for n,v in allocated.items()},
        unallocated_cash=str(cash),
        estimation=dict(volatility={n:float(np.sqrt(cov[i,i])) for i,n in enumerate(names)},correlation=correlation(cov),
            portfolio_volatility=sigma,marginal_risk=dict(zip(names,marginal)),risk_contribution=dict(zip(names,component)),
            risk_contribution_pct={n:None if sigma in (None,0) else 100*c/sigma for n,c in zip(names,component)}),
        holding=dict(correlation=correlation(hold_cov),portfolio_volatility=hsigma,
            risk_contribution_pct={n:None if hsigma in (None,0) else 100*c/hsigma for n,c in zip(names,hcomponent)}),
        concentration=dict(weights=concentration([float(x) for x in weights]),risk=concentration(component)),
        equity_curve=[dict(time=t,equity=str(v)) for t,v in zip(hold,portfolio)],
        sleeves={n:[str(v) for v in sleeves[n]] for n in names},
        summary=dict(initial=str(capital),final=str(portfolio[-1]),total_return_pct=str(100*(portfolio[-1]/capital-1)),
            max_drawdown_pct=str(100*max_drawdown(portfolio)),
            scaled_full_run_fees=str(sum(cost.values())),usage=usage,
            per_period_volatility=float(np.std(np.diff([float(x) for x in portfolio])/np.array([float(x) for x in portfolio[:-1]]),ddof=1))))


# ---------------------------------------------------------------- API
class PortfolioRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    run_hashes:list[Annotated[str,Field(pattern=r'^[a-f0-9]{64}$')]]=Field(min_length=2,max_length=10)
    method:Literal[METHODS]='equal'
    weights:dict[str,Decimal]=Field(default_factory=dict)
    budgets:dict[str,Decimal]=Field(default_factory=dict)
    capital:Decimal=Field(default=Decimal('100000'),gt=0,le=Decimal('1e12'))
    invested_fraction:Decimal=Field(default=Decimal('1'),gt=0,le=1)
    estimation_fraction:Decimal=Field(default=Decimal('0.5'),ge=Decimal('0.2'),le=Decimal('0.8'))

    @model_validator(mode='after')
    def check(self):
        if len(set(self.run_hashes))!=len(self.run_hashes):raise ValueError('Each backtest may be allocated only once')
        for name,values in (('weights',self.weights),('budgets',self.budgets)):
            if set(values)-set(self.run_hashes):raise ValueError(f'{name} reference unknown backtests')
            if any(v<0 for v in values.values()):raise ValueError(f'{name} must be nonnegative (long-only allocation)')
        if self.method=='fixed' and (set(self.weights)!=set(self.run_hashes) or sum(self.weights.values())<=0):
            raise ValueError('Fixed allocation needs a weight for every backtest with a positive total')
        if self.method=='risk_budget' and self.budgets and (set(self.budgets)!=set(self.run_hashes) or any(v<=0 for v in self.budgets.values())):
            raise ValueError('Risk budgets must be positive for every backtest (or omitted for equal risk)')
        return self


@quant_router.post('/portfolio/allocate')
def allocate(request:PortfolioRequest):
    from app.quant.backtest_api import results_db
    curves={};initial={};fees={};sources={};exposures={};fee_paths={}
    with closing(results_db()) as db:
        for run_hash in request.run_hashes:
            row=db.execute('SELECT strategy_id,version,result FROM quant_backtests WHERE run_hash=?',(run_hash,)).fetchone()
            if row is None:raise HTTPException(404,f'Backtest {run_hash[:12]} not found')
            result=json.loads(row[2])
            curves[run_hash]=[(p['time'],Decimal(p['equity'])) for p in result['equity_curve'] if p['equity'] is not None]
            exposures[run_hash]={p['time']:Decimal(p.get('exposure_quote') or 0) for p in result['equity_curve'] if p['equity'] is not None}
            fee_paths[run_hash]={p['time']:Decimal(p.get('fees_quote') or 0) for p in result['equity_curve'] if p['equity'] is not None}
            initial[run_hash]=Decimal(result['portfolio']['initial_cash']);fees[run_hash]=Decimal(result['portfolio']['fees_quote'])
            sources[run_hash]=dict(strategy_id=row[0],version=row[1],strategy_hash=result['settings']['strategy_hash'],
                timeframe=result['settings']['definition']['timeframe'],symbols=result['settings']['definition']['symbols'])
    settings=request.model_dump(mode='json')
    try:research=combine(curves,initial,fees,dict(settings,weights={k:Decimal(v) for k,v in settings['weights'].items()},
        budgets={k:float(v) for k,v in settings['budgets'].items()}),exposures,fee_paths)
    except ValueError as error:raise HTTPException(422,str(error)) from None
    identity=dict(engine=ENGINE,settings=settings)
    return dict(engine=ENGINE,calculated_at=utc_ms(),analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
        settings=settings,sources=sources,research=research,methods=[
            'Inputs are immutable saved backtests; returns are simple per-period equity changes at common timestamps only.',
            'Weights are estimated on the estimation segment only and applied from the first later timestamp. Results describe that holding segment.',
            'Equal: 1/N. Fixed: user weights normalized. Inverse volatility: 1/σ normalized. Risk budget: long-only weights whose component risk contributions w_i(Σw)_i/σ match the budgets (equal by default).',
            'Capital is split once: weight × invested fraction × capital per strategy; weights sum to at most one, so strategies cannot allocate the same capital. Unallocated capital is held as cash at zero return.',
            'Each sleeve is held without rebalancing and scales its own simulated equity exactly, including that run\'s fees. No rebalancing trades or costs are invented. Fees shown are full-run fees scaled to the allocated capital.',
            'Strategies with different symbols that overlap are not netted here; shared-symbol exposure appears in each sleeve separately. Correlation describes the sample and may change.',
            'Volatility is per period of the common timestamps, not annualized. This is research, not an allocation recommendation.'])
