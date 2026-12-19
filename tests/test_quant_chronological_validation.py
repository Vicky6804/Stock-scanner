from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Event
import unittest
from unittest.mock import patch

from app.quant import validation_api as api
from app.quant.chronological_validation import prefix_datasets
from app.quant.validation_registry import validation_db
from app.quant.strategy_registry import save_version,SaveVersion
from app.quant.strategy_rules import Predicate
from test_quant_execution_model import T,D,candle
import test_quant_backtest_api as fixtures


class ChronologicalValidationTests(unittest.TestCase):
    setUpBase=fixtures.BacktestApiTests.setUp
    tearDownBase=fixtures.BacktestApiTests.tearDown
    dataset=fixtures.BacktestApiTests.dataset

    def setUp(self):
        self.setUpBase()
        service=fixtures.api.service()
        self.registry_patch=patch('app.quant.validation_registry.service',return_value=service);self.registry_patch.start()
        self.bars=[candle(T+i*D,high='101',low='99',close='100').model_dump(mode='json') for i in range(70)]
        for i in range(50,70):
            self.bars[i]=candle(T+i*D,opening='987654.321',high='987655',low='987653',close='987654.321').model_dump(mode='json')
        self.request['dataset'].update(limit=70,end=T+70*D)
        self.registration=dict(study_id='sealed-study-one',name='Chronological QA',strategy=dict(strategy_id='test',version=1),
            execution=self.request,split=dict(train_bars=30,validation_bars=20,holdout_bars=20,embargo_bars=0),prior_data_exposure='unknown')
        original=self.dataset
        def complete_dataset(query):
            data=original(query);data['end']=self.bars[-1]['end_time'];return data
        self.mock.side_effect=complete_dataset

    def tearDown(self):
        self.registry_patch.stop();self.tearDownBase()

    def register(self):
        response=self.client.post('/api/quant/validation/studies',json=self.registration)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def trial(self,partition,identifier=None,strategy_id='test'):
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
            request_id=identifier or partition+'-trial-one',strategy=dict(strategy_id=strategy_id,version=1),partition=partition))
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def lock(self):return self.client.post('/api/quant/validation/studies/sealed-study-one/selection',json=dict(
        strategy=dict(strategy_id='test',version=1),rationale='Predeclared manual candidate after train and tuning review.'))

    def test_sealed_data_never_enters_training_or_validation_outputs(self):
        study=self.register();self.assertEqual(study['holdout_state'],'sealed')
        self.assertNotIn('987654.321',json.dumps(study))
        train=self.trial('train');validation=self.trial('validation')
        for trial,end,count in [(train,T+30*D,30),(validation,T+50*D,20)]:
            self.assertEqual(trial['status'],'completed',trial)
            result=trial['result']['run'];self.assertEqual(len(result['settings']['bars']['ABCUSDT']),count)
            self.assertTrue(all(row['end_time']<=end for row in result['settings']['observations']['ABCUSDT']['1m']))
            self.assertNotIn('987654.321',json.dumps(trial))
            self.assertEqual(result['portfolio']['initial_cash'],'10000')
        self.assertEqual(len(validation['result']['run']['settings']['observations']['ABCUSDT']['1m']),50)
        self.assertEqual(validation['result']['run']['settings']['bars']['ABCUSDT'][0]['open_time'],T+30*D)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertNotIn('private',public);self.assertNotIn('987654.321',json.dumps(public))

    def test_selection_requires_successful_both_partitions_and_reveal_is_one_candidate_once(self):
        self.register()
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/holdout').status_code,409)
        self.trial('train');self.assertEqual(self.lock().status_code,422)
        self.trial('validation');selected=self.lock();self.assertEqual(selected.status_code,200,selected.text)
        self.assertEqual(selected.json()['holdout_state'],'locked_candidate_not_revealed')
        self.assertEqual(self.lock().json(),selected.json())
        rejected=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
            request_id='later-tuning',strategy=dict(strategy_id='test',version=1),partition='validation'))
        self.assertEqual(rejected.status_code,409)
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Evaluation cannot call provider')):
            final=self.client.post('/api/quant/validation/studies/sealed-study-one/holdout')
        self.assertEqual(final.status_code,200,final.text);outcome=final.json()
        self.assertEqual(outcome['status'],'completed',outcome)
        self.assertIn('987654.321',json.dumps(outcome))
        self.assertEqual(len(outcome['result']['run']['settings']['bars']['ABCUSDT']),20)
        with patch('app.quant.validation_api.evaluate_partition',side_effect=AssertionError('No second holdout execution')):
            self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/holdout').json(),outcome)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'exposed');self.assertEqual(len(public['trials']),3)

    def test_failures_are_recorded_and_identical_retry_does_not_recompute(self):
        self.register()
        with patch('app.quant.validation_api.evaluate_partition',side_effect=RuntimeError('controlled execution failure')) as execute:
            failed=self.trial('train');repeat=self.trial('train')
        self.assertEqual(failed,repeat);self.assertEqual(execute.call_count,1)
        self.assertEqual(failed['status'],'failed');self.assertIn('controlled execution failure',failed['error'])
        self.assertEqual(self.lock().status_code,422)

    def test_trial_identity_conflict_and_reserved_holdout_route(self):
        self.register();self.trial('train','same-request')
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
            request_id='same-request',strategy=dict(strategy_id='test',version=1),partition='validation'))
        self.assertEqual(response.status_code,409)
        for partition,identifier in [('holdout','some-request'),('train','final_holdout')]:
            response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
                request_id=identifier,strategy=dict(strategy_id='test',version=1),partition=partition))
            self.assertEqual(response.status_code,422)

    def test_registration_and_event_results_are_immutable_and_idempotent(self):
        first=self.register();calls=self.mock.call_count
        self.assertEqual(self.register(),first);self.assertEqual(self.mock.call_count,calls)
        self.trial('train')
        with closing(validation_db()) as db:
            for table in ['quant_validation_studies','quant_validation_events','quant_validation_results']:
                with self.assertRaises(sqlite3.IntegrityError):db.execute('DELETE FROM '+table)
        self.registration['name']='different registration'
        self.assertEqual(self.client.post('/api/quant/validation/studies',json=self.registration).status_code,409)

    def test_active_trial_blocks_selection_and_competing_candidate(self):
        self.register();started=Event();release=Event();original=api.evaluate_partition
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test release timed out')
            return original(*args)
        with patch('app.quant.validation_api.evaluate_partition',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.trial,'train')
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(self.lock().status_code,409)
                response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
                    request_id='competing-trial',strategy=dict(strategy_id='test',version=1),partition='validation'))
                self.assertEqual(response.status_code,409)
            finally:release.set()
            self.assertEqual(future.result(timeout=20)['status'],'completed')

    def test_altered_engine_requires_new_study_without_erasing_old_evidence(self):
        self.register();first=self.trial('train')
        with patch('app.quant.validation_api.engines',return_value={'changed':'engine'}):
            self.assertEqual(self.trial('train'),first)
            response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
                request_id='new-validation',strategy=dict(strategy_id='test',version=1),partition='validation'))
            self.assertEqual(response.status_code,409)

    def test_candidate_cannot_change_universe_or_add_uncollected_timeframe(self):
        self.register();changed=dict(self.saved['definition']);changed['symbols']=['XYZUSDT']
        save_version(SaveVersion(strategy_id='changed',definition=changed))
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
            request_id='changed-trial',strategy=dict(strategy_id='changed',version=1),partition='train'))
        self.assertEqual(response.status_code,422)
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json();self.assertFalse(public['trials'])
        changed['symbols']=['ABCUSDT'];changed['confirmation']=Predicate(timeframe='5m',field='close',value=0).model_dump(mode='json')
        save_version(SaveVersion(strategy_id='higher',definition=changed))
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/trials',json=dict(
            request_id='higher-trial',strategy=dict(strategy_id='higher',version=1),partition='train'))
        self.assertEqual(response.status_code,422)

    def test_embargo_bars_are_not_executed_but_past_feature_context_is_retained(self):
        self.bars.extend(candle(T+i*D,high='101',low='99',close='100').model_dump(mode='json') for i in range(70,74))
        self.registration['execution']['dataset'].update(limit=74,end=T+74*D)
        self.registration['split']['embargo_bars']=2
        study=self.register();bounds=study['manifest']['partitions']
        self.assertEqual(bounds['validation']['start'],T+32*D)
        self.assertEqual(bounds['holdout']['start'],T+54*D)
        result=self.trial('validation')['result']['run']
        self.assertEqual(result['execution_groups'][0]['bar_open'],T+32*D)
        self.assertEqual(result['execution_groups'][-1]['bar_end'],T+52*D)
        self.assertEqual(len(result['settings']['observations']['ABCUSDT']['1m']),52)

    def test_altered_future_holdout_cannot_change_earlier_decisions_or_fills(self):
        self.register();first=self.trial('train')['result']['run']
        self.registration['study_id']='sealed-study-two'
        for i in range(50,70):self.bars[i]=candle(T+i*D,opening='500',high='501',low='499',close='500').model_dump(mode='json')
        self.register()
        response=self.client.post('/api/quant/validation/studies/sealed-study-two/trials',json=dict(
            request_id='train-trial-one',strategy=dict(strategy_id='test',version=1),partition='train'))
        self.assertEqual(response.status_code,200,response.text);second=response.json()['result']['run']
        self.assertEqual(first['execution_groups'],second['execution_groups'])
        self.assertEqual(first['decisions'],second['decisions'])
        self.assertEqual(first['settings']['observations'],second['settings']['observations'])

    def test_prior_evaluated_final_window_is_flagged_instead_of_claiming_unseen(self):
        fixtures.BacktestApiTests.create(self)
        study=self.register()
        self.assertGreater(study['manifest']['prior_application_outcomes']['known_overlapping_evaluations'],0)
        self.assertIn('not certified',study['manifest']['holdout_claim'])

    def test_missing_primary_candle_prevents_sealing_incomplete_panel(self):
        del self.bars[10]
        response=self.client.post('/api/quant/validation/studies',json=self.registration)
        self.assertEqual(response.status_code,422)
        self.assertFalse(self.client.get('/api/quant/validation/studies').json()['studies'])

    def test_failed_final_attempt_is_exposed_and_cannot_be_silently_retried(self):
        self.register();self.trial('train');self.trial('validation');self.assertEqual(self.lock().status_code,200)
        with patch('app.quant.validation_api.evaluate_partition',side_effect=RuntimeError('controlled final failure')) as execute:
            first=self.client.post('/api/quant/validation/studies/sealed-study-one/holdout')
            second=self.client.post('/api/quant/validation/studies/sealed-study-one/holdout')
        self.assertEqual(first.json(),second.json());self.assertEqual(execute.call_count,1)
        self.assertEqual(first.json()['status'],'failed')
        self.assertEqual(self.client.get('/api/quant/validation/studies/sealed-study-one').json()['holdout_state'],'exposed')

    def test_outcomes_inspected_after_registration_are_flagged_at_reveal(self):
        study=self.register();self.assertEqual(study['manifest']['prior_application_outcomes']['known_overlapping_evaluations'],0)
        fixtures.BacktestApiTests.create(self)
        self.trial('train');self.trial('validation');self.assertEqual(self.lock().status_code,200)
        final=self.client.post('/api/quant/validation/studies/sealed-study-one/holdout').json()
        self.assertGreater(final['outcome_exposure_at_reveal']['known_overlapping_evaluations'],0)

    def test_concurrent_final_reveal_returns_running_state_without_second_execution(self):
        self.register();self.trial('train');self.trial('validation');self.assertEqual(self.lock().status_code,200)
        started=Event();release=Event();original=api.evaluate_partition
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test final release timed out')
            return original(*args)
        with patch('app.quant.validation_api.evaluate_partition',side_effect=slow) as execute,ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.client.post,'/api/quant/validation/studies/sealed-study-one/holdout')
            try:
                self.assertTrue(started.wait(10))
                concurrent=self.client.post('/api/quant/validation/studies/sealed-study-one/holdout')
                self.assertEqual(concurrent.status_code,200,concurrent.text)
                self.assertEqual(concurrent.json()['status'],'running')
                self.assertNotIn('result',concurrent.json())
            finally:release.set()
            self.assertEqual(future.result(timeout=20).json()['status'],'completed')
            self.assertEqual(execute.call_count,1)


class PrefixCoverageTests(unittest.TestCase):
    def test_incomplete_higher_frame_and_future_diagnostics_are_withheld(self):
        def bar(opened,close):
            result=candle(opened,opening=close,high=close,low=close,close=close).model_dump(mode='json')
            result['end_time']=opened+5*D;return result
        source=dict(schema=1,venue='binance',product='spot',symbol='ABCUSDT',interval='5m',start=T-5*D,end=T+10*D,
            bars=[bar(T-5*D,'100'),bar(T,'100'),bar(T+5*D,'777.77')],dataset_hash='original',
            source='explicit fixture',quality={'future_rejected_price':'777.77'})
        first=prefix_datasets({'ABCUSDT':{'5m':source}},T+7*D)['ABCUSDT']['5m']
        self.assertEqual(len(first['bars']),2)
        self.assertNotIn('777.77',json.dumps(first))
        self.assertEqual(first['quality']['expected_bars'],2)
        source['bars'][-1]=bar(T+5*D,'500');source['dataset_hash']='revised-future'
        second=prefix_datasets({'ABCUSDT':{'5m':source}},T+7*D)['ABCUSDT']['5m']
        self.assertEqual(first,second)
