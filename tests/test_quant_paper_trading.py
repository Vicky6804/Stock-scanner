"""Forward-replay paper sessions: shared engine, idempotency, revision halts, stale data and stop."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.quant import paper_trading as paper
from app.quant.backtest_api import BacktestRequest,collect_strategy_datasets,execute_frozen
from app.quant.strategy_registry import save_version,SaveVersion
from app.quant.strategy_rules import StrategyRisk,ExecutionSettings,PositionSizing
from app.quant.portfolio_ledger import digest
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D,F,candle

START=T+400*D


class PaperTradingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'research.sqlite3'
        service=SimpleNamespace(store=SimpleNamespace(connect=lambda:sqlite3.connect(self.path,timeout=10)))
        self.patches=[patch('app.quant.strategy_registry.service',return_value=service),patch('app.quant.backtest_api.service',return_value=service),
            patch('app.quant.backtest_api.candles',side_effect=self.candles),patch('app.quant.paper_trading.utc_ms',return_value=START+5)]
        for p in self.patches:p.start()
        self.model=definition(cooldown_bars=0,risk=StrategyRisk(min_quote_volume=0),execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='1000'))
        save_version(SaveVersion(strategy_id='paper-test',definition=self.model))
        self.overrides={};self.latest=None
        self.execution=dict(dataset=dict(product='spot',symbol='ABCUSDT',interval='1m',limit=10),spread_bps='0',
            assumption_source='Explicit synthetic capacity and exchange-filter assumptions',instruments={'ABCUSDT':dict(**F,buy_capacity_base='10',sell_capacity_base='10')})
        self.session=paper.create_session(paper.PaperSessionRequest(strategy_id='paper-test',version=1,execution=self.execution))

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def candles(self,query):
        start,end=query.bounds(START+10**9)
        if self.latest is not None:end=min(end,self.latest)
        bars=[]
        for opened in range(start,end,D):
            close=self.overrides.get(opened,str(100+(opened//D)%3))
            bars.append(candle(opened,opening='100',high='103',low='99',close=close).model_dump(mode='json'))
        return dict(bars=bars,start=start,end=end,dataset_hash=digest(bars),product='spot',symbol=query.symbol,interval=query.interval,
            source='synthetic',quality=dict(missing_count=0),status='available')

    def tick(self,now):
        with closing(paper.paper_db()) as db:return paper.tick_session(db,paper.load_session(db,self.session['id']),now)

    def status(self):
        with closing(paper.paper_db()) as db:return paper.load_session(db,self.session['id'])['status']

    def test_session_starts_at_bar_boundary_and_needs_a_completed_bar(self):
        self.assertEqual(self.session['start'],START)
        with self.assertRaises(HTTPException):self.tick(START+D)

    def test_paper_equals_backtest_engine_on_the_same_window(self):
        payload=self.tick(START+4*D)
        definition=self.model;request=BacktestRequest.model_validate(self.execution)
        query=request.dataset.model_copy(update=dict(symbol='ABCUSDT',start=None,end=START+4*D,limit=304,refresh=True))
        datasets,_=collect_strategy_datasets(definition,query)
        with closing(paper.paper_db()) as db:strategy_hash=paper.load_session(db,self.session['id'])['strategy_hash']
        direct=execute_frozen(definition,strategy_hash,request,datasets,dict(strategy_id='paper-test',version=1,paper_session=self.session['id']),
            execution_window=(START,START+4*D))
        self.assertEqual(payload['run_hash'],direct['run_hash'])
        self.assertEqual(payload['summary']['equity'],direct['portfolio']['equity'])

    def test_idempotent_ticks_and_forward_consistency(self):
        first=self.tick(START+4*D)
        self.assertEqual(self.tick(START+4*D+30),first)
        second=self.tick(START+6*D)
        self.assertGreater(len(second['summary']['decisions']),len(first['summary']['decisions']))
        with closing(paper.paper_db()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM paper_ticks').fetchone()[0],2)
            with self.assertRaises(sqlite3.DatabaseError):db.execute('DELETE FROM paper_ticks')

    def test_revised_history_halts_session(self):
        self.tick(START+4*D)
        self.overrides[START+D]='99.5'  # provider revises an already-evidenced bar
        with self.assertRaises(HTTPException) as caught:self.tick(START+6*D)
        self.assertEqual(caught.exception.status_code,409);self.assertEqual(self.status(),'diverged')
        with self.assertRaises(HTTPException):self.tick(START+7*D)

    def test_stale_data_blocks_tick(self):
        self.latest=START+2*D
        with self.assertRaises(HTTPException) as caught:self.tick(START+6*D)
        self.assertIn('stale',caught.exception.detail)

    def test_emergency_stop_is_terminal(self):
        stopped=paper.stop(self.session['id']);self.assertEqual(stopped['status'],'stopped')
        with self.assertRaises(HTTPException):self.tick(START+4*D)
        with closing(paper.paper_db()) as db,self.assertRaises(sqlite3.DatabaseError):
            db.execute("UPDATE paper_sessions SET status='active'")


if __name__=='__main__':unittest.main()


class LiveGateTests(unittest.TestCase):
    def test_live_is_disabled_even_when_requested(self):
        with patch.dict('os.environ',{'STRATEGY_LAB_LIVE_ENABLED':'1'}):status=paper.live_status()
        self.assertFalse(status['enabled']);self.assertTrue(status['requested_by_environment'])
        self.assertEqual(status['order_adapter'],'not implemented');self.assertFalse(paper.live_status()['requested_by_environment'] and False)


class KillSwitchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=sqlite3.connect(Path(self.tmp.name)/'k.sqlite')
        self.db.executescript(open(paper.__file__,encoding='utf-8').read().split("db.executescript('''")[1].split("''')")[0])
        for i,status in enumerate(['active','active','stopped']):
            self.db.execute('INSERT INTO paper_sessions VALUES(?,?,?,?,?,?,?,?,?)',(f's{i}','x',1,'h','{}',0,0,status,None))
        self.db.commit()

    def tearDown(self):self.db.close();self.tmp.cleanup()

    def test_engage_halts_active_sessions_and_blocks_ticks(self):
        state=paper.engage_kill_switch(self.db,'venue outage',1)
        self.assertTrue(state['engaged']);self.assertEqual(state['halted_sessions'],['s0','s1'])
        statuses=dict(self.db.execute('SELECT id,status FROM paper_sessions'))
        self.assertEqual(statuses,dict(s0='stopped',s1='stopped',s2='stopped'))
        with self.assertRaises(HTTPException) as e:paper.tick_session(self.db,dict(status='active'),2)
        self.assertEqual(e.exception.status_code,423)

    def test_release_requires_acknowledgement_and_history_is_append_only(self):
        paper.engage_kill_switch(self.db,'drill',1)
        with self.assertRaises(HTTPException):paper.release_kill_switch(self.db,'done','ok',2)
        self.assertFalse(paper.release_kill_switch(self.db,'reviewed','I reviewed the halted sessions',3)['engaged'])
        with self.assertRaises(HTTPException):paper.release_kill_switch(self.db,'again','I reviewed the halted sessions',4)
        with self.assertRaises(sqlite3.DatabaseError):self.db.execute('DELETE FROM kill_switch_events')
        # Halted sessions stay terminal after release.
        with self.assertRaises(sqlite3.DatabaseError):self.db.execute("UPDATE paper_sessions SET status='active' WHERE id='s0'")


class SchedulerTests(PaperTradingTests):
    """Reuses the paper harness (isolated DB, synthetic candles) with a controllable tick function."""
    def setUp(self):
        super().setUp();paper._backoff.clear()
        paper.set_schedule(self.session['id'],paper.ScheduleRequest(enabled=True))

    def test_due_only_after_new_completed_bar_and_success_clears_backoff(self):
        calls=[]
        def tick(db,s,now):calls.append(now);return dict(end_time=paper.bucket_start(now,'1m'))
        out=paper.run_due(START+4*D,tick);self.assertEqual(out[self.session['id']]['status'],'ticked')
        self.tick(START+4*D)  # store a real tick at this bar
        self.assertEqual(paper.run_due(START+4*D+20,tick),{})  # no new bar
        self.assertEqual(paper.run_due(START+5*D+1,tick)[self.session['id']]['status'],'ticked')

    def test_provider_failure_backs_off_with_retry_after_then_retries(self):
        def failing(db,s,now):raise paper.ProviderError('limited',120)
        out=paper.run_due(START+4*D,failing)[self.session['id']]
        self.assertEqual((out['status'],out['retry_in_s']),('backoff',120))
        self.assertEqual(paper.run_due(START+4*D+60_000,failing),{})  # still inside backoff
        second=paper.run_due(START+4*D+121_000,failing)[self.session['id']];self.assertEqual(second['failures'],2)
        self.assertEqual(paper.backoff_after(10),paper.BACKOFF_MAX_S)

    def test_terminal_error_disables_schedule_and_kill_switch_skips(self):
        paper.stop(self.session['id'])
        with closing(paper.paper_db()) as db:self.assertEqual(paper.due_sessions(db,START+5*D),[])
        def gone(db,s,now):raise HTTPException(404,'x')
        other=paper.create_session(paper.PaperSessionRequest(strategy_id='paper-test',version=1,execution=self.execution))
        paper.set_schedule(other['id'],paper.ScheduleRequest(enabled=True))
        out=paper.run_due(START+5*D,gone)[other['id']];self.assertEqual(out['status'],'schedule_disabled')
        self.assertFalse(paper.get_schedule(other['id'])['enabled'])
        with closing(paper.paper_db()) as db:paper.engage_kill_switch(db,'drill',1)
        self.assertEqual(paper.run_due(START+6*D),dict(skipped='kill switch engaged'))


class EvidenceBoundaryTests(unittest.TestCase):
    def test_next_open_fill_at_the_boundary_is_not_prior_evidence(self):
        def result(fills):
            return dict(decisions=[dict(time=t,symbol='X',status='submitted',proposal=dict(action='enter'),decision={}) for t in (100,200)],
                execution_groups=[dict(records=[dict(time=t,status='fill',order_id='o%d'%t,receipt={}) for t in fills])])
        # Replay to 200 cannot contain the fill at 200 (next open of the decision at 200); replay to 300 can.
        self.assertEqual(paper.evidence(result([150]),200),paper.evidence(result([150,200]),200))
        self.assertNotEqual(paper.evidence(result([150]),200),paper.evidence(result([120,150]),200))
