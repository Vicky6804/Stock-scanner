import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.quant.strategy_rules import (Predicate,RuleGroup,RuleReference,StrategyDefinition,RuleEvaluator)
from app.quant.strategy_registry import SaveVersion,save_version,get_version,list_versions,registry_db,templates,validate_definition
from app.quant.strategy_preview import PreviewRequest,preview_version
from test_quant_research_labs import candles,START,STEP


def definition(**changes):
    body=dict(name='Deterministic rule test',hypothesis='Completed close strength may continue after the decision.',
        symbols=['BTCUSDT'],assumptions=['Test-only deterministic data.'],failure_scenarios=['Whipsaws.'],
        timeframe='1m',entry=Predicate(timeframe='1m',field='close',value=100))
    body.update(changes)
    return StrategyDefinition(**body)


class RuleTests(unittest.TestCase):
    def rows(self,values):return [dict(end_time=START+(i+1)*STEP,close=value,ema_20=2) for i,value in enumerate(values)]

    def test_comparisons_crossover_and_rhs_use_completed_asof(self):
        rows=self.rows([1,2,3,1]);evaluator=RuleEvaluator({'1m':rows})
        condition=Predicate(timeframe='1m',field='close',operator='crossabove',rhs_field='ema_20')
        self.assertTrue(evaluator.evaluate(condition,START+3*STEP)[0])
        self.assertFalse(evaluator.evaluate(condition,START+2*STEP)[0])
        self.assertIsNone(evaluator.evaluate(condition,START+STEP)[0])
        self.assertIsNone(evaluator.evaluate(condition,START+5*STEP)[0])
        self.assertTrue(evaluator.evaluate(Predicate(timeframe='1m',field='close',operator='between',value=[2,3]),START+3*STEP)[0])
        prefix=RuleEvaluator({'1m':rows[:3]})
        self.assertEqual(prefix.evaluate(condition,START+3*STEP),evaluator.evaluate(condition,START+3*STEP))
        rows[2]['close']=-100
        self.assertTrue(evaluator.evaluate(condition,START+3*STEP)[0])

    def test_temporal_operators_and_prior_only_percentile(self):
        evaluator=RuleEvaluator({'1m':self.rows([1,2,3,4])})
        for operator in ['rising','rollingmax']:
            self.assertTrue(evaluator.evaluate(Predicate(timeframe='1m',field='close',operator=operator,periods=3),START+4*STEP)[0])
        percentile=Predicate(timeframe='1m',field='close',operator='percentile_gte',periods=3,value=100)
        passed,evidence=evaluator.evaluate(percentile,START+4*STEP)
        self.assertTrue(passed);self.assertEqual(evidence['percentile'],100)
        flat=RuleEvaluator({'1m':self.rows([3,3,3,3])})
        self.assertEqual(flat.evaluate(percentile,START+4*STEP)[1]['percentile'],50)
        self.assertFalse(flat.evaluate(Predicate(timeframe='1m',field='close',operator='rising',periods=3),START+4*STEP)[0])

    def test_unknown_logic_refs_and_gaps(self):
        rows=self.rows([1,None,3]);evaluator=RuleEvaluator({'1m':rows}, {'valid':Predicate(timeframe='1m',field='close',value=0)})
        condition=Predicate(timeframe='1m',field='close',value=0)
        negated=RuleGroup(kind='not',children=[RuleReference(name='valid')])
        self.assertIsNone(evaluator.evaluate(negated,START+2*STEP)[0])
        self.assertFalse(evaluator.evaluate(RuleGroup(children=[condition,Predicate(timeframe='1m',field='ema_20',value=5)]),START+2*STEP)[0])
        self.assertTrue(evaluator.evaluate(RuleGroup(kind='any',children=[condition,Predicate(timeframe='1m',field='ema_20',value=0)]),START+2*STEP)[0])
        rows[2]['end_time']+=STEP
        evaluator=RuleEvaluator({'1m':rows})
        self.assertIsNone(evaluator.evaluate(Predicate(timeframe='1m',field='ema_20',operator='crossabove',value=1),START+4*STEP)[0])

    def test_higher_frames_reject_future_and_stale_observations(self):
        evaluator=RuleEvaluator({'5m':[dict(end_time=START+5*STEP,close=2),dict(end_time=START+10*STEP,close=0)]})
        rule=Predicate(timeframe='5m',field='close',value=1)
        self.assertIsNone(evaluator.evaluate(rule,START+4*STEP)[0])
        self.assertTrue(evaluator.evaluate(rule,START+9*STEP)[0])
        self.assertFalse(evaluator.evaluate(rule,START+10*STEP)[0])
        self.assertIsNone(evaluator.evaluate(rule,START+15*STEP)[0])

    def test_contract_rejects_unsafe_or_ambiguous_rules(self):
        for body in [dict(field='unknown',value=1),dict(field='close',value=1,rhs_field='ema_20'),
                     dict(field='close',operator='between',value=[3,2]),dict(field='close',operator='percentile_gte',value=101)]:
            with self.assertRaises(ValueError):Predicate(**body)
        with self.assertRaises(ValueError):definition(direction='short')
        with self.assertRaises(ValueError):definition(blocks={'loop':RuleReference(name='loop')})
        with self.assertRaises(ValueError):definition(entry=RuleReference(name='absent'))
        with self.assertRaises(ValueError):definition(timeframe='1h') # Entry is a lower 1m rule.
        self.assertTrue(all(StrategyDefinition.model_validate(value) for value in templates().values()))
        with self.assertRaises(ValueError):RuleEvaluator({'1m':[dict(end_time=2),dict(end_time=1)]})


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'strategy.sqlite3'
        self.patch=patch('app.quant.strategy_registry.service',return_value=SimpleNamespace(store=SimpleNamespace(connect=lambda:sqlite3.connect(self.path,timeout=10))))
        self.patch.start()

    def tearDown(self):self.patch.stop();self.temp.cleanup()

    def test_append_only_idempotency_versions_and_clone_identity(self):
        first=save_version(SaveVersion(strategy_id='test',definition=definition()))
        replay=save_version(SaveVersion(strategy_id='test',definition=definition()))
        self.assertTrue(replay['idempotent']);self.assertEqual(first['content_hash'],replay['content_hash'])
        changed=definition(name='Second immutable definition')
        with self.assertRaises(HTTPException) as error:save_version(SaveVersion(strategy_id='test',definition=changed))
        self.assertEqual(error.exception.status_code,409)
        second=save_version(SaveVersion(strategy_id='test',expected_parent_hash=first['content_hash'],definition=changed))
        self.assertEqual(second['version'],2)
        self.assertEqual(get_version('test',1)['definition'],first['definition'])
        clone=save_version(SaveVersion(strategy_id='cloned',definition=definition()))
        self.assertEqual(clone['content_hash'],first['content_hash'])
        with closing(registry_db()) as db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute('UPDATE strategy_versions SET version=99')
            with self.assertRaises(sqlite3.IntegrityError):db.execute('DELETE FROM strategy_versions')

    def test_concurrent_edits_have_one_winner_without_overwrite(self):
        first=save_version(SaveVersion(strategy_id='race',definition=definition()))
        barrier=Barrier(2)
        def writer(name):
            barrier.wait(timeout=5)
            try:return save_version(SaveVersion(strategy_id='race',expected_parent_hash=first['content_hash'],definition=definition(name=name)))['version']
            except HTTPException as error:return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:outcomes=list(pool.map(writer,['Concurrent one','Concurrent two']))
        self.assertEqual(sorted(outcomes),[2,409])
        self.assertEqual(len(list_versions('race')['versions']),2)
        self.assertEqual(get_version('race',1)['content_hash'],first['content_hash'])

    def test_exact_dataset_preview_explanations_and_replay(self):
        saved=save_version(SaveVersion(strategy_id='preview',definition=definition()))
        bars=candles(30)
        dataset=dict(bars=[c.model_dump(mode='json') for c in bars],start=START,end=START+30*STEP,dataset_hash='test-fixture')
        request=PreviewRequest(dataset={'interval':'1m','limit':30})
        with patch('app.quant.strategy_preview.candles',return_value=dataset) as collector:
            first=preview_version('preview',1,request)
            self.assertEqual(collector.call_args.args[0].end%STEP,0)
            replay=preview_version('preview',1,PreviewRequest.model_validate({'dataset':first['settings']}))
        self.assertEqual(first['evaluation_hash'],replay['evaluation_hash'])
        self.assertEqual(first['strategy_hash'],saved['content_hash'])
        self.assertEqual(first['counts'],dict(passed=29,rejected=1,unknown=0))
        self.assertEqual(first['decisions'][0]['entry_evidence']['entry']['observed'],100)
        self.assertIn('not trades',first['limitations'][0])
        with self.assertRaises(HTTPException):preview_version('preview',1,PreviewRequest(dataset={'symbol':'ETHUSDT','interval':'1m'}))

    def test_draft_validation_does_not_persist(self):
        with patch('app.quant.strategy_registry.registry_db',side_effect=AssertionError('Validation must not touch storage')):
            validated=validate_definition(definition())
        self.assertIn('not saved',validated['status'])
        self.assertEqual(validated['definition']['symbols'],['BTCUSDT'])

    def test_explicit_replay_uses_canonical_provider_clock_and_bounds_work(self):
        save_version(SaveVersion(strategy_id='clock',definition=definition()))
        bars=candles(30);end=START+30*STEP
        dataset=dict(bars=[c.model_dump(mode='json') for c in bars],start=START,end=end,dataset_hash='provider-validated-fixture')
        request=PreviewRequest(dataset={'interval':'1m','limit':30,'start':START,'end':end})
        with patch('app.quant.strategy_preview.utc_ms',return_value=end-2000),patch('app.quant.strategy_preview.candles',return_value=dataset):
            result=preview_version('clock',1,request)
        self.assertEqual(len(result['decisions']),30)
        oversized=PreviewRequest(dataset={'interval':'1m','start':START,'end':START+2000*STEP})
        with patch('app.quant.strategy_preview.candles') as collector:
            with self.assertRaises(HTTPException) as error:preview_version('clock',1,oversized)
            self.assertEqual(error.exception.status_code,422);collector.assert_not_called()


class TemplateCatalogTests(unittest.TestCase):
    def test_every_template_documents_hypothesis_data_rules_and_failures(self):
        from app.quant.strategy_registry import research_templates
        executable=templates()
        self.assertEqual(len(executable),11)
        for key,value in executable.items():
            self.assertTrue(value['hypothesis'] and value['failure_scenarios'] and value['assumptions'],key)
            self.assertIsNotNone(value['entry']);self.assertIsNotNone(value['exit'])
        research=research_templates()
        self.assertEqual(set(research),{'relative_strength_rotation','cross_sectional_momentum','pairs_trading','funding_basis','order_flow_imbalance'})
        for key,value in research.items():
            for field in ('hypothesis','required_data','entry_rules','exit_rules','assumptions','risk_conditions','failure_scenarios','lab'):
                self.assertTrue(value[field],(key,field))


class BothDirectionSchemaTests(unittest.TestCase):
    def test_both_requires_short_entry_and_single_direction_serialization_is_unchanged(self):
        from test_quant_position_lifecycle import definition
        from app.quant.strategy_rules import StrategyDefinition
        body=definition().model_dump(mode='json')
        self.assertNotIn('short_entry',body);self.assertNotIn('short_exit',body)
        perp=dict(body,product='perpetual')
        with self.assertRaises(ValueError):StrategyDefinition.model_validate(dict(perp,direction='both'))
        with self.assertRaises(ValueError):StrategyDefinition.model_validate(dict(perp,direction='long',short_entry=body['entry']))
        both=StrategyDefinition.model_validate(dict(perp,direction='both',short_entry=body['entry'],short_exit=body['entry']))
        dumped=both.model_dump(mode='json');self.assertIn('short_entry',dumped)
        self.assertEqual(StrategyDefinition.model_validate(dumped),both)
