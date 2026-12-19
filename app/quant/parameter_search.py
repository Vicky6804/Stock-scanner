"""Bounded deterministic grid/discrete-random candidates; no strategy execution."""
from copy import deepcopy
from math import isfinite,prod
from random import Random
from typing import Any,Literal

from pydantic import Field,model_validator

from app.quant.portfolio_ledger import LedgerError,digest
from app.quant.strategy_rules import StrictModel,StrategyDefinition,RULE_ENGINE

SEARCH_ENGINE='typed-discrete-parameter-search/1'
RISK_FIELDS={'stop_loss_pct','take_profit_pct','trailing_stop_pct','max_holding_bars','max_positions','max_daily_trades',
    'max_gross_exposure_pct','max_daily_loss_pct','max_drawdown_pct','min_quote_volume','max_spread_bps'}
EXECUTION_FIELDS={'limit_offset_bps','limit_expiry_bars'}
ROOT_FIELDS={'cooldown_bars','pyramiding_additions','allow_reentry'}
RULE_ROOTS={'entry','exit','invalidation_exit','confirmation','regime_filter','asset_selection','blocks'}


def finite_value(value):
    if value is None or isinstance(value,bool):return True
    if isinstance(value,str):return len(value)<=200
    if isinstance(value,int):return abs(value)<=10**18
    if isinstance(value,float):return isfinite(value)
    if isinstance(value,list) and len(value)==2:return all(isinstance(v,(int,float)) and not isinstance(v,bool) and finite_value(v) for v in value)
    return False


class ParameterDimension(StrictModel):
    path:str=Field(min_length=2,max_length=200)
    values:list[Any]=Field(min_length=1,max_length=50)

    @model_validator(mode='after')
    def discrete_values(self):
        if not self.path.startswith('/') or any(not finite_value(v) for v in self.values):raise ValueError('Use a JSON pointer and finite scalar or numeric-pair choices')
        if len({digest(v) for v in self.values})!=len(self.values):raise ValueError('A dimension repeats the same JSON choice')
        return self


class ParameterSearchPlan(StrictModel):
    method:Literal['grid','random']='grid'
    dimensions:list[ParameterDimension]=Field(min_length=1,max_length=6)
    max_candidates:int=Field(default=16,ge=1,le=32,strict=True)
    seed:int=Field(default=0,ge=0,le=4294967295,strict=True)

    @model_validator(mode='after')
    def bounded(self):
        if len({d.path for d in self.dimensions})!=len(self.dimensions):raise ValueError('Parameter paths must be unique')
        total=prod(len(d.values) for d in self.dimensions)
        if total>1000000000:raise ValueError('Discrete search space exceeds one billion combinations')
        if self.method=='grid' and total>self.max_candidates:raise ValueError('Full grid exceeds candidate budget; reduce the grid or choose random search')
        if self.method=='random' and self.max_candidates>total:raise ValueError('Random candidate budget exceeds distinct combinations')
        return self


def parameter_target(body,path):
    tokens=[p.replace('~1','/').replace('~0','~') for p in path.split('/')[1:]]
    if not tokens or any(not t for t in tokens):raise LedgerError('Invalid parameter pointer')
    parent=body
    try:
        for token in tokens[:-1]:
            if isinstance(parent,list):
                if not token.isdigit() or str(int(token))!=token:raise KeyError(token)
                parent=parent[int(token)]
            else:parent=parent[token]
        key=tokens[-1]
        if not isinstance(parent,dict) or key not in parent:raise KeyError(key)
    except (KeyError,IndexError,TypeError):raise LedgerError('Parameter pointer is not present in the saved definition: '+path) from None
    root=tokens[0]
    allowed=(len(tokens)==1 and root in ROOT_FIELDS or
        len(tokens)==2 and root=='parameters' and isinstance(parent[key],(int,float)) and not isinstance(parent[key],bool) or
        len(tokens)==2 and root=='risk' and key in RISK_FIELDS or
        len(tokens)==2 and root=='sizing' and key in ('value','max_quote') or
        len(tokens)==2 and root=='execution' and key in EXECUTION_FIELDS or
        root in RULE_ROOTS and parent.get('kind')=='condition' and key in ('value','periods'))
    if not allowed:raise LedgerError('Parameter path is not an allowed research scalar: '+path)
    return parent,key


def decode_rank(rank,dimensions):
    indices=[]
    for dimension in reversed(dimensions):indices.append(rank%len(dimension.values));rank//=len(dimension.values)
    return list(reversed(indices))


def candidate_at_rank(definition,dimensions,rank,index,seen):
    """Normalize one declared combination, retaining invalid and duplicate slots."""
    body=deepcopy(definition.model_dump(mode='json'));indices=decode_rank(rank,dimensions)
    assignments={d.path:deepcopy(d.values[i]) for d,i in zip(dimensions,indices)}
    for path,value in assignments.items():
        parent,key=parameter_target(body,path);parent[key]=value
    row=dict(index=index,cartesian_rank=rank,assignments=assignments)
    try:normalized=StrategyDefinition.model_validate(body).model_dump(mode='json')
    except ValueError as error:row.update(status='invalid',error=str(error))
    else:
        content_hash=digest(dict(engine=RULE_ENGINE,definition=normalized))
        if content_hash in seen:row.update(status='duplicate',duplicate_of=seen[content_hash],content_hash=content_hash)
        else:
            seen[content_hash]=index;row.update(status='valid',content_hash=content_hash,definition=normalized)
    return row


def generate_candidates(definition,plan):
    """Every planned combination returns valid/invalid/duplicate evidence.

    A random search samples integer Cartesian ranks without replacement; it
    never constructs the full large grid. Failed cross-field contracts consume
    their planned candidate slot and are never silently replaced.
    """
    original=definition.model_dump(mode='json')
    for dimension in plan.dimensions:parameter_target(original,dimension.path)
    total=prod(len(d.values) for d in plan.dimensions)
    ranks=list(range(total)) if plan.method=='grid' else Random(plan.seed).sample(range(total),plan.max_candidates)
    configurations=[];seen={}
    for ordinal,rank in enumerate(ranks,1):
        configurations.append(candidate_at_rank(definition,plan.dimensions,rank,ordinal,seen))
    return dict(engine=SEARCH_ENGINE,method=plan.method,seed=plan.seed,space_combinations=total,planned_candidates=len(configurations),
        plan=plan.model_dump(mode='json'),candidates=configurations,
        limitations=['Discrete choices are explicit research hypotheses, not validated profitable parameter ranges.',
            'Invalid and normalized-duplicate combinations retain their slots; no hidden replacement or outcome-based candidate generation.',
            'Universe, product, primary timeframe, rule structure and fee/slippage assumptions cannot be searched through this interface.',
            'Grid/random generation does not execute a strategy, select a final candidate, validate an edge or deploy orders.'])
