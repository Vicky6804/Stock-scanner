"""Causal decision eligibility and explicit OHLC fill assumptions, never broker orders."""
from dataclasses import dataclass
from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR

from app.quant.market_data import Candle,INTERVAL_MS,advance,bucket_start,follows,next_open
from app.quant.portfolio_ledger import amount,text,precision,decimal_math,timestamp,LedgerError,floor_step

EXECUTION_ENGINE='ohlc-execution-model/1'


@dataclass(frozen=True)
class TradingCosts:
    spread_bps:Decimal
    slippage_bps:Decimal
    source:str

    def __post_init__(self):
        for name in ('spread_bps','slippage_bps'):
            value=amount(getattr(self,name));object.__setattr__(self,name,value)
            if value>1000:raise LedgerError('Spread/slippage assumption exceeds 1000 bps')
        if not isinstance(self.source,str) or not self.source or len(self.source)>200:raise LedgerError('Explicit cost source or assumption is required')


@dataclass(frozen=True)
class LiquidityBudget:
    buy_base:Decimal
    sell_base:Decimal
    asof:int
    source:str
    kind:str
    max_age_ms:int

    def __post_init__(self):
        for name in ('buy_base','sell_base'):object.__setattr__(self,name,amount(getattr(self,name)))
        timestamp(self.asof)
        if self.kind not in ('book_or_trade_evidence','explicit_assumption'):raise LedgerError('Liquidity must be evidence or an explicit assumption')
        if not isinstance(self.source,str) or not self.source or len(self.source)>200:raise LedgerError('Liquidity provenance is required')
        if not isinstance(self.max_age_ms,int) or isinstance(self.max_age_ms,bool) or self.max_age_ms<1:raise LedgerError('Invalid capacity freshness limit')


@dataclass(frozen=True)
class EntryOrder:
    side:str
    kind:str
    quantity:Decimal
    signal_end:int
    interval:str
    expiry_bars:int
    limit_price:Decimal|None=None
    max_buy_price:Decimal|None=None

    def __post_init__(self):
        if self.side not in ('buy','sell') or self.kind not in ('market','limit'):raise LedgerError('Invalid simulated order side/type')
        object.__setattr__(self,'quantity',amount(self.quantity,True));timestamp(self.signal_end)
        if self.interval not in INTERVAL_MS or bucket_start(self.signal_end,self.interval)!=self.signal_end:raise LedgerError('Signal close must align to the native interval')
        if not isinstance(self.expiry_bars,int) or isinstance(self.expiry_bars,bool) or not 1<=self.expiry_bars<=100:raise LedgerError('Invalid limit lifetime')
        for name in ('limit_price','max_buy_price'):
            value=getattr(self,name)
            if value is not None:object.__setattr__(self,name,amount(value,True))
        if self.kind=='limit' and self.limit_price is None or self.kind=='market' and self.limit_price is not None:raise LedgerError('Only limit orders require a limit price')
        if self.side=='buy' and self.max_buy_price is None:raise LedgerError('A finite buy capital/price cap is required')
        if self.side=='buy' and self.limit_price is not None and self.max_buy_price<self.limit_price:raise LedgerError('Buy cap must cover limit')


@decimal_math
def adverse_price(reference,side,costs,tick):
    reference,tick=amount(reference,True),amount(tick,True)
    if side not in ('buy','sell'):raise LedgerError('Invalid fill side')
    shift=(costs.spread_bps/2+costs.slippage_bps)/10000
    raw=reference*(1+shift if side=='buy' else 1-shift)
    rounded=(raw/tick).to_integral_value(rounding=ROUND_CEILING if side=='buy' else ROUND_FLOOR)*tick
    if rounded<=0:raise LedgerError('Effective fill price is below a positive exchange tick')
    return rounded


def validate_bar(bar,interval):
    if not isinstance(bar,Candle) or not bar.closed:raise LedgerError('Fill simulation requires a completed canonical candle')
    if interval not in INTERVAL_MS or bucket_start(bar.open_time,interval)!=bar.open_time or bar.end_time-bar.open_time!=INTERVAL_MS[interval]:
        raise LedgerError('Fill candle has incorrect native interval alignment')


def result(status,reason,bar,**values):
    return dict(engine=EXECUTION_ENGINE,status=status,reason=reason,bar_open=bar.open_time,bar_end=bar.end_time,
                quantity='0',price=None,execution_time=None,available_at=bar.end_time,**values)


@decimal_math
def entry_attempt(order,bar,budget,costs,filters,*,previous_bar_end,already_filled='0',consumed_base='0'):
    """Pure candidate: caller commits accounting, then allocates shared side capacity."""
    validate_bar(bar,order.interval);timestamp(previous_bar_end)
    f=precision(filters);filled=amount(already_filled);consumed=amount(consumed_base)
    if order.quantity%f['step_size'] or filled%f['step_size'] or filled>order.quantity or order.quantity<f['min_quantity']:
        raise LedgerError('Invalid requested/filled quantity precision')
    for value in (order.limit_price,order.max_buy_price):
        if value is not None and value%f['tick_size']:raise LedgerError('Order cap/limit violates tick size')
    if bar.open_time<order.signal_end:return result('inactive','Decision was not available at this bar open',bar)
    if previous_bar_end<order.signal_end or bar.open_time<previous_bar_end:raise LedgerError('Order path is out of order')
    if not follows(previous_bar_end,bar.open_time,INTERVAL_MS[order.interval]):return result('cancel','Missing candle in pending order path',bar)
    if filled==order.quantity:return result('complete','Order already fully filled',bar)
    duration=INTERVAL_MS[order.interval]
    if order.kind=='market' and bar.open_time!=next_open(order.signal_end,duration):return result('cancel','Market IOC can execute only at the first eligible open',bar)
    if order.kind=='limit' and bar.open_time>=advance(order.signal_end,order.expiry_bars,duration):return result('expired','Limit lifetime exhausted',bar)
    price=adverse_price(bar.open,order.side,costs,f['tick_size']);phase='open';reference=bar.open
    if order.kind=='limit':
        marketable=price<=order.limit_price if order.side=='buy' else price>=order.limit_price
        if not marketable:
            reference=bar.low if order.side=='buy' else bar.high
            extreme=adverse_price(reference,order.side,costs,f['tick_size'])
            through=extreme<order.limit_price if order.side=='buy' else extreme>order.limit_price
            if not through:return result('resting','No strict trade-through after assumed spread/slippage',bar)
            price=order.limit_price;phase='intrabar_assumed'
    if order.side=='buy' and price>order.max_buy_price:return result('cancel','Opening buy price exceeds reserved capital cap',bar)
    if budget is None:return result('unavailable','No known liquidity evidence or explicit capacity assumption',bar)
    if budget.asof>bar.open_time or bar.open_time-budget.asof>budget.max_age_ms:
        return result('unavailable','Capacity was future or stale at bar open',bar)
    capacity=budget.buy_base if order.side=='buy' else budget.sell_base
    if consumed>capacity:raise LedgerError('Shared bar capacity has already been overallocated')
    remaining=order.quantity-filled;quantity=floor_step(min(remaining,capacity-consumed),f['step_size'])
    if not quantity:return result('no_fill','No remaining side capacity at a valid quantity step',bar,
        residual_policy='cancel' if order.kind=='market' else 'keep_until_expiry')
    return dict(engine=EXECUTION_ENGINE,status='filled' if quantity==remaining else 'partial',reason=None,
        side=order.side,quantity=text(quantity),price=text(price),reference=text(reference),phase=phase,
        execution_time=bar.open_time if phase=='open' else bar.end_time-1,available_at=bar.open_time if phase=='open' else bar.end_time,
        bar_open=bar.open_time,bar_end=bar.end_time,time_is_assumed=phase!='open',
        residual_policy='cancel' if order.kind=='market' else 'keep_until_expiry',
        capacity_source=budget.source,capacity_kind=budget.kind,capacity_asof=budget.asof,
        assumed_spread_bps=text(costs.spread_bps),assumed_slippage_bps=text(costs.slippage_bps),cost_source=costs.source,
        limitations=['OHLC fills do not establish historical queue priority, depth or actual executable prices.',
                     'Capacity excludes the current candle total volume; sharing/allocation must be committed once by the event runner.'])


@decimal_math
def long_bracket(bar,interval,stop,target,costs,tick,*,entry_time,entry_phase,previous_bar_end):
    """Trigger only; quantity/capacity/accounting remain independent execution gates."""
    validate_bar(bar,interval);timestamp(entry_time);timestamp(previous_bar_end)
    stop=amount(stop,True);target=amount(target,True) if target is not None else None;tick=amount(tick,True)
    if stop%tick or target is not None and target%tick:raise LedgerError('Invalid bracket precision')
    if entry_phase not in ('open','intrabar_assumed'):raise LedgerError('Unknown entry timing phase')
    if entry_time>=bar.end_time or previous_bar_end>bar.open_time:raise LedgerError('Position was not available for this candle path')
    if not follows(previous_bar_end,bar.open_time,INTERVAL_MS[interval]):return result('unavailable','Missing price path; cannot reconstruct bracket execution',bar)
    same_intrabar=entry_time>bar.open_time
    if same_intrabar and (entry_phase!='intrabar_assumed' or entry_time!=bar.end_time-1):raise LedgerError('Unsupported within-bar entry timing')
    reason=reference=phase=None
    if not same_intrabar and bar.open<=stop:reason,reference,phase='stop_gap',bar.open,'open'
    elif not same_intrabar and target is not None and bar.open>=target:reason,reference,phase='target_gap',bar.open,'open'
    elif bar.low<=stop:reason,reference,phase='stop_first' if target is not None and bar.high>=target else 'stop',stop,'intrabar_assumed'
    elif not same_intrabar and target is not None and bar.high>=target:reason,reference,phase='target',target,'intrabar_assumed'
    if reference is None:return result('no_trigger','No admissible bracket trigger; same-bar intrabar entries cannot earn a target',bar)
    return dict(engine=EXECUTION_ENGINE,status='triggered',reason=reason,side='sell',reference=text(reference),
        price=text(adverse_price(reference,'sell',costs,tick)),phase=phase,
        execution_time=bar.open_time if phase=='open' else bar.end_time-1,
        available_at=bar.open_time if phase=='open' else bar.end_time,time_is_assumed=phase!='open',
        limitation='Market-triggered stop/target assumption; capacity may leave a partial exit. This is not a guaranteed broker stop fill.')


@decimal_math
def next_trailing_stop(previous_stop,completed_high,trailing_pct,tick):
    """Use after resolving the completed candle; never apply it retrospectively."""
    previous_stop,high,pct,tick=amount(previous_stop,True),amount(completed_high,True),amount(trailing_pct,True),amount(tick,True)
    if pct>=100 or previous_stop%tick:raise LedgerError('Invalid trailing stop settings')
    candidate=(high*(1-pct/100)/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
    return max(previous_stop,candidate)
