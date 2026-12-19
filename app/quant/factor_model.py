"""Explicit cross-sectional factor normalization and gate-first scoring."""
from decimal import Decimal, localcontext
from statistics import median
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.quant.performance import number
from app.quant.portfolio_ledger import LedgerError, decimal_math, text
from app.quant.strategy_rules import StrictModel

FACTOR_ENGINE = 'fixed-universe-factor-research/1'
FACTOR_DEFINITIONS = {
    'momentum': ('Trailing close return', 'percent'),
    'trend': ('Trailing normalized regression slope', 'percent per bar'),
    'volatility': ('Normalized ATR', 'percent; direction and target are editable'),
    'relative_strength': ('Geometric return relative to benchmark', 'percent'),
    'volume': ('Quote RVOL versus strictly preceding reference', 'multiple'),
    'liquidity': ('Decision quote volume / intended quote order', 'candle capacity multiple, not book liquidity'),
    'mean_reversion': ('Trailing price Z-score', 'sample standard deviations; lower favors negative deviations'),
    'market_regime': ('Confirmed regime direction', '-1 / 0 / 1'),
    'derivatives_positioning': ('Last settled funding rate at or before the decision (perpetual sources; at most 24h old)', 'percent per settlement; unavailable for spot'),
    'execution_cost': ('Declared two-sided fees plus adverse slippage', 'basis points; assumed proxy, not measured spread'),
    'risk': ('Trailing downside realized volatility', 'annualized percent, continuous 365-day convention'),
}
FactorName = Literal['momentum','trend','volatility','relative_strength','volume','liquidity',
                     'mean_reversion','market_regime','derivatives_positioning','execution_cost','risk']


def exact_setting(value):
    if isinstance(value, (float, bool)):
        raise ValueError('Model weights, targets and risk limits require decimal strings, integers or Decimal')
    return value


class FactorSpec(StrictModel):
    factor: FactorName
    weight: Decimal = Field(default=Decimal(1), ge=0, le=100)
    direction: Literal['higher','lower','target'] = 'higher'
    target: Decimal | None = None

    @field_validator('weight','target',mode='before')
    @classmethod
    def exact_values(cls,value):return exact_setting(value)

    @model_validator(mode='after')
    def target_contract(self):
        if (self.direction == 'target') != (self.target is not None):
            raise ValueError('Target orientation requires exactly one explicit target; other orientations do not use a target')
        return self


class FactorModel(StrictModel):
    name: str = Field(default='Editable momentum participation model',min_length=1,max_length=120)
    normalization: Literal['percentile','robust_z'] = 'percentile'
    robust_z_clip: Decimal = Field(default=Decimal(5),gt=0,le=20)
    factors: list[FactorSpec] = Field(default_factory=lambda:[FactorSpec(factor=f) for f in ('momentum','trend','volume')],min_length=1,max_length=11)

    @field_validator('robust_z_clip',mode='before')
    @classmethod
    def exact_clip(cls,value):return exact_setting(value)

    @model_validator(mode='after')
    def unique_positive(self):
        if len({s.factor for s in self.factors}) != len(self.factors):
            raise ValueError('Factor names must be unique')
        if not any(s.weight > 0 for s in self.factors):
            raise ValueError('A model requires at least one positive weight')
        return self


class FactorGates(StrictModel):
    min_quote_volume: Decimal = Field(default=Decimal('100000'),ge=0,le=Decimal('1e12'))
    order_quote: Decimal = Field(default=Decimal(1000),gt=0,le=Decimal('1e9'))
    max_participation_pct: Decimal = Field(default=Decimal(1),gt=0,le=100)
    max_natr_pct: Decimal = Field(default=Decimal(10),gt=0,le=1000)
    max_declared_roundtrip_bps: Decimal = Field(default=Decimal(100),ge=0,le=5000)
    require_historical_spread: bool = False

    @field_validator('min_quote_volume','order_quote','max_participation_pct','max_natr_pct','max_declared_roundtrip_bps',mode='before')
    @classmethod
    def exact_limits(cls,value):return exact_setting(value)


@decimal_math
def average_ranks(values):
    values=[number(v) for v in values]
    ordered=sorted(values)
    return [sum((Decimal(i+1) for i,x in enumerate(ordered) if x==v),Decimal(0))/ordered.count(v) for v in values]


@decimal_math
def correlation(left,right,rank=False):
    if len(left)!=len(right):raise LedgerError('Correlation vectors must have identical coverage')
    if len(left)<3:return None
    left=[number(v) for v in left];right=[number(v) for v in right]
    if rank:left,right=average_ranks(left),average_ranks(right)
    am=sum(left)/len(left);bm=sum(right)/len(right)
    a=[v-am for v in left];b=[v-bm for v in right]
    va=sum(v*v for v in a);vb=sum(v*v for v in b)
    if not va or not vb:return None
    result=sum(x*y for x,y in zip(a,b))/(va.sqrt()*vb.sqrt())
    return float(max(Decimal(-1),min(Decimal(1),result)))


@decimal_math
def normalize(values,method,clip=Decimal(5)):
    if len(values)<3:raise LedgerError('Factor normalization requires at least three fixed-universe assets')
    values=[number(v) for v in values]
    if method=='percentile':
        return dict(status='available',reason=None,values=[text((r-1)/(len(values)-1)) for r in average_ranks(values)],
                    center=None,scale=None,clipped_values=0,informative=min(values)!=max(values))
    if method!='robust_z':raise LedgerError('Unknown factor normalization')
    clip=number(clip)
    if clip<=0:raise LedgerError('Robust-Z clip must be positive')
    center=median(values);scale=Decimal('1.4826')*median([abs(v-center) for v in values])
    if not scale:
        constant=min(values)==max(values)
        return dict(status='available' if constant else 'unavailable',
            reason=None if constant else 'Zero MAD in a nonconstant panel; no substitute scale or missing-value imputation',
            values=['0']*len(values) if constant else [None]*len(values),center=text(center),scale='0',clipped_values=0,informative=False)
    z=[(v-center)/scale for v in values]
    return dict(status='available',reason=None,values=[text(max(-clip,min(clip,v))) for v in z],
        center=text(center),scale=text(scale),clipped_values=sum(abs(v)>clip for v in z),informative=True)


@decimal_math
def oriented(value,spec):
    value=number(value)
    return value if spec.direction=='higher' else -value if spec.direction=='lower' else -abs(value-spec.target)


@decimal_math
def weighted_mean(items):
    # Preserve an identical component exposure under unequal weights. Round
    # once at the output precision, not after every multiplication/addition.
    with localcontext() as context:
        context.prec=80
        total=sum((weight for _,weight in items),Decimal(0))
        if total<=0:raise LedgerError('Weighted mean requires positive total weight')
        result=sum((number(value)*weight for value,weight in items),Decimal(0))/total
    return +result


@decimal_math
def score_panel(raw,gates,model):
    """All rows survive; no score exists until every fixed-universe gate passes."""
    symbols=sorted(raw)
    if len(symbols)<3 or set(symbols)!=set(gates):raise LedgerError('Factor panel and gate universe must match with at least three assets')
    active=[s for s in model.factors if s.weight>0]
    reasons={s:list(gates[s]) for s in symbols}
    for s in symbols:
        reasons[s].extend('Required factor unavailable: '+spec.factor for spec in active if raw[s].get(spec.factor) is None)
    complete=not any(reasons.values());normalizations={};exposures={s:{} for s in symbols}
    if complete:
        for spec in active:
            result=normalize([oriented(raw[s][spec.factor],spec) for s in symbols],model.normalization,model.robust_z_clip)
            normalizations[spec.factor]={k:v for k,v in result.items() if k!='values'}
            for s,value in zip(symbols,result['values']):exposures[s][spec.factor]=value
            if result['status']!='available':
                for s in symbols:reasons[s].append(spec.factor+': '+result['reason'])
    complete=complete and not any(reasons.values())
    scores={};ablations={}
    for s in symbols:
        scores[s]=text(weighted_mean([(exposures[s][spec.factor],spec.weight) for spec in active])) if complete else None
        ablations[s]={}
        for omitted in active:
            remaining=[spec for spec in active if spec.factor!=omitted.factor]
            ablations[s][omitted.factor]=(text(weighted_mean([(exposures[s][spec.factor],spec.weight) for spec in remaining])) if complete and remaining else None)
    ranks=average_ranks([-number(scores[s]) for s in symbols]) if complete else [None]*len(symbols)
    return dict(eligible=complete,normalizations=normalizations,
        rows=[dict(symbol=s,gate_reasons=reasons[s],raw=raw[s],normalized=exposures[s],score=scores[s],rank=text(rank) if rank is not None else None,
                   ablations=ablations[s]) for s,rank in zip(symbols,ranks)],
        score_unit='fractional percentile' if model.normalization=='percentile' else 'clipped robust Z; not a profit probability')


@decimal_math
def groups(scores,top_n):
    values={s:number(v) for s,v in scores.items()}
    if not 1<=top_n<=len(values):raise LedgerError('Cohort size exceeds the complete universe')
    ordered=sorted(values.values());low=ordered[top_n-1];high=ordered[-top_n]
    return dict(high=sorted(s for s,v in values.items() if v>=high),low=sorted(s for s,v in values.items() if v<=low))


@decimal_math
def target_turnover(previous,current):
    if previous is None:return None
    if not previous or not current:raise LedgerError('Turnover needs nonempty target cohorts')
    symbols=set(previous)|set(current)
    return float(sum(abs((Decimal(1)/len(current) if s in current else 0)-(Decimal(1)/len(previous) if s in previous else 0)) for s in symbols)/2)


def deciles(scores):
    if len(scores)<10:return dict(status='unavailable',reason='Deciles require at least ten fixed-universe assets',assignments={})
    symbols=sorted(scores);rank=average_ranks([scores[s] for s in symbols])
    return dict(status='available',reason=None,assignments={s:1+int(10*(r-1)/len(symbols)) for s,r in zip(symbols,rank)})
