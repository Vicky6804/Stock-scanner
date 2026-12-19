"""Original baseline returns grouped by a regime known at each bar open."""
from bisect import bisect_right
from decimal import Decimal

from app.quant.market_data import Candle,INTERVAL_MS
from app.quant.performance import number
from app.quant.portfolio_ledger import LedgerError,decimal_math,text,EPS,timestamp
from app.quant.regime import LABELS,add_regimes
from app.quant.research_features import research_features
from app.quant.volume import add_volume


@decimal_math
def contextual_regime_returns(points,observations,interval,axis,reference_symbol):
    if axis not in LABELS or interval not in INTERVAL_MS or len(points)<2:raise LedgerError('Invalid baseline regime context')
    duration=INTERVAL_MS[interval];times=[r['end_time'] for r in observations]
    if times!=sorted(set(times)):raise LedgerError('Regime context observations must be ordered and unique')
    values=[number(p['equity']) for p in points]
    for point in points:timestamp(point['time'])
    if any(v<=0 for v in values) or any(b['time']-a['time']!=duration for a,b in zip(points,points[1:])):
        raise LedgerError('Baseline regime accounting requires positive contiguous native equity')
    groups={state:dict(state=state,label=label,periods=[]) for state,label in LABELS[axis].items()}
    groups[None]=dict(state=None,label='unavailable at bar open',periods=[]);periods=[];peak=values[0]
    for index,(before,after) in enumerate(zip(points,points[1:])):
        opened=before['time'];ended=after['time'];position=bisect_right(times,opened)-1;observation=observations[position] if position>=0 else None
        state=observation.get('regime_'+axis) if observation is not None and opened-observation['end_time']<duration else None
        if state not in LABELS[axis]:state=None
        start,end=values[index],values[index+1];peak=max(peak,end)
        period=dict(start=opened,end=ended,state=state,state_observation_end=observation['end_time'] if state is not None else None,
            pnl_quote=text(end-start),native_return_pct=text(100*(end/start-1)),global_close_drawdown_pct=text(100*((peak-end)/peak)))
        periods.append(period);groups[state]['periods'].append(period)
    output=[]
    for group in groups.values():
        rows=group.pop('periods');count=len(rows)
        output.append(dict(**group,native_periods=count,pnl_quote=text(sum((number(r['pnl_quote']) for r in rows),Decimal(0))) if count else None,
            mean_native_return_pct=text(sum((number(r['native_return_pct']) for r in rows),Decimal(0))/count) if count else None,
            worst_native_return_pct=text(min(number(r['native_return_pct']) for r in rows)) if count else None,
            largest_global_close_drawdown_pct=text(max(number(r['global_close_drawdown_pct']) for r in rows)) if count else None,
            at_least_30_native_observations=count>=30))
    total=sum((number(g['pnl_quote']) for g in output if g['pnl_quote'] is not None),Decimal(0));source=values[-1]-values[0];residual=total-source
    if abs(residual)>EPS:raise LedgerError('Baseline regime PnL groups do not reconcile to original portfolio PnL')
    return dict(axis=axis,reference_symbol=reference_symbol,groups=output,periods=periods,
        known_periods=sum(p['state'] is not None for p in periods),unknown_periods=sum(p['state'] is None for p in periods),
        reconciliation=dict(source_net_pnl_quote=text(source),grouped_net_pnl_quote=text(total),residual_quote=text(residual),
            tolerance_quote=text(EPS),native_periods=len(periods),reconciled=True),
        assignment='Latest confirmed reference-symbol regime at or before each native bar open; current/future closing regimes never label that return',
        interpretation='Original unchanged portfolio performance in a reference-symbol context, not causal regime attribution or a global market classification',
        limitations=['Unknown/stale states remain an explicit group. An unobserved state has unavailable statistics, not zero performance.',
            'Grouped PnL sums reconcile to the original account. Noncontiguous state returns are not compounded into an investable regime equity curve.',
            'Largest global drawdown retains the full baseline peak history; it is not a separately reset regime drawdown.',
            'State means are descriptive native returns with visible counts, not independent observations, significance or future return probabilities.'])


def baseline_regime_diagnostics(result,datasets,definition,axis):
    reference=sorted(definition.symbols)[0];frame=definition.timeframe
    candles=[Candle.model_validate(b) for b in datasets[reference][frame]['bars']]
    rows=research_features(candles,frame,definition.parameters)
    add_volume(candles,rows,frame,definition.parameters);add_regimes(candles,rows,definition.parameters)
    return contextual_regime_returns(result['performance']['equity_curve'],rows,frame,axis,reference)
