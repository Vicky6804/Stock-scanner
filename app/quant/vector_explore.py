"""Fast vectorized exploration and measured parity with the event engine.

The explorer uses float arrays and a single tight loop per symbol. It is meant for screening
many parameter sets quickly; it is NOT evidence. Every exploratory result must be re-run in
the event engine (Decimal ledger, broker, capacity, lifecycle, risk circuits) before it is
cited. ``parity_report`` measures how closely the fast path reproduces stored engine runs.

Modeled (same as the engine): next-open market entry after a completed-bar entry signal,
next-open exit after an exit signal or after ``max_holding_bars`` completed bars, fixed
percentage stop and target checked intrabar with stop-first ambiguity, gap fills at the open,
cooldown counted from the exit bar, fee per side and adverse slippage plus half the spread per side,
one campaign per symbol.

Not modeled (differences are expected and reported): trailing stops, pyramiding, portfolio
cash/exposure/position limits across symbols, daily trade limits, capacity scaling, exchange
filters/rounding, risk circuits and pending-order state.
"""
import numpy as np

ENGINE='vectorized-explorer/1'


def arrays(bars):
    f=lambda k:np.array([float(b[k]) for b in bars],dtype=float)
    return dict(open_time=np.array([int(b['open_time']) for b in bars],dtype=np.int64),open=f('open'),high=f('high'),low=f('low'),close=f('close'))


def explore(a,entry,exit_,*,stop_pct=None,target_pct=None,max_holding_bars=10**9,cooldown_bars=0,fee_bps=0.0,slippage_bps=0.0,spread_bps=0.0,allow_reentry=True):
    """``entry``/``exit_`` are boolean arrays aligned with bars (signal known at that bar's close)."""
    n=len(a['open']);slip=(slippage_bps+spread_bps/2)/1e4;fee=fee_bps/1e4
    trades=[];i=0;position=None;cooldown_until=-1;pending=None;ever=False
    o,h,l=a['open'],a['high'],a['low']
    for j in range(n):
        if pending=='exit' and position:
            position.update(exit_bar=j,exit_raw=o[j]);trades.append(position);cooldown_until=j+cooldown_bars;position=None
        elif pending=='entry' and position is None:
            position=dict(entry_bar=j,entry_raw=o[j],held=0,reason=None);ever=True
        pending=None
        if position:
            e=position['entry_raw']*(1+slip)  # engine brackets are set from the entry fill price
            stop=e*(1-stop_pct/100) if stop_pct else None;target=e*(1+target_pct/100) if target_pct else None
            hit=None
            stopped=stop is not None and l[j]<=stop;reached=target is not None and h[j]>=target
            # Engine labels: 'stop', 'target', or 'stop_first' when both are touched in one bar (ambiguous OHLC).
            if stopped:hit=('stop_first' if reached else 'stop',min(o[j],stop) if j>position['entry_bar'] else stop)
            elif reached:hit=('target',max(o[j],target) if j>position['entry_bar'] else target)
            if hit:
                position.update(exit_bar=j,exit_raw=hit[1],reason=hit[0],intrabar=True);trades.append(position);position=None;cooldown_until=j+1+cooldown_bars
            else:position['held']+=1
        if j==n-1:break
        if position:
            if exit_[j]:pending='exit';position['reason']='rule_exit'
            elif position['held']>=max_holding_bars:pending='exit';position['reason']='time_exit'
        elif entry[j] and j+1>=cooldown_until and (allow_reentry or not ever):pending='entry'
    out=[];duration=int(a['open_time'][1]-a['open_time'][0]) if n>1 else 0
    for t in trades:
        # Intrabar exits carry the engine's assumed final-millisecond accounting timestamp.
        exit_time=int(a['open_time'][t['exit_bar']])+(duration-1 if t.get('intrabar') else 0)
        buy=t['entry_raw']*(1+slip);sell=t['exit_raw']*(1-slip)
        out.append(dict(entry_time=int(a['open_time'][t['entry_bar']]),exit_time=exit_time,exit_reason=t['reason'],
            gross_return_pct=100*(sell/buy-1),net_return_pct=100*(sell*(1-fee)/(buy*(1+fee))-1),bars=t['exit_bar']-t['entry_bar']))
    open_position=None if position is None else int(a['open_time'][position['entry_bar']])
    rets=np.array([t['net_return_pct'] for t in out]) if out else np.array([])
    return dict(engine=ENGINE,trades=out,open_entry_time=open_position,
        summary=dict(trades=len(out),compounded_net_return_pct=float(100*(np.prod(1+rets/100)-1)) if len(rets) else 0.0,
            win_rate_pct=float(100*np.mean(rets>0)) if len(rets) else None))


def signals_from_decisions(decisions,symbol,times):
    """Map stored engine decisions (rule evidence only) to boolean arrays by bar."""
    by_time={d['time']:d['decision'] for d in decisions if d['symbol']==symbol}
    entry=np.array([by_time.get(t,{}).get('entry_passed') is True for t in times]);exit_=np.array([by_time.get(t,{}).get('exit_passed') is True for t in times])
    return entry,exit_


def parity_report(result):
    """Compare the explorer with a stored event-engine result on the same bars and rule evidence."""
    s=result['settings'];d=s['definition'];risk=d['risk'];ex=d['execution']
    unsupported=[k for k,v in dict(trailing_stop=risk.get('trailing_stop_pct'),pyramiding=d.get('pyramiding_additions')).items() if v]
    symbols=[];matched=0;engine_total=0;fast_total=0;mismatches=[];diffs=[]
    for symbol,bars in s['bars'].items():
        a=arrays(bars);ends=[int(b['end_time']) for b in bars]
        entry,exit_=signals_from_decisions(result['decisions'],symbol,ends)
        fast=explore(a,entry,exit_,stop_pct=float(risk['stop_loss_pct']) if risk.get('stop_loss_pct') else None,
            target_pct=float(risk['take_profit_pct']) if risk.get('take_profit_pct') else None,max_holding_bars=risk['max_holding_bars'],
            cooldown_bars=d.get('cooldown_bars',0),fee_bps=float(ex['fee_bps_per_side']),slippage_bps=float(s['costs']['slippage_bps']),spread_bps=float(s['costs']['spread_bps']),
            allow_reentry=d.get('allow_reentry',True))
        engine=[c for c in result['positions']['closed'] if c['symbol']==symbol]
        keyed={(t['entry_time'],t['exit_time'],t['exit_reason']):t for t in fast['trades']}
        for c in engine:
            fills=c['fills'];buy=[f for f in fills if f['side']=='buy'];sell=[f for f in fills if f['side']=='sell']
            k=(c['entry_time'],c['exit_time'],c['exit_reason'])
            if k in keyed and buy and sell:
                matched+=1;cost=sum(float(f['gross_quote'])+float(f['fee_quote']) for f in buy);proceeds=sum(float(f['gross_quote'])-float(f['fee_quote']) for f in sell)
                diffs.append(abs(100*(proceeds/cost-1)-keyed[k]['net_return_pct']))
            else:mismatches.append(dict(symbol=symbol,engine=k))
        engine_keys={(c['entry_time'],c['exit_time'],c['exit_reason']) for c in engine}
        mismatches+=[dict(symbol=symbol,fast=k) for k in keyed if k not in engine_keys]
        engine_total+=len(engine);fast_total+=len(fast['trades']);symbols.append(symbol)
    return dict(engine=ENGINE,run_hash=result['run_hash'],symbols=symbols,unsupported_features=unsupported,engine_campaigns=engine_total,
        fast_trades=fast_total,matched=matched,match_rate=matched/engine_total if engine_total else None,
        max_net_return_difference_pp=max(diffs) if diffs else None,mismatches=mismatches[:50],
        note='Mismatches are expected where the engine applies portfolio cash, position limits, capacity, filters or risk circuits.')


from fastapi import HTTPException
from app.quant.api import quant_router


@quant_router.get('/backtests/{run_hash}/parity')
def backtest_parity(run_hash:str):
    """Fast-path parity diagnostics for one stored event-engine run."""
    import json
    from contextlib import closing
    from app.quant.backtest_api import results_db
    with closing(results_db()) as db:row=db.execute('SELECT result FROM quant_backtests WHERE run_hash=?',(run_hash,)).fetchone()
    if row is None:raise HTTPException(404,'Backtest not found')
    return parity_report(json.loads(row[0]))
