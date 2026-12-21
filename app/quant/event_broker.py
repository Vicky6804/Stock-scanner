"""Single-run deterministic order orchestration over the spot ledger and fill model."""
from dataclasses import asdict
from decimal import Decimal
import json
from threading import RLock

from app.quant.execution_model import entry_attempt,validate_bar,adverse_price,EntryOrder,TradingCosts,LiquidityBudget,EXECUTION_ENGINE
from app.quant.market_data import advance,follows
from app.quant.portfolio_ledger import amount,decimal_math,text,digest,precision,floor_step,LedgerError

BROKER_ENGINE='spot-event-broker/3'


def identity(value):
    if isinstance(value,Decimal):return text(value)
    if isinstance(value,dict):return {str(k):identity(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [identity(v) for v in value]
    return value


class EventBroker:
    """One owner per simulated portfolio/run; no exchange or background threads."""
    def __init__(self,ledger,portfolio,quote_asset,interval,costs,instruments,lifecycle=None,risk=None):
        self.ledger=ledger;self.portfolio=portfolio;self.quote_asset=quote_asset;self.interval=interval
        if not isinstance(costs,TradingCosts):raise LedgerError('Explicit trading costs are required')
        self.costs=costs;self.instruments={s:{k:text(v) for k,v in precision(f).items()} for s,f in instruments.items()};self.pending={};self.records=[]
        self.last_end=None;self.completed={};self.lock=RLock();self.failed_reason=None;self._mutating=False
        self.lifecycle=lifecycle
        self.risk=risk
        if lifecycle is not None:
            if lifecycle.definition.timeframe!=interval or set(lifecycle.filters)-set(self.instruments):raise LedgerError('Lifecycle timeframe/universe does not match broker')
            if costs.slippage_bps!=lifecycle.definition.execution.slippage_bps_per_side:raise LedgerError('Lifecycle and broker slippage assumptions differ')

    @decimal_math
    def submit(self,order_id,strategy_hash,symbol,spec,fee_bps,now,sell_reference=None,exit_allocations=None,exit_reason='rule_exit'):
        if not isinstance(spec,EntryOrder) or spec.interval!=self.interval or spec.signal_end!=now:raise LedgerError('Order must be submitted at its primary completed decision boundary')
        if symbol not in self.instruments:raise LedgerError('Instrument precision metadata is unavailable')
        reserve=spec.max_buy_price if spec.side=='buy' else amount(sell_reference,True)
        with self.lock:
            if self.failed_reason is not None:raise LedgerError('Execution run failed; start a fresh deterministic replay')
            new_intent=False
            if self.lifecycle is not None:
                life=self.lifecycle
                if strategy_hash!=life.strategy_hash or amount(fee_bps)!=life.definition.execution.fee_bps_per_side:raise LedgerError('Order must use its immutable strategy identity and fee assumptions')
                life.reconcile(self.ledger.snapshot(self.portfolio,now))
                new_intent=order_id not in life.orders
                if spec.side=='buy':
                    if self.costs.spread_bps>life.definition.risk.max_spread_bps:raise LedgerError('Assumed spread exceeds strategy entry limit')
                    life.register_entry(order_id,symbol,spec.quantity,now)
                    if new_intent:
                        allowed,reason=life.entry_fill_permission(order_id,now)
                        if not allowed:
                            life.terminal(order_id,'rejected',now);raise LedgerError(reason)
                else:
                    if spec.kind!='market':raise LedgerError('Lifecycle rule/time exits currently require market orders')
                    if exit_allocations is None or sum((amount(v,True) for v in exit_allocations.values()),Decimal(0))!=spec.quantity:raise LedgerError('An exit must identify its complete owned tranche allocation')
                    life.register_exit(order_id,symbol,exit_allocations,now,exit_reason)
            try:
                row=self.ledger.submit(self.portfolio,order_id,strategy_hash,symbol,spec.side,spec.quantity,reserve,
                    fee_bps,self.instruments[symbol],now,spec.limit_price,quote_asset=self.quote_asset)
            except LedgerError:
                if self.lifecycle is not None and new_intent:self.lifecycle.terminal(order_id,'rejected',now)
                raise
            except BaseException as error:
                self.failed_reason=str(error) or type(error).__name__;raise
            if order_id in self.pending:
                current=self.pending[order_id]
                if current['symbol']!=symbol or current['spec']!=spec:raise LedgerError('Existing broker order has different execution semantics')
            elif row['status']=='open':self.pending[order_id]=dict(symbol=symbol,spec=spec,last_end=None)
            return row

    def _record(self,order_id,status,time,**values):
        item=dict(broker_engine=BROKER_ENGINE,execution_engine=EXECUTION_ENGINE,order_id=order_id,status=status,time=time,**values)
        self.records.append(item);return item

    def _cancel(self,order_id,time,reason):
        state=self.ledger.cancel(self.portfolio,order_id,time)
        if state['status']!='cancelled':raise LedgerError('Order completed outside this broker; reconciliation and a fresh replay are required')
        if self.lifecycle is not None:self.lifecycle.terminal(order_id,'cancelled',time)
        return self._record(order_id,'cancelled',time,reason=reason)

    def cancel(self,order_id,now,reason='Strategy cancelled pending order'):
        with self.lock:
            if order_id not in self.pending:raise LedgerError('No owned pending broker order to cancel')
            if self.lifecycle is not None:self.lifecycle._time(now)
            try:record=self._cancel(order_id,now,reason)
            except BaseException as error:
                self.failed_reason=str(error) or type(error).__name__;raise
            self.pending.pop(order_id,None);return record

    @decimal_math
    def _protect(self,bars,budgets,phase,used,attempted):
        life=self.lifecycle
        if life is None:return
        candidates=[]
        for symbol,bar in sorted(bars.items()):
            for candidate in life.bracket_candidates(symbol,bar,self.costs):
                if candidate['status']=='latched':
                    if phase!='open':continue
                    candidate=dict(candidate,status='triggered',phase='open',execution_time=bar.open_time,
                        available_at=bar.open_time,reference=text(bar.open),price=text(adverse_price(bar.open,'sell',self.costs,self.instruments[symbol]['tick_size'])),time_is_assumed=False)
                if candidate['status']=='unavailable':continue
                if candidate.get('phase')!=phase:continue
                candidates.append((symbol,candidate))
        # Intrabar stop-first priority, with higher long stops before lower
        # ones on a downward crossing; targets use ascending crossing levels.
        candidates.sort(key=lambda item:(not item[1]['reason'].startswith('stop'),
            -Decimal(item[1]['reference']) if item[1]['reason'].startswith('stop') else Decimal(item[1]['reference']),item[0],item[1]['tranche_id']))
        for symbol,candidate in candidates:
            tranche_id=candidate['tranche_id'];attempt_key=(symbol,tranche_id,phase)
            if attempt_key in attempted:continue
            attempted.add(attempt_key);bar=bars[symbol];now=candidate['execution_time']
            available=life.available_exit_allocations(symbol)
            if tranche_id not in available:continue
            requested=Decimal(available[tranche_id]);reason=candidate['reason']
            life.latch_exit(symbol,tranche_id,reason,now)
            budget=budgets.get(symbol)
            if budget is None or budget.asof>bar.open_time or bar.open_time-budget.asof>budget.max_age_ms:
                self._record(None,'protection_unavailable',now,symbol=symbol,tranche_id=tranche_id,reason='Protective capacity missing/future/stale',trigger=candidate);continue
            consumed=used.get((symbol,'sell'),Decimal(0))
            if consumed>budget.sell_base:raise LedgerError('Protective side capacity was overallocated')
            quantity=floor_step(min(requested,budget.sell_base-consumed),self.instruments[symbol]['step_size'])
            if not quantity:
                self._record(None,'protection_unfilled',now,symbol=symbol,tranche_id=tranche_id,reason='No valid protective side capacity',trigger=candidate);continue
            order_id='protect_'+digest(dict(portfolio=self.portfolio,symbol=symbol,tranche=tranche_id,open=bar.open_time,phase=phase))
            life.register_exit(order_id,symbol,{tranche_id:requested},now,reason)
            try:
                self.ledger.submit(self.portfolio,order_id,life.strategy_hash,symbol,'sell',requested,candidate['price'],
                    life.definition.execution.fee_bps_per_side,self.instruments[symbol],now,quote_asset=self.quote_asset)
            except LedgerError as error:
                life.terminal(order_id,'rejected',now)
                self._record(order_id,'protection_rejected',now,symbol=symbol,reason=str(error),trigger=candidate);continue
            fill_id='simfill_'+digest(dict(portfolio=self.portfolio,order_id=order_id,open=bar.open_time,phase=phase))
            try:receipt=self.ledger.fill(self.portfolio,fill_id,order_id,quantity,candidate['price'],now)
            except LedgerError as error:
                self._cancel(order_id,now,'Protective financial gate rejected candidate: '+str(error));continue
            life.fill(receipt,bar.open_time,phase)
            if self.risk is not None:self.risk.observe(self.ledger.snapshot(self.portfolio,now),now)
            used[(symbol,'sell')]=consumed+quantity
            self._record(order_id,'fill',now,candidate=dict(candidate,side='sell',quantity=text(quantity)),receipt=receipt)
            if Decimal(receipt['remaining_quantity']):self._cancel(order_id,now,'Protective market IOC residual; trigger remains latched')

    def process(self,bars,budgets):
        with self.lock:
            if self.failed_reason is not None:raise LedgerError('Execution run failed; start a fresh deterministic replay')
            self._mutating=False
            try:return self._process(bars,budgets)
            except BaseException as error:
                if self._mutating:self.failed_reason=str(error) or type(error).__name__
                raise
            finally:self._mutating=False

    @decimal_math
    def _process(self,bars,budgets):
        """Process one aligned bar group: opens, assumed intrabar fills, then expiries."""
        if not bars:raise LedgerError('An aligned bar group is required')
        if set(budgets)-set(bars) or any(value is not None and not isinstance(value,LiquidityBudget) for value in budgets.values()):raise LedgerError('Invalid bar liquidity evidence')
        for symbol,bar in bars.items():
            if symbol not in self.instruments:raise LedgerError('Unknown instrument in execution group')
            validate_bar(bar,self.interval)
        opens={bar.open_time for bar in bars.values()};ends={bar.end_time for bar in bars.values()}
        if len(opens)!=1 or len(ends)!=1:raise LedgerError('A broker group must share the same native time bounds')
        opened,ended=next(iter(opens)),next(iter(ends))
        fingerprint=digest(identity(dict(bars={s:b.model_dump(mode='json') for s,b in sorted(bars.items())},
            budgets={s:asdict(b) if b is not None else None for s,b in sorted(budgets.items())},costs=asdict(self.costs),instruments=self.instruments)))
        with self.lock:
            if opened in self.completed:
                previous=self.completed[opened]
                if previous['fingerprint']!=fingerprint:raise LedgerError('A completed execution bar cannot be revised; start a new run')
                return json.loads(json.dumps(previous['result']))
            if self.last_end is not None and not follows(self.last_end,opened,ended-opened):raise LedgerError('Execution groups must be contiguous and strictly ordered')
            before=self.ledger.snapshot(self.portfolio,opened)
            if self.lifecycle is not None:self.lifecycle.reconcile(before)
            missing_held={p['symbol'] for p in before['positions']}-set(bars)
            missing_required=missing_held|{p['symbol'] for p in self.pending.values() if p['symbol'] not in bars}
            self._mutating=True
            # Mark all symbols before any portfolio-wide risk check. Opening fills
            # never depend on the current group's high/low/close/total volume.
            for symbol,bar in sorted(bars.items()):
                self.ledger.mark(self.portfolio,symbol,bar.open,opened,opened,'canonical candle open; OHLC simulation')
            if self.risk is not None:self.risk.observe(self.ledger.snapshot(self.portfolio,opened),opened)
            start=len(self.records);used={};touched=set();protect_attempted=set()
            ordered=sorted(self.pending,key=lambda identifier:(
                self.pending[identifier]['spec'].side!='sell',self.pending[identifier]['spec'].signal_end,identifier))
            for phase,time in [('open',opened),('intrabar_assumed',ended-1)]:
                if phase=='intrabar_assumed':
                    # Intrabar fills are explicitly assigned to the closing
                    # accounting phase. No rule is evaluated before bar end.
                    for symbol,bar in sorted(bars.items()):
                        self.ledger.mark(self.portfolio,symbol,bar.close,ended-1,ended-1,'canonical candle closing mark; assumed intrabar accounting phase')
                if phase=='open':self._protect(bars,budgets,phase,used,protect_attempted)
                for order_id in ordered:
                    pending=self.pending[order_id];symbol=pending['symbol'];spec=pending['spec']
                    if symbol not in bars or order_id in touched:continue
                    state=self.ledger.order(self.portfolio,order_id)
                    if state['status']!='open':continue
                    already=spec.quantity-Decimal(state['remaining']);bar=bars[symbol]
                    previous=pending['last_end'] if pending['last_end'] is not None else spec.signal_end
                    attempt=entry_attempt(spec,bar,budgets.get(symbol),self.costs,self.instruments[symbol],
                        previous_bar_end=previous,already_filled=already,consumed_base=used.get((symbol,spec.side),Decimal(0)))
                    if attempt['status'] in ('filled','partial'):
                        if attempt['phase']!=phase:continue
                        if spec.side=='buy' and missing_held:
                            self._cancel(order_id,time,'Required held-position price path is missing');touched.add(order_id);continue
                        if spec.side=='buy' and self.lifecycle is not None:
                            if phase=='intrabar_assumed':
                                p=self.lifecycle.positions.get(symbol)
                                stop_precedes=p is not None and any(t['quantity'] and t['entry_time']<=opened and bar.low<=t['stop'] and
                                    adverse_price(t['stop'],'buy',self.costs,self.instruments[symbol]['tick_size'])>=Decimal(attempt['price']) for t in p['tranches'].values())
                                if stop_precedes:
                                    self._cancel(order_id,time,'Pre-existing stop precedes the lower intrabar entry limit');touched.add(order_id);continue
                            allowed,reason=self.lifecycle.entry_fill_permission(order_id,attempt['execution_time'])
                            if not allowed:
                                self._cancel(order_id,time,'Lifecycle admission rejected candidate: '+reason);touched.add(order_id);continue
                        fill_id='simfill_'+digest(dict(portfolio=self.portfolio,order_id=order_id,open=opened,phase=phase))
                        if spec.side=='buy' and self.risk is not None:
                            gate=self.risk.authorize_entry(self.ledger.snapshot(self.portfolio,time),time,attempt['quantity'],
                                attempt['price'],bar.open if phase=='open' else bar.close,json.loads(state['payload'])['fee_bps'])
                            if not gate['allowed']:
                                self._cancel(order_id,time,'Independent risk circuit: '+gate['reason']);touched.add(order_id);continue
                        try:
                            receipt=self.ledger.fill(self.portfolio,fill_id,order_id,attempt['quantity'],attempt['price'],attempt['execution_time'])
                        except LedgerError as error:
                            self._cancel(order_id,time,'Independent accounting/risk gate rejected candidate: '+str(error));touched.add(order_id);continue
                        if self.lifecycle is not None:self.lifecycle.fill(receipt,opened,phase)
                        if self.risk is not None:self.risk.observe(self.ledger.snapshot(self.portfolio,time),time)
                        used[(symbol,spec.side)]=used.get((symbol,spec.side),Decimal(0))+Decimal(attempt['quantity'])
                        self._record(order_id,'fill',time,candidate=attempt,receipt=receipt)
                        touched.add(order_id)
                        if spec.kind=='market' and Decimal(receipt['remaining_quantity']):self._cancel(order_id,time,'Market IOC residual')
                    elif attempt['status'] in ('cancel','expired'):
                        self._cancel(order_id,time,attempt['reason']);touched.add(order_id)
                    elif attempt['status']=='complete':touched.add(order_id)
                    elif phase=='open' and spec.kind=='market' and attempt['status']!='inactive':
                        self._cancel(order_id,time,attempt['reason']);touched.add(order_id)
                    elif phase=='intrabar_assumed':
                        self._record(order_id,attempt['status'],time,reason=attempt['reason']);touched.add(order_id)
                self._protect(bars,budgets,phase,used,protect_attempted)
            for order_id in ordered:
                pending=self.pending[order_id];spec=pending['spec']
                if opened<spec.signal_end:continue
                if pending['symbol'] in bars:pending['last_end']=ended
                state=self.ledger.order(self.portfolio,order_id)
                if state['status']=='open' and spec.side=='buy' and self.lifecycle is not None:
                    conflict=self.lifecycle.pending_entry_exit_conflict(order_id)
                    if conflict:
                        self._cancel(order_id,ended,'Lifecycle exit cancelled pending exposure: '+conflict)
                        state=self.ledger.order(self.portfolio,order_id)
                if state['status']=='open' and spec.kind=='market' and pending['symbol'] not in bars:
                    self._cancel(order_id,ended,'Market IOC could not be priced; execution unavailable')
                    state=self.ledger.order(self.portfolio,order_id)
                if state['status']=='open' and spec.kind=='limit' and ended>=advance(spec.signal_end,spec.expiry_bars,ended-opened):
                    self._cancel(order_id,ended,'Limit lifetime exhausted at completed bar end')
                    state=self.ledger.order(self.portfolio,order_id)
                if state['status']!='open':self.pending.pop(order_id,None)
            self.last_end=ended
            if self.lifecycle is not None:
                for symbol,bar in sorted(bars.items()):self.lifecycle.complete_bar(symbol,bar)
            result=dict(broker_engine=BROKER_ENGINE,bar_open=opened,bar_end=ended,
                status='incomplete' if missing_required else 'processed',missing_required_symbols=sorted(missing_required),
                records=self.records[start:],capacity_used={symbol+':'+side:text(value) for (symbol,side),value in used.items()},
                portfolio=self.ledger.snapshot(self.portfolio,ended),
                limitations=['Single-run deterministic OHLC assumptions, not historical queue/order-book execution.',
                    'Intrabar events use closing marks and an assumed final-millisecond accounting timestamp; exact intrabar chronology is unavailable.',
                    'Orders are pre-reserved before processing the bar. No new rule decision is generated inside an OHLC bar.',
                    'Capacity is shared within this broker/run only; multi-worker paper/live coordination requires persistent lifecycle infrastructure.'])
            if self.lifecycle is not None:result['lifecycle_reconciliation']=self.lifecycle.reconcile(result['portfolio'])
            if self.risk is not None:result['risk']=self.risk.observe(result['portfolio'],ended)
            self.completed[opened]=dict(fingerprint=fingerprint,result=json.loads(json.dumps(result)))
            return json.loads(json.dumps(result))
