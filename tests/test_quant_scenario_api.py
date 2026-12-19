from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
import unittest
from unittest.mock import patch

from app.quant import scenario_api as api
import test_quant_walk_forward as fixtures
import test_quant_chronological_validation as chronological


class ScenarioApiTests(unittest.TestCase):
    tearDown=fixtures.WalkForwardApiTests.tearDown
    setUpBaseFixture=fixtures.WalkForwardApiTests.setUpBaseFixture
    setUpBase=fixtures.WalkForwardApiTests.setUpBase
    tearDownBase=fixtures.WalkForwardApiTests.tearDownBase
    dataset=fixtures.WalkForwardApiTests.dataset
    register=fixtures.WalkForwardApiTests.register
    trial=chronological.ChronologicalValidationTests.trial

    def setUp(self):
        fixtures.WalkForwardApiTests.setUp(self)
        self.request=dict(request_id='scenario-job-one',source_trial_id='train-trial-one',
            plan=dict(paths=400,central_mass='.9',block_bars=3,horizon_bars=30,seed=17))

    def source(self):self.register();return self.trial('train',strategy_id='long-candidate')

    def run_scenario(self):
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios',json=self.request)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_immutable_training_source_all_path_audit_and_provider_free_exact_replay(self):
        trial=self.source();job=self.run_scenario();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(job['source_run_hash'],trial['run_hash']);self.assertEqual(job['source_series']['sample_returns'],70)
        self.assertEqual(job['source_equity'][0]['time'],trial['result']['run']['execution_window']['start'])
        self.assertEqual(job['source_equity'][0]['equity'],trial['result']['run']['portfolio']['initial_cash'])
        self.assertEqual(job['source_series']['observed_net_return_pct'],trial['summary']['total_return_pct'])
        self.assertEqual(job['result']['methods'][0]['status'],'available_conditional')
        self.assertEqual(len(job['result']['methods'][0]['path_audit']),400)
        self.assertNotIn('987654.321',str(job))
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'sealed');self.assertIsNone(public['selection'])
        self.assertEqual(len(public['scenario_jobs']),1);self.assertNotIn('source_equity',public['scenario_jobs'][0])
        with patch('app.quant.scenario_api.analyze_scenarios',side_effect=AssertionError('No duplicate scenario work')):
            self.assertEqual(self.run_scenario(),job)
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('No provider during scenario replay')):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(replay.json()['methods_recomputed'],2)
        self.assertIn('source strategy execution was not recomputed',replay.json()['scope'])

    def test_unavailable_methods_remain_completed_recorded_diagnostics_not_fake_zero_results(self):
        self.source();self.request['plan'].update(block_bars=20,central_mass='.95')
        job=self.run_scenario();self.assertEqual(job['status'],'completed')
        self.assertTrue(all(m['status']=='unavailable' and m['summary'] is None and not m['path_audit'] for m in job['result']['methods']))
        replay=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text)

    def test_tuning_and_unknown_final_sources_are_rejected_without_acceptance(self):
        self.source();self.trial('validation',strategy_id='long-candidate')
        for source_id,status in [('validation-trial-one',422),('final_holdout',404)]:
            self.request['source_trial_id']=source_id
            response=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios',json=self.request)
            self.assertEqual(response.status_code,status,response.text)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertFalse(public['scenario_jobs']);self.assertEqual(public['holdout_state'],'sealed')

    def test_active_scenario_blocks_final_lock_and_other_accepted_research(self):
        self.source();started=Event();release=Event();original=api.analyze_scenarios
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test release timed out')
            return original(*args)
        with patch('app.quant.scenario_api.analyze_scenarios',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.run_scenario)
            try:
                self.assertTrue(started.wait(10));self.assertEqual(self.run_scenario()['status'],'running')
                lock=self.client.post('/api/quant/validation/studies/sealed-study-one/selection',json=dict(
                    strategy=dict(strategy_id='long-candidate',version=1),rationale='Research must finish before final selection.'))
                self.assertEqual(lock.status_code,409)
                other=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
                    request_id='competing-trial',strategy=dict(strategy_id='long-candidate',version=1),partition='train'))
                self.assertEqual(other.status_code,409)
            finally:release.set()
            self.assertEqual(future.result(timeout=30)['status'],'completed')

    def test_source_and_summary_tampering_or_conflicting_policy_fail_explicitly(self):
        self.source();job=self.run_scenario()
        for kind in ('source','summary'):
            changed=deepcopy(job)
            if kind=='source':changed['source_equity'][0]['equity']='999999'
            else:changed['result']['methods'][0]['summary']['total_return_pct']['median']=99999
            with patch('app.quant.scenario_api.get_scenario_job',return_value=changed):
                replay=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios/'+job['request_id']+'/replay')
            self.assertEqual(replay.status_code,409)
        self.request['plan']['seed']=18
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios',json=self.request).status_code,409)

    def test_failed_calculations_are_immutable_and_matching_retry_never_reexecutes(self):
        self.source()
        with patch('app.quant.scenario_api.analyze_scenarios',side_effect=RuntimeError('controlled scenario calculation failure')) as compute:
            first=self.run_scenario();second=self.run_scenario()
        self.assertEqual(first,second);self.assertEqual(compute.call_count,1);self.assertEqual(first['status'],'failed')
        self.assertIn('controlled scenario',first['error'])

    def test_locked_final_candidate_and_excess_work_prohibit_new_scenarios(self):
        self.source();self.request['plan'].update(paths=2000,horizon_bars=2000)
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios',json=self.request)
        self.assertEqual(response.status_code,422);self.assertIn('two million',response.text)
        self.request['plan'].update(paths=400,horizon_bars=30)
        self.trial('validation',strategy_id='long-candidate')
        lock=self.client.post('/api/quant/validation/studies/sealed-study-one/selection',json=dict(
            strategy=dict(strategy_id='long-candidate',version=1),rationale='Predeclared candidate after training and tuning review.'))
        self.assertEqual(lock.status_code,200,lock.text)
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios',json=self.request).status_code,409)

    def test_experiment_budget_counts_each_accepted_seed_policy(self):
        self.source();self.request['plan'].update(methods=['circular_block_bootstrap'],horizon_bars=10)
        for index in range(10):
            self.request.update(request_id='scenario-budget-'+str(index));self.request['plan']['seed']=index
            self.assertEqual(self.run_scenario()['status'],'completed')
        self.request['request_id']='scenario-budget-over'
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/scenarios',json=self.request)
        self.assertEqual(response.status_code,422);self.assertIn('budget',response.text)
        self.assertEqual(len(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['scenario_jobs']),10)
