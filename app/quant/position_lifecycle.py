"""Single-version spot position lifecycle. Trigger tranches are not tax-cost lots."""
from copy import deepcopy
from decimal import Decimal,ROUND_FLOOR,ROUND_CEILING
import re

from app.quant.execution_model import long_bracket,next_trailing_stop,validate_bar
from app.quant.market_data import INTERVAL_MS,bucket_start,follows
from app.quant.portfolio_ledger import amount,text,timestamp,digest,decimal_math,precision,LedgerError,EPS,key

POSITION_ENGINE='strategy-position-lifecycle/1'


class PositionLifecycle:
    """One immutable strategy version per ledger/run until attributed portfolios exist."""
    def __init__(self,definition,strategy_hash,instruments):
        if definition.product not in ('spot','nse') or definition.direction!='long':raise LedgerError('This lifecycle currently requires unlevered spot or NSE cash long definitions')
        if not isinstance(strategy_hash,str) or not re.fullmatch('[a-f0-9]{64}',strategy_hash):raise LedgerError('Saved strategy content hash is required')
        if definition.risk.stop_loss_pct>=100 or definition.risk.trailing_stop_pct is not None and definition.risk.trailing_stop_pct>=100:
            raise LedgerError('A positive exchange stop requires stop/trailing percentages below 100')
        self.definition=definition.model_copy(deep=True);self.strategy_hash=strategy_hash
        self.filters={s:precision(instruments[s]) for s in definition.symbols if s in instruments}
        if set(self.filters)!=set(definition.symbols):raise LedgerError('All universe instruments need explicit precision metadata')
        self.positions={};self.orders={};self.receipts={};self.closed=[];self.ever_filled=set();self.cooldown_until={}
        self.bar_ends={};self.bar_hashes={};self.entry_counts={};self.last_time=0

    def _time(self,now):
        timestamp(now)
        if now<self.last_time:raise LedgerError('Position events cannot move backward in time')

    def _position(self,symbol):
        return self.positions.get(symbol)

    def _reserved(self,symbol,tranche_id):
        return sum((o['allocations'].get(tranche_id,Decimal(0)) for o in self.orders.values()
            if o['symbol']==symbol and o['side']=='sell' and o['status']=='open'),Decimal(0))

    def _available(self,symbol,latched_only=False):
        p=self._position(symbol)
        if p is None:return {}
        return {identifier:q for identifier,t in p['tranches'].items()
            if (not latched_only or t['exit_latched']) and (q:=t['quantity']-self._reserved(symbol,identifier))>0}

    def entry_fill_permission(self,order_id,now):
        self._time(now);order=self.orders.get(order_id)
        if order is None or order['side']!='buy' or order['status']!='open':return False,'No open entry intent'
        p=self._position(order['symbol'])
        conflict=self.pending_entry_exit_conflict(order_id)
        if conflict:return False,conflict
        if p is None and len(self.positions)>=self.definition.risk.max_positions:return False,'Strategy position limit'
        if order['filled']>0:
            if order_id not in p['entry_orders']:return False,'Old entry remainder belongs to a closed campaign'
            return True,'Continuation of an already-counted entry order'
        if not p and now<self.cooldown_until.get(order['symbol'],0):return False,'Cooldown is active'
        if not p and order['symbol'] in self.ever_filled and not self.definition.allow_reentry:return False,'Re-entry is disabled'
        day=now//86400000
        if self.entry_counts.get(day,0)>=self.definition.risk.max_daily_trades:return False,'Daily first-filled entry-order limit'
        if p and order_id not in p['entry_orders'] and p['additions']>=self.definition.pyramiding_additions:return False,'Pyramiding addition limit'
        return True,'Entry lifecycle permission only; independent financial/risk gates still apply'

    def pending_entry_exit_conflict(self,order_id):
        order=self.orders.get(order_id)
        if order is None or order['side']!='buy' or order['status']!='open':return None
        p=self._position(order['symbol'])
        if order.get('campaign_id') is not None and (p is None or p['campaign_id']!=order['campaign_id']):return 'Pending addition belongs to a closed campaign'
        if p and any(t['quantity'] and t['exit_latched'] for t in p['tranches'].values()):return 'Risk exit is already latched'
        if order['filled']>0 and p is None:return 'Old entry remainder belongs to a closed campaign'
        return None

    @decimal_math
    def register_entry(self,order_id,symbol,quantity,now):
        key(order_id);quantity=amount(quantity,True);timestamp(now)
        if bucket_start(now,self.definition.timeframe)!=now:raise LedgerError('Entry intent must follow a native completed decision boundary')
        if symbol not in self.filters or quantity%self.filters[symbol]['step_size']:raise LedgerError('Invalid strategy symbol or entry quantity')
        content=dict(side='buy',symbol=symbol,quantity=quantity,created=now)
        if order_id in self.orders:
            if self.orders[order_id]['intent']!=content:raise LedgerError('Entry intent ID conflicts')
            return
        self._time(now)
        if any(o['symbol']==symbol and o['side']=='buy' and o['status']=='open' for o in self.orders.values()):raise LedgerError('A prior entry remains pending')
        p=self._position(symbol)
        self.orders[order_id]=dict(**content,intent=content,status='open',remaining=quantity,filled=Decimal(0),allocations={},
            campaign_id=p['campaign_id'] if p else None)
        self.last_time=now

    @decimal_math
    def register_exit(self,order_id,symbol,allocations,now,reason):
        key(order_id)
        if not isinstance(reason,str) or not reason or len(reason)>200:raise LedgerError('An exit reason is required')
        allocations={identifier:amount(q,True) for identifier,q in allocations.items()}
        content=dict(side='sell',symbol=symbol,allocations=allocations,created=now,reason=reason)
        if order_id in self.orders:
            if self.orders[order_id]['intent']!=content:raise LedgerError('Exit intent ID conflicts')
            return
        self._time(now);p=self._position(symbol)
        if p is None:raise LedgerError('Cannot exit a missing campaign')
        available=self._available(symbol)
        if not allocations or any(q>available.get(identifier,Decimal(0)) for identifier,q in allocations.items()):raise LedgerError('Exit would overallocate a trigger tranche')
        quantity=sum(allocations.values(),Decimal(0))
        if quantity%self.filters[symbol]['step_size']:raise LedgerError('Total exit quantity violates exchange step')
        self.orders[order_id]=dict(side='sell',symbol=symbol,quantity=quantity,created=now,intent=content,
            status='open',remaining=quantity,filled=Decimal(0),allocations=dict(allocations),reason=reason)
        for identifier in allocations:p['tranches'][identifier]['exit_latched']=p['tranches'][identifier]['exit_latched'] or reason
        self.last_time=now

    def available_exit_allocations(self,symbol):
        return {k:text(v) for k,v in self._available(symbol).items()}

    def latch_exit(self,symbol,tranche_id,reason,now):
        self._time(now)
        tranche=self.positions[symbol]['tranches'][tranche_id]
        if tranche['quantity']<=0:raise LedgerError('Cannot latch an empty tranche')
        tranche['exit_latched']=tranche['exit_latched'] or reason;self.last_time=now

    def terminal(self,order_id,status,now):
        if status not in ('filled','cancelled','rejected','expired'):raise LedgerError('Invalid terminal order state')
        order=self.orders[order_id]
        if order['status']!='open':
            if order['status']!=status:raise LedgerError('Conflicting terminal order state')
            return
        self._time(now)
        if status=='filled' and order['remaining']!=0:raise LedgerError('Unfilled quantity cannot be declared filled')
        order['status']=status;order['allocations']={};self.last_time=now

    @decimal_math
    def fill(self,receipt,bar_open,phase):
        timestamp(bar_open)
        if phase not in ('open','intrabar_assumed'):raise LedgerError('Unknown entry/exit accounting phase')
        now=receipt['time'];fingerprint=digest(dict(receipt=receipt,bar_open=bar_open,phase=phase))
        if receipt['fill_id'] in self.receipts:
            if self.receipts[receipt['fill_id']]!=fingerprint:raise LedgerError('Conflicting lifecycle fill receipt')
            return
        self._time(now);order=self.orders.get(receipt['order_id']);symbol=receipt['symbol']
        if order is None or order['status']!='open' or order['symbol']!=symbol or order['side']!=receipt['side']:raise LedgerError('Fill does not match an open lifecycle intent')
        quantity,price,fee=amount(receipt['quantity'],True),amount(receipt['price'],True),amount(receipt['fee_quote'])
        duration=INTERVAL_MS[self.definition.timeframe]
        if now!=(bar_open if phase=='open' else bar_open+duration-1):raise LedgerError('Fill timestamp does not match its declared candle phase')
        if quantity>order['remaining'] or quantity%self.filters[symbol]['step_size'] or price%self.filters[symbol]['tick_size']:raise LedgerError('Fill quantity/price mismatch')
        if Decimal(receipt['remaining_quantity'])!=order['remaining']-quantity:raise LedgerError('Broker/lifecycle order remainder mismatch')
        p=self._position(symbol);old_quantity=p['quantity'] if p else Decimal(0);old_cost=p['cost'] if p else Decimal(0)
        next_quantity=old_quantity+quantity if order['side']=='buy' else old_quantity-quantity
        if next_quantity<0 or next_quantity!=Decimal(receipt['position_quantity_after']):raise LedgerError('Position ownership/quantity mismatch; attributed multi-version execution is not enabled')
        if order['side']=='buy':
            permitted,reason=self.entry_fill_permission(receipt['order_id'],now)
            if not permitted:raise LedgerError(reason)
            expected_cost=old_cost+quantity*price+fee
            realized=Decimal(0)
            tick=self.filters[symbol]['tick_size']
            stop=(price*(1-self.definition.risk.stop_loss_pct/100)/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
            target=(price*(1+self.definition.risk.take_profit_pct/100)/tick).to_integral_value(rounding=ROUND_CEILING)*tick if self.definition.risk.take_profit_pct is not None else None
            if stop<=0:raise LedgerError('Entry stop rounds to a non-executable price')
        else:
            if p is None:raise LedgerError('Exit has no owning campaign')
            if sum(order['allocations'].values(),Decimal(0))<quantity or any(q>p['tranches'][identifier]['quantity'] for identifier,q in order['allocations'].items()):
                raise LedgerError('Exit allocation invariant violated')
            expected_cost=old_cost-(old_cost if quantity==old_quantity else old_cost*quantity/old_quantity)
            realized=quantity*price-fee-(old_cost-expected_cost)
        if abs(expected_cost-Decimal(receipt['position_cost_after']))>EPS or abs(realized-Decimal(receipt['realized_pnl']))>EPS:
            raise LedgerError('Lifecycle cost/PnL does not reconcile with the portfolio ledger')
        # All checks precede mutation. Tranches govern trigger timing; campaign
        # cost and realized PnL follow the ledger's average-cost convention.
        if order['side']=='buy':
            if p is None:
                p=dict(symbol=symbol,campaign_id=receipt['fill_id'],quantity=Decimal(0),cost=Decimal(0),
                    realized=Decimal(0),fees=Decimal(0),first_entry_time=now,holding_bars=0,entry_orders=set(),
                    additions=0,tranches={},fills=[]);self.positions[symbol]=p
            if order['filled']==0:
                self.entry_counts[now//86400000]=self.entry_counts.get(now//86400000,0)+1
                if p['entry_orders']:p['additions']+=1
                p['entry_orders'].add(receipt['order_id'])
            p['tranches'][receipt['fill_id']]=dict(quantity=quantity,entry_price=price,entry_time=now,
                entry_bar_open=bar_open,entry_phase=phase,stop=stop,target=target,exit_latched=None)
            self.ever_filled.add(symbol)
        else:
            remainder=quantity
            for identifier in sorted(order['allocations'],key=lambda identifier:(p['tranches'][identifier]['entry_time'],identifier)):
                take=min(remainder,order['allocations'][identifier])
                p['tranches'][identifier]['quantity']-=take;order['allocations'][identifier]-=take;remainder-=take
                if remainder==0:break
            if remainder:raise LedgerError('Exit allocation invariant violated')
        p['quantity']=next_quantity;p['cost']=Decimal(receipt['position_cost_after']);p['realized']+=Decimal(receipt['realized_pnl']);p['fees']+=fee
        p['fills'].append(deepcopy(receipt));order['filled']+=quantity;order['remaining']-=quantity
        if order['remaining']==0:order['status']='filled';order['allocations']={}
        if p['quantity']==0:
            cooldown_base=bar_open if phase=='open' else bar_open+duration
            self.cooldown_until[symbol]=cooldown_base+self.definition.cooldown_bars*duration
            self.closed.append(dict(symbol=symbol,campaign_id=p['campaign_id'],entry_time=p['first_entry_time'],exit_time=now,
                realized_pnl=text(p['realized']),fees_quote=text(p['fees']),fills=deepcopy(p['fills']),
                exit_reason=order.get('reason'),trigger_reasons=sorted({t['exit_latched'] for t in p['tranches'].values() if t['exit_latched']}),
                exposure_bars=p['holding_bars']+(1 if phase=='intrabar_assumed' else 0)))
            del self.positions[symbol]
        self.receipts[receipt['fill_id']]=fingerprint;self.last_time=now

    @decimal_math
    def bracket_candidates(self,symbol,bar,costs):
        validate_bar(bar,self.definition.timeframe)
        if (symbol,bar.open_time) in self.bar_hashes:raise LedgerError('Resolve brackets before completed-bar trailing updates')
        p=self._position(symbol)
        if p is None:return []
        previous=self.bar_ends.get(symbol,bar.open_time)
        candidates=[]
        for identifier,available in self._available(symbol).items():
            tranche=p['tranches'][identifier]
            if tranche['exit_latched']:
                candidates.append(dict(tranche_id=identifier,quantity=text(available),status='latched',reason=tranche['exit_latched']))
                continue
            trigger=long_bracket(bar,self.definition.timeframe,tranche['stop'],tranche['target'],costs,self.filters[symbol]['tick_size'],
                entry_time=tranche['entry_time'],entry_phase=tranche['entry_phase'],previous_bar_end=previous)
            if trigger['status'] in ('triggered','unavailable'):candidates.append(dict(tranche_id=identifier,quantity=text(available),**trigger))
        return candidates

    @decimal_math
    def complete_bar(self,symbol,bar):
        validate_bar(bar,self.definition.timeframe)
        fingerprint=digest(bar.model_dump(mode='json'));key=(symbol,bar.open_time)
        if key in self.bar_hashes:
            if self.bar_hashes[key]!=fingerprint:raise LedgerError('Completed lifecycle candle was revised')
            return
        self._time(bar.end_time)
        previous=self.bar_ends.get(symbol)
        if previous is not None and not follows(previous,bar.open_time,bar.end_time-bar.open_time):raise LedgerError('Lifecycle history is not contiguous')
        p=self._position(symbol)
        if p:
            if any(t['quantity'] and t['entry_time']>=bar.end_time for t in p['tranches'].values()):raise LedgerError('A next-bar entry cannot age inside the preceding candle')
            p['holding_bars']+=1
            if self.definition.risk.trailing_stop_pct is not None:
                for tranche in p['tranches'].values():
                    if tranche['quantity'] and not (tranche['entry_bar_open']==bar.open_time and tranche['entry_phase']=='intrabar_assumed'):
                        tranche['stop']=next_trailing_stop(tranche['stop'],bar.high,self.definition.risk.trailing_stop_pct,self.filters[symbol]['tick_size'])
        self.bar_ends[symbol]=bar.end_time;self.bar_hashes[key]=fingerprint;self.last_time=bar.end_time

    def proposal(self,symbol,decision):
        now=decision['decision_time'];self._time(now)
        if self.bar_ends.get(symbol)!=now:raise LedgerError('Rules must follow the completed primary candle')
        if any(value is not None and not isinstance(value,bool) for value in [decision['entry_passed'],decision['exit_passed']]):raise LedgerError('Rule decisions require boolean/unknown truth')
        p=self._position(symbol)
        entries=[identifier for identifier,o in self.orders.items() if o['symbol']==symbol and o['side']=='buy' and o['status']=='open']
        latched=p is not None and any(t['exit_latched'] for t in p['tranches'].values() if t['quantity'])
        timed=p is not None and p['holding_bars']>=self.definition.risk.max_holding_bars
        exiting=decision['exit_passed'] is True or timed or latched
        available=self._available(symbol,latched_only=latched and not timed and decision['exit_passed'] is not True)
        if exiting:return dict(action='exit' if available else 'cancel_entries' if entries else 'wait',
            reason='time_exit' if timed else 'latched_exit' if latched else 'rule_exit',
            allocations={k:text(v) for k,v in available.items()},cancel_entry_orders=entries)
        if decision['entry_passed'] is not True:return dict(action='wait',reason='Entry rejected or unavailable')
        if decision['exit_passed'] is None:return dict(action='wait',reason='Exit evidence unavailable; no exposure increase')
        if entries:return dict(action='wait',reason='Prior entry order remains pending')
        if any(o['symbol']==symbol and o['side']=='sell' and o['status']=='open' for o in self.orders.values()):return dict(action='wait',reason='Exit order remains pending')
        if now<self.cooldown_until.get(symbol,0):return dict(action='wait',reason='Cooldown requires complete post-exit bars')
        if not p and symbol in self.ever_filled and not self.definition.allow_reentry:return dict(action='wait',reason='Re-entry disabled after first campaign')
        if p and p['additions']>=self.definition.pyramiding_additions:return dict(action='wait',reason='Pyramiding addition limit')
        count=self.entry_counts.get(now//86400000,0)
        count+=sum(o['side']=='buy' and o['status']=='open' and o['filled']==0 for o in self.orders.values())
        if count>=self.definition.risk.max_daily_trades:return dict(action='wait',reason='Daily entry-order slots unavailable')
        occupied=set(self.positions)|{o['symbol'] for o in self.orders.values() if o['side']=='buy' and o['status']=='open'}
        if symbol not in occupied and len(occupied)>=self.definition.risk.max_positions:return dict(action='wait',reason='Strategy position limit')
        return dict(action='add' if p else 'enter',reason='Lifecycle eligible; sizing and independent risk still required')

    @decimal_math
    def reconcile(self,ledger_snapshot):
        """Independent state comparison; caller must also synchronize order state."""
        source={p['symbol']:p for p in ledger_snapshot['positions']}
        if set(source)!=set(self.positions):raise LedgerError('Portfolio and lifecycle position universes differ')
        for symbol,p in self.positions.items():
            if sum((t['quantity'] for t in p['tranches'].values()),Decimal(0))!=p['quantity']:raise LedgerError('Trigger tranche quantities do not sum to campaign')
            if p['quantity']!=Decimal(source[symbol]['quantity']) or abs(p['cost']-Decimal(source[symbol]['cost']))>EPS:raise LedgerError('Portfolio and lifecycle quantity/cost differ')
            if any(self._reserved(symbol,identifier)>tranche['quantity'] for identifier,tranche in p['tranches'].items()):raise LedgerError('Trigger tranche is over-reserved')
        realized=sum((p['realized'] for p in self.positions.values()),Decimal(0))+sum((Decimal(p['realized_pnl']) for p in self.closed),Decimal(0))
        fees=sum((p['fees'] for p in self.positions.values()),Decimal(0))+sum((Decimal(p['fees_quote']) for p in self.closed),Decimal(0))
        if abs(realized-Decimal(ledger_snapshot['realized_pnl']))>EPS or abs(fees-Decimal(ledger_snapshot['fees_quote']))>EPS:raise LedgerError('Campaign fees/PnL do not reconcile to portfolio')
        return dict(status='positions_reconciled',engine=POSITION_ENGINE,strategy_hash=self.strategy_hash,
            open_campaigns=len(self.positions),closed_campaigns=len(self.closed))

    def snapshot(self):
        def serialize(value):
            if isinstance(value,Decimal):return text(value)
            if isinstance(value,set):return sorted(value)
            if isinstance(value,dict):return {str(k):serialize(v) for k,v in value.items()}
            if isinstance(value,list):return [serialize(v) for v in value]
            return value
        return serialize(dict(engine=POSITION_ENGINE,strategy_hash=self.strategy_hash,positions=self.positions,
            closed=self.closed,orders=self.orders,cooldown_until=self.cooldown_until,
            entry_counts=self.entry_counts,last_time=self.last_time))
