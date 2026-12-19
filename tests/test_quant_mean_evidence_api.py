from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
from threading import Event
import json
import unittest
from unittest.mock import patch

from app.quant import mean_evidence_api as api
from app.quant.studentized_mean import StudentizedMeanPlan
from app.quant.portfolio_ledger import digest
from app.quant.strategy_registry import SaveVersion, save_version
from app.quant.validation_registry import events, validation_db
import test_quant_multiple_testing_api as fixtures
import test_quant_execution_model as candles


class MeanEvidenceTests(unittest.TestCase):
    setUpBase=fixtures.MultipleTestingApiTests.setUpBase
    tearDownBase=fixtures.MultipleTestingApiTests.tearDownBase
    tearDown=fixtures.MultipleTestingApiTests.tearDown
    dataset=fixtures.MultipleTestingApiTests.dataset
    register=fixtures.MultipleTestingApiTests.register
    trial=fixtures.MultipleTestingApiTests.trial
    lock=fixtures.MultipleTestingApiTests.lock
    source=fixtures.MultipleTestingApiTests.source

    def setUp(self):
        fixtures.MultipleTestingApiTests.setUp(self)
        self.search['inference_protocol']=StudentizedMeanPlan(replicates=999).model_dump(mode='json')
        self.request=dict(request_id='mean-evidence-one',source_optimizer_id='source-optimizer')

    def audit(self):
        response=self.client.post(self.root+'/mean-evidence',json=self.request)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def test_short_source_unavailable_baseline_public_summary_and_no_holdout_exposure(self):
        self.source();job=self.audit();self.assertEqual(job['status'],'completed',job)
        self.assertTrue(job['fixed_family']);self.assertTrue(job['complete_recorded_family'])
        self.assertEqual(len(job['candidate_panel']),2)
        for row in job['result']['candidates']:
            self.assertEqual(row['studentized']['status'],'unavailable')
            self.assertIn('120 native returns',row['studentized']['reason'])
        self.assertFalse(job['result']['calibration']['production_eligible'])
        for source in job['source_candidates']:
            self.assertEqual(len(source['source_equity']),31)
            self.assertEqual(source['source_equity'][0]['equity'],'10000')
        self.assertNotIn('987654.321',json.dumps(job))
        public=self.client.get(self.root).json()
        self.assertEqual(public['holdout_state'],'sealed')
        self.assertEqual(public['mean_evidence_jobs'][0]['protocol_hash'],job['inference_protocol']['protocol_hash'])
        self.assertNotIn('candidate_panel',public['mean_evidence_jobs'][0])
        coverage=self.client.get(self.root+'/experiment-coverage').json()
        self.assertIn(dict(kind='mean_evidence',request_id=self.request['request_id'],status='completed'),coverage['recorded_research_jobs'])

    def test_missing_protocol_or_posthoc_override_is_rejected_before_acceptance(self):
        self.search.pop('inference_protocol');self.source()
        response=self.client.post(self.root+'/mean-evidence',json=self.request)
        self.assertEqual(response.status_code,422,response.text)
        self.assertIn('retroactively',response.text)
        for override in ('plan','inference_protocol'):
            response=self.client.post(self.root+'/mean-evidence',json={**self.request,override:{'seed':5}})
            self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(self.client.get(self.root).json()['mean_evidence_jobs'],[])

    def test_retry_conflict_and_historical_replay_after_later_exposure_and_lock(self):
        self.source();job=self.audit()
        with patch.object(api,'calculate',side_effect=AssertionError('No repeated accepted calculation')):
            self.assertEqual(self.audit(),job)
        changed={**self.request,'source_optimizer_id':'another-source'}
        self.assertEqual(self.client.post(self.root+'/mean-evidence',json=changed).status_code,409)
        self.trial('train');self.trial('validation');self.assertEqual(self.lock().status_code,200)
        self.assertEqual(self.audit(),job)
        self.request['request_id']='after-lock-evidence'
        self.assertEqual(self.client.post(self.root+'/mean-evidence',json=self.request).status_code,409)
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('No providers during replay')):
            response=self.client.post(self.root+'/mean-evidence/'+job['request_id']+'/replay')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['candidate_series_verified'],2)

    def test_duplicate_invalid_failed_and_adaptive_families_are_not_filtered(self):
        self.search['search'].update(dimensions=[dict(path='/risk/stop_loss_pct',values=['2',2,'-1'])],max_candidates=3)
        self.source();job=self.audit()
        self.assertEqual([r['status'] for r in job['attempts']],['completed','duplicate','invalid'])
        self.assertFalse(job['complete_recorded_family'])
        self.assertIn('predeclared-family',job['result']['candidates'][0]['studentized']['reason'])
        self.search['request_id']='adaptive-source-one'
        self.search['search'].update(method='bayesian',dimensions=[dict(path='/risk/max_holding_bars',values=[3,4,5,6])],initial_points=2,max_candidates=3)
        response=self.client.post(self.root+'/optimizer',json=self.search);self.assertEqual(response.status_code,200,response.text)
        self.request.update(request_id='adaptive-evidence-one',source_optimizer_id='adaptive-source-one')
        job=self.audit();self.assertFalse(job['fixed_family'])
        self.assertTrue(all(r['studentized']['status']=='unavailable' for r in job['result']['candidates']))

    def test_running_job_blocks_other_research_and_terminal_failure_is_retained(self):
        self.source();started=Event();release=Event()
        def slow(*args):
            started.set()
            if not release.wait(30):raise RuntimeError('Test release timeout')
            raise RuntimeError('Deliberate calculation failure')
        with patch.object(api,'calculate',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.audit)
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(self.audit()['status'],'running')
                other={**self.request,'request_id':'concurrent-evidence'}
                self.assertEqual(self.client.post(self.root+'/mean-evidence',json=other).status_code,409)
                self.assertEqual(self.lock().status_code,409)
                self.assertEqual(self.client.post(self.root+'/trials',json=dict(request_id='concurrent-trial',strategy=dict(strategy_id='test',version=1),partition='train')).status_code,409)
            finally:release.set()
            job=future.result(timeout=30)
        self.assertEqual(job['status'],'failed');self.assertIn('Deliberate',job['error'])
        self.assertEqual(self.audit(),job)
        self.assertEqual(self.client.post(self.root+'/mean-evidence/'+job['request_id']+'/replay').status_code,409)

    def test_replay_rejects_environment_source_and_result_changes(self):
        self.source();job=self.audit();url=self.root+'/mean-evidence/'+job['request_id']+'/replay'
        with patch('app.quant.inference_protocol.numerical_environment',return_value={}):
            self.assertEqual(self.client.post(url).status_code,422)
        changed=deepcopy(job);changed['result']['hypothesis']='changed'
        with patch.object(api,'get_mean_evidence',return_value=changed):
            self.assertEqual(self.client.post(url).status_code,409)
        changed=deepcopy(job);changed['candidate_panel'][0]['equity'][0]['equity']='9000'
        with patch.object(api,'get_mean_evidence',return_value=changed):
            self.assertEqual(self.client.post(url).status_code,409)
        self.assertEqual(self.client.get(self.root+'/mean-evidence/missing-job').status_code,404)
        with patch.object(api._slots,'acquire',return_value=False):
            self.assertEqual(self.client.post(url).status_code,429)

    def test_empty_failed_family_has_explicit_unavailability(self):
        self.register()
        with patch('app.quant.optimizer_api.evaluate_window',side_effect=RuntimeError('Execution failure')):
            response=self.client.post(self.root+'/optimizer',json=self.search)
        self.assertEqual(response.status_code,200,response.text)
        job=self.audit();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(job['candidate_panel'],[]);self.assertEqual(len(job['attempts']),2)
        self.assertEqual(job['result']['holm']['status'],'unavailable')
        self.assertFalse(job['result']['calibration']['production_eligible'])

    def test_budget_and_global_slots_reject_before_acceptance(self):
        self.source()
        with patch.object(api._slots,'acquire',return_value=False):
            self.assertEqual(self.client.post(self.root+'/mean-evidence',json=self.request).status_code,429)
        with patch.object(api,'mean_evidence_jobs',return_value=[dict(request_id='existing-'+str(i)) for i in range(10)]):
            response=self.client.post(self.root+'/mean-evidence',json=self.request)
        self.assertEqual(response.status_code,422,response.text)
        self.assertIn('budget',response.text)
        self.assertEqual(self.client.get(self.root).json()['mean_evidence_jobs'],[])

    def test_adequate_daily_executions_compute_all_resamples_and_replay_exactly(self):
        # Synthetic fixture through real saved strategies, financial execution,
        # independent performance reconciliation and HTTP persistence, not prices
        # substituted directly into the inference endpoint.
        definition=json.loads(json.dumps(self.saved['definition']).replace('"1m"','"1d"'))
        definition['risk'].update(stop_loss_pct='10',take_profit_pct=None,max_holding_bars=5)
        save_version(SaveVersion(strategy_id='daily-mean',definition=definition))
        day=86400000;self.bars=[]
        for i in range(520):
            close=str(Decimal(100)+Decimal(i%9-4)/10)
            bar=candles.candle(candles.T+i*day,high='101',low='99',close=close).model_dump(mode='json')
            bar['end_time']=candles.T+(i+1)*day;self.bars.append(bar)
        self.mock.side_effect=lambda query:dict(bars=self.bars,start=candles.T,end=candles.T+520*day,
            dataset_hash=digest(self.bars),product='spot',symbol=query.symbol,interval='1d',
            source='Synthetic daily execution fixture, not market evidence',quality=dict(missing_count=0),status='available')
        self.registration['strategy']=dict(strategy_id='daily-mean',version=1)
        self.registration['split'].update(train_bars=480)
        self.registration['execution']['dataset'].update(interval='1d',limit=520,end=candles.T+520*day)
        self.search['base_strategy']=self.registration['strategy']
        self.search['search'].update(dimensions=[dict(path='/risk/max_holding_bars',values=[3,5,7])],max_candidates=3)
        self.source();job=self.audit();result=job['result']
        self.assertEqual(result['source']['sample_returns'],480)
        self.assertEqual(result['holm']['status'],'available',result['holm'])
        self.assertTrue(result['calibration']['settings_match_synthetic_profile'])
        self.assertFalse(result['calibration']['production_eligible'])
        for row in result['candidates']:
            method=row['studentized'];self.assertEqual(method['status'],'available',method)
            self.assertEqual(len(method['null_pivots']),999)
            self.assertEqual(len(method['resample_hac_se_standardized']),999)
            self.assertEqual(method['failed_replicates'],[])
            self.assertGreaterEqual(method['p_value'],1/1000)
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Replay cannot use providers')):
            response=self.client.post(self.root+'/mean-evidence/'+job['request_id']+'/replay')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['candidate_series_verified'],3)
