from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
from threading import Event
import unittest
from unittest.mock import patch

from app.quant import parameter_walk_forward_api as api
from app.quant.validation_registry import validation_db,events
from test_quant_execution_model import T,D,candle
import test_quant_walk_forward as fixtures


class ParameterWalkForwardTests(unittest.TestCase):
    tearDown=fixtures.WalkForwardApiTests.tearDown
    setUpBaseFixture=fixtures.WalkForwardApiTests.setUpBaseFixture
    setUpBase=fixtures.WalkForwardApiTests.setUpBase
    tearDownBase=fixtures.WalkForwardApiTests.tearDownBase
    dataset=fixtures.WalkForwardApiTests.dataset
    register=fixtures.WalkForwardApiTests.register
    lock=fixtures.WalkForwardApiTests.lock

    def setUp(self):
        fixtures.WalkForwardApiTests.setUp(self)
        self.request=dict(request_id='parameter-fold-job',base_strategy=dict(strategy_id='long-candidate',version=1),
            search=dict(method='grid',dimensions=[dict(path='/risk/max_holding_bars',values=[3,5])],max_candidates=2,seed=17),
            selection=dict(min_closed_campaigns=1,min_training_score='-100'),
            windows=dict(mode='rolling',train_bars=30,test_bars=10,folds=2,embargo_bars=0))

    def run_parameter_job(self,study='sealed-study-one'):
        response=self.client.post('/api/quant/validation/studies/'+study+'/parameter-walk-forward',json=self.request)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_fold_specific_searches_prefixes_selection_order_and_exact_replay(self):
        self.register();job=self.run_parameter_job();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(job['result']['verified_forward_folds'],2)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'sealed');self.assertIsNone(public['selection'])
        self.assertEqual(len(public['optimizer_jobs']),2);self.assertEqual(len(public['trials']),6)
        self.assertNotIn('request',public['parameter_walk_forward_jobs'][0])
        with closing(validation_db()) as db:history=events(db,'sealed-study-one')
        for fold,selection in zip(job['result']['folds'],job['selections']):
            child=self.client.get('/api/quant/validation/studies/sealed-study-one/optimizer/'+fold['search_request_id']).json()
            self.assertEqual(child['execution_window'],fold['train'])
            self.assertTrue(all(b['end_time']<=fold['train']['end'] for frames in child['frozen_training_datasets'].values() for data in frames.values() for b in data['bars']))
            accepted=next(e for e in history if e['event_key']=='started_'+fold['forward']['request_id'])
            search_finished=next(e for e in history if e['event_key']=='optimizer_finished_'+child['request_id'])
            self.assertLess(search_finished['sequence'],selection['sequence']);self.assertLess(selection['sequence'],accepted['sequence'])
        stability=job['result']['temporal_stability'];self.assertEqual(len(stability['configurations']),2)
        self.assertTrue(all(c['complete_eligible_training_coverage'] for c in stability['configurations']))
        for config in stability['configurations']:
            scores=[Decimal(f['training_score']) for f in config['folds']]
            self.assertEqual(Decimal(config['training_score_range']),max(scores)-min(scores))
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Replay cannot call providers')):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(replay.json()['training_searches_verified'],2)
        self.assertEqual(replay.json()['forward_folds_verified'],2)
        with patch('app.quant.parameter_walk_forward_api.execute_parameter_walk_forward',side_effect=AssertionError('Retry cannot repeat research')):
            self.assertEqual(self.run_parameter_job(),job)

    def test_adaptive_bayesian_observations_reset_for_every_fold(self):
        self.register();self.request['search'].update(method='bayesian',initial_points=2,max_candidates=3,
            dimensions=[dict(path='/risk/max_holding_bars',values=[3,4,5,6])])
        job=self.run_parameter_job();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(job['result']['verified_forward_folds'],2)
        for fold in job['result']['folds']:
            child=api.get_optimizer_job('sealed-study-one',fold['search_request_id'])
            self.assertEqual([len(p['proposal']['observations']) for p in child['proposals']],[0,1,2])
            self.assertEqual(child['proposals'][-1]['proposal']['phase'],'expected_improvement')
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)

    def test_stability_gates_can_skip_forward_without_pointwise_fallback(self):
        self.register();self.request['robust_region']=dict(min_neighbors=2,max_score_range='1000',min_worst_score=None)
        job=self.run_parameter_job();self.assertEqual(job['status'],'completed')
        self.assertEqual(job['result']['verified_forward_folds'],0)
        self.assertTrue(all(f['forward'] is None for f in job['result']['folds']))
        self.assertTrue(all(f['search_result']['selection']['pointwise_selected'] is not None for f in job['result']['folds']))
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(replay.json()['forward_folds_verified'],0)

    def test_forward_revisions_cannot_change_that_folds_training_search(self):
        self.register();first=self.run_parameter_job()
        self.registration['study_id']='sealed-study-two'
        for i in range(30,40):self.bars[i]=candle(T+i*D,opening='102',high='103',low='101',close='102').model_dump(mode='json')
        self.register();second=self.run_parameter_job('sealed-study-two')
        a,b=[j['result']['folds'][0] for j in (first,second)]
        self.assertEqual(a['selection']['selected']['content_hash'],b['selection']['selected']['content_hash'])
        self.assertEqual(a['selection']['selected_score'],b['selection']['selected_score'])
        self.assertEqual([r['summary'] for r in a['search_result']['configurations']],[r['summary'] for r in b['search_result']['configurations']])
        self.assertNotEqual(a['forward']['run_hash'],b['forward']['run_hash'])

    def test_parent_busy_guard_blocks_new_trials_searches_and_final_lock(self):
        self.register();started=Event();release=Event();original=api.execute_parameter_walk_forward
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test release timed out')
            return original(*args)
        with patch('app.quant.parameter_walk_forward_api.execute_parameter_walk_forward',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.run_parameter_job)
            try:
                self.assertTrue(started.wait(10));self.assertEqual(self.lock().status_code,409)
                self.assertEqual(self.run_parameter_job()['status'],'running')
                optimizer={k:v for k,v in self.request.items() if k!='windows'};optimizer['request_id']='competing-search'
                self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=optimizer).status_code,409)
            finally:release.set()
            self.assertEqual(future.result(timeout=30)['status'],'completed')

    def test_bounds_budget_conflicts_and_replay_tampering_fail_explicitly(self):
        self.register();self.request['windows']['train_bars']=70
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward',json=self.request)
        self.assertEqual(response.status_code,422)
        self.assertFalse(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['parameter_walk_forward_jobs'])
        self.request['windows']['train_bars']=30;job=self.run_parameter_job();changed=deepcopy(job)
        changed['selections'][0]['selection']['selected_score']='999'
        with patch('app.quant.parameter_walk_forward_api.get_parameter_walk_forward',return_value=changed):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,409)
        self.request['windows']['mode']='expanding'
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward',json=self.request).status_code,409)

    def test_failed_training_attempts_remain_recorded_without_forward_execution(self):
        self.register()
        with patch('app.quant.optimizer_api.evaluate_window',side_effect=RuntimeError('controlled fold candidate failure')):
            job=self.run_parameter_job()
        self.assertEqual(job['status'],'completed');self.assertEqual(job['result']['verified_forward_folds'],0)
        self.assertTrue(all(f['search_result']['verified_configurations']==0 for f in job['result']['folds']))
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(len(public['trials']),4);self.assertTrue(all(t['status']=='failed' for t in public['trials']))
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,409)

    def test_seeded_random_expanding_searches_preserve_embargo_and_declared_order(self):
        self.register();self.request['search'].update(method='random',dimensions=[dict(path='/risk/max_holding_bars',values=[3,4,5,6])])
        self.request['windows'].update(mode='expanding',embargo_bars=2)
        job=self.run_parameter_job();self.assertEqual(job['status'],'completed',job)
        a,b=job['result']['folds'];self.assertEqual(a['test']['start'],T+32*D)
        self.assertEqual(b['train'],dict(start=T,end=T+40*D,bars=40));self.assertEqual(b['test']['start'],T+42*D)
        self.assertEqual([r['cartesian_rank'] for r in a['search_result']['configurations']],
            [r['cartesian_rank'] for r in b['search_result']['configurations']])
        self.assertEqual(job['result']['verified_forward_folds'],2)

    def test_candidate_budget_is_rejected_before_any_parent_or_child_acceptance(self):
        self.register();self.request['windows']['folds']=4
        self.request['search'].update(max_candidates=32,dimensions=[dict(path='/risk/max_holding_bars',values=list(range(1,33)))])
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward',json=self.request)
        self.assertEqual(response.status_code,422);self.assertIn('100 accepted-subtrial',response.text)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertFalse(public['trials']);self.assertFalse(public['optimizer_jobs']);self.assertFalse(public['parameter_walk_forward_jobs'])

    def test_forward_failures_remain_distinct_from_verified_searches(self):
        self.register()
        with patch('app.quant.walk_forward_api.evaluate_window',side_effect=RuntimeError('controlled later-window failure')):
            job=self.run_parameter_job()
        self.assertEqual(job['status'],'completed');self.assertEqual(job['result']['verified_forward_folds'],0)
        self.assertTrue(all(f['status']=='forward_failed' and f['search_result']['verified_configurations']==2 for f in job['result']['folds']))
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,409)

    def test_failed_parent_retry_returns_original_failure_without_research(self):
        self.register()
        with patch('app.quant.parameter_walk_forward_api.execute_parameter_walk_forward',side_effect=RuntimeError('controlled parent failure')) as execute:
            first=self.run_parameter_job();second=self.run_parameter_job()
        self.assertEqual(first,second);self.assertEqual(first['status'],'failed');self.assertEqual(execute.call_count,1)


class TemporalDiagnosticsTests(unittest.TestCase):
    def fold(self,index,scores,selected):
        configurations=[];candidates=[]
        for identity,(score,eligible) in scores.items():
            configurations.append(dict(content_hash=identity,assignments={'/cooldown_bars':ord(identity)},status='completed',request_id=str(index)+identity))
            candidates.append(dict(training_request_id=str(index)+identity,eligible=eligible,score=score))
        return dict(fold=index,search_result=dict(configurations=configurations,selection=dict(candidates=candidates)),
            selection=dict(selected=dict(content_hash=selected) if selected else None),
            forward=dict(request_id='forward'+str(index),summary={'total_return_pct':str(index*10)}) if selected else None)

    def test_independent_temporal_ranges_switches_and_missing_coverage(self):
        folds=[self.fold(1,{'A':('5',True),'B':('3',False)},'A'),
            self.fold(2,{'A':('1',True),'B':('4',True)},'B'),self.fold(3,{'B':('2',True)},None)]
        report=api.temporal_diagnostics(folds,'return_minus_drawdown');groups={c['content_hash']:c for c in report['configurations']}
        self.assertEqual(groups['A']['worst_training_score'],'1');self.assertEqual(groups['A']['training_score_range'],'4')
        self.assertEqual(groups['A']['mean_training_score'],'3');self.assertEqual(groups['A']['observed_folds'],2)
        self.assertFalse(groups['A']['complete_eligible_training_coverage']);self.assertEqual(groups['B']['eligible_training_folds'],2)
        self.assertEqual(groups['B']['mean_training_score'],'3');self.assertEqual(groups['B']['selected_folds'],1)
        self.assertEqual(report['selected_parameter_switches'],1);self.assertEqual(report['adjacent_selected_fold_comparisons'],1)
        self.assertIsNone(groups['A']['folds'][1]['forward_return_pct'])
        self.assertEqual(groups['B']['folds'][1]['forward_return_pct'],'20')
