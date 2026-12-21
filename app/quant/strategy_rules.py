"""Versioned strategy contracts and pure causal rules shared by future execution paths."""
from __future__ import annotations
from bisect import bisect_right
from decimal import Decimal
import math
from typing import Annotated,Literal

from pydantic import BaseModel,ConfigDict,Field,model_serializer,model_validator

from app.quant.market_data import Interval,Product,INTERVAL_MS,SECOND_INTERVALS,follows,next_open
from app.quant.research_contract import ALL_METRICS
from app.quant.research_features import ResearchParameters

FIELDS=ALL_METRICS | {'close','open','high','low','ema_20','ema_50','ema_200','sma_20','sma_50','sma_200','atr','vwap'}
RULE_ENGINE='strategy-rules/1'


class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)


class Predicate(StrictModel):
    kind:Literal['condition']='condition'
    timeframe:Interval='1h'
    field:str
    operator:Literal['gt','gte','lt','lte','eq','between','exists','crossabove','crossbelow',
                     'rising','falling','rollingmax','rollingmin','percentile_gte']='gt'
    value:float|list[float]|None=None
    rhs_field:str|None=None
    periods:int=Field(default=5,ge=1,le=200,strict=True)

    @model_validator(mode='after')
    def valid(self):
        if self.field not in FIELDS or self.rhs_field is not None and self.rhs_field not in FIELDS:
            raise ValueError('Unknown strategy feature')
        if self.operator=='between':
            if self.rhs_field or not isinstance(self.value,list) or len(self.value)!=2 or self.value[0]>self.value[1]:
                raise ValueError('Between requires ordered [lower, upper] and no RHS field')
        elif self.operator in ('exists','rising','falling','rollingmax','rollingmin'):
            if self.rhs_field or self.value is not None:raise ValueError('This operator takes only field and periods')
        elif self.operator=='percentile_gte':
            if self.rhs_field or not isinstance(self.value,(int,float)) or not 0<=self.value<=100:
                raise ValueError('Percentile comparison requires a 0–100 threshold')
        elif self.rhs_field is not None:
            if self.value is not None:raise ValueError('Choose a constant or RHS field, not both')
        elif not isinstance(self.value,(int,float)):
            raise ValueError('Comparison requires a constant or RHS field')
        return self


class RuleGroup(StrictModel):
    kind:Literal['all','any','not']='all'
    children:list[Rule]=Field(min_length=1,max_length=20)

    @model_validator(mode='after')
    def valid_not(self):
        if self.kind=='not' and len(self.children)!=1:raise ValueError('NOT is unary')
        return self


class RuleReference(StrictModel):
    kind:Literal['ref']='ref'
    name:str=Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')


Rule=Annotated[Predicate|RuleGroup|RuleReference,Field(discriminator='kind')]
RuleGroup.model_rebuild()


class PositionSizing(StrictModel):
    method:Literal['fixed_quote','equity_percent','risk_percent','volatility_target','atr_risk']='fixed_quote'
    value:Decimal=Field(default=Decimal('1000'),gt=0,le=Decimal('1e9'))
    max_quote:Decimal=Field(default=Decimal('10000'),gt=0,le=Decimal('1e12'))
    # Only for atr_risk; omitted from dumps when absent so legacy definition hashes are unchanged.
    atr_multiple:Decimal|None=Field(default=None,gt=0,le=20)

    @model_serializer(mode='wrap')
    def _omit_absent(self,handler):
        data=handler(self)
        if self.atr_multiple is None:data.pop('atr_multiple',None)
        return data

    @model_validator(mode='after')
    def valid(self):
        if self.method!='fixed_quote' and self.value>100:raise ValueError('Percentage sizing must not exceed 100')
        if self.method=='fixed_quote' and self.value>self.max_quote:raise ValueError('Fixed size exceeds maximum quote')
        if (self.method=='atr_risk')!=(self.atr_multiple is not None):raise ValueError('atr_multiple is required for, and only for, atr_risk sizing')
        return self


class StrategyRisk(StrictModel):
    stop_loss_pct:Decimal=Field(default=Decimal('2'),gt=0,le=100)
    take_profit_pct:Decimal|None=Field(default=Decimal('4'),gt=0,le=10000)
    trailing_stop_pct:Decimal|None=Field(default=None,gt=0,le=100)
    max_holding_bars:int=Field(default=100,ge=1,le=100000,strict=True)
    max_positions:int=Field(default=3,ge=1,le=100,strict=True)
    max_daily_trades:int=Field(default=10,ge=1,le=10000,strict=True)
    max_gross_exposure_pct:Decimal=Field(default=Decimal('100'),gt=0,le=1000)
    max_daily_loss_pct:Decimal=Field(default=Decimal('5'),gt=0,le=100)
    max_drawdown_pct:Decimal=Field(default=Decimal('20'),gt=0,le=100)
    max_leverage:Decimal=Field(default=Decimal('1'),ge=1,le=10)
    min_quote_volume:Decimal=Field(default=Decimal('100000'),ge=0,le=Decimal('1e15'))
    max_spread_bps:Decimal=Field(default=Decimal('20'),gt=0,le=1000)
    max_data_age_seconds:int=Field(default=180,ge=1,le=3600,strict=True)


class ExecutionSettings(StrictModel):
    order_type:Literal['market','limit']='market'
    limit_offset_bps:Decimal=Field(default=Decimal('0'),ge=0,le=1000)
    limit_expiry_bars:int=Field(default=3,ge=1,le=100,strict=True)
    fee_bps_per_side:Decimal=Field(default=Decimal('10'),ge=0,le=200)
    slippage_bps_per_side:Decimal=Field(default=Decimal('5'),ge=0,le=1000)
    ambiguous_bar_policy:Literal['stop_first']='stop_first'


class StrategyDefinition(StrictModel):
    schema_version:Literal['1']='1'
    name:str=Field(min_length=1,max_length=80)
    hypothesis:str=Field(min_length=10,max_length=4000)
    required_data:list[str]=Field(default_factory=lambda:['completed OHLCV'],min_length=1,max_length=20)
    assumptions:list[str]=Field(min_length=1,max_length=20)
    failure_scenarios:list[str]=Field(min_length=1,max_length=20)
    product:Product='spot'
    symbols:list[Annotated[str,Field(pattern=r'^[A-Z0-9]{2,30}$')]]=Field(min_length=1,max_length=20)
    direction:Literal['long','short','both']='long'
    timeframe:Interval='1h'
    parameters:ResearchParameters=Field(default_factory=ResearchParameters)
    blocks:dict[str,Rule]=Field(default_factory=dict,max_length=20)
    regime_filter:Rule|None=None
    asset_selection:Rule|None=None
    entry:Rule
    confirmation:Rule|None=None
    exit:Rule|None=None
    invalidation_exit:Rule|None=None
    short_entry:Rule|None=None   # direction 'both' only: short-side entry; entry/exit are the long side
    short_exit:Rule|None=None    # direction 'both' only: optional short-side exit
    sizing:PositionSizing=Field(default_factory=PositionSizing)
    risk:StrategyRisk=Field(default_factory=StrategyRisk)
    execution:ExecutionSettings=Field(default_factory=ExecutionSettings)
    allow_reentry:bool=True
    pyramiding_additions:int=Field(default=0,ge=0,le=5,strict=True)
    cooldown_bars:int=Field(default=5,ge=0,le=10000,strict=True)

    @model_serializer(mode='wrap')
    def _omit_absent_short_rules(self,handler):
        # Single-direction definitions serialize exactly as before the short-side fields existed,
        # so every stored content/run hash and frozen replay stays identical.
        body=handler(self)
        for key in ('short_entry','short_exit'):
            if body.get(key) is None:body.pop(key,None)
        return body

    @model_validator(mode='after')
    def contract(self):
        if len(set(self.symbols))!=len(self.symbols):raise ValueError('Universe symbols must be unique')
        if self.product in ('spot','nse') and (self.direction!='long' or self.risk.max_leverage!=1 or self.risk.max_gross_exposure_pct>100):
            raise ValueError('Spot and NSE cash strategy definitions require unlevered long exposure')
        if self.direction=='both' and self.short_entry is None:raise ValueError('Direction both requires a short_entry rule (entry/exit are the long side)')
        if self.direction!='both' and (self.short_entry is not None or self.short_exit is not None):
            raise ValueError('short_entry/short_exit are only valid with direction both')
        count=0;frames={self.timeframe}
        def visit(rule,path=(),depth=1):
            nonlocal count
            count+=1
            if count>200 or depth>8:raise ValueError('Expanded strategy rules exceed 200 nodes or depth eight')
            if isinstance(rule,Predicate):
                if INTERVAL_MS[rule.timeframe]<INTERVAL_MS[self.timeframe]:raise ValueError('Rule frames must be primary or higher')
                frames.add(rule.timeframe)
            elif isinstance(rule,RuleReference):
                if rule.name not in self.blocks or rule.name in path:raise ValueError('Missing or cyclic reusable rule block')
                visit(self.blocks[rule.name],path+(rule.name,),depth+1)
            else:
                for child in rule.children:visit(child,path,depth+1)
        for name in self.blocks:
            if not name or len(name)>40 or not name[0].islower() or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789_' for c in name):
                raise ValueError('Invalid reusable block name')
        for rule in list(self.blocks.values())+[r for r in [self.regime_filter,self.asset_selection,self.entry,self.confirmation,self.exit,self.invalidation_exit,self.short_entry,self.short_exit] if r is not None]:visit(rule)
        if len(frames)>3:raise ValueError('At most three decision/confirmation timeframes')
        if self.product!='spot' and frames&set(SECOND_INTERVALS):raise ValueError('15s, 30s and 45s timeframes are available for Binance Spot only')
        if self.product=='nse':
            from app.quant.nse_data import SUPPORTED
            if not frames<=set(SUPPORTED):raise ValueError('NSE strategies support '+', '.join(SUPPORTED)+' timeframes (Yahoo Finance data)')
        return self


def combine(kind,values):
    if kind=='not':return None if values[0] is None else not values[0]
    if kind=='all':return False if False in values else None if None in values else True
    return True if True in values else None if None in values else False


class RuleEvaluator:
    """Immutable observation index; as-of joins reject future, stale and gapped history."""
    def __init__(self,observations,blocks=None):
        self.observations={frame:tuple(dict(row) for row in rows) for frame,rows in observations.items()}
        self.blocks=blocks or {};self.times={}
        for frame,rows in self.observations.items():
            times=[row['end_time'] for row in rows]
            if times!=sorted(set(times)):raise ValueError('Rule observations must be strictly ordered and unique')
            self.times[frame]=times

    def evaluate(self,rule,decision_time):
        if isinstance(rule,RuleReference):
            passed,evidence=self.evaluate(self.blocks[rule.name],decision_time)
            return passed,dict(kind='ref',name=rule.name,passed=passed,child=evidence)
        if isinstance(rule,RuleGroup):
            children=[self.evaluate(child,decision_time) for child in rule.children]
            passed=combine(rule.kind,[child[0] for child in children])
            return passed,dict(kind=rule.kind,passed=passed,children=[child[1] for child in children])
        rows=self.observations.get(rule.timeframe,[]);times=self.times.get(rule.timeframe,[])
        index=bisect_right(times,decision_time)-1;duration=INTERVAL_MS[rule.timeframe]
        count=2 if rule.operator in ('crossabove','crossbelow') else rule.periods+1 if rule.operator in ('rising','falling','rollingmax','rollingmin','percentile_gte') else 1
        window=rows[index-count+1:index+1] if index>=count-1 else []
        reason=None
        if index<0 or decision_time-times[index]>=duration and next_open(times[index],duration)+duration<=decision_time:reason='missing or stale completed observation'
        elif len(window)!=count or any(not follows(a['end_time'],b['end_time']-duration,duration) for a,b in zip(window,window[1:])):reason='insufficient contiguous rule history'
        def value(row,key):
            raw=row.get(key)
            return float(raw) if isinstance(raw,(int,float,Decimal)) and not isinstance(raw,bool) and math.isfinite(float(raw)) else None
        values=[value(row,rule.field) for row in window] if not reason else []
        rhs=[value(row,rule.rhs_field) for row in window] if rule.rhs_field and not reason else [rule.value]*len(values)
        observed=values[-1] if values else None
        passed=None;percentile=None
        if not reason:
            if rule.operator=='exists':passed=observed is not None
            elif any(v is None for v in values) or any(v is None for v in rhs) and rule.rhs_field:reason='unavailable feature or warm-up'
            elif rule.operator in ('gt','gte','lt','lte','eq'):
                passed={'gt':lambda:observed>rhs[-1],'gte':lambda:observed>=rhs[-1],'lt':lambda:observed<rhs[-1],'lte':lambda:observed<=rhs[-1],'eq':lambda:observed==rhs[-1]}[rule.operator]()
            elif rule.operator=='between':passed=rule.value[0]<=observed<=rule.value[1]
            elif rule.operator=='crossabove':passed=values[-2]<=rhs[-2] and observed>rhs[-1]
            elif rule.operator=='crossbelow':passed=values[-2]>=rhs[-2] and observed<rhs[-1]
            elif rule.operator=='rising':passed=all(b>a for a,b in zip(values,values[1:]))
            elif rule.operator=='falling':passed=all(b<a for a,b in zip(values,values[1:]))
            elif rule.operator=='rollingmax':passed=observed>max(values[:-1])
            elif rule.operator=='rollingmin':passed=observed<min(values[:-1])
            else:
                percentile=100*(sum(v<observed for v in values[:-1])+.5*sum(v==observed for v in values[:-1]))/rule.periods
                passed=percentile>=rule.value
        return passed,dict(kind='condition',field=rule.field,timeframe=rule.timeframe,operator=rule.operator,
            threshold=rule.value,rhs_field=rule.rhs_field,observed=observed,rhs_observed=rhs[-1] if rhs else None,
            percentile=percentile,bar_end=times[index] if index>=0 else None,passed=passed,reason=reason)

    def short_decision(self,definition,decision_time):
        """Short side of a 'both' strategy: shared regime/selection/confirmation gates, its own entry and exit."""
        entry={}
        for name in ('regime_filter','asset_selection','short_entry','confirmation'):
            rule=getattr(definition,name)
            if rule is not None:entry[name]=self.evaluate(rule,decision_time)[1]
        exits={name:self.evaluate(getattr(definition,name),decision_time)[1] for name in ('short_exit','invalidation_exit') if getattr(definition,name) is not None}
        return dict(short_entry_passed=combine('all',[item['passed'] for item in entry.values()]),
            short_exit_passed=combine('any',[item['passed'] for item in exits.values()]) if exits else False,
            short_entry_evidence=entry,short_exit_evidence=exits)

    def decision(self,definition,decision_time):
        entry={}
        for name in ('regime_filter','asset_selection','entry','confirmation'):
            rule=getattr(definition,name)
            if rule is not None:entry[name]=self.evaluate(rule,decision_time)[1]
        exits={name:self.evaluate(getattr(definition,name),decision_time)[1] for name in ('exit','invalidation_exit') if getattr(definition,name) is not None}
        return dict(decision_time=decision_time,entry_passed=combine('all',[item['passed'] for item in entry.values()]),
            exit_passed=combine('any',[item['passed'] for item in exits.values()]) if exits else False,
            entry_evidence=entry,exit_evidence=exits,
            **(self.short_decision(definition,decision_time) if definition.direction=='both' else {}),
            limitation='Rule evaluation only; portfolio, position, liquidity, exchange and risk gates must still authorize any execution.')
