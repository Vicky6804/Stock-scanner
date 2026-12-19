from pathlib import Path
from decimal import Decimal
import tempfile
import unittest

from app.quant.backtest_runner import run_backtest
from app.quant.risk_circuit import SpotLossCircuit
from app.quant.execution_model import TradingCosts
from app.quant.portfolio_ledger import LedgerError
from app.quant.strategy_rules import RuleEvaluator,Predicate,StrategyRisk,ExecutionSettings,PositionSizing
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D,F,FREE,candle,budget


class BacktestRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'run.sqlite3'
        self.model=definition(cooldown_bars=0,execution=ExecutionSettings(slippage_bps_per_side=0),
            risk=StrategyRisk(min_quote_volume=0),sizing=PositionSizing(value='1000'))
        self.bars=[candle(T+i*D,opening='100',high='101',low='99',close='100') for i in range(4)]

    def tearDown(self):self.temp.cleanup()

    def run_case(self,model=None,bars=None,capacities=None,path=None):
        model=model or self.model;bars=bars or {'ABCUSDT':self.bars}
        evaluators={s:RuleEvaluator({'1m':[dict(end_time=b.end_time,close=float(b.close)) for b in series]},model.blocks) for s,series in bars.items()}
        capacities=capacities or {b.open_time:{s:budget(asof=b.open_time-1) for s in bars} for b in next(iter(bars.values()))}
        return run_backtest(path or self.path,model,'a'*64,bars,evaluators,{s:F for s in bars},FREE,capacities)

    def test_saved_rules_size_next_open_and_keep_open_position_marked(self):
        result=self.run_case()
        fills=[r for g in result['execution_groups'] for r in g['records'] if r['status']=='fill']
        self.assertEqual(len(fills),1)
        self.assertEqual(fills[0]['time'],T+D)
        self.assertEqual(fills[0]['receipt']['quantity'],'9.9')
        self.assertEqual(result['portfolio']['cash'],'9009.01')
        self.assertEqual(result['portfolio']['equity'],'9999.01')
        self.assertEqual(result['portfolio']['unrealized_pnl'],'-0.99')
        self.assertEqual(result['reconciliation']['status'],'positions_reconciled')
        replay=self.run_case(path=Path(self.temp.name)/'replay.sqlite3')
        self.assertEqual(result,replay)
        with self.assertRaises(LedgerError):self.run_case()

    def test_completed_exit_rule_fills_following_open(self):
        model=self.model.model_copy(update={'exit':Predicate(timeframe='1m',field='close',value=100,operator='gt'),'allow_reentry':False})
        self.bars[1]=candle(T+D,opening='100',high='102',low='99',close='101')
        self.bars[2]=candle(T+2*D,opening='102',high='103',low='101',close='102')
        result=self.run_case(model=model)
        self.assertEqual(result['positions']['closed'][0]['realized_pnl'],'17.8002')
        self.assertEqual(result['portfolio']['cash'],'10017.8002')
        self.assertFalse(result['portfolio']['positions'])
        self.assertEqual(result['positions']['closed'][0]['exit_time'],T+2*D)

    def test_missing_panel_rejected_before_execution(self):
        model=self.model.model_copy(update={'symbols':['ABCUSDT','XYZUSDT']})
        with self.assertRaisesRegex(LedgerError,'coverage differs'):
            self.run_case(model=model,bars={'ABCUSDT':self.bars,'XYZUSDT':self.bars[:-1]})
        self.assertFalse(self.path.exists())

    def test_gap_cap_rejects_unfunded_open_without_same_close_fill(self):
        self.bars[1]=candle(T+D,opening='110',high='111',low='109',close='110')
        result=self.run_case()
        group=result['execution_groups'][1]
        self.assertFalse([r for r in group['records'] if r['status']=='fill'])
        self.assertEqual(group['portfolio']['cash'],'10000')
        self.assertTrue(any(r['status']=='cancelled' for r in group['records']))

    def test_current_bar_high_and_volume_do_not_increase_opening_capacity(self):
        capacities={b.open_time:{'ABCUSDT':budget(buy='0.5',asof=b.open_time-1)} for b in self.bars}
        result=self.run_case(capacities=capacities)
        self.assertEqual(result['portfolio']['positions'][0]['quantity'],'0.5')
        self.assertEqual(result['portfolio']['fees_quote'],'0.05')

    def test_actual_loss_latches_daily_circuit_and_blocks_reentry(self):
        model=self.model.model_copy(update={'risk':StrategyRisk(min_quote_volume=0,max_daily_loss_pct='0.01')})
        self.bars[1]=candle(T+D,opening='100',high='101',low='97',close='100')
        result=self.run_case(model=model)
        self.assertEqual(result['portfolio']['cash'],'9978.2398')
        self.assertEqual(len(result['positions']['closed']),1)
        self.assertEqual([e['circuit'] for e in result['risk_events']],['daily_halt'])
        self.assertEqual(len([e for e in result['order_events'] if e['status']=='fill']),2)

    def test_projected_entry_costs_rechecked_before_financial_fill(self):
        model=self.model.model_copy(update={'risk':StrategyRisk(min_quote_volume=0,max_daily_loss_pct='0.001')})
        result=self.run_case(model=model)
        self.assertEqual(result['portfolio']['cash'],'10000')
        self.assertFalse(result['positions']['positions'])
        self.assertTrue(any('Entry would breach' in e.get('reason','') for e in result['order_events']))
        self.assertFalse(result['risk_events'])

    def test_simultaneous_symbols_share_reserved_capital(self):
        model=self.model.model_copy(update={'symbols':['XYZUSDT','ABCUSDT']})
        bars={'ABCUSDT':self.bars,'XYZUSDT':self.bars}
        evaluators={s:RuleEvaluator({'1m':[dict(end_time=b.end_time,close=100) for b in series]}) for s,series in bars.items()}
        capacities={b.open_time:{s:budget(asof=b.open_time-1) for s in bars} for b in self.bars}
        result=run_backtest(self.path,model,'a'*64,bars,evaluators,{s:dict(F,min_notional='50') for s in bars},FREE,capacities,initial_cash='1000')
        opening=result['execution_groups'][1]
        self.assertEqual([p['symbol'] for p in opening['portfolio']['positions']],['ABCUSDT'])
        self.assertEqual(opening['portfolio']['cash'],'20.021')
        self.assertTrue(any(d['symbol']=='XYZUSDT' and d['status']=='rejected' for d in result['decisions'] if d['time']==T+D))
        self.assertGreaterEqual(Decimal(result['portfolio']['available_cash']),0)

    def test_sample_end_releases_unfilled_limit_without_liquidating(self):
        model=self.model.model_copy(update={'execution':ExecutionSettings(order_type='limit',limit_offset_bps='1000',limit_expiry_bars=10,slippage_bps_per_side=0)})
        result=self.run_case(model=model)
        self.assertEqual(result['portfolio']['cash'],'10000')
        self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.assertEqual(result['order_events'][-1]['reason'],'End of sample; no future execution bars')
        self.assertFalse([e for e in result['order_events'] if e['status']=='fill'])

    def test_later_candle_changes_do_not_change_earlier_equity(self):
        first=self.run_case()
        self.bars[-1]=candle(T+3*D,opening='100',high='103',low='99',close='102')
        second=self.run_case(path=Path(self.temp.name)/'changed.sqlite3')
        self.assertEqual(first['equity_curve'][:-1],second['equity_curve'][:-1])
        self.assertEqual(first['order_events'],second['order_events'])
        self.assertNotEqual(first['run_hash'],second['run_hash'])

    def test_future_data_cannot_change_simultaneous_fill_priority(self):
        model=self.model.model_copy(update={'symbols':['XYZUSDT','ABCUSDT'],
            'risk':StrategyRisk(min_quote_volume=0,max_daily_loss_pct='0.015')})
        bars={'ABCUSDT':list(self.bars),'XYZUSDT':list(self.bars)}
        first=self.run_case(model=model,bars=bars)
        self.assertEqual([p['symbol'] for p in first['execution_groups'][1]['portfolio']['positions']],['ABCUSDT'])
        bars['XYZUSDT'][-1]=candle(T+3*D,opening='100',high='103',low='99',close='102')
        second=self.run_case(model=model,bars=bars,path=Path(self.temp.name)/'future.sqlite3')
        for original,changed in zip(first['execution_groups'][:-1],second['execution_groups'][:-1]):
            self.assertEqual(original,changed)


class LossCircuitTests(unittest.TestCase):
    def snapshot(self,equity,stale=False):
        return dict(equity=equity,missing_marks=[],stale_marks=['ABCUSDT'] if stale else [])

    def test_daily_latch_resets_at_utc_boundary_drawdown_does_not(self):
        circuit=SpotLossCircuit('5','20')
        self.assertTrue(circuit.observe(self.snapshot('10000'),T)['allowed'])
        self.assertFalse(circuit.observe(self.snapshot('9500'),T+1)['allowed'])
        self.assertFalse(circuit.observe(self.snapshot('10000'),T+2)['allowed'])
        self.assertTrue(circuit.observe(self.snapshot('10000'),T+86400000)['allowed'])
        self.assertFalse(circuit.observe(self.snapshot('8000'),T+86400001)['allowed'])
        self.assertFalse(circuit.observe(self.snapshot('10000'),T+2*86400000)['allowed'])
        self.assertEqual(len(circuit.events),3)

    def test_projected_fees_can_reject_without_latching_actual_equity(self):
        circuit=SpotLossCircuit('0.1','20');snapshot=self.snapshot('10000')
        gate=circuit.authorize_entry(snapshot,T,'100','100','100','10')
        self.assertFalse(gate['allowed']);self.assertEqual(gate['projected_equity'],'9990')
        self.assertTrue(circuit.observe(snapshot,T)['allowed'])
        self.assertFalse(circuit.events)

    def test_missing_marks_and_time_reversal_fail_closed(self):
        circuit=SpotLossCircuit('5','20')
        self.assertFalse(circuit.observe(self.snapshot('10000',True),T)['allowed'])
        with self.assertRaises(LedgerError):circuit.observe(self.snapshot('10000'),T-1)

    def test_decimal_snapshot_precision_is_not_rejected_as_external_input(self):
        circuit=SpotLossCircuit('5','20')
        self.assertTrue(circuit.observe(self.snapshot('10000.12345678901234567890123456789'),T)['allowed'])
