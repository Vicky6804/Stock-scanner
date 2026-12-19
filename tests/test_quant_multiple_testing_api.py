from concurrent.futures import ThreadPoolExecutor
from threading import Event
import json
import unittest
from unittest.mock import patch

from app.quant import multiple_testing_api as api
from app.quant import optimizer_api  # Register optimizer routes in the fixture router.
from app.quant.portfolio_ledger import digest
from app.quant.strategy_registry import SaveVersion, save_version
import test_quant_chronological_validation as fixtures


class MultipleTestingApiTests(unittest.TestCase):
    setUpBase = fixtures.ChronologicalValidationTests.setUpBase
    tearDownBase = fixtures.ChronologicalValidationTests.tearDownBase
    tearDown = fixtures.ChronologicalValidationTests.tearDown
    dataset = fixtures.ChronologicalValidationTests.dataset
    register = fixtures.ChronologicalValidationTests.register
    trial = fixtures.ChronologicalValidationTests.trial
    lock = fixtures.ChronologicalValidationTests.lock

    def setUp(self):
        fixtures.ChronologicalValidationTests.setUp(self)
        self.root = '/api/quant/validation/studies/sealed-study-one'
        self.search = dict(request_id='source-optimizer', base_strategy=dict(strategy_id='test', version=1),
                           search=dict(method='grid', dimensions=[dict(path='/risk/max_holding_bars', values=[3, 6])],
                                       max_candidates=2, seed=0))
        self.request = dict(request_id='diagnostic-one', source_optimizer_id='source-optimizer',
                            plan=dict(blocks=8, independent_trials=None))

    def source(self):
        self.register()
        response = self.client.post(self.root + '/optimizer', json=self.search)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def audit(self):
        response = self.client.post(self.root + '/multiple-testing', json=self.request)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_training_family_audit_baseline_and_no_short_history_inference(self):
        self.source()
        job = self.audit()
        self.assertEqual(job['status'], 'completed', job)
        self.assertEqual(len(job['candidate_panel']), 2)
        self.assertTrue(job['complete_recorded_family'])
        self.assertTrue(job['fixed_family'])
        self.assertIn('30 calendar', job['result']['deflated_sharpe']['reason'])
        self.assertIsNone(job['result']['pbo']['value'])
        for source in job['source_candidates']:
            self.assertEqual(len(source['source_equity']), 31)
            self.assertEqual(source['source_equity'][0]['equity'], '10000')
            self.assertEqual(source['source_equity'][0]['time'], fixtures.T)
            self.assertTrue(all(p['time'] <= fixtures.T + 30 * fixtures.D for p in source['source_equity']))
        self.assertNotIn('987654.321', json.dumps(job))
        public = self.client.get(self.root).json()
        self.assertEqual(public['holdout_state'], 'sealed')
        self.assertEqual(public['multiple_testing_jobs'][0]['request_id'], self.request['request_id'])
        self.assertNotIn('candidate_panel', public['multiple_testing_jobs'][0])

    def test_idempotent_request_conflict_and_exact_snapshot_replay_after_later_work(self):
        self.source()
        job = self.audit()
        with patch.object(api, 'calculate', side_effect=AssertionError('Must not repeat accepted work')):
            self.assertEqual(self.audit(), job)
        self.request['plan']['blocks'] = 10
        self.assertEqual(self.client.post(self.root + '/multiple-testing', json=self.request).status_code, 409)
        self.trial('train')
        with patch('app.quant.backtest_api.candles', side_effect=AssertionError('No provider access')):
            replay = self.client.post(self.root + '/multiple-testing/diagnostic-one/replay')
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json()['candidate_series_verified'], 2)
        self.assertIn('not reverified', replay.json()['scope'])
        self.assertEqual(self.client.get(self.root + '/multiple-testing/diagnostic-one').json(), job)

    def test_rejected_slots_and_failed_executions_never_vanish_from_coverage(self):
        self.search['search'].update(dimensions=[dict(path='/risk/stop_loss_pct', values=['2', 2, '-1'])], max_candidates=3)
        self.source()
        job = self.audit()
        self.assertEqual([r['status'] for r in job['attempts']], ['completed', 'duplicate', 'invalid'])
        self.assertFalse(job['complete_recorded_family'])
        self.assertIsNone(job['result']['deflated_sharpe']['value'])
        self.assertEqual(job['recorded_search_audit'][0]['planned_slots'], 3)
        self.request.update(request_id='failure-audit', source_optimizer_id='failure-source')
        self.search['request_id'] = 'failure-source'
        with patch('app.quant.optimizer_api.evaluate_window', side_effect=RuntimeError('Controlled failure')):
            response = self.client.post(self.root + '/optimizer', json=self.search)
        self.assertEqual(response.status_code, 200, response.text)
        job = self.audit()
        self.assertEqual(job['attempts'][0]['status'], 'failed')
        self.assertEqual(job['candidate_panel'], [])
        self.assertEqual(job['result']['pbo']['status'], 'unavailable')

    def test_bayesian_adaptive_family_never_gets_fixed_family_inference(self):
        self.search['search']['method'] = 'bayesian'
        self.source()
        job = self.audit()
        self.assertFalse(job['fixed_family'])
        self.assertIn('Adaptive', job['result']['pbo']['reason'])
        self.assertIsNone(job['result']['deflated_sharpe']['value'])

    def test_accepted_audit_blocks_selection_and_other_research_until_terminal(self):
        self.source()
        started, release = Event(), Event()
        original = api.calculate
        def slow(*args):
            started.set()
            if not release.wait(20):
                raise RuntimeError('Test release timeout')
            return original(*args)
        with patch.object(api, 'calculate', side_effect=slow), ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.audit)
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(self.lock().status_code, 409)
                other = dict(self.search, request_id='other-search')
                self.assertEqual(self.client.post(self.root + '/optimizer', json=other).status_code, 409)
                self.assertEqual(self.audit()['status'], 'running')
            finally:
                release.set()
            self.assertEqual(future.result(timeout=30)['status'], 'completed')

    def test_locked_candidate_prohibits_new_audit_but_allows_read_and_replay(self):
        self.source()
        self.audit()
        self.trial('train')
        self.trial('validation')
        self.assertEqual(self.lock().status_code, 200)
        self.request['request_id'] = 'post-lock-audit'
        self.assertEqual(self.client.post(self.root + '/multiple-testing', json=self.request).status_code, 409)
        self.assertEqual(self.client.get(self.root + '/multiple-testing/diagnostic-one').status_code, 200)
        self.assertEqual(self.client.post(self.root + '/multiple-testing/diagnostic-one/replay').status_code, 200)

    def test_invalid_plan_unknown_source_and_calculation_failure_are_explicit(self):
        self.register()
        self.assertEqual(self.client.post(self.root + '/multiple-testing', json=self.request).status_code, 404)
        self.request['plan']['blocks'] = 9
        self.assertEqual(self.client.post(self.root + '/multiple-testing', json=self.request).status_code, 422)
        self.request['plan']['blocks'] = 8
        self.assertEqual(self.client.get(self.root + '/multiple-testing/missing').status_code, 404)
        response = self.client.post(self.root + '/optimizer', json=self.search)
        self.assertEqual(response.status_code, 200)
        with patch.object(api, 'calculate', side_effect=RuntimeError('Controlled calculation failure')):
            job = self.audit()
        self.assertEqual(job['status'], 'failed')
        self.assertIn('Controlled', job['error'])
        self.assertNotIn('result', job)
        self.assertEqual(self.client.post(self.root + '/multiple-testing/diagnostic-one/replay').status_code, 409)

    def test_adequate_daily_frozen_executions_produce_replayable_conditional_statistics(self):
        # Explicit synthetic prices: a positive inference path through real
        # saved versions, execution ledger, performance audit and HTTP API.
        definition = json.loads(json.dumps(self.saved['definition']).replace('"1m"', '"1d"'))
        definition['risk'].update(stop_loss_pct='10', take_profit_pct=None, max_holding_bars=5)
        save_version(SaveVersion(strategy_id='daily', definition=definition))
        day = 86400000
        self.bars = []
        for i in range(280):
            bar = fixtures.candle(fixtures.T + i * day, high='101', low='99', close=str(100 + (i % 9 - 4) / 10)).model_dump(mode='json')
            bar['end_time'] = fixtures.T + (i + 1) * day
            self.bars.append(bar)
        self.mock.side_effect = lambda query: dict(bars=self.bars, start=fixtures.T, end=fixtures.T + 280 * day,
            dataset_hash=digest(self.bars), product='spot', symbol=query.symbol, interval='1d',
            source='Synthetic daily execution fixture, not market evidence', quality=dict(missing_count=0), status='available')
        self.registration['strategy'] = dict(strategy_id='daily', version=1)
        self.registration['split'].update(train_bars=240)
        self.registration['execution']['dataset'].update(interval='1d', limit=280, end=fixtures.T + 280 * day)
        self.search['base_strategy'] = self.registration['strategy']
        self.search['search'].update(dimensions=[dict(path='/risk/max_holding_bars', values=list(range(1, 11)))], max_candidates=10)
        self.request['plan']['independent_trials'] = 10
        self.source()
        job = self.audit()
        self.assertEqual(job['result']['deflated_sharpe']['status'], 'available', job['result'])
        self.assertEqual(job['result']['pbo']['status'], 'available', job['result'])
        self.assertEqual(job['result']['pbo']['available_splits'], 70)
        self.assertEqual(job['result']['source']['sample_returns'], 240)
        response = self.client.post(self.root + '/multiple-testing/diagnostic-one/replay')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['candidate_series_verified'], 10)


if __name__ == '__main__':
    unittest.main()
