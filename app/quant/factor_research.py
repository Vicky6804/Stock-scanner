"""Causal fixed-universe factor exposures and descriptive forward diagnostics."""
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from statistics import mean
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from app.quant.event_study import forward_label
from app.quant.factor_model import (FactorGates, FactorModel, correlation, deciles, exact_setting,
    groups, score_panel, target_turnover)
from app.quant.market_data import adjacent,CandleQuery, INTERVAL_MS
from app.quant.performance import number
from app.quant.portfolio_ledger import LedgerError, decimal_math, text
from app.quant.regime import add_regimes
from app.quant.research_features import ResearchParameters, research_features
from app.quant.strategy_rules import StrictModel
from app.quant.volume import add_volume


class FactorRequest(StrictModel):
    dataset: CandleQuery = Field(default_factory=CandleQuery)
    symbols: list[Annotated[str,Field(pattern=r'^[A-Z0-9]{2,30}$')]] = Field(default_factory=lambda:['ETHUSDT','SOLUSDT','BNBUSDT'],min_length=3,max_length=20)
    benchmark: str = Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    model: FactorModel = Field(default_factory=FactorModel)
    gates: FactorGates = Field(default_factory=FactorGates)
    parameters: ResearchParameters = Field(default_factory=ResearchParameters)
    momentum_lookback: int = Field(default=20,ge=1,le=250,strict=True)
    horizons: list[Annotated[int,Field(strict=True,ge=1,le=100)]] = Field(default_factory=lambda:[1,5,20],min_length=1,max_length=6)
    top_n: int = Field(default=1,ge=1,le=10,strict=True)
    fee_bps_per_side: Decimal = Field(default=Decimal(10),ge=0,le=200)
    slippage_bps_per_side: Decimal = Field(default=Decimal(5),ge=0,le=1000)
    redundancy_threshold: Decimal = Field(default=Decimal('.8'),gt=0,le=1)

    @field_validator('fee_bps_per_side','slippage_bps_per_side','redundancy_threshold',mode='before')
    @classmethod
    def exact_costs(cls,value):return exact_setting(value)

    @model_validator(mode='after')
    def bounded(self):
        if not self.dataset.closed_only or self.dataset.limit>1000:
            raise ValueError('Factor research requires completed candles and at most1000bars')
        if len(set(self.symbols))!=len(self.symbols) or self.benchmark in self.symbols:
            raise ValueError('Fixed universe must be unique and exclude its benchmark')
        if self.top_n>len(self.symbols):raise ValueError('Top cohort exceeds universe')
        self.horizons=sorted(set(self.horizons))
        return self


def feature_series(data,request):
    p=request.parameters.model_copy(update=dict(volume_order_quote=float(request.gates.order_quote),
        volume_min_quote=float(request.gates.min_quote_volume),volume_max_participation_pct=float(request.gates.max_participation_pct)))
    output={}
    for symbol,bars in data.items():
        rows=research_features(bars,request.dataset.interval,p)
        add_volume(bars,rows,request.dataset.interval,p);add_regimes(bars,rows,p)
        output[symbol]=rows
    return output


def trailing_return(bars,index,lookback,duration):
    if index is None or index<lookback:return None
    window=bars[index-lookback:index+1]
    if any(not adjacent(a,b) or b.end_time-b.open_time!=duration for a,b in zip(window,window[1:])):return None
    return window[-1].close/window[0].close-1


def display_measurement(value):
    return None if value is None else text(number(str(value)))


FUNDING_MAX_AGE_MS=24*3600000


def funding_asof(series,timestamp):
    """Latest settled funding rate with time <= timestamp, at most 24 hours old; None otherwise."""
    best=None
    for row in series or []:
        if row['time']<=timestamp and row.get('rate') is not None:best=row
        elif row['time']>timestamp:break
    return None if best is None or timestamp-best['time']>FUNDING_MAX_AGE_MS else best


@decimal_math
def decision_inputs(data,features,positions,timestamp,request,funding=None):
    raw={};gates={};evidence={};duration=INTERVAL_MS[request.dataset.interval]
    bindex=positions[request.benchmark].get(timestamp)
    breturn=trailing_return(data[request.benchmark],bindex,request.momentum_lookback,duration)
    bfeature=features[request.benchmark][bindex] if bindex is not None else {}
    roundtrip=2*(request.fee_bps_per_side+request.slippage_bps_per_side)
    for symbol in request.symbols:
        index=positions[symbol].get(timestamp);row=features[symbol][index] if index is not None else {}
        candle=data[symbol][index] if index is not None else None
        momentum=trailing_return(data[symbol],index,request.momentum_lookback,duration)
        quote=candle.quote_volume if candle else None
        participation=100*request.gates.order_quote/quote if quote else None
        natr=number(str(row['research_natr'])) if row.get('research_natr') is not None else None
        reasons=[]
        if candle is None:reasons.append('Aligned decision candle unavailable')
        if bindex is None:reasons.append('Aligned benchmark decision candle unavailable')
        if quote is None or quote<=0 or quote<request.gates.min_quote_volume:reasons.append('Mandatory quote-volume gate')
        if participation is None or participation>request.gates.max_participation_pct:reasons.append('Mandatory intended-order participation gate')
        if natr is None or natr>request.gates.max_natr_pct:reasons.append('Mandatory known-NATR risk ceiling')
        if roundtrip>request.gates.max_declared_roundtrip_bps:reasons.append('Mandatory declared-cost limit')
        if request.gates.require_historical_spread:reasons.append('Required historical spread is unavailable from candle data')
        raw[symbol]=dict(momentum=text(100*momentum) if momentum is not None else None,
            trend=display_measurement(row.get('trend_slope_pct')),volatility=display_measurement(natr),
            relative_strength=text(100*((1+momentum)/(1+breturn)-1)) if momentum is not None and breturn is not None else None,
            volume=display_measurement(row.get('volume_quote_rvol')),
            liquidity=text(quote/request.gates.order_quote) if quote is not None else None,
            mean_reversion=display_measurement(row.get('price_zscore')),
            market_regime=display_measurement(row.get('regime_direction')),
            derivatives_positioning=(lambda f:text(Decimal(str(f['rate']))*100) if f else None)(funding_asof((funding or {}).get(symbol),timestamp)),
            execution_cost=text(roundtrip),risk=display_measurement(row.get('downside_volatility_pct')))
        gates[symbol]=reasons
        evidence[symbol]=dict(quote_volume=text(quote) if quote is not None else None,
            order_participation_pct=text(participation) if participation is not None else None,
            normalized_atr_pct=display_measurement(natr),declared_roundtrip_bps=text(roundtrip),
            regime_direction=row.get('regime_direction'))
    return raw,gates,evidence,bfeature.get('regime_direction')


def mean_or_none(values):return mean(values) if values else None


def diagnostic(exposure,labels,top_n):
    symbols=sorted(exposure);cohort=groups(exposure,top_n)
    net=[str(labels[s]['cost_adjusted_return_pct']) for s in symbols]
    high=mean(labels[s]['cost_adjusted_return_pct'] for s in cohort['high'])
    low=mean(labels[s]['cost_adjusted_return_pct'] for s in cohort['low'])
    buckets=deciles(exposure)
    rows=[]
    for i in range(1,11) if buckets['status']=='available' else []:
        members=sorted(s for s,b in buckets['assignments'].items() if b==i)
        rows.append(dict(decile=i,members=members,count=len(members),
            mean_net_return_pct=mean_or_none([labels[s]['cost_adjusted_return_pct'] for s in members]),
            mean_gross_return_pct=mean_or_none([labels[s]['gross_return_pct'] for s in members])))
    return dict(information_coefficient=correlation([exposure[s] for s in symbols],net),
        rank_information_coefficient=correlation([exposure[s] for s in symbols],net,rank=True),
        high_symbols=cohort['high'],low_symbols=cohort['low'],high_mean_net_pct=high,low_mean_net_pct=low,
        high_mean_gross_pct=mean(labels[s]['gross_return_pct'] for s in cohort['high']),
        universe_mean_net_pct=mean(labels[s]['cost_adjusted_return_pct'] for s in symbols),
        high_minus_low_pp=high-low,deciles=dict(status=buckets['status'],reason=buckets['reason'],rows=rows))


def summarize(rows):
    fields=('information_coefficient','rank_information_coefficient','high_mean_net_pct','low_mean_net_pct',
            'high_mean_gross_pct','universe_mean_net_pct','high_minus_low_pp')
    return dict(complete_outcome_decisions=len(rows),
        valid_ic_decisions=sum(r['information_coefficient'] is not None for r in rows),
        valid_rank_ic_decisions=sum(r['rank_information_coefficient'] is not None for r in rows),
        means={key:mean_or_none([r[key] for r in rows if r[key] is not None]) for key in fields},
        deciles=[dict(decile=i,count=sum(r['deciles']['rows'][i-1]['count'] for r in rows),
            # Aggregate asset-label observations; do not average empty or unequal
            # decision buckets as if they had the same number of observations.
            mean_net_return_pct=(sum(r['deciles']['rows'][i-1]['mean_net_return_pct']*r['deciles']['rows'][i-1]['count']
                for r in rows if r['deciles']['rows'][i-1]['count'])/sum(r['deciles']['rows'][i-1]['count'] for r in rows)
                if any(r['deciles']['rows'][i-1]['count'] for r in rows) else None))
                for i in (range(1,11) if rows and rows[0]['deciles']['status']=='available' else [])])


def check_factor_work(request,bars):
    active=sum(spec.weight>0 for spec in request.model.factors)
    units=len(request.symbols)*bars*((2*active+1)*len(request.horizons)+active*(active-1)//2)
    if units>300000:raise LedgerError('Factor study exceeds300000asset-diagnostic work units; reduce the declared universe, bars, factors or horizons')
    return units


@decimal_math
def factor_study(data,request,funding=None):
    expected=set(request.symbols+[request.benchmark])
    if set(data)!=expected:raise LedgerError('Factor source keys must match the full requested universe and benchmark')
    if any(len(bars)>1000 for bars in data.values()):raise LedgerError('Factor source exceeds1000bars per symbol')
    work_units=check_factor_work(request,max((len(bars) for bars in data.values()),default=0))
    features=feature_series(data,request)
    positions={s:{bar.end_time:i for i,bar in enumerate(bars)} for s,bars in data.items()}
    times=sorted({bar.end_time for bars in data.values() for bar in bars})
    active=[spec.factor for spec in request.model.factors if spec.weight>0]
    timelines=[];estimates=defaultdict(list);regimes=defaultdict(list);pairs=defaultdict(list)
    for pair in combinations(active,2):pairs[pair]=[]
    previous=None;previous_time=None;turnovers=[];duration=INTERVAL_MS[request.dataset.interval]
    for timestamp in times:
        raw,gates,evidence,regime=decision_inputs(data,features,positions,timestamp,request,funding)
        panel=score_panel(raw,gates,request.model);panel.update(decision_time=timestamp,benchmark_regime_direction=regime,
            forward={},cohorts=None,target_turnover=None)
        for row in panel['rows']:row['gate_evidence']=evidence[row['symbol']]
        timelines.append(panel)
        if not panel['eligible']:
            previous=previous_time=None;continue
        rows=panel['rows'];scores={r['symbol']:r['score'] for r in rows};panel['cohorts']=groups(scores,request.top_n)
        continuity=previous is not None and timestamp-previous_time==duration
        panel['target_turnover']=target_turnover(previous if continuity else None,panel['cohorts']['high'])
        if panel['target_turnover'] is not None:turnovers.append(panel['target_turnover'])
        previous=panel['cohorts']['high'];previous_time=timestamp
        exposures={'model':scores,**{f:{r['symbol']:r['normalized'][f] for r in rows} for f in active}}
        ablations={f:{r['symbol']:r['ablations'][f] for r in rows} for f in active if all(r['ablations'][f] is not None for r in rows)}
        for first,second in combinations(active,2):
            coefficient=correlation(list(exposures[first].values()),list(exposures[second].values()))
            if coefficient is not None:pairs[(first,second)].append(coefficient)
        for horizon in request.horizons:
            labels={};excluded={}
            for symbol in request.symbols+[request.benchmark]:
                label,reason=forward_label(data[symbol],positions[symbol][timestamp],horizon,
                    request.fee_bps_per_side,request.slippage_bps_per_side)
                labels[symbol]=label
                if reason:excluded[symbol]=reason
            outcome=dict(complete=not excluded,excluded=excluded,labels=labels,diagnostics={},ablations={})
            panel['forward'][str(horizon)]=outcome
            if excluded:continue
            for name,exposure in exposures.items():
                stats=diagnostic(exposure,labels,request.top_n);outcome['diagnostics'][name]=stats
                estimates[(str(horizon),name)].append(stats)
                regimes[(str(horizon),name,str(regime) if regime is not None else 'unknown')].append(stats)
            for omitted,exposure in ablations.items():
                stats=diagnostic(exposure,labels,request.top_n);outcome['ablations'][omitted]=stats
                estimates[(str(horizon),'without_'+omitted)].append(stats)
    names=['model']+active+['without_'+f for f in active if len(active)>1]
    summary={str(h):{name:summarize(estimates[(str(h),name)]) for name in names} for h in request.horizons}
    matched=[p for p in timelines if p['eligible'] and all(p['forward'][str(h)]['complete'] for h in request.horizons)]
    def matched_stats(panel,horizon,name):
        outcome=panel['forward'][str(horizon)]
        return outcome['diagnostics'][name] if name in outcome['diagnostics'] else outcome['ablations'][name.removeprefix('without_')]
    decay={str(h):{name:summarize([matched_stats(p,h,name) for p in matched]) for name in names} for h in request.horizons}
    has_complete_outcomes=any(p['forward'].get(str(request.horizons[0]),{}).get('complete') for p in timelines)
    return dict(timeline=timelines,total_decisions=len(times),eligible_decisions=sum(p['eligible'] for p in timelines),work_units=work_units,
        summary=summary,matched_horizon_decay=dict(complete_decisions=len(matched),
            decision_times=[p['decision_time'] for p in matched],summary=decay,
            convention='Identical decision dates with every requested horizon complete; each horizon retains its original exposure, labels and costs'),
        regime_summary=[dict(horizon=h,exposure=f,benchmark_regime_direction=r,**summarize(rows)) for (h,f,r),rows in sorted(regimes.items())],
        factor_correlations=[dict(first=a,second=b,status='available' if values else 'unavailable',
            reason=None if values else 'No complete nonconstant same-time exposure pairs',
            valid_decisions=len(values),mean_correlation=mean_or_none(values),
            mean_absolute_correlation=mean_or_none([abs(v) for v in values]),
            redundant_at_declared_threshold=(mean(abs(v) for v in values)>=float(request.redundancy_threshold) if values else None)) for (a,b),values in sorted(pairs.items())],
        turnover=dict(valid_consecutive_changes=len(turnovers),mean_target_weight_turnover=mean_or_none(turnovers),
            convention='Half L1 change of consecutive equal-weight high-cohort targets; missing panels reset continuity; no initial or gap zero is imputed'),
        decile_status='available' if len(request.symbols)>=10 and has_complete_outcomes else 'unavailable',
        decile_reason=('At least ten fixed-universe assets required; decile estimates remain unavailable' if len(request.symbols)<10
            else None if has_complete_outcomes else 'No complete fixed-universe forward outcomes'),
        score_unit='fractional percentile' if request.model.normalization=='percentile' else 'clipped robust Z',
        interpretation='Exploratory fixed-universe cross-sectional exposures and long-event outcome labels, not an executed portfolio or a probability of profit')
