from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.quant import holdout
from app.quant.backtest_api import BacktestRequest,collect_strategy_datasets,execute_frozen
from app.quant.strategy_registry import save_version,SaveVersion,get_version
from app.quant.strategy_rules import StrategyRisk,ExecutionSettings,PositionSizing
from app.quant.portfolio_ledger import digest
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D,F,candle

NOW=T+400*D+5


class HoldoutTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'research.sqlite3'
        service=SimpleNamespace(store=SimpleNamespace(connect=lambda:sqlite3.connect(self.path,timeout=10)))
        self.patches=[patch('app.quant.strategy_registry.service',return_value=service),patch('app.quant.backtest_api.service',return_value=service),
            patch('app.quant.backtest_api.candles',side_effect=self.candles)]
        for p in self.patches:p.start()
        self.model=definition(cooldown_bars=0,risk=StrategyRisk(min_quote_volume=0),execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='1000'))
        save_version(SaveVersion(strategy_id='holdout-test',definition=self.model))
        self.execution=dict(dataset=dict(product='spot',symbol='ABCUSDT',interval='1m',limit=10),spread_bps='0',
            assumption_source='Explicit synthetic capacity and exchange-filter assumptions',instruments={'ABCUSDT':dict(**F,buy_capacity_base='10',sell_capacity_base='10')})
        with closing(holdout.holdout_db()) as db:
            self.h=holdout.register(db,holdout.HoldoutRequest(strategy_id='holdout-test',version=1,min_bars=3,execution=self.execution),NOW)

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def candles(self,query):
        start,end=query.bounds(T+10**9)
        bars=[candle(o,opening='100',high='103',low='99',close=str(100+(o//D)%3)).model_dump(mode='json') for o in range(start,end,D)]
        return dict(bars=bars,start=start,end=end,dataset_hash=digest(bars),product='spot',symbol=query.symbol,interval=query.interval,
            source='synthetic',quality=dict(missing_count=0),status='available')

    def evaluate(self,now):
        with closing(holdout.holdout_db()) as db:return holdout.evaluate(db,holdout.load(db,self.h['id']),now)

    def test_lock_is_next_boundary_and_minimum_bars_enforced(self):
        self.assertEqual(self.h['lock_time'],T+401*D)
        with self.assertRaises(HTTPException) as e:self.evaluate(T+403*D)
        self.assertEqual(e.exception.status_code,409);self.assertIn('2 of 3',e.exception.detail)

    def test_evaluation_matches_engine_and_is_idempotent_and_immutable(self):
        out=self.evaluate(T+404*D+1)
        request=BacktestRequest.model_validate(self.execution)
        query=request.dataset.model_copy(update=dict(symbol='ABCUSDT',start=None,end=T+404*D,limit=3+holdout.WARMUP,refresh=True))
        datasets,_=collect_strategy_datasets(self.model,query)
        direct=execute_frozen(self.model,self.h['strategy_hash'],request,datasets,dict(strategy_id='holdout-test',version=1,holdout=self.h['id']),
            execution_window=(T+401*D,T+404*D))
        self.assertEqual(out['run_hash'],direct['run_hash']);self.assertEqual(out['equity'],direct['portfolio']['equity'])
        self.assertEqual(self.evaluate(T+404*D+30),out)
        with closing(holdout.holdout_db()) as db:
            with self.assertRaises(sqlite3.DatabaseError):db.execute('DELETE FROM prospective_evaluations')
            with self.assertRaises(sqlite3.DatabaseError):db.execute("UPDATE prospective_holdouts SET lock_time=0")


if __name__=='__main__':unittest.main()
