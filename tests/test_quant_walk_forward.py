from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
from threading import Event
import unittest
from unittest.mock import patch

from app.quant import walk_forward_api as api
from app.quant.walk_forward import WalkForwardPlan,walk_forward_windows,choose_training_candidate
from app.quant.validation_registry import validation_db,events
from app.quant.strategy_registry import save_version,SaveVersion
from app.quant.portfolio_ledger import LedgerError
from test_quant_execution_model import T,D,candle
import test_quant_chronological_validation as fixtures


class WalkForwardSelectionTests(unittest.TestCase):
    def manifest(self,bars=100):return dict(timeframe='1m',symbols=['ABCUSDT'],partitions={'train':dict(start=T,end=T+bars*D,bars=bars)})

    def test_rolling_and_expanding_bounds_with_embargo(self):
        rolling=walk_forward_windows(self.manifest(),WalkForwardPlan(train_bars=30,test_bars=10,folds=3,embargo_bars=2),2)
        self.assertEqual(rolling[1]['train'],dict(start=T+10*D,end=T+40*D,bars=30))
        self.assertEqual(rolling[1]['test'],dict(start=T+42*D,end=T+52*D,bars=10))
        expanding=walk_forward_windows(self.manifest(),WalkForwardPlan(mode='expanding',train_bars=30,test_bars=10,folds=3),2)
        self.assertEqual(expanding[2]['train'],dict(start=T,end=T+50*D,bars=50))
        with self.assertRaises(LedgerError):walk_forward_windows(self.manifest(40),WalkForwardPlan(train_bars=30,test_bars=10,folds=2),1)

    def row(self,name,ret,dd,closed=3,sharpe=None):return dict(request_id='train-'+name,status='completed',
        candidate=dict(strategy_id=name,version=1,content_hash=name*64),
        summary=dict(total_return_pct=str(ret),max_drawdown_pct=str(dd),sharpe=dict(value=sharpe,reason='Insufficient sample')),trades=dict(closed_campaigns=closed))

    def test_independent_score_gates_and_deterministic_ties(self):
        plan=WalkForwardPlan(drawdown_penalty='2',max_training_drawdown_pct='10',min_closed_campaigns=2,min_training_score=None)
        rows=[self.row('b',8,2),self.row('a',10,3),self.row('c',99,11),self.row('d',100,0,closed=0)]
        chosen=choose_training_candidate(rows,plan)
        self.assertEqual(chosen['selected']['strategy_id'],'a');self.assertEqual(chosen['selected_score'],'4')
        self.assertEqual(choose_training_candidate(list(reversed(rows)),plan)['selected'],chosen['selected'])
        self.assertFalse(chosen['candidates'][2]['eligible']);self.assertFalse(chosen['candidates'][3]['eligible'])

    def test_unavailable_risk_ratio_and_failed_trial_do_not_get_fallback_scores(self):
        row=self.row('a',99,0)
        failed=dict(request_id='failure',candidate=dict(strategy_id='b',version=1,content_hash='b'*64),status='failed',error='controlled')
        chosen=choose_training_candidate([row,failed],WalkForwardPlan(objective='sharpe'))
        self.assertIsNone(chosen['selected']);self.assertTrue(all(not r['eligible'] for r in chosen['candidates']))


class WalkForwardApiTests(unittest.TestCase):
    tearDown=fixtures.ChronologicalValidationTests.tearDown
    setUpBaseFixture=fixtures.ChronologicalValidationTests.setUpBase
    tearDownBase=fixtures.ChronologicalValidationTests.tearDownBase
    dataset=fixtures.ChronologicalValidationTests.dataset
    register=fixtures.ChronologicalValidationTests.register
    lock=fixtures.ChronologicalValidationTests.lock

    def setUpBase(self):
        # The chronological fixture calls its base through this name.
        self.setUpBaseFixture()

    def setUp(self):
        fixtures.ChronologicalValidationTests.setUp(self)
        self.bars=[candle(T+i*D,high='101',low='99',close='100').model_dump(mode='json') for i in range(110)]
        for i in range(90,110):self.bars[i]=candle(T+i*D,opening='987654.321',high='987655',low='987653',close='987654.321').model_dump(mode='json')
        definition=deepcopy(self.saved['definition']);definition['risk']['max_holding_bars']=5
        save_version(SaveVersion(strategy_id='long-candidate',definition=definition))
        definition['entry'].update(operator='lt',value=0)
        save_version(SaveVersion(strategy_id='cash-candidate',definition=definition))
        self.registration['strategy']=dict(strategy_id='long-candidate',version=1)
        self.registration['execution']['dataset'].update(limit=110,end=T+110*D)
        self.registration['split'].update(train_bars=70,validation_bars=20,holdout_bars=20)
        self.job=dict(request_id='walkforward-job-one',candidates=[dict(strategy_id=s,version=1) for s in ['long-candidate','cash-candidate']],
            plan=dict(mode='rolling',train_bars=30,test_bars=10,folds=2,embargo_bars=0,min_closed_campaigns=1,min_training_score='-100'))

    def run_job(self,study='sealed-study-one'):
        response=self.client.post('/api/quant/validation/studies/'+study+'/walk-forward',json=self.job)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_real_execution_selects_from_training_and_never_touches_final_or_tuning(self):
        self.register();job=self.run_job();self.assertEqual(job['status'],'completed',job)
        result=job['result'];self.assertEqual(result['verified_forward_folds'],2)
        self.assertTrue(all(f['selection']['selected']['strategy_id']=='long-candidate' for f in result['folds']))
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'sealed');self.assertIsNone(public['selection'])
        self.assertEqual(len(public['trials']),6)
        self.assertEqual(self.lock().status_code,422)
        for trial in public['trials']:
            detailed=self.client.get('/api/quant/validation/studies/sealed-study-one/trials/'+trial['request_id']).json()
            for frames in detailed['result']['run']['datasets'].values():
                self.assertTrue(all(b['end_time']<=trial['execution_window']['end'] for data in frames.values() for b in data['bars']))
                self.assertLessEqual(trial['execution_window']['end'],T+70*D)
        with closing(validation_db()) as db:history=events(db,'sealed-study-one')
        for fold in result['folds']:
            selection=next(e for e in history if e['kind']=='walkforward_selection' and e['payload']['fold']==fold['fold'])
            accepted=next(e for e in history if e['kind']=='trial_started' and e['payload']['request_id']==fold['forward']['request_id'])
            self.assertLess(selection['sequence'],accepted['sequence'])
        with patch('app.quant.walk_forward_api.execute_walk_forward',side_effect=AssertionError('Identical retry cannot rerun')):
            self.assertEqual(self.run_job(),job)

    def test_ineligible_training_cohort_does_not_manufacture_forward_results(self):
        self.register();self.job['plan']['min_closed_campaigns']=1000
        job=self.run_job();self.assertEqual(job['status'],'completed')
        self.assertEqual(job['result']['verified_forward_folds'],0)
        self.assertTrue(all(f['forward'] is None for f in job['result']['folds']))
        self.assertEqual(len(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['trials']),4)

    def test_forward_revision_cannot_change_earlier_selection(self):
        self.register();first=self.run_job()
        self.registration['study_id']='sealed-study-two'
        for i in range(30,40):self.bars[i]=candle(T+i*D,opening='102',high='103',low='101',close='102').model_dump(mode='json')
        self.register();second=self.run_job('sealed-study-two')
        self.assertEqual(first['result']['folds'][0]['selection'],second['result']['folds'][0]['selection'])
        self.assertNotEqual(first['result']['folds'][0]['forward']['run_hash'],second['result']['folds'][0]['forward']['run_hash'])

    def test_active_job_blocks_candidate_lock_and_other_development(self):
        self.register();started=Event();release=Event();original=api.execute_walk_forward
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test release timed out')
            return original(*args)
        with patch('app.quant.walk_forward_api.execute_walk_forward',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.run_job)
            try:
                self.assertTrue(started.wait(10));self.assertEqual(self.lock().status_code,409)
                response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
                    request_id='competing-trial',strategy=dict(strategy_id='long-candidate',version=1),partition='train'))
                self.assertEqual(response.status_code,409)
                running=self.run_job();self.assertEqual(running['status'],'running')
            finally:release.set()
            self.assertEqual(future.result(timeout=30)['status'],'completed')

    def test_changed_plan_conflicts_and_windows_cannot_enter_tuning_or_holdout(self):
        self.register();self.job['plan']['train_bars']=70
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/walk-forward',json=self.job)
        self.assertEqual(response.status_code,422)
        self.assertFalse(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['walk_forward_jobs'])
        self.job['plan']['train_bars']=30;self.run_job();self.job['plan']['drawdown_penalty']='2'
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/walk-forward',json=self.job)
        self.assertEqual(response.status_code,409)

    def test_failed_subtrials_stay_recorded_without_fallback_forward_execution(self):
        self.register()
        with patch('app.quant.walk_forward_api.evaluate_window',side_effect=RuntimeError('controlled training failure')) as execute:
            job=self.run_job()
        self.assertEqual(execute.call_count,4)
        self.assertEqual(job['result']['failed_training_trials'],4)
        self.assertEqual(job['result']['verified_forward_folds'],0)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertTrue(all(t['status']=='failed' for t in public['trials']))
        self.assertTrue(all(f['forward'] is None for f in job['result']['folds']))

    def test_parent_failure_is_auditable_and_matching_retry_never_reexecutes(self):
        self.register()
        with patch('app.quant.walk_forward_api.execute_walk_forward',side_effect=RuntimeError('controlled job failure')) as execute:
            first=self.run_job();repeat=self.run_job()
        self.assertEqual(first,repeat);self.assertEqual(execute.call_count,1)
        self.assertEqual(first['status'],'failed');self.assertIn('controlled job failure',first['error'])
