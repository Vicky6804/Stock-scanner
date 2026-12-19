"""Pre-outcome protocol identity, resource limits and execution ownership."""
from contextlib import closing
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.quant import inference_protocol as protocol
from app.quant.optimizer_api import OptimizerRequest, optimizer_request_hash, verify_optimizer_protocol
from app.quant.parameter_walk_forward_api import ParameterWalkForwardRequest, parameter_request_payload
from app.quant.portfolio_ledger import LedgerError, digest
from app.quant.studentized_mean import StudentizedMeanPlan
from app.quant.validation_registry import validation_db, events
import test_quant_optimizer_api as optimizer_fixture
import test_quant_parameter_walk_forward as fold_fixture


class ProtocolTests(unittest.TestCase):
    def test_bound_identity_rejects_settings_and_environment_changes(self):
        plan=StudentizedMeanPlan(replicates=999)
        binding=protocol.bind_protocol(plan)
        self.assertEqual(protocol.verify_protocol(binding),plan)
        changed=deepcopy(binding);changed['plan']['seed']+=1
        with self.assertRaisesRegex(LedgerError,'immutable identity'):protocol.verify_protocol(changed)
        with patch.object(protocol,'numerical_environment',return_value={'numpy':'different'}):
            with self.assertRaisesRegex(LedgerError,'environment changed'):protocol.verify_protocol(binding)

    def test_embedded_certificate_does_not_read_mutable_disk_on_replay(self):
        binding=protocol.bind_protocol(StudentizedMeanPlan())
        with patch.object(protocol,'CERTIFICATE',None):
            self.assertEqual(protocol.verify_protocol(binding),StudentizedMeanPlan())
        changed=deepcopy(binding);changed['validation_certificate']['status']='unverified'
        changed['validation_certificate_hash']=digest(changed['validation_certificate'])
        changed['protocol_hash']=digest({k:v for k,v in changed.items() if k!='protocol_hash'})
        with self.assertRaisesRegex(LedgerError,'validation evidence'):protocol.verify_protocol(changed)

    def test_work_limit_is_checked_before_execution(self):
        plan=StudentizedMeanPlan(replicates=999)
        protocol.preflight_protocol(plan,3,480)
        with self.assertRaisesRegex(LedgerError,'500million'):protocol.preflight_protocol(plan,100,20000)
        protocol.preflight_protocol(None,100,20000)

    def test_optional_field_preserves_both_legacy_hash_formats(self):
        body=dict(request_id='legacy-protocol-test',base_strategy=dict(strategy_id='test',version=1),
            search=dict(method='grid',dimensions=[dict(path='/risk/max_holding_bars',values=[3,6])],max_candidates=2))
        request=OptimizerRequest.model_validate(body)
        legacy=request.model_dump(mode='json');legacy.pop('inference_protocol');legacy.pop('robust_region')
        self.assertEqual(optimizer_request_hash(request),digest(legacy))
        fold=ParameterWalkForwardRequest.model_validate(body)
        old_fold=fold.model_dump(mode='json');old_fold.pop('inference_protocol')
        self.assertEqual(parameter_request_payload(fold),old_fold)
        self.assertIn('robust_region',old_fold)
        declared=request.model_copy(update={'inference_protocol':StudentizedMeanPlan()})
        self.assertNotEqual(optimizer_request_hash(request),optimizer_request_hash(declared))


class OptimizerProtocolTests(unittest.TestCase):
    setUp=optimizer_fixture.OptimizerApiTests.setUp
    setUpBase=optimizer_fixture.OptimizerApiTests.setUpBase
    tearDownBase=optimizer_fixture.OptimizerApiTests.tearDownBase
    tearDown=optimizer_fixture.OptimizerApiTests.tearDown
    dataset=optimizer_fixture.OptimizerApiTests.dataset
    register=optimizer_fixture.OptimizerApiTests.register
    run_search=optimizer_fixture.OptimizerApiTests.run_search

    def test_protocol_precedes_all_trials_and_replays_without_provider(self):
        self.register();self.search['inference_protocol']=StudentizedMeanPlan(replicates=999).model_dump(mode='json')
        job=self.run_search();self.assertEqual(job['status'],'completed',job)
        self.assertEqual(verify_optimizer_protocol(job).replicates,999)
        with closing(validation_db()) as db:history=events(db,'sealed-study-one')
        accepted=next(e for e in history if e['kind']=='optimizer_started')
        trials=[e for e in history if e['kind']=='trial_started']
        self.assertEqual(len(trials),2)
        self.assertTrue(all(accepted['sequence']<e['sequence'] for e in trials))
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Replay cannot use providers')):
            response=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer/'+job['request_id']+'/replay')
        self.assertEqual(response.status_code,200,response.text)
        changed=deepcopy(job);changed['request_hash']='0'*64
        with self.assertRaisesRegex(LedgerError,'request identity'):verify_optimizer_protocol(changed)
        self.search['inference_protocol']['seed']+=1
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/optimizer',json=self.search)
        self.assertEqual(response.status_code,409,response.text)


class FoldProtocolTests(unittest.TestCase):
    setUp=fold_fixture.ParameterWalkForwardTests.setUp
    tearDown=fold_fixture.ParameterWalkForwardTests.tearDown
    setUpBaseFixture=fold_fixture.ParameterWalkForwardTests.setUpBaseFixture
    setUpBase=fold_fixture.ParameterWalkForwardTests.setUpBase
    tearDownBase=fold_fixture.ParameterWalkForwardTests.tearDownBase
    dataset=fold_fixture.ParameterWalkForwardTests.dataset
    register=fold_fixture.ParameterWalkForwardTests.register
    run_parameter_job=fold_fixture.ParameterWalkForwardTests.run_parameter_job

    def test_parent_protocol_propagates_to_each_training_search(self):
        self.register();self.request['inference_protocol']=StudentizedMeanPlan(replicates=999).model_dump(mode='json')
        job=self.run_parameter_job();self.assertEqual(job['status'],'completed',job)
        for fold in job['result']['folds']:
            child=self.client.get('/api/quant/validation/studies/sealed-study-one/optimizer/'+fold['search_request_id']).json()
            self.assertEqual(verify_optimizer_protocol(child).model_dump(mode='json'),self.request['inference_protocol'])
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Replay cannot use providers')):
            response=self.client.post('/api/quant/validation/studies/sealed-study-one/parameter-walk-forward/'+job['request_id']+'/replay')
        self.assertEqual(response.status_code,200,response.text)
