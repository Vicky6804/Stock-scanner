"""Conditional block-bootstrap and Gaussian AR(1) equity-return scenarios.

This module never reads market providers, simulates orders or estimates a
validated probability of future trading profit. Accounting inputs stay exact;
statistical simulations use finite floating-point log returns.
"""
from decimal import Decimal
from math import exp,expm1,fsum,isfinite,sqrt
from random import Random
from typing import Literal

from pydantic import Field,model_validator

from app.quant.market_data import INTERVAL_MS
from app.quant.performance import number
from app.quant.portfolio_ledger import LedgerError,decimal_math,digest,text,timestamp
from app.quant.strategy_rules import StrictModel

SCENARIO_ENGINE='conditional-equity-scenarios/1'
METHODS=('circular_block_bootstrap','gaussian_ar1')


class ScenarioPlan(StrictModel):
    methods:list[Literal['circular_block_bootstrap','gaussian_ar1']]=Field(default_factory=lambda:list(METHODS),min_length=1,max_length=2)
    paths:int=Field(default=1000,ge=200,le=2000,strict=True)
    seed:int=Field(default=0,ge=0,le=4294967295,strict=True)
    block_bars:int=Field(default=5,ge=2,le=200,strict=True)
    horizon_bars:int|None=Field(default=None,ge=1,le=2000,strict=True)
    central_mass:Decimal=Field(default=Decimal('.95'),ge=Decimal('.5'),le=Decimal('.99'))

    @model_validator(mode='after')
    def unique_methods(self):
        if len(set(self.methods))!=len(self.methods):raise ValueError('Scenario methods must be unique')
        return self


@decimal_math
def scenario_source(points,interval):
    if interval not in INTERVAL_MS or not 3<=len(points)<=2001:raise LedgerError('Scenario source requires 2–2000 native returns and a known interval')
    canonical=[]
    for point in points:
        stamp=timestamp(point['time']);equity=number(point['equity'])
        if equity<=0:raise LedgerError('Scenario source equity must remain strictly positive')
        canonical.append(dict(time=stamp,equity=text(equity)))
    if any(b['time']-a['time']!=INTERVAL_MS[interval] for a,b in zip(canonical,canonical[1:])):
        raise LedgerError('Scenario equity must be ordered and natively contiguous; gaps are not shuffled away')
    values=[number(p['equity']) for p in canonical]
    returns=[float((b/a).ln()) for a,b in zip(values,values[1:])]
    if not all(isfinite(r) for r in returns):raise LedgerError('Scenario log returns are nonfinite')
    return canonical,returns,dict(interval=interval,start=canonical[0]['time'],end=canonical[-1]['time'],
        sample_returns=len(returns),elapsed_ms=canonical[-1]['time']-canonical[0]['time'],
        initial_equity=text(values[0]),final_equity=text(values[-1]),observed_net_return_pct=text(100*(values[-1]/values[0]-1)),
        series_hash=digest(dict(interval=interval,points=canonical)),
        return_convention='Log ratios of consecutive net marked equity, including the initial cash baseline; no new execution costs are appended')


def percentile(values,probability):
    if not values or not 0<=probability<=1 or not all(isfinite(v) for v in values):raise LedgerError('Invalid scenario percentile inputs')
    ordered=sorted(values);position=(len(values)-1)*probability;lower=int(position);weight=position-lower
    return ordered[lower]*(1-weight)+ordered[min(lower+1,len(ordered)-1)]*weight


def circular_indices(size,block_bars,horizon,rng):
    indices=[]
    while len(indices)<horizon:
        start=rng.randrange(size);indices.extend((start+i)%size for i in range(min(block_bars,horizon-len(indices))))
    return indices


def fit_ar1(values):
    x,y=values[:-1],values[1:];count=len(x)
    if count<3:return dict(available=False,reason='AR(1) requires at least three lagged regression pairs')
    mx,my=fsum(x)/count,fsum(y)/count
    denominator=fsum((v-mx)**2 for v in x)
    if denominator<=1e-24:return dict(available=False,reason='Lagged return variance is too small to identify AR(1)')
    phi=fsum((a-mx)*(b-my) for a,b in zip(x,y))/denominator;intercept=my-phi*mx
    residuals=[b-intercept-phi*a for a,b in zip(x,y)];sigma=sqrt(fsum(e*e for e in residuals)/(count-2))
    output=dict(available=True,reason=None,intercept=intercept,phi=phi,innovation_sigma=sigma,regression_pairs=count,
        residual_degrees_of_freedom=count-2,initial_log_return=values[-1],
        fitting='OLS with intercept; innovation sample variance uses regression_pairs minus two fitted parameters')
    if not all(isfinite(v) for v in (phi,intercept,sigma)) or sigma<=1e-12:
        output.update(available=False,reason='AR(1) innovations are degenerate or nonfinite')
    elif abs(phi)>=.99:output.update(available=False,reason='AR(1) fails the declared absolute-phi < 0.99 stability gate; coefficient is not clipped')
    residual_mean=fsum(residuals)/count;centered=[e-residual_mean for e in residuals];variance=fsum(e*e for e in centered)/count
    output['residual_diagnostics']=dict(
        skewness=(fsum(e**3 for e in centered)/count)/(variance**1.5) if variance else None,
        excess_kurtosis=(fsum(e**4 for e in centered)/count)/(variance**2)-3 if variance else None,
        interpretation='Descriptive residual moments; Gaussian/homoskedastic assumptions and parameter uncertainty are not validated by these values')
    return output


def simulate_ar1(model,horizon,rng):
    previous=model['initial_log_return'];path=[]
    for _ in range(horizon):
        previous=model['intercept']+model['phi']*previous+rng.gauss(0.,model['innovation_sigma']);path.append(previous)
    return path


def path_statistics(log_returns,checkpoints):
    level=0.;peak=0.;maximum=0.;fan={0:100.};valid=True
    for step,value in enumerate(log_returns,1):
        level+=value
        if not isfinite(level):return dict(available=False,reason='Nonfinite simulated log equity',final_log_return=None,total_return_pct=None,max_drawdown_pct=None),{}
        peak=max(peak,level);maximum=max(maximum,-expm1(level-peak))
        if abs(level)>700:valid=False
        if step in checkpoints:fan[step]=100*exp(level) if abs(level)<=700 else None
    return dict(available=valid,reason=None if valid else 'Simulated log equity exceeds the declared ±700 numerical range; no clipping',
        final_log_return=level,total_return_pct=100*expm1(level) if valid else None,max_drawdown_pct=100*maximum),fan


def distribution(values,tail):
    return dict(lower=percentile(values,tail),median=percentile(values,.5),upper=percentile(values,1-tail),
        minimum=min(values),maximum=max(values),mean=fsum(v/len(values) for v in values))


def run_method(method,values,plan,horizon):
    count=len(values);tail=(1-float(plan.central_mass))/2
    gates=dict(minimum_native_returns=60,minimum_expected_draws_per_central_tail=20,
        source_returns=count,expected_draws_per_central_tail=float(Decimal(plan.paths)*(1-plan.central_mass)/2),
        maximum_horizon_source_multiple=2)
    reason=None;model=None
    if count<60:reason='Requires at least 60 contiguous native equity returns'
    elif Decimal(plan.paths)*(1-plan.central_mass)/2<20:reason='Requested central range has fewer than 20 expected Monte Carlo draws in either tail'
    elif horizon>2*count:reason='Scenario horizon exceeds twice the observed source span'
    if method=='circular_block_bootstrap':
        gates.update(minimum_nominal_full_blocks=20,nominal_full_blocks=count//plan.block_bars)
        if reason is None and count//plan.block_bars<20:reason='Requires at least 20 nominal full source blocks; these are not claimed independent'
    elif reason is None:
        model=fit_ar1(values)
        if not model['available']:reason=model['reason']
    result=dict(method=method,status='unavailable' if reason else 'available_conditional',reason=reason,adequacy=gates,model=model,
        paths_requested=plan.paths,paths_verified=0,summary=None,fan=[],path_audit=[])
    if reason:return result
    rng=Random(int(digest(dict(seed=plan.seed,method=method))[:16],16));checkpoints={round(i*horizon/min(40,horizon)) for i in range(1,min(40,horizon)+1)}
    fans={step:[] for step in [0,*sorted(checkpoints)]};audit=[];traces=[]
    for index in range(plan.paths):
        if method=='circular_block_bootstrap':
            indices=circular_indices(count,plan.block_bars,horizon,rng);path=[values[i] for i in indices];sampling_hash=digest(indices)
        else:path=simulate_ar1(model,horizon,rng);sampling_hash=digest(path)
        stats,fan=path_statistics(path,checkpoints);audit.append(dict(index=index+1,sampling_hash=sampling_hash,**stats))
        if index<8:traces.append(dict(index=index+1,points=[dict(bar=k,equity_index=v) for k,v in fan.items()],
            source_return_indices=indices if method=='circular_block_bootstrap' else None))
        for step in fans:fans[step].append(fan.get(step))
    result.update(path_audit=audit,example_paths=traces,paths_verified=sum(p['available'] for p in audit))
    if result['paths_verified']!=plan.paths:
        result.update(status='unavailable',reason='At least one path is numerically unavailable; no scenarios were silently removed from summaries');return result
    totals=[p['total_return_pct'] for p in audit];drawdowns=[p['max_drawdown_pct'] for p in audit]
    result['summary']=dict(total_return_pct=distribution(totals,tail),max_drawdown_pct=distribution(drawdowns,tail),
        positive_path_frequency_pct=100*sum(p['final_log_return']>0 for p in audit)/plan.paths,
        frequency_interpretation='Empirical frequency among conditional simulated paths; not a calibrated probability of future profit')
    result['fan']=[dict(bar=step,lower=percentile(series,tail),median=percentile(series,.5),upper=percentile(series,1-tail)) for step,series in fans.items()]
    return result


def analyze_scenarios(points,interval,plan):
    canonical,values,source=scenario_source(points,interval);horizon=plan.horizon_bars or len(values)
    if plan.paths*horizon*len(plan.methods)>2000000:raise LedgerError('Scenario work exceeds two million path-bars; reduce paths, horizon or methods')
    results=[run_method(method,values,plan,horizon) for method in plan.methods]
    return dict(engine=SCENARIO_ENGINE,source=source,plan=plan.model_dump(mode='json'),horizon_bars=horizon,
        horizon_ms=horizon*INTERVAL_MS[interval],methods=results,
        coverage='all_methods_available' if all(r['status']=='available_conditional' for r in results) else 'partial_or_unavailable_methods',
        input_hash=digest(dict(engine=SCENARIO_ENGINE,points=canonical,interval=interval,plan=plan.model_dump(mode='json'))),
        conventions=dict(percentiles='Linear type-7 empirical interpolation',normalization='Each simulated path starts at equity index 100',
            central_mass=str(plan.central_mass),bands='Conditional scenario ranges, not confidence intervals on future expected returns',
            block_sampling='Uniform fixed-length circular blocks; original order within each block, end-to-start wraparound',
            monte_carlo='OLS Gaussian AR(1) on native net-equity log returns, initialized at the last observed return',
            precision='Exact Decimal source ratios and observed accounting; finite floating-point statistical paths'),
        limitations=['Scenarios condition on one inspected strategy execution and its historical return distribution. They do not establish a trading edge.',
            'Existing costs are embedded in net-equity returns. This does not rerun strategy signals, fills, liquidity, margin, risk stops or portfolio constraints on alternative markets.',
            'Circular blocks preserve only declared local order and impose an end-to-start boundary; longer dependence and regime changes can remain unmodeled.',
            'Gaussian AR(1) assumes a stable linear relationship and homoskedastic normal innovations. Heavy tails, volatility clustering and parameter-estimation uncertainty can be understated.',
            'Reported path frequencies and central scenario bands are model-conditional descriptions, not calibrated future profit probabilities or confidence intervals for an edge.',
            'No annualized Sharpe, significance, untouched holdout claim, multiple-testing correction or automatic deployment is inferred.',
            'Source gaps are rejected. Unavailable methods and numerical paths remain explicit; none are filled with zeros or silently dropped.'])
