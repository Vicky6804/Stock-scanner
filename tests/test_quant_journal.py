from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.quant.api import quant_router
from app.quant import journal  # noqa: F401  (registers routes)
from app.quant.strategy_registry import save_version,SaveVersion
from app.quant.strategy_rules import StrategyRisk,ExecutionSettings,PositionSizing
from app.quant.portfolio_ledger import digest
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D,F,candle


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'research.sqlite3'
        service=SimpleNamespace(store=SimpleNamespace(connect=lambda:sqlite3.connect(self.path,timeout=10)))
        self.patches=[patch('app.quant.strategy_registry.service',return_value=service),patch('app.quant.backtest_api.service',return_value=service),
            patch('app.quant.backtest_api.candles',side_effect=self.dataset)]
        for p in self.patches:p.start()
        model=definition(risk=StrategyRisk(min_quote_volume=0),execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='1000'))
        save_version(SaveVersion(strategy_id='test',definition=model))
        app=FastAPI();app.include_router(quant_router);self.client=TestClient(app)
        self.bars=[candle(T+i*D,high='101',low='99',close='100').model_dump(mode='json') for i in range(4)]
        self.request=dict(dataset=dict(product='spot',symbol='ABCUSDT',interval='1m',start=T,end=T+4*D,limit=4),
            spread_bps='0',assumption_source='Explicit synthetic capacity and exchange-filter assumptions',
            instruments={'ABCUSDT':dict(**F,buy_capacity_base='10',sell_capacity_base='10')})
        self.run=self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request).json()['run_hash']

    def tearDown(self):
        self.client.close()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def dataset(self,query):
        return dict(bars=self.bars,start=T,end=T+4*D,dataset_hash=digest(self.bars),product='spot',symbol=query.symbol,interval='1m',
            source='synthetic',quality=dict(missing_count=0),status='available')

    def test_entries_link_fills_to_decision_reasons(self):
        data=self.client.get(f'/api/quant/journal/backtest/{self.run}').json()
        self.assertEqual(len(data['entries']),1)
        entry=data['entries'][0]
        self.assertEqual(entry['side'],'buy');self.assertEqual(entry['executed_price'],'100')
        self.assertIsNotNone(entry['rule_evidence']);self.assertEqual(entry['sizing']['status'],'sized')

    def test_notes_are_append_only_tagged_and_superseded(self):
        item=self.client.get(f'/api/quant/journal/backtest/{self.run}').json()['entries'][0]['item']
        first=self.client.post('/api/quant/journal/notes',json=dict(target_kind='backtest',target_id=self.run,item=item,tags=['Breakout','late-entry'],note='Entered after gap')).json()
        self.assertEqual(first['tags'],['breakout','late-entry'])
        self.client.post('/api/quant/journal/notes',json=dict(target_kind='backtest',target_id=self.run,item=item,tags=['breakout'],note='Corrected',supersedes=first['id']))
        data=self.client.get(f'/api/quant/journal/backtest/{self.run}').json()
        self.assertEqual([n['note'] for n in data['notes']],['Corrected']);self.assertEqual(len(data['note_history']),2)
        self.assertEqual(len(self.client.get(f'/api/quant/journal/backtest/{self.run}?tag=breakout').json()['entries']),1)
        self.assertEqual(len(self.client.get(f'/api/quant/journal/backtest/{self.run}?tag=late-entry').json()['entries']),0)
        self.assertEqual(self.client.post('/api/quant/journal/notes',json=dict(target_kind='backtest',target_id=self.run,tags=['Bad Tag'])).status_code,422)
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as db,self.assertRaises(sqlite3.DatabaseError):db.execute('DELETE FROM journal_notes')

    def test_compare_two_experiments(self):
        self.request['spread_bps']='20'
        other=self.client.post('/api/quant/strategies/test/versions/1/backtests',json=self.request).json()['run_hash']
        data=self.client.post('/api/quant/journal/compare',json=dict(run_hashes=[self.run,other])).json()
        self.assertEqual([e['run_hash'] for e in data['experiments']],[self.run,other])
        self.assertEqual(data['experiments'][0]['fills'],1)


if __name__=='__main__':unittest.main()
