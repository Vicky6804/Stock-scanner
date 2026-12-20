"""Forward-replay paper sessions: shared engine, idempotency, revision halts, stale data and stop."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from decimal import Decimal as D_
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
        self.alerts=patch('app.quant.notify.notify',return_value='queued');self.alerts.start()   # never touch the real notification log

    def tearDown(self):self.alerts.stop();self.db.close();self.tmp.cleanup()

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


class ReplayBudgetTests(unittest.TestCase):
    def test_small_universes_keep_original_budget_and_large_ones_share_the_panel(self):
        self.assertEqual(paper.replay_budget(1),dict(per_symbol=1000,warmup=300,horizon=700))
        self.assertEqual(paper.replay_budget(4),dict(per_symbol=1000,warmup=300,horizon=700))
        self.assertEqual(paper.replay_budget(8),dict(per_symbol=500,warmup=250,horizon=250))
        self.assertEqual(paper.replay_budget(20),dict(per_symbol=200,warmup=100,horizon=100))
        for n in range(1,21):
            b=paper.replay_budget(n);self.assertLessEqual(b['per_symbol']*n,paper.PANEL_BARS);self.assertGreaterEqual(b['horizon'],paper.MIN_HORIZON)


class MultiSymbolPaperTests(PaperTradingTests):
    SYMBOLS=['AAAUSDT','BBBUSDT','CCCUSDT','DDDUSDT','EEEUSDT','FFFUSDT']

    def setUp(self):
        super().setUp()
        self.model=definition(symbols=self.SYMBOLS,cooldown_bars=0,risk=StrategyRisk(min_quote_volume=0),
            execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='100'))
        save_version(SaveVersion(strategy_id='paper-multi',definition=self.model))
        self.execution=dict(self.execution,dataset=dict(product='spot',symbol='AAAUSDT',interval='1m',limit=10),
            instruments={s:dict(**F,buy_capacity_base='10',sell_capacity_base='10') for s in self.SYMBOLS})
        self.session=paper.create_session(paper.PaperSessionRequest(strategy_id='paper-multi',version=1,execution=self.execution))

    def test_every_symbol_is_collected_traded_and_kept_within_the_panel(self):
        self.assertEqual(self.session['symbols'],self.SYMBOLS)
        budget=self.session['replay'];self.assertEqual(budget,paper.replay_budget(6))
        payload=self.tick(START+4*D)
        self.assertEqual(sorted(payload['dataset_hashes']),self.SYMBOLS)
        self.assertEqual({d['symbol'] for d in payload['summary']['decisions']},set(self.SYMBOLS))
        filled={f['receipt']['symbol'] for f in payload['summary']['fills']}
        self.assertGreater(len(filled),1);self.assertLessEqual(filled,set(self.SYMBOLS))
        late=self.tick(START+budget['horizon']*D)
        self.assertEqual(sorted(late['dataset_hashes']),self.SYMBOLS)
        with self.assertRaises(HTTPException) as error:self.tick(START+(budget['horizon']+1)*D)
        self.assertIn('replay horizon',error.exception.detail)

    def test_paper_equals_backtest_engine_on_the_same_window(self):
        payload=self.tick(START+4*D);budget=paper.replay_budget(6)
        request=BacktestRequest.model_validate(self.execution)
        query=request.dataset.model_copy(update=dict(start=None,end=START+4*D,limit=4+budget['warmup'],refresh=True))
        datasets,_=collect_strategy_datasets(self.model,query)
        with closing(paper.paper_db()) as db:strategy_hash=paper.load_session(db,self.session['id'])['strategy_hash']
        direct=execute_frozen(self.model,strategy_hash,request,datasets,dict(strategy_id='paper-multi',version=1,paper_session=self.session['id']),
            execution_window=(START,START+4*D))
        self.assertEqual(payload['run_hash'],direct['run_hash'])


class PaperPortfolioTests(PaperTradingTests):
    def setUp(self):
        super().setUp()
        from app.quant import paper_portfolio
        self.pp=paper_portfolio
        other=definition(cooldown_bars=0,risk=StrategyRisk(min_quote_volume=0),execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='500'))
        save_version(SaveVersion(strategy_id='paper-other',definition=other))
        self.second=paper.create_session(paper.PaperSessionRequest(strategy_id='paper-other',version=1,execution=dict(self.execution,initial_cash='5000')))

    def test_combined_view_is_the_exact_sum_of_sleeves_with_attribution_and_shared_exposure(self):
        p=self.pp.create_portfolio(self.pp.PaperPortfolioRequest(name='Two strategies',sessions=[self.session['id'],self.second['id']]))
        self.assertEqual(p['totals']['equity'],'15000')    # no ticks yet: initial cash
        out=self.pp.tick_portfolio(p['id'],now=START+4*D)
        self.assertEqual({o['status'] for o in out['outcomes'].values()},{'ticked'})
        sleeves={s['strategy_id']:s for s in out['sleeves']}
        self.assertEqual(D_(out['totals']['equity']),sum(D_(s['equity']) for s in out['sleeves']))
        self.assertEqual(D_(out['pnl']),sum(D_(s['pnl']) for s in out['sleeves']))
        self.assertEqual(sleeves['paper-test']['capital_weight_pct'],str(D_(10000)/D_(15000)*100))
        shared=[e for e in out['exposure'] if e['shared']]
        self.assertEqual([e['symbol'] for e in shared],['ABCUSDT'])
        self.assertEqual(D_(shared[0]['quantity']),sum(D_(h['quantity']) for h in shared[0]['holders']))
        self.assertEqual(self.pp.tick_portfolio(p['id'],now=START+4*D+30)['totals'],out['totals'])   # idempotent

    def test_a_stopped_member_is_skipped_and_others_still_tick(self):
        p=self.pp.create_portfolio(self.pp.PaperPortfolioRequest(name='Mixed',sessions=[self.session['id'],self.second['id']]))
        with closing(paper.paper_db()) as db:
            db.execute("UPDATE paper_sessions SET status='stopped',reason='test' WHERE id=?",(self.second['id'],));db.commit()
        out=self.pp.tick_portfolio(p['id'],now=START+4*D)
        self.assertEqual(out['outcomes'][self.second['id']]['status'],'skipped')
        self.assertEqual(out['outcomes'][self.session['id']]['status'],'ticked')
        with self.assertRaises(HTTPException):self.pp.create_portfolio(self.pp.PaperPortfolioRequest(name='Dup',sessions=[self.session['id'],self.session['id']]))
        with self.assertRaises(HTTPException):self.pp.get_portfolio('missing')


class NotificationTests(PaperTradingTests):
    ENV={'STRATEGY_LAB_TELEGRAM_BOT_TOKEN':'tkn','STRATEGY_LAB_TELEGRAM_CHAT_ID':'42','STRATEGY_LAB_WEBHOOK_URL':'https://hooks.example/x'}

    def setUp(self):
        super().setUp()
        from app.quant import notify
        self.n=notify;self.sent=[]
        class R:status_code=200
        def post(url,json=None,timeout=None):self.sent.append((url,json));return R()
        self.post=post

    def log(self):
        with closing(self.n.notify_db()) as db:return db.execute('SELECT key,outcome,detail FROM notification_log ORDER BY sequence').fetchall()

    def test_channels_delivery_dedupe_and_failures(self):
        self.assertEqual(self.n.channels({}),{})
        self.assertEqual(sorted(self.n.channels(self.ENV)),['telegram','webhook'])
        self.assertEqual(self.n.notify('k','warning','T','M',env={},post=self.post,background=False),'no_channel')
        self.assertEqual(self.n.notify('k','warning','T','M',env=self.ENV,post=self.post,background=False,now=1000),'queued')
        urls=[u for u,_ in self.sent];self.assertIn('https://api.telegram.org/bottkn/sendMessage',urls);self.assertIn('https://hooks.example/x',urls)
        tg=next(b for u,b in self.sent if 'telegram' in u);self.assertEqual(tg['chat_id'],'42');self.assertIn('[WARNING] T',tg['text'])
        hook=next(b for u,b in self.sent if 'hooks' in u);self.assertEqual((hook['key'],hook['severity'],hook['message']),('k','warning','M'))
        self.assertEqual(self.n.notify('k','warning','T','M',env=self.ENV,post=self.post,background=False,now=2000),'suppressed')
        self.assertEqual(self.n.notify('k','warning','T','M',env=self.ENV,post=self.post,background=False,now=2000+self.n.DEFAULT_COOLDOWN_MS),'queued')
        def broken(url,json=None,timeout=None):raise ConnectionError('down')
        self.n.notify('other','critical','T','M',env=self.ENV,post=broken,background=False)
        outcomes=[r[1] for r in self.log()]
        self.assertEqual(outcomes,['no_channel','queued','sent','suppressed','queued','sent','queued','failed'])
        with closing(self.n.notify_db()) as db:
            with self.assertRaises(sqlite3.DatabaseError):db.execute('UPDATE notification_log SET outcome="x"')
        with self.assertRaises(ValueError):self.n.notify('k','loud','T','M',env=self.ENV,post=self.post,background=False)

    def test_new_paper_fills_and_kill_switch_raise_alerts_once(self):
        calls=[]
        with patch('app.quant.notify.notify',side_effect=lambda *a,**k:calls.append((a,k)) or 'queued'):
            self.tick(START+4*D);self.tick(START+4*D+30)    # repeat tick: no new fills, no new alert
            with closing(paper.paper_db()) as db:paper.engage_kill_switch(db,'venue outage drill',START+5*D)
        keys=[a[0] for a,_ in calls]
        self.assertEqual(sum(k.startswith('paper:fills:') for k in keys),1)
        self.assertTrue(any(k.startswith('kill-switch:') for k in keys))
        fill=next(a for a,_ in calls if a[0].startswith('paper:fills:'));self.assertIn('BUY',fill[3]);self.assertIn('ABCUSDT',fill[3])
