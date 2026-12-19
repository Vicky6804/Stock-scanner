"""Predeclared execution perturbations and causal regime-entry diagnostics."""
from copy import deepcopy
from decimal import Decimal
from typing import Literal

from pydantic import Field,field_validator,model_validator

from app.quant.backtest_api import BacktestRequest
from app.quant.portfolio_ledger import LedgerError,decimal_math,digest,text
from app.quant.regime import LABELS
from app.quant.strategy_rules import StrictModel,StrategyDefinition,RULE_ENGINE

STRESS_ENGINE='frozen-execution-stress/2'


class CostStressLevel(StrictModel):
    label:str=Field(pattern=r'^[a-z][a-z0-9_]{0,31}$')
    fee_multiplier:Decimal=Field(default=Decimal(1),ge=1,le=10)
    fee_add_bps:Decimal=Field(default=Decimal(0),ge=0,le=100)
    slippage_multiplier:Decimal=Field(default=Decimal(1),ge=1,le=10)
    slippage_add_bps:Decimal=Field(default=Decimal(0),ge=0,le=100)
    spread_multiplier:Decimal=Field(default=Decimal(1),ge=1,le=10)
    spread_add_bps:Decimal=Field(default=Decimal(0),ge=0,le=100)

    @field_validator('fee_multiplier','fee_add_bps','slippage_multiplier','slippage_add_bps','spread_multiplier','spread_add_bps',mode='before')
    @classmethod
    def exact_costs(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Financial stress assumptions require decimal strings or integers')
        return value

    @model_validator(mode='after')
    def adverse(self):
        if self.label=='baseline':raise ValueError('The baseline label is reserved for automatic reproduction')
        if all(getattr(self,k)==1 for k in ('fee_multiplier','slippage_multiplier','spread_multiplier')) and all(getattr(self,k)==0 for k in ('fee_add_bps','slippage_add_bps','spread_add_bps')):
            raise ValueError('A cost stress level must declare at least one adverse perturbation')
        return self


class StressPlan(StrictModel):
    costs:list[CostStressLevel]=Field(default_factory=lambda:[CostStressLevel(label='fees_2x',fee_multiplier=2),
        CostStressLevel(label='slippage_2x',slippage_multiplier=2),
        CostStressLevel(label='all_costs_2x',fee_multiplier=2,slippage_multiplier=2,spread_multiplier=2)],max_length=6)
    cross_symbol:bool=True
    include_regimes:bool=True
    regime_axis:Literal['direction','trend','volatility','volatility_motion','liquidity']='direction'

    @model_validator(mode='after')
    def unique_levels(self):
        if len({c.label for c in self.costs})!=len(self.costs):raise ValueError('Cost stress labels must be unique')
        return self


@decimal_math
def prepare_stress_cases(definition,request,bounds,plan):
    original=definition.model_dump(mode='json');execution=request.model_dump(mode='json')
    execution['dataset'].update(start=bounds['start'],end=bounds['end'],limit=bounds['bars'],refresh=False)
    raw=[dict(label='baseline',kind='baseline',definition=deepcopy(original),execution=deepcopy(execution))]
    for level in plan.costs:
        body=deepcopy(original);run=deepcopy(execution)
        body['execution']['fee_bps_per_side']=text(Decimal(body['execution']['fee_bps_per_side'])*level.fee_multiplier+level.fee_add_bps)
        body['execution']['slippage_bps_per_side']=text(Decimal(body['execution']['slippage_bps_per_side'])*level.slippage_multiplier+level.slippage_add_bps)
        run['spread_bps']=text(Decimal(run['spread_bps'])*level.spread_multiplier+level.spread_add_bps)
        run['assumption_source']='Stress hypothesis '+level.label+'; baseline assumption SHA-256 '+digest(execution['assumption_source'])[:16]
        raw.append(dict(label=level.label,kind='cost',definition=body,execution=run,perturbation=level.model_dump(mode='json')))
    if plan.cross_symbol:
        for symbol in sorted(definition.symbols):
            body=deepcopy(original);body['symbols']=[symbol];run=deepcopy(execution)
            run['instruments']={symbol:run['instruments'][symbol]};run['dataset']['symbol']=symbol
            raw.append(dict(label='symbol_'+symbol,kind='symbol',definition=body,execution=run,symbol=symbol))
    if plan.include_regimes:
        for state,label in LABELS[plan.regime_axis].items():
            body=deepcopy(original);predicate=dict(kind='condition',timeframe=definition.timeframe,
                field='regime_'+plan.regime_axis,operator='eq',value=state)
            body['regime_filter']=dict(kind='all',children=[body['regime_filter'],predicate]) if body['regime_filter'] is not None else predicate
            raw.append(dict(label='regime_'+plan.regime_axis+'_'+str(state),kind='regime',definition=body,execution=deepcopy(execution),
                regime_axis=plan.regime_axis,regime_state=state,regime_label=label))
    cases=[];seen={};work=0
    for index,case in enumerate(raw,1):
        row=dict(index=index,**case);work+=bounds['bars']*len(case['definition']['symbols'])
        try:
            normalized=StrategyDefinition.model_validate(case['definition']).model_dump(mode='json')
            normalized_execution=BacktestRequest.model_validate(case['execution']).model_dump(mode='json')
        except ValueError as error:row.update(status='invalid',error=str(error))
        else:
            strategy_hash=digest(dict(engine=RULE_ENGINE,definition=normalized))
            # Provenance labels do not create another independent financial case.
            financial=deepcopy(normalized_execution);financial.pop('assumption_source')
            identity=digest(dict(engine=STRESS_ENGINE,definition=normalized,execution=financial))
            row.update(definition=normalized,execution=normalized_execution,strategy_hash=strategy_hash,case_hash=identity)
            if identity in seen:row.update(status='duplicate',duplicate_of=seen[identity])
            else:row.update(status='valid');seen[identity]=index
        cases.append(row)
    if work>20000:raise LedgerError('Stress plan exceeds 20000 planned symbol-candles; reduce cases or source span')
    return dict(engine=STRESS_ENGINE,plan=plan.model_dump(mode='json'),execution_window=bounds,planned_cases=len(cases),
        planned_symbol_candles=work,cases=cases,baseline_regime_context=dict(axis=plan.regime_axis,reference_symbol=sorted(definition.symbols)[0],
            policy='Original unchanged baseline returns grouped by the reference state known at each native bar open') if plan.include_regimes else None,
        limitations=['All cases are registered before outcomes. Invalid or financially duplicate cases retain their slots and are not silently replaced.',
            'Cost changes are explicit adverse hypotheses, not observed historical venue quotes. Higher costs can change fills, sizing, risk admissions and trade counts.',
            'Regime cases add an entry gate using each symbol’s confirmed causal state; existing exits and positions are not forcibly reset when regimes change.',
            'Unavailable regime evidence blocks entries and is reported separately. Cash-only inactivity is not robustness evidence.',
            'Single-symbol cases use the same initial capital and parameters within the registered fixed universe; returns are not additive portfolio attribution or unseen-symbol validation.',
            'No state, symbol or cost level is selected using favorable later outcomes. Tuning/final data, statistical significance and deployment remain excluded.'])


def regime_coverage(run,axis,state):
    frame=run['settings']['definition']['timeframe'];bounds=run['execution_window'];output=[]
    for symbol in run['settings']['definition']['symbols']:
        rows=[r for r in run['settings']['observations'][symbol][frame] if bounds['start']<r['end_time']<=bounds['end']]
        known=[r for r in rows if r.get('regime_'+axis) is not None]
        output.append(dict(symbol=symbol,axis=axis,state=state,label=LABELS[axis][state],decision_observations=len(rows),
            known_observations=len(known),matching_observations=sum(r['regime_'+axis]==state for r in known),
            unknown_observations=len(rows)-len(known),
            interpretation='Each symbol’s confirmed close-time entry state, not a retrospectively isolated episode or global market label'))
    return output
