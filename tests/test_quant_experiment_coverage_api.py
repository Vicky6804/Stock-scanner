from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from app.quant import experiment_coverage as coverage
from app.quant import multiple_testing_api as api
from app.quant import walk_forward_api  # Register real fold execution routes.
from app.quant.portfolio_ledger import digest
from app.quant.strategy_registry import SaveVersion, save_version
import test_quant_multiple_testing_api as fixtures


class ExperimentCoverageApiTests(unittest.TestCase):
    setUpBase = fixtures.MultipleTestingApiTests.setUpBase
    tearDownBase = fixtures.MultipleTestingApiTests.tearDownBase
    tearDown = fixtures.MultipleTestingApiTests.tearDown
    dataset = fixtures.MultipleTestingApiTests.dataset
    register = fixtures.MultipleTestingApiTests.register
    trial = fixtures.MultipleTestingApiTests.trial
    lock = fixtures.MultipleTestingApiTests.lock
    source = fixtures.MultipleTestingApiTests.source
    audit = fixtures.MultipleTestingApiTests.audit
    setUp = fixtures.MultipleTestingApiTests.setUp

    def preview(self):
        response = self.client.get(self.root + '/experiment-coverage')
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def census(self, identifier='study-census-one'):
        request = dict(request_id=identifier, source_scope='study_training', source_optimizer_id=None,
                       plan=dict(blocks=8, independent_trials=None))
        response = self.client.post(self.root + '/multiple-testing', json=request)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_manual_trials_and_equal_reexecutions_form_audited_aliases(self):
        self.register()
        self.trial('train', 'manual-one')
        self.trial('train', 'manual-retry')
        definition = deepcopy(self.saved['definition'])
        definition['risk']['max_holding_bars'] = 3
        save_version(SaveVersion(strategy_id='manual-other', definition=definition))
        self.trial('train', 'manual-three', strategy_id='manual-other')
        preview = self.preview()
        self.assertEqual(preview['counts']['accepted_training_trials'], 3)
        self.assertEqual(preview['counts']['verified_training_executions'], 3)
        self.assertEqual(preview['counts']['unique_hypothesis_contexts'], 2)
        self.assertEqual(preview['counts']['execution_aliases'], 1)
        self.assertEqual(preview['counts']['financial_contexts'], 1)
        self.assertTrue(preview['complete_recorded_family'])
        self.assertFalse(preview['fixed_family'])
        job = self.census()
        self.assertEqual(job['status'], 'completed', job)
        self.assertEqual(len(job['candidate_panel']), 2)
        self.assertIn('jointly predeclared', job['result']['pbo']['reason'])
        self.assertIsNone(job['result']['deflated_sharpe']['value'])

    def test_all_sequential_searches_and_rejected_slots_remain_in_scope(self):
        self.source()
        self.search['request_id'] = 'second-source'
        self.search['search'].update(dimensions=[dict(path='/risk/stop_loss_pct', values=['2', 2, '-1'])], max_candidates=3)
        response = self.client.post(self.root + '/optimizer', json=self.search)
        self.assertEqual(response.status_code, 200, response.text)
        job = self.census()
        self.assertEqual(job['counts']['optimizer_planned_slots'], 5)
        self.assertEqual(job['counts']['optimizer_recorded_slots'], 5)
        self.assertEqual([r['status'] for r in job['attempts']], ['completed', 'completed', 'completed', 'duplicate', 'invalid'])
        self.assertEqual(len(job['recorded_search_audit']), 2)
        self.assertFalse(job['complete_recorded_family'])
        self.assertFalse(job['fixed_family'])
        self.assertIsNone(job['result']['pbo']['value'])

    def test_failed_parent_keeps_unexecuted_fixed_plan_slots(self):
        self.register()
        with patch('app.quant.optimizer_api.execute_optimizer', side_effect=RuntimeError('Controlled parent failure')):
            response = self.client.post(self.root + '/optimizer', json=self.search)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['status'], 'failed')
        job = self.census()
        self.assertEqual([r['status'] for r in job['attempts']], ['not_executed', 'not_executed'])
        self.assertEqual(job['counts']['optimizer_recorded_slots'], 2)
        self.assertEqual(job['counts']['accepted_training_trials'], 0)
        self.assertFalse(job['complete_recorded_family'])
        self.assertIsNone(job['result']['deflated_sharpe']['value'])

    def test_failed_manual_attempt_and_tuning_data_do_not_disappear_or_leak(self):
        self.register()
        self.trial('train', 'manual-one')
        with patch('app.quant.validation_api.evaluate_partition', side_effect=RuntimeError('Controlled manual failure')):
            failed = self.trial('train', 'failed-manual')
        self.assertEqual(failed['status'], 'failed')
        self.trial('validation')
        original = coverage.training_source
        def authorize(db, study, events, request_id):
            self.assertEqual(request_id, 'manual-one', 'No tuning/failure financial read is allowed')
            return original(db, study, events, request_id)
        with patch.object(coverage, 'training_source', side_effect=authorize) as read:
            job = self.census()
        self.assertEqual(read.call_count, 1)
        self.assertEqual(job['counts']['accepted_training_trials'], 2)
        self.assertEqual(job['counts']['metadata_only_later_trials'], 1)
        self.assertFalse(job['complete_recorded_family'])
        self.assertEqual(len(job['attempts']), 2)
        self.assertNotIn('987654.321', json.dumps(job))
        tuning = next(t for t in job['recorded_trial_audit'] if t['partition'] == 'validation')
        self.assertEqual(tuning['financial_use'], 'metadata_only_non_training')

    def test_immutable_cutoff_replay_and_legacy_request_identity_survive_later_research(self):
        self.source()
        legacy = self.audit()
        self.assertEqual(legacy['request_hash'], digest(self.request))
        self.assertNotIn('source_scope', legacy)
        job = self.census()
        self.assertTrue(job['fixed_family'])
        self.trial('train', 'later-manual')
        self.assertEqual(self.preview()['counts']['accepted_training_trials'], 3)
        self.assertEqual(self.census(), job)
        with patch('app.quant.backtest_api.candles', side_effect=AssertionError('No provider calls')):
            for request_id in (job['request_id'], legacy['request_id']):
                response = self.client.post(self.root + '/multiple-testing/' + request_id + '/replay')
                self.assertEqual(response.status_code, 200, response.text)
        accepted = self.client.get(self.root + '/multiple-testing/' + job['request_id']).json()
        self.assertEqual(accepted, job)
        public = self.client.get(self.root).json()
        self.assertEqual([j['source_scope'] for j in public['multiple_testing_jobs']], ['optimizer', 'study_training'])

    def test_real_fold_contexts_are_never_intersected_into_one_panel(self):
        chronological = fixtures.fixtures
        self.bars = [chronological.candle(chronological.T + i * chronological.D, high='101', low='99', close='100').model_dump(mode='json') for i in range(110)]
        self.registration['execution']['dataset'].update(limit=110, end=chronological.T + 110 * chronological.D)
        self.registration['split']['train_bars'] = 70
        self.register()
        self.trial('train')
        response = self.client.post(self.root + '/walk-forward', json=dict(request_id='fixed-cohort-folds', candidates=[self.registration['strategy']],
            plan=dict(train_bars=30, test_bars=10, folds=2, min_closed_campaigns=0, min_training_score=None)))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['status'], 'completed')
        job = self.census()
        self.assertEqual(job['counts']['financial_contexts'], 3)
        self.assertEqual(job['counts']['accepted_training_trials'], 3)
        self.assertEqual(job['counts']['metadata_only_later_trials'], 2)
        self.assertEqual(job['candidate_panel'], [])
        self.assertIn('different windows', job['result']['pbo']['reason'])
        self.assertEqual(len(job['source_candidates']), 3)

    def test_subset_selection_is_forbidden_and_final_lock_preserves_readonly_audit(self):
        self.register()
        for body in (dict(source_scope='study_training', source_optimizer_id='subset'),
                     dict(source_scope='optimizer', source_optimizer_id=None), dict(source_scope='unknown')):
            response = self.client.post(self.root + '/multiple-testing', json=dict(self.request, **body))
            self.assertEqual(response.status_code, 422, response.text)
        self.trial('train')
        job = self.census()
        self.trial('validation')
        self.assertEqual(self.lock().status_code, 200)
        response = self.client.post(self.root + '/multiple-testing', json=dict(request_id='after-final-lock', source_scope='study_training'))
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.client.get(self.root + '/experiment-coverage').status_code, 200)
        self.assertEqual(self.client.post(self.root + '/multiple-testing/' + job['request_id'] + '/replay').status_code, 200)

    def test_whole_study_scope_cannot_bypass_source_optimizer_engine_guard(self):
        self.source()
        original = coverage.optimizer_jobs
        def changed(history):
            jobs = original(history)
            for job in jobs:
                job['engine'] = 'unsupported-engine'
            return jobs
        with patch.object(coverage, 'optimizer_jobs', side_effect=changed):
            preview = self.preview()
        self.assertFalse(preview['fixed_family'])
        self.assertFalse(preview['complete_recorded_family'])
        self.assertFalse(preview['recorded_search_audit'][0]['engine_supported'])
        self.assertEqual(preview['counts']['verified_training_executions'], 2)


if __name__ == '__main__':
    unittest.main()
