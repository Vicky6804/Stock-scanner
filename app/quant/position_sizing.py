"""Decimal sizing hypotheses; allocation is not an execution/risk guarantee."""
from decimal import Decimal,ROUND_FLOOR

from app.quant.execution_model import adverse_price
from app.quant.portfolio_ledger import amount,precision,text,decimal_math,LedgerError


@decimal_math
def size_position(definition,equity,available_cash,gross_available,entry_cap,stop,mark,filters,costs,annualized_vol_pct=None,atr=None):
    equity=amount(equity,True);cash=amount(available_cash);gross=amount(gross_available)
    cap,stop,mark=amount(entry_cap,True),amount(stop,True),amount(mark,True);f=precision(filters)
    if definition.product not in ('spot','nse') or definition.direction!='long':raise LedgerError('This sizing implementation currently requires unlevered spot or NSE cash long')
    if cap%f['tick_size'] or stop%f['tick_size'] or stop>=cap:raise LedgerError('Stop and entry cap must be valid ordered exchange prices')
    if costs.slippage_bps!=definition.execution.slippage_bps_per_side:raise LedgerError('Sizing and execution slippage assumptions must agree')
    fee=definition.execution.fee_bps_per_side/10000
    stop_fill=adverse_price(stop,'sell',costs,f['tick_size'])
    unit_risk=cap*(1+fee)-stop_fill*(1-fee)
    if unit_risk<=0:raise LedgerError('Positive modeled loss distance is required')
    sizing=definition.sizing;risk_budget=None
    if sizing.method=='fixed_quote':notional=sizing.value
    elif sizing.method=='equity_percent':notional=equity*sizing.value/100
    elif sizing.method=='risk_percent':
        risk_budget=equity*sizing.value/100;notional=risk_budget/unit_risk*cap
    elif sizing.method=='atr_risk':
        # Risk budget over an ATR-scaled adverse distance plus round-trip fees at the cap.
        if atr is None:raise LedgerError('ATR sizing requires a causal ATR measurement at the decision time')
        distance=sizing.atr_multiple*amount(atr,True)
        risk_budget=equity*sizing.value/100;notional=risk_budget/(distance+cap*fee*2)*cap
    else:
        if annualized_vol_pct is None:raise LedgerError('Volatility-target sizing requires a causal annualized volatility measurement')
        vol=amount(annualized_vol_pct,True);notional=equity*sizing.value/vol
    # Gross headroom is expressed before the new fill. Allow for this order's
    # fees and cap-versus-current-mark loss instead of sizing to a pre-fee cap.
    fraction=definition.risk.max_gross_exposure_pct/100
    gross=min(gross,equity*fraction)
    gross_cost_factor=1+fraction*(fee+max(Decimal(0),1-mark/cap))
    notional=min(notional,sizing.max_quote,cash/(1+fee),gross/gross_cost_factor)
    raw_quantity=notional/cap
    if raw_quantity>Decimal('1e18'):raise LedgerError('Sizing result exceeds the supported quantity range')
    quantity=(raw_quantity/f['step_size']).to_integral_value(rounding=ROUND_FLOOR)*f['step_size'];notional=quantity*cap
    valid=quantity>=f['min_quantity'] and quantity>0 and notional>=f['min_notional']
    return dict(status='sized' if valid else 'rejected',reason=None if valid else 'Available budgets cannot support exchange minimums',
        method=sizing.method,quantity=text(quantity),entry_cap=text(cap),modeled_stop_fill=text(stop_fill),
        notional_quote=text(notional),reserved_quote=text(notional*(1+fee)),modeled_loss_quote=text(quantity*unit_risk),
        risk_budget_quote=text(risk_budget) if risk_budget is not None else None,
        limitation='Stop gaps may exceed modeled loss; portfolio limits and liquidity must be rechecked at order admission and fill.')
