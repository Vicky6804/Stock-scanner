"""Deterministic fixed-universe historical spot strategy runner; no exchange calls."""
from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR

from app.quant.event_broker import EventBroker,BROKER_ENGINE,identity
from app.quant.execution_model import EntryOrder,TradingCosts,LiquidityBudget,validate_bar,adverse_price,EXECUTION_ENGINE
from app.quant.market_data import INTERVAL_MS,adjacent,use_calendar
from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError,amount,decimal_math,text,digest,precision,LEDGER_ENGINE
from app.quant.position_lifecycle import PositionLifecycle,POSITION_ENGINE
from app.quant.position_sizing import size_position
from app.quant.risk_circuit import SpotLossCircuit,RISK_ENGINE
from app.quant.portfolio_risk import PortfolioRiskPolicy,RISK_BUDGET_ENGINE,CORRELATION_ENGINE
from app.quant.strategy_rules import RULE_ENGINE
from app.quant.strategy_rules import RuleEvaluator

BACKTEST_ENGINE='fixed-universe-spot-backtest/4'


@decimal_math
def run_backtest(path,definition,strategy_hash,bars,evaluators,instruments,costs,capacities,*,
                 initial_cash='10000',quote_asset='USDT',market_gap_cap_bps='100',volatility=None,feature_identity=None,strategy_reference=None,
                 portfolio_risk=None,risk_history=None,atr=None):
    """Inputs must be frozen canonical bars and causal evaluators for every symbol.

    Capacity keys are opening timestamps with per-symbol LiquidityBudget values.
    The entire fixed panel is validated before any ledger mutation. Gaps reject
    the run rather than compressing an incomplete execution path.

    ``portfolio_risk`` optionally enables the central risk budget. When omitted, settings,
    run hash and outputs are identical to the legacy engine. ``risk_history`` supplies
    frozen primary bars (including context before the execution window) for causal
    correlation evidence; only bars completed by each publication time are used.
    """
    definition=definition.model_copy(deep=True)
    symbols=sorted(definition.symbols);duration=INTERVAL_MS[definition.timeframe]
    if definition.product not in ('spot','nse') or definition.direction!='long':raise LedgerError('Historical runner currently supports unlevered spot or NSE cash long only')
    if not isinstance(costs,TradingCosts):raise LedgerError('Explicit costs are required')
    if set(bars)!=set(symbols) or set(evaluators)!=set(symbols):raise LedgerError('Every fixed-universe symbol requires bars and a causal rule evaluator')
    if set(instruments)!=set(symbols):raise LedgerError('Every fixed-universe symbol requires precision metadata')
    if any(not isinstance(e,RuleEvaluator) for e in evaluators.values()):raise LedgerError('Causal rule evaluators are required')
    evaluators={s:RuleEvaluator(e.observations,definition.blocks) for s,e in evaluators.items()}
    filters={s:precision(instruments[s]) for s in symbols};panel={s:tuple(bars[s]) for s in symbols}
    first=panel[symbols[0]]
    if not 2<=len(first)<=2000:raise LedgerError('Backtest requires 2 to 2000 aligned primary candles')
    times=[b.open_time for b in first]
    use_calendar(definition.product)  # NSE nights, weekends and holidays are session breaks, not data gaps
    if any(b.open_time<=a.open_time or not adjacent(a,b) for a,b in zip(first,first[1:])):raise LedgerError('Execution panel must be contiguous and ordered')
    for symbol in symbols:
        if [b.open_time for b in panel[symbol]]!=times:raise LedgerError('Fixed-universe panel coverage differs across symbols')
        for bar in panel[symbol]:validate_bar(bar,definition.timeframe)
    if set(capacities)!=set(times):raise LedgerError('Every execution group requires explicit capacity inputs')
    for opened,group in capacities.items():
        if set(group)!=set(symbols):raise LedgerError('Every symbol requires an explicit capacity value, including unavailable')
        for budget in group.values():
            if budget is not None and (not isinstance(budget,LiquidityBudget) or budget.asof>opened):raise LedgerError('Capacity must be known at its bar open')
    policy=None
    if portfolio_risk is not None:
        policy=PortfolioRiskPolicy.parse(portfolio_risk)
        if policy.correlation.interval_ms!=duration:raise LedgerError('Correlation interval must equal the primary timeframe')
        history={s:sorted({b.end_time:b for b in list((risk_history or {}).get(s,()))+list(panel[s])}.values(),key=lambda b:b.end_time) for s in symbols}
    gap=amount(market_gap_cap_bps)
    if gap>1000:raise LedgerError('Market gap cap exceeds 1000 bps')
    settings=dict(engine=BACKTEST_ENGINE,strategy_hash=strategy_hash,strategy_reference=strategy_reference,definition=definition.model_dump(mode='json'),
        initial_cash=text(amount(initial_cash,True)),quote_asset=quote_asset,market_gap_cap_bps=text(gap),
        costs=identity(vars(costs)),instruments=identity(filters),feature_identity=feature_identity,
        bars={s:[b.model_dump(mode='json') for b in panel[s]] for s in symbols},
        capacities=identity({str(t):{s:vars(b) if b is not None else None for s,b in group.items()} for t,group in capacities.items()}),
        observations={s:identity(evaluators[s].observations) for s in symbols},volatility=identity(volatility or {}),
        engines=dict(broker=BROKER_ENGINE,execution=EXECUTION_ENGINE,ledger=LEDGER_ENGINE,position=POSITION_ENGINE,rules=RULE_ENGINE,risk=RISK_ENGINE))
    if policy is not None:
        settings['portfolio_risk']=policy.dump()
        settings['risk_history']={s:[b.model_dump(mode='json') for b in history[s]] for s in symbols}
        settings['engines'].update(risk_budget=RISK_BUDGET_ENGINE,correlation=CORRELATION_ENGINE)
    if atr is not None:settings['atr']=identity(atr)
    run_hash=digest(settings)
    ledger=SpotPortfolioLedger(path)
    # A run owns an isolated, empty portfolio. Replaying into an existing ledger
    # would mix old evidence with a newly constructed in-memory lifecycle.
    with ledger.connection() as db:
        if db.execute('SELECT 1 FROM sim_portfolios LIMIT 1').fetchone():raise LedgerError('Backtest ledger must be empty; replay into a fresh run')
    ledger.create('backtest',initial_cash,times[0],max_positions=definition.risk.max_positions,
        max_gross_pct=definition.risk.max_gross_exposure_pct,
        max_mark_age_ms=definition.risk.max_data_age_seconds*1000,quote_asset=quote_asset,
        risk_policy=portfolio_risk if policy is not None else None)
    correlation_evidence=[]
    def publish(asof):
        # Only bars whose close is available at ``asof``; later bars cannot change earlier evidence.
        closes={s:[(b.end_time,str(b.close)) for b in history[s] if b.end_time<=asof] for s in symbols}
        receipt=ledger.publish_correlation('backtest',closes,asof,asof)
        correlation_evidence.append(dict(asof=asof,snapshot_hash=receipt['snapshot_hash']))
    if policy is not None:publish(times[0])
    life=PositionLifecycle(definition,strategy_hash,instruments)
    circuit=SpotLossCircuit(definition.risk.max_daily_loss_pct,definition.risk.max_drawdown_pct)
    broker=EventBroker(ledger,'backtest',quote_asset,definition.timeframe,costs,instruments,life,circuit)
    curve=[];journal=[];groups=[]
    for index,opened in enumerate(times):
        group={s:panel[s][index] for s in symbols};ended=opened+duration
        processed=broker.process(group,capacities[opened]);groups.append(processed)
        state=processed['portfolio'];risk=processed['risk']
        if policy is not None:publish(ended)
        curve.append(dict(time=ended,**{key:state[key] for key in ('cash','equity','realized_pnl','unrealized_pnl','fees_quote')},
            exposure_quote=text(sum((Decimal(p['market_value']) for p in state['positions']),Decimal(0))),risk=risk))
        proposals=[]
        for symbol in symbols:
            decision=evaluators[symbol].decision(definition,ended)
            proposal=life.proposal(symbol,decision)
            if not risk['allowed']:
                allocations=life.available_exit_allocations(symbol)
                proposal=dict(action='exit' if allocations else 'cancel_entries',reason=risk['reason'],allocations=allocations,
                    cancel_entry_orders=[o for o,p in broker.pending.items() if p['symbol']==symbol and p['spec'].side=='buy'])
            record=dict(time=ended,symbol=symbol,decision=decision,proposal=proposal,status='observed')
            journal.append(record);proposals.append((symbol,proposal,record))
        # Exits and confirmed cancellations precede new reservations across the
        # whole portfolio. Symbol ordering is an explicit allocation policy.
        proposals.sort(key=lambda item:(item[1]['action'] in ('enter','add'),item[0]))
        for symbol,proposal,record in proposals:
            for identifier in proposal.get('cancel_entry_orders',[]):
                if identifier in broker.pending:broker.cancel(identifier,ended,proposal['reason'])
            if index==len(times)-1:
                record['status']='sample_end_no_next_open';continue
            action=proposal['action'];bar=group[symbol];f=filters[symbol]
            if action not in ('exit','enter','add'):continue
            # Priority/idempotency keys may use only information known at this
            # decision. A full-run hash includes future bars and would change
            # simultaneous fill priority when an unrelated later bar changes.
            order_id=f'order_{symbol}_{ended}_{action}_{strategy_hash[:16]}'
            try:
                if action=='exit':
                    allocations=proposal['allocations'];quantity=sum((Decimal(v) for v in allocations.values()),Decimal(0))
                    reference=(bar.close/f['tick_size']).to_integral_value(rounding=ROUND_FLOOR)*f['tick_size']
                    spec=EntryOrder('sell','market',quantity,ended,definition.timeframe,1)
                    broker.submit(order_id,strategy_hash,symbol,spec,definition.execution.fee_bps_per_side,ended,
                        sell_reference=reference,exit_allocations=allocations,exit_reason=proposal['reason'])
                else:
                    if bar.quote_volume<definition.risk.min_quote_volume:raise LedgerError('Completed primary candle quote volume below strategy minimum')
                    state=ledger.snapshot('backtest',ended)
                    gate=circuit.observe(state,ended)
                    if not gate['allowed']:raise LedgerError(gate['reason'])
                    if definition.execution.order_type=='limit':
                        cap=(bar.close*(1-definition.execution.limit_offset_bps/10000)/f['tick_size']).to_integral_value(rounding=ROUND_FLOOR)*f['tick_size']
                        limit=cap
                    else:
                        cap=(adverse_price(bar.close,'buy',costs,f['tick_size'])*(1+gap/10000)/f['tick_size']).to_integral_value(rounding=ROUND_CEILING)*f['tick_size']
                        limit=None
                    stop=(cap*(1-definition.risk.stop_loss_pct/100)/f['tick_size']).to_integral_value(rounding=ROUND_FLOOR)*f['tick_size']
                    exposure=sum((Decimal(p['market_value']) for p in state['positions']),Decimal(0))+Decimal(state['reserved_quote'])
                    headroom=max(Decimal(0),Decimal(state['equity'])*definition.risk.max_gross_exposure_pct/100-exposure)
                    vol=(volatility or {}).get(symbol,{}).get(ended)
                    sized=size_position(definition,state['equity'],state['available_cash'],headroom,cap,stop,bar.close,f,costs,vol,
                        (atr or {}).get(symbol,{}).get(ended))
                    record['sizing']=sized
                    if sized['status']!='sized':raise LedgerError(sized['reason'])
                    spec=EntryOrder('buy',definition.execution.order_type,sized['quantity'],ended,definition.timeframe,
                        definition.execution.limit_expiry_bars,limit,cap)
                    broker.submit(order_id,strategy_hash,symbol,spec,definition.execution.fee_bps_per_side,ended)
                record.update(status='submitted',order_id=order_id)
            except LedgerError as error:
                if broker.failed_reason is not None:raise
                record.update(status='rejected',reason=str(error))
    # End-of-sample cancellation releases unused capital; positions stay marked.
    for identifier in list(broker.pending):broker.cancel(identifier,times[-1]+duration,'End of sample; no future execution bars')
    final=ledger.snapshot('backtest',times[-1]+duration)
    audit=ledger.audit('backtest',times[-1]+duration);reconciliation=life.reconcile(final)
    return dict(engine=BACKTEST_ENGINE,run_hash=run_hash,settings=settings,portfolio=final,equity_curve=curve,
        decisions=journal,execution_groups=groups,order_events=broker.records,positions=life.snapshot(),risk_events=circuit.events,
        audit=audit,reconciliation=reconciliation,
        **(dict(risk_budget=dict(policy=policy.dump(),correlation_evidence=correlation_evidence,
            final=ledger.risk_report('backtest',times[-1]+duration))) if policy is not None else {}),
        limitations=['Fixed user-specified universe, not point-in-time exchange membership; selection/survivorship bias remains.',
            'Unlevered spot long only. No funding, shorts, margin or liquidation model.',
            'Capacity and costs are explicit evidence/assumptions; OHLC cannot establish historical queue execution.',
            'Daily loss and drawdown use observed opening/closing equity, not an inferred intrabar equity path.',
            'Market buys use a finite close-derived gap cap. Sample-end positions remain open and marked.',
            'Primary-candle quote volume is the liquidity screening horizon. Allocation ties use ascending symbol.',
            'Correlation, turnover and portfolio/symbol/strategy/cluster budgets apply only when a portfolio_risk policy is supplied; '
            'correlation clusters are a transitive threshold convention, not covariance risk decomposition. No margin or leverage model.'
            if policy is not None else 'This runner does not yet enforce correlation, turnover or a complete production risk policy.'])
