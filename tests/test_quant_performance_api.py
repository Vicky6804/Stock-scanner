from copy import deepcopy
from unittest.mock import patch
import unittest

from app.quant import performance_api
from app.quant.strategy_registry import save_version,SaveVersion
import test_quant_backtest_api as fixtures
from test_quant_execution_model import T,D,candle


class PerformanceApiTests(unittest.TestCase):
    setUp=fixtures.BacktestApiTests.setUp
    tearDown=fixtures.BacktestApiTests.tearDown
    dataset=fixtures.BacktestApiTests.dataset
    create=fixtures.BacktestApiTests.create

    def test_report_uses_stored_data_and_matches_independent_equity_and_fee_values(self):
        result=self.create();url='/api/quant/backtests/'+result['run_hash']+'/performance'
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Analytics must not call a provider')):
            response=self.client.get(url)
        self.assertEqual(response.status_code,200,response.text);report=response.json()
        self.assertEqual(report['summary']['net_profit_quote'],'-0.99')
        self.assertEqual(report['execution']['fees_quote'],'0.99')
        self.assertEqual(report['summary']['total_return_pct'],'-0.0099')
        self.assertIsNone(report['summary']['sharpe']['value'])
        self.assertEqual(report['dataset_hashes'],result['dataset_hashes'])
        self.assertEqual(report['data_sources']['ABCUSDT']['1m']['source'],'synthetic deterministic API fixture')
        self.assertEqual(self.client.get(url).json()['analytics_hash'],report['analytics_hash'])
        changed=self.client.get(url,params={'risk_free_pct':'5'}).json()
        self.assertNotEqual(changed['analytics_hash'],report['analytics_hash'])

    def test_unknown_benchmark_missing_run_and_invalid_target_are_explicit(self):
        result=self.create();url='/api/quant/backtests/'+result['run_hash']+'/performance'
        self.assertEqual(self.client.get(url,params={'benchmark':'NOTSTORED'}).status_code,422)
        self.assertEqual(self.client.get(url,params={'risk_free_pct':'101'}).status_code,422)
        self.assertEqual(self.client.get('/api/quant/backtests/missing/performance').status_code,404)

    def test_controlled_comparison_distinguishes_same_and_different_market_samples(self):
        first=self.create();save_version(SaveVersion(strategy_id='clone',definition=self.saved['definition']))
        second=self.client.post('/api/quant/strategies/clone/versions/1/backtests',json=self.request).json()
        compare=self.client.post('/api/quant/performance/compare',json={'run_hashes':[first['run_hash'],second['run_hash']]})
        self.assertEqual(compare.status_code,200,compare.text)
        self.assertTrue(compare.json()['same_market_sample'])
        self.bars[-1]=candle(T+3*D,high='102',low='99',close='101').model_dump(mode='json')
        revised=self.create()
        compare=self.client.post('/api/quant/performance/compare',json={'run_hashes':[first['run_hash'],revised['run_hash']]})
        self.assertFalse(compare.json()['same_market_sample'])
        duplicate=self.client.post('/api/quant/performance/compare',json={'run_hashes':[first['run_hash']]*2})
        self.assertEqual(duplicate.status_code,422)

    def test_corrupt_source_is_not_reported_as_verified_performance(self):
        result=self.create();corrupted=deepcopy(result);corrupted['portfolio']['fees_quote']='0'
        with patch('app.quant.performance_api.get_backtest',return_value=corrupted):
            response=self.client.get('/api/quant/backtests/'+result['run_hash']+'/performance')
        self.assertEqual(response.status_code,422)
        self.assertIn('cash/fees',response.text)

    def test_busy_slot_is_reported_without_claiming_computation(self):
        result=self.create()
        with patch('app.quant.performance_api._slots') as slots:
            slots.acquire.return_value=False
            response=self.client.get('/api/quant/backtests/'+result['run_hash']+'/performance')
            self.assertEqual(response.status_code,429);slots.release.assert_not_called()
