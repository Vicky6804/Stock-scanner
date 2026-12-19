from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from unittest.mock import patch

from app.quant import optimizer_api as api
import test_quant_chronological_validation as fixtures


class OptimizerApiTests(unittest.TestCase):
    setUpBase=fixtures.ChronologicalValidationTests.setUpBase
    tearDownBase=fixtures.ChronologicalValidationTests.tearDownBase
    tearDown=fixtures.ChronologicalValidationTests.tearDown
    dataset=fixtures.ChronologicalValidationTests.dataset
    register=fixtures.ChronologicalValidationTests.register
    trial=fixtures.ChronologicalValidationTests.trial
    lock=fixtures.ChronologicalValidationTests.lock

    def setUp(self):
        fixtures.ChronologicalValidationTests.setUp(self)
        self.search=dict(request_id='optimizer-job-one',base_strategy={'strategy_id':'test','version':1},
            search=dict(method='grid',dimensions=[{'path':'/risk/max_holding_bars','values':[3,6]}],max_candidates=2,seed=0),
            selection=dict(min_closed_campaigns=1,min_training_score='-100'))

    def run_search(self):
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=self.search)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_grid_executes_saved_versions_with_full_audit_and_no_final_exposure(self):
        self.register();job=self.run_search();self.assertEqual(job['status'],'completed',job)
        result=job['result'];self.assertEqual(result['verified_configurations'],2)
        self.assertIsNotNone(result['selection']['selected'])
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'sealed');self.assertIsNone(public['selection']);self.assertEqual(len(public['trials']),2)
        for row in result['configurations']:
            candidate=row['candidate'];saved=self.client.get(f'/api/quant/strategies/{candidate["strategy_id"]}/versions/1').json()
            self.assertEqual(saved['content_hash'],row['content_hash'])
            detailed=self.client.get('/api/quant/validation/studies/sealed-study-one/trials/'+row['request_id']).json()
            self.assertEqual(detailed['partition'],'optimizer_train')
            self.assertTrue(all(b['end_time']<=fixtures.T+30*fixtures.D for frames in detailed['result']['run']['datasets'].values() for data in frames.values() for b in data['bars']))
        self.assertEqual(result['sensitivity'][0]['path'],'/risk/max_holding_bars')
        self.assertEqual([r['verified_configurations'] for r in result['sensitivity'][0]['values']],[1,1])
        with patch('app.quant.optimizer_api.execute_optimizer',side_effect=AssertionError('No repeated execution')):
            self.assertEqual(self.run_search(),job)
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('No provider during replay')):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(replay.json()['configurations_verified'],2)

    def test_invalid_and_normalized_duplicate_configs_retain_their_slots(self):
        self.register();self.search['search'].update(dimensions=[{'path':'/risk/stop_loss_pct','values':['2',2,'-1']}],max_candidates=3)
        result=self.run_search()['result']
        self.assertEqual([r['status'] for r in result['configurations']],['completed','duplicate','invalid'])
        self.assertEqual(result['planned_candidates'],3);self.assertEqual(result['verified_configurations'],1)
        self.assertEqual(len(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['trials']),1)

    def test_random_method_runs_declared_distinct_configurations_and_seed_is_retained(self):
        self.register();self.search['search'].update(method='random',seed=17,dimensions=[{'path':'/risk/max_holding_bars','values':[3,4,5,6]}])
        job=self.run_search()
        self.assertEqual(job['search']['method'],'random');self.assertEqual(job['search']['seed'],17)
        self.assertEqual(len({r['cartesian_rank'] for r in job['result']['configurations']}),2)
        self.assertEqual(job['result']['verified_configurations'],2)

    def test_active_optimizer_blocks_other_research_and_selection(self):
        self.register();started=Event();release=Event();original=api.execute_optimizer
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test release timed out')
            return original(*args)
        with patch('app.quant.optimizer_api.execute_optimizer',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.run_search)
            try:
                self.assertTrue(started.wait(10));self.assertEqual(self.lock().status_code,409)
                response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
                    request_id='other-candidate',strategy={'strategy_id':'test','version':1},partition='train'))
                self.assertEqual(response.status_code,409)
                self.assertEqual(self.run_search()['status'],'running')
            finally:release.set()
            self.assertEqual(future.result(timeout=30)['status'],'completed')

    def test_locked_study_prohibits_new_search_and_changed_request_conflicts(self):
        self.register();self.run_search();self.search['selection']['drawdown_penalty']='2'
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=self.search)
        self.assertEqual(response.status_code,409)
        self.trial('train');self.trial('validation');self.assertEqual(self.lock().status_code,200)
        self.search['request_id']='another-search'
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=self.search).status_code,409)

    def test_failed_executions_are_recorded_and_never_get_sensitivity_zeros(self):
        self.register()
        with patch('app.quant.optimizer_api.evaluate_window',side_effect=RuntimeError('controlled candidate failure')) as execute:
            result=self.run_search()['result']
        self.assertEqual(execute.call_count,2);self.assertEqual(result['verified_configurations'],0)
        self.assertIsNone(result['selection']['selected'])
        self.assertTrue(all(r['status']=='failed' for r in result['configurations']))
        self.assertTrue(all(r['mean_training_return_pct'] is None for r in result['sensitivity'][0]['values']))

    def test_unsupported_search_path_is_rejected_before_acceptance(self):
        self.register();self.search['search']['dimensions']=[{'path':'/execution/fee_bps_per_side','values':[0,10]}]
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=self.search)
        self.assertEqual(response.status_code,422)
        self.assertFalse(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['optimizer_jobs'])

    def test_pair_sensitivity_counts_only_verified_cells_and_keeps_invalid_missing(self):
        self.register();self.search['search'].update(max_candidates=4,dimensions=[
            {'path':'/risk/stop_loss_pct','values':['2','-1']},{'path':'/risk/max_holding_bars','values':[3,6]}])
        result=self.run_search()['result'];pair=result['pair_sensitivity'][0]
        self.assertEqual(len(pair['cells']),4)
        self.assertEqual([c['verified_configurations'] for c in pair['cells']],[1,1,0,0])
        self.assertTrue(all(c['mean_training_return_pct'] is None for c in pair['cells'][2:]))

    def test_bayesian_proposals_are_committed_before_results_and_replay_exactly(self):
        self.register();self.search['search'].update(method='bayesian',seed=17,max_candidates=4,initial_points=2,
            dimensions=[{'path':'/risk/max_holding_bars','values':[3,4,5,6,7,8,9,10]}])
        job=self.run_search();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(job['result']['verified_configurations'],4);self.assertEqual(len(job['proposals']),4)
        self.assertEqual([p['proposal']['phase'] for p in job['proposals']],['seeded_warmup','seeded_warmup','expected_improvement','expected_improvement'])
        self.assertEqual([len(p['proposal']['observations']) for p in job['proposals']],[0,1,2,3])
        self.assertEqual(len({r['cartesian_rank'] for r in job['result']['configurations']}),4)
        from contextlib import closing
        from app.quant.validation_registry import validation_db,events
        with closing(validation_db()) as db:history=events(db,'sealed-study-one')
        for index,row in enumerate(job['result']['configurations']):
            p=job['proposals'][index]
            accepted=next(e for e in history if e['event_key']=='started_'+row['request_id'])
            finished=next(e for e in history if e['event_key']=='finished_'+row['request_id'])
            self.assertLess(p['sequence'],accepted['sequence']);self.assertLess(accepted['sequence'],finished['sequence'])
            if index<3:self.assertLess(finished['sequence'],job['proposals'][index+1]['sequence'])
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('No provider during replay')):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(replay.json()['configurations_verified'],4)
        self.assertEqual(self.run_search(),job)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'sealed');self.assertIsNone(public['selection'])
        self.assertNotIn('proposals',public['optimizer_jobs'][0])

    def test_bayesian_failed_ineligible_and_duplicate_attempts_never_become_zero_observations(self):
        self.register();self.search['search'].update(method='bayesian',max_candidates=3,initial_points=2,
            dimensions=[{'path':'/risk/stop_loss_pct','values':['2',2,'-1']}])
        with patch('app.quant.optimizer_api.evaluate_window',side_effect=RuntimeError('controlled Bayesian failure')):
            job=self.run_search()
        rows=job['result']['configurations'];self.assertEqual(sorted(r['status'] for r in rows),['duplicate','failed','invalid'])
        self.assertTrue(all(p['proposal']['observations']==[] for p in job['proposals']))
        self.assertIsNone(job['result']['selection']['selected']);self.assertEqual(job['result']['verified_configurations'],0)

    def test_bayesian_replay_rejects_changed_proposal_evidence(self):
        from copy import deepcopy
        self.register();self.search['search'].update(method='bayesian',max_candidates=2,initial_points=2)
        job=self.run_search();changed=deepcopy(job);changed['proposals'][1]['proposal']['prior_attempts']=[]
        with patch('app.quant.optimizer_api.get_optimizer_job',return_value=changed):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,409);self.assertIn('causal proposal',replay.text)

    def test_bayesian_successes_below_gates_are_excluded_from_surrogate(self):
        self.register();self.search['search'].update(method='bayesian',initial_points=2)
        self.search['selection']['min_closed_campaigns']=1000
        job=self.run_search();self.assertEqual(job['result']['verified_configurations'],2)
        self.assertIsNone(job['result']['selection']['selected'])
        self.assertTrue(all(p['proposal']['observations']==[] for p in job['proposals']))
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)

    def test_missing_method_retains_existing_grid_default(self):
        request={**self.search,'search':{k:v for k,v in self.search['search'].items() if k!='method'}}
        self.assertEqual(api.OptimizerRequest.model_validate(request).search.method,'grid')

    def test_predeclared_robust_region_selects_complete_neighborhood_and_replays(self):
        self.register();self.search['search'].update(max_candidates=3,dimensions=[dict(path='/risk/max_holding_bars',values=[3,4,5])])
        self.search['robust_region']=dict(min_neighbors=2,max_score_range='1000',min_worst_score=None)
        job=self.run_search();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(job['robust_region']['max_score_range'],'1000')
        stability=job['result']['stability'];self.assertIsNotNone(stability['selected'])
        self.assertEqual(stability['selected_center_index'],2)
        self.assertEqual(job['result']['selection']['selected'],stability['selected'])
        self.assertEqual(job['result']['selection']['selected_score'],stability['selected_score'])
        region=next(r for r in stability['regions'] if r['eligible'])
        self.assertTrue(region['coverage_complete']);self.assertEqual(region['verified_neighbors'],2)
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(self.run_search(),job)
        self.search['robust_region']['max_score_range']='0'
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=self.search).status_code,409)

    def test_missing_stable_region_never_falls_back_to_isolated_best(self):
        self.register();self.search['robust_region']=dict(min_neighbors=2,max_score_range='1000',min_worst_score=None)
        job=self.run_search();selection=job['result']['selection']
        self.assertIsNotNone(selection['pointwise_selected']);self.assertIsNone(selection['selected'])
        self.assertIsNone(job['result']['stability']['selected_score'])
        self.assertTrue(all('Too few' in r['reason'] for r in job['result']['stability']['regions']))

    def test_stability_replay_rejects_tampered_analysis(self):
        from copy import deepcopy
        self.register();self.search['robust_region']=dict(min_neighbors=1,max_score_range='1000',min_worst_score=None)
        job=self.run_search();changed=deepcopy(job);changed['result']['stability']['regions'][0]['worst_score']='999'
        with patch('app.quant.optimizer_api.get_optimizer_job',return_value=changed):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,409);self.assertIn('Stability analysis',replay.text)

    def test_bayesian_robust_region_replay_uses_original_pointwise_proposal_scores(self):
        self.register();self.search['search'].update(method='bayesian',max_candidates=3,initial_points=2,
            dimensions=[dict(path='/risk/max_holding_bars',values=[3,4,5])])
        self.search['robust_region']=dict(min_neighbors=2,max_score_range='1000',min_worst_score=None)
        job=self.run_search();self.assertEqual(job['status'],'completed',job)
        self.assertIsNotNone(job['result']['stability']['selected']);self.assertEqual(job['proposals'][2]['proposal']['phase'],'expected_improvement')
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)

    def test_absent_optional_stability_preserves_legacy_request_hash(self):
        from app.quant.portfolio_ledger import digest
        self.register();payload=api.OptimizerRequest.model_validate(self.search).model_dump(mode='json')
        payload.pop('robust_region');payload.pop('inference_protocol') # Both optional features are absent from the legacy schema.
        job=self.run_search();self.assertEqual(job['request_hash'],digest(payload));self.assertNotIn('stability',job['result'])
        self.search['robust_region']=None;self.assertEqual(self.run_search(),job)
