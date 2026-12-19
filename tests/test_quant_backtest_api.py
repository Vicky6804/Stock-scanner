from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.quant.api import quant_router
from app.quant import backtest_api as api
from app.quant.strategy_registry import save_version,SaveVersion
from app.quant.strategy_rules import StrategyRisk,ExecutionSettings,PositionSizing
from app.quant.market_data import encoded
from app.quant.portfolio_ledger import digest
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D,F,candle


class BacktestApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'research.sqlite3'
        service=SimpleNamespace(store=SimpleNamespace(connect=lambda:sqlite3.connect(self.path,timeout=10)))
        self.patches=[patch('app.quant.strategy_registry.service',return_value=service),patch('app.quant.backtest_api.service',return_value=service)]
        for p in self.patches:p.start()
        model=definition(risk=StrategyRisk(min_quote_volume=0),execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='1000'))
        self.saved=save_version(SaveVersion(strategy_id='test',definition=model))
        app=FastAPI();app.include_router(quant_router);self.client=TestClient(app)
        self.bars=[candle(T+i*D,high='101',low='99',close='100').model_dump(mode='json') for i in range(4)]
        self.request=dict(dataset=dict(product='spot',symbol='ABCUSDT',interval='1m',start=T,end=T+4*D,limit=4),
            spread_bps='0',assumption_source='Explicit synthetic capacity and exchange-filter assumptions',
            instruments={'ABCUSDT':dict(**F,buy_capacity_base='10',sell_capacity_base='10')})
        self.collector=patch('app.quant.backtest_api.candles',side_effect=self.dataset);self.mock=self.collector.start()

    def tearDown(self):
        self.collector.stop();self.client.close()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def dataset(self,query):
        return dict(bars=self.bars,start=T,end=T+4*D,dataset_hash=digest(self.bars),product='spot',symbol=query.symbol,interval='1m',
            source='synthetic deterministic API fixture',quality=dict(missing_count=0),status='available')

    def create(self):
        response=self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_http_run_persists_immutable_exact_evidence_and_offline_replay(self):
        result=self.create();run=result['run_hash']
        self.assertEqual(result['portfolio']['equity'],'9999.01')
        self.assertEqual(len(result['decisions']),4)
        self.assertEqual(self.client.get('/api/quant/backtests/'+run).json(),result)
        self.assertEqual(self.client.get('/api/quant/backtests').json()['backtests'][0]['run_hash'],run)
        self.assertEqual(self.create(),result)
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Replay must not call the provider')):
            replay=self.client.post('/api/quant/backtests/'+run+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(replay.json()['status'],'verified')
        with closing(api.results_db()) as db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute('UPDATE quant_backtests SET created=0')
            with self.assertRaises(sqlite3.IntegrityError):db.execute('DELETE FROM quant_backtests')

    def test_revised_dataset_creates_new_experiment(self):
        first=self.create();self.bars[-1]=candle(T+3*D,high='102',low='99',close='101').model_dump(mode='json')
        second=self.create()
        self.assertNotEqual(first['run_hash'],second['run_hash'])
        self.assertEqual(len(self.client.get('/api/quant/backtests').json()['backtests']),2)

    def test_identical_cloned_definition_retains_requested_strategy_attribution(self):
        first=self.create()
        save_version(SaveVersion(strategy_id='clone',definition=self.saved['definition']))
        response=self.client.post('/api/quant/strategies/clone/versions/1/backtests',json=self.request)
        self.assertEqual(response.status_code,200,response.text);second=response.json()
        self.assertEqual(second['strategy_id'],'clone')
        self.assertEqual(first['settings']['strategy_hash'],second['settings']['strategy_hash'])
        self.assertNotEqual(first['run_hash'],second['run_hash'])
        self.assertEqual(self.client.post('/api/quant/backtests/'+second['run_hash']+'/replay').status_code,200)

    def test_missing_execution_path_is_rejected_and_not_recorded_as_success(self):
        del self.bars[1]
        response=self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request)
        self.assertEqual(response.status_code,422)
        self.assertIn('contiguous',response.text)
        self.assertFalse(self.client.get('/api/quant/backtests').json()['backtests'])

    def test_contract_rejects_wrong_universe_and_unbounded_request(self):
        self.request['instruments']['XYZUSDT']=self.request['instruments']['ABCUSDT']
        self.assertEqual(self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request).status_code,422)
        self.assertFalse(self.mock.called)
        del self.request['instruments']['XYZUSDT'];self.request['dataset']['limit']=1001
        self.assertEqual(self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request).status_code,422)

    def test_feature_version_change_prevents_false_replay_success(self):
        run=self.create()['run_hash']
        with patch('app.quant.backtest_api.feature_identity',return_value=dict(feature_engine='changed')):
            response=self.client.post('/api/quant/backtests/'+run+'/replay')
        self.assertEqual(response.status_code,409)

    def test_busy_research_slot_returns_explicit_capacity_error(self):
        with patch('app.quant.backtest_api._slots') as slots:
            slots.acquire.return_value=False
            self.assertEqual(self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request).status_code,429)
            slots.release.assert_not_called()
        self.assertFalse(self.mock.called)
