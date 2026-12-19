from copy import deepcopy
import unittest
from unittest.mock import patch

from app.quant.experiment_coverage import search_slots, study_training_source


class ExperimentCoverageTests(unittest.TestCase):
    def source(self, request_id='trial-one', content='a', window=0, equity=None):
        points = equity or [dict(time=i * 60000, equity=str(v)) for i, v in enumerate([100, 101, 100, 102])]
        return dict(source_trial_id=request_id, source_role='train', source_candidate=dict(content_hash=content),
                    source_run_hash='run-' + request_id, source_equity=points, interval='1m',
                    source_execution_window=dict(start=window, end=window + 180000, bars=3),
                    source_dataset_hashes={'A':{'1m':'frozen'}}, source_engines={'execution':'known'})

    def event(self, request_id, content='a', status='completed', partition='train', parent=None):
        payload = dict(request_id=request_id, candidate=dict(content_hash=content), partition=partition, parent_job=parent)
        return [dict(kind='trial_started', created=0, payload=payload),
                dict(kind='trial_finished', created=1, payload=dict(request_id=request_id, status=status))]

    def census(self, history, sources):
        stored = dict(study_id='study', manifest=dict(timeframe='1m', prior_data_exposure='unknown'))
        def read(db, study, events, request_id):
            self.assertIn(request_id, sources, 'Later/tuning/auxiliary financial outcomes must not be read')
            return deepcopy(sources[request_id])
        with patch('app.quant.experiment_coverage.training_source', side_effect=read) as calls:
            result = study_training_source(None, stored, history)
        return result, calls.call_count

    def test_exact_aliases_and_known_contexts_are_counted_separately(self):
        history = self.event('one') + self.event('two') + self.event('three', content='b')
        result, count = self.census(history, {'one':self.source('one'), 'two':self.source('two'), 'three':self.source('three', content='b')})
        self.assertEqual(count, 3)
        self.assertEqual(result['counts']['unique_hypothesis_contexts'], 2)
        self.assertEqual(result['counts']['execution_aliases'], 1)
        self.assertEqual(len(result['candidate_panel']), 2)
        self.assertEqual(len(result['context_groups'][0]['candidates'][0]['aliases']), 2)
        self.assertTrue(result['complete_recorded_family'])
        self.assertFalse(result['fixed_family'])
        self.assertIn('jointly predeclared', result['inference_unavailable_reason'])

    def test_unequal_windows_are_retained_without_intersection_or_selection(self):
        result, _ = self.census(self.event('one') + self.event('two'),
                                {'one':self.source('one'), 'two':self.source('two', window=60000)})
        self.assertEqual(result['counts']['financial_contexts'], 2)
        self.assertEqual(result['candidate_panel'], [])
        self.assertEqual(len(result['source_candidates']), 2)
        self.assertIn('no intersection', result['pool_unavailable_reason'])

    def test_alias_conflict_never_certifies_an_identical_hypothesis(self):
        changed = self.source('two')
        changed['source_equity'][-1]['equity'] = '103'
        result, _ = self.census(self.event('one') + self.event('two'), {'one':self.source('one'), 'two':changed})
        self.assertFalse(result['complete_recorded_family'])
        self.assertEqual(len(result['conflicts']), 1)
        self.assertEqual(result['candidate_panel'], [])
        self.assertIn('conflicting', result['pool_unavailable_reason'])

    def test_failed_and_auxiliary_trials_remain_visible_but_later_equity_is_never_read(self):
        history = (self.event('train') + self.event('failed', status='failed') + self.event('tuning', partition='validation')
                   + self.event('forward', partition='walkforward_test') + self.event('stress', partition='stress_train')
                   + [dict(kind='holdout_started', created=2, payload=dict(request_id='final', partition='holdout', candidate={}))])
        result, count = self.census(history, {'train':self.source('train')})
        self.assertEqual(count, 1)
        self.assertEqual(result['counts']['accepted_training_trials'], 2)
        self.assertEqual(result['counts']['auxiliary_stress_trials'], 1)
        self.assertEqual(result['counts']['metadata_only_later_trials'], 3)
        self.assertFalse(result['complete_recorded_family'])
        self.assertEqual(len(result['recorded_trial_audit']), 6)
        self.assertEqual(len(result['attempts']), 3)

    def test_failed_fixed_parent_recovers_every_committed_slot_including_unexecuted(self):
        job = dict(request_id='search', status='failed', search=dict(method='grid', planned_candidates=4, candidates=[
            dict(index=1, status='valid'), dict(index=2, status='valid'), dict(index=3, status='duplicate', duplicate_of=1),
            dict(index=4, status='invalid', error='Bad risk')]))
        trials = [dict(request_id='child', parent_job='search', configuration_index=1, partition='optimizer_train', status='failed')]
        slots = search_slots(job, trials)
        self.assertEqual([s['status'] for s in slots], ['failed', 'not_executed', 'duplicate', 'invalid'])
        self.assertEqual(slots[0]['request_id'], 'child')
        self.assertEqual(slots[2]['duplicate_of'], 1)

    def test_failed_adaptive_parent_preserves_committed_proposals_not_fabricated_slots(self):
        job = dict(request_id='bayes', status='failed', search=dict(method='bayesian', planned_candidates=3),
                   proposals=[dict(configuration=dict(index=1, status='valid'))])
        slots = search_slots(job, [])
        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0]['status'], 'not_executed')


if __name__ == '__main__':
    unittest.main()
