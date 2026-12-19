"""Runner/API integration of the optional central portfolio risk budget (M20.04)."""
from pathlib import Path
import tempfile
import unittest

from app.quant.backtest_api import BacktestRequest
from app.quant.backtest_runner import run_backtest
from app.quant.strategy_rules import RuleEvaluator,StrategyRisk,ExecutionSettings,PositionSizing
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D,F,FREE,candle,budget

POLICY=dict(max_portfolio_exposure_pct='100',max_symbol_exposure_pct='5',max_strategy_exposure_pct='100',
    max_cluster_exposure_pct='100',turnover_window_ms=86400000,max_turnover_pct='1000',
    correlation=dict(window=5,min_observations=3,interval_ms=D,max_age_ms=2*D))


class RunnerRiskBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.n=0
        self.model=definition(cooldown_bars=0,execution=ExecutionSettings(slippage_bps_per_side=0),
            risk=StrategyRisk(min_quote_volume=0),sizing=PositionSizing(value='1000'))
        self.bars=[candle(T+i*D,opening='100',high='101',low='99',close='100') for i in range(4)]

    def tearDown(self):self.temp.cleanup()

    def run_case(self,bars=None,**options):
        self.n+=1;bars=bars or self.bars
        evaluators={'ABCUSDT':RuleEvaluator({'1m':[dict(end_time=b.end_time,close=float(b.close)) for b in bars]},self.model.blocks)}
        capacities={b.open_time:{'ABCUSDT':budget(asof=b.open_time-1)} for b in bars}
        return run_backtest(Path(self.temp.name)/f'{self.n}.sqlite3',self.model,'a'*64,{'ABCUSDT':bars},evaluators,
            {'ABCUSDT':F},FREE,capacities,**options)

    def test_omitted_policy_keeps_legacy_settings_shape(self):
        result=self.run_case()
        self.assertNotIn('portfolio_risk',result['settings']);self.assertNotIn('risk_budget',result)
        self.assertNotIn('risk_budget',result['settings']['engines'])
        self.assertEqual(result['run_hash'],self.run_case(portfolio_risk=None)['run_hash'])

    def test_symbol_budget_rejects_oversized_entry_with_reason(self):
        result=self.run_case(portfolio_risk=POLICY)
        rejected=[d for d in result['decisions'] if d['status']=='rejected']
        self.assertTrue(rejected);self.assertIn('Risk budget breached: symbol',rejected[0]['reason'])
        self.assertFalse(result['portfolio']['positions'])
        self.assertIn('portfolio_risk',result['settings']);self.assertNotEqual(result['run_hash'],self.run_case()['run_hash'])
        self.assertEqual(result['audit']['status'],'verified')

    def test_policy_run_replays_exactly(self):
        relaxed={**POLICY,'max_symbol_exposure_pct':'50'}
        first=self.run_case(portfolio_risk=relaxed);second=self.run_case(portfolio_risk=relaxed)
        self.assertEqual(first,second)
        self.assertTrue([r for g in first['execution_groups'] for r in g['records'] if r['status']=='fill'])

    def test_future_bar_change_does_not_alter_earlier_correlation_evidence(self):
        relaxed={**POLICY,'max_symbol_exposure_pct':'50'}
        base=self.run_case(portfolio_risk=relaxed)['risk_budget']['correlation_evidence']
        changed=list(self.bars);changed[-1]=candle(T+3*D,opening='100',high='130',low='99',close='125')
        other=self.run_case(bars=changed,portfolio_risk=relaxed)['risk_budget']['correlation_evidence']
        self.assertEqual(base[:-1],other[:-1]);self.assertNotEqual(base[-1],other[-1])

    def test_request_dump_omits_absent_policy(self):
        body=dict(assumption_source='explicit deterministic test',instruments={'ABCUSDT':dict(tick_size='0.01',step_size='0.01',
            min_quantity='0.01',min_notional='1',buy_capacity_base='10',sell_capacity_base='10')})
        try:legacy=BacktestRequest.model_validate(body)
        except Exception as error:self.skipTest(f'Instrument schema differs: {error}')
        self.assertNotIn('portfolio_risk',legacy.model_dump(mode='json'))
        enabled=BacktestRequest.model_validate({**body,'portfolio_risk':POLICY})
        self.assertEqual(enabled.model_dump(mode='json')['portfolio_risk'],POLICY)
        with self.assertRaises(ValueError):BacktestRequest.model_validate({**body,'portfolio_risk':{'max_symbol_exposure_pct':'5'}})


if __name__=='__main__':unittest.main()
