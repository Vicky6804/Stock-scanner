from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal,localcontext
from threading import Event
import unittest
from unittest.mock import patch

from app.quant import stress_api as api
from app.quant.strategy_registry import save_version,SaveVersion
import test_quant_walk_forward as fixtures
import test_quant_chronological_validation as chronological


class StressApiTests(unittest.TestCase):
    tearDown=fixtures.WalkForwardApiTests.tearDown
    setUpBaseFixture=fixtures.WalkForwardApiTests.setUpBaseFixture
    setUpBase=fixtures.WalkForwardApiTests.setUpBase
    tearDownBase=fixtures.WalkForwardApiTests.tearDownBase
    dataset=fixtures.WalkForwardApiTests.dataset
    register=fixtures.WalkForwardApiTests.register
    trial=chronological.ChronologicalValidationTests.trial

    def setUp(self):
        fixtures.WalkForwardApiTests.setUp(self)
        self.request=dict(request_id='stress-job-one',source_trial_id='train-trial-one',plan=dict(
            costs=[dict(label='fees_2x',fee_multiplier='2'),dict(label='slippage_add',slippage_add_bps='10')],
            cross_symbol=False,include_regimes=False))

    def source(self):self.register();return self.trial('train',strategy_id='long-candidate')

    def run_stress(self):
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/stress',json=self.request)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def detailed(self,row):return self.client.get('/api/quant/validation/studies/sealed-study-one/trials/'+row['request_id']).json()

    def test_real_cost_reexecution_baseline_exact_finances_independent_fees_and_replay(self):
        source=self.source();job=self.run_stress();self.assertEqual(job['status'],'completed',job)
        result=job['result'];self.assertTrue(result['baseline_reproduced']);self.assertEqual(result['verified_cases'],3)
        baseline,fees,slip=result['cases'];original=source['result']['run'];actual=self.detailed(baseline)['result']['run']
        for key in api.FINANCIAL_KEYS:self.assertEqual(actual[key],original[key],key)
        self.assertLess(Decimal(fees['summary']['total_return_pct']),Decimal(baseline['summary']['total_return_pct']))
        self.assertGreater(Decimal(fees['fees_quote']),Decimal(baseline['fees_quote']))
        self.assertLess(Decimal(slip['summary']['total_return_pct']),Decimal(baseline['summary']['total_return_pct']))
        detailed=self.detailed(fees)['result']['run']
        with localcontext() as context:
            context.prec=50;expected=sum((Decimal(e['receipt']['quantity'])*Decimal(e['receipt']['price'])*Decimal('20')/10000 for e in detailed['order_events'] if e['status']=='fill'),Decimal(0))
        self.assertEqual(Decimal(fees['fees_quote']),expected)
        self.assertNotEqual(fees['run_hash'],baseline['run_hash']);self.assertIsNotNone(fees['comparison'])
        public=self.client.get('/api/quant/validation/studies/sealed-study-one').json()
        self.assertEqual(public['holdout_state'],'sealed');self.assertIsNone(public['selection'])
        self.assertNotIn('frozen_training_datasets',public['stress_jobs'][0]);self.assertNotIn('987654.321',str(job))
        with patch('app.quant.backtest_api.candles',side_effect=AssertionError('Replay cannot call providers')):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/stress/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(replay.json()['cases_verified'],3)
        with patch('app.quant.stress_api.execute_stress',side_effect=AssertionError('No duplicate stress execution')):
            self.assertEqual(self.run_stress(),job)

    def test_isolated_symbols_and_confirmed_regime_cases_keep_coverage_and_no_activity_explicit(self):
        definition=deepcopy(self.saved['definition']);definition['symbols']=['ABCUSDT','XYZUSDT'];definition['risk']['max_holding_bars']=5
        save_version(SaveVersion(strategy_id='panel-candidate',definition=definition))
        self.registration['strategy']=dict(strategy_id='panel-candidate',version=1)
        self.registration['execution']['instruments']['XYZUSDT']=deepcopy(self.registration['execution']['instruments']['ABCUSDT'])
        self.register();self.trial('train',strategy_id='panel-candidate')
        self.request['plan'].update(costs=[],cross_symbol=True,include_regimes=True,regime_axis='direction')
        job=self.run_stress();self.assertEqual(job['status'],'completed',job)
        rows=job['result']['cases'];self.assertEqual(len(rows),6)
        context=job['result']['baseline_regime'];self.assertEqual(context['reference_symbol'],'ABCUSDT')
        self.assertEqual(context['known_periods']+context['unknown_periods'],70)
        self.assertTrue(context['reconciliation']['reconciled'])
        baseline=self.detailed(rows[0])['result']['run']['portfolio']
        self.assertEqual(Decimal(context['reconciliation']['grouped_net_pnl_quote']),Decimal(baseline['equity'])-Decimal(baseline['initial_cash']))
        self.assertEqual(job['result']['verified_cases'],6)
        for row in [r for r in rows if r['kind']=='symbol']:
            trial=self.detailed(row)['result']['run']
            self.assertEqual(trial['settings']['definition']['symbols'],[row['symbol']]);self.assertEqual(list(trial['datasets']),[row['symbol']])
            self.assertEqual(trial['portfolio']['initial_cash'],'10000');self.assertIsNone(row['comparison'])
        regimes=[r for r in rows if r['kind']=='regime'];self.assertEqual(len(regimes),3)
        self.assertTrue(any(r['activity']=='no_activity' for r in regimes))
        for row in regimes:
            self.assertEqual(len(row['regime_coverage']),2)
            for c in row['regime_coverage']:self.assertEqual(c['known_observations']+c['unknown_observations'],70)
            run=self.detailed(row)['result']['run']
            self.assertTrue(all(b['end_time']<=run['execution_window']['end'] for frames in run['datasets'].values() for d in frames.values() for b in d['bars']))

    def test_zero_cost_duplicates_and_hard_cap_rejections_retain_their_slots(self):
        self.source();self.request['plan']['costs']=[dict(label='zero_slip_times_two',slippage_multiplier='2'),dict(label='over_fee',fee_multiplier='10',fee_add_bps='100')]
        job=self.run_stress();self.assertEqual(job['status'],'completed',job)
        self.assertEqual([r['status'] for r in job['result']['cases']],['completed','duplicate','completed'])
        # Base fee10*10+100 reaches the valid200bps limit; the generated cost remains exact.
        self.assertEqual(job['generated']['cases'][2]['definition']['execution']['fee_bps_per_side'],'200')
        self.request['request_id']='stress-over-cap';self.request['plan']['costs']=[dict(label='over_fee',fee_multiplier='10',fee_add_bps='100')]
        # A base with a higher immutable fee produces a visible invalid case.
        definition=deepcopy(self.saved['definition']);definition['execution']['fee_bps_per_side']='20'
        save_version(SaveVersion(strategy_id='higher-fee',definition=definition));self.trial('train','higher-fee-source',strategy_id='higher-fee')
        self.request['source_trial_id']='higher-fee-source';job=self.run_stress()
        self.assertEqual([r['status'] for r in job['result']['cases']],['completed','invalid'])

    def test_failed_baseline_blocks_all_comparisons_and_is_not_retried(self):
        self.source();original=api.case_evaluation
        def changed(*args):
            result=original(*args);result['run']['portfolio']['equity']='999999';return result
        with patch('app.quant.stress_api.case_evaluation',side_effect=changed) as execute:
            first=self.run_stress();second=self.run_stress()
        self.assertEqual(first,second);self.assertEqual(first['status'],'failed');self.assertEqual(execute.call_count,1)
        self.assertFalse(first['result']['baseline_reproduced'])
        self.assertTrue(all(r['status']=='blocked_baseline' for r in first['result']['cases'][1:]))

    def test_case_failure_preserves_partial_coverage_and_never_supplies_zero_return(self):
        self.source();original=api.case_evaluation
        def fail_cost(stored,parent,case,*args):
            if case['kind']=='cost':raise RuntimeError('controlled stressed execution failure')
            return original(stored,parent,case,*args)
        with patch('app.quant.stress_api.case_evaluation',side_effect=fail_cost):job=self.run_stress()
        self.assertEqual(job['status'],'completed');self.assertEqual(job['result']['verified_cases'],1)
        self.assertEqual(job['result']['coverage'],'incomplete_execution_coverage')
        self.assertTrue(all(r['status']=='failed' and 'summary' not in r for r in job['result']['cases'][1:]))

    def test_active_parent_blocks_other_research_and_final_lock(self):
        self.source();started=Event();release=Event();original=api.execute_stress
        def slow(*args):
            started.set()
            if not release.wait(20):raise RuntimeError('Test release timed out')
            return original(*args)
        with patch('app.quant.stress_api.execute_stress',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.run_stress)
            try:
                self.assertTrue(started.wait(10));self.assertEqual(self.run_stress()['status'],'running')
                response=self.client.post('/api/quant/validation/studies/sealed-study-one/selection',json=dict(
                    strategy=dict(strategy_id='long-candidate',version=1),rationale='Stress must finish before final candidate selection.'))
                self.assertEqual(response.status_code,409)
            finally:release.set()
            self.assertEqual(future.result(timeout=30)['status'],'completed')

    def test_tuning_source_conflicting_policy_and_tampered_report_fail_explicitly(self):
        self.source();self.trial('validation',strategy_id='long-candidate');self.request['source_trial_id']='validation-trial-one'
        response=self.client.post('/api/quant/validation/studies/sealed-study-one/stress',json=self.request)
        self.assertEqual(response.status_code,422)
        self.request['source_trial_id']='train-trial-one';job=self.run_stress();changed=deepcopy(job)
        changed['result']['cases'][1]['comparison']['net_return_delta_pct']='999'
        with patch('app.quant.stress_api.get_stress_job',return_value=changed):
            replay=self.client.post('/api/quant/validation/studies/sealed-study-one/stress/'+job['request_id']+'/replay')
        self.assertEqual(replay.status_code,409)
        self.request['plan']['costs'][0]['fee_multiplier']='3'
        self.assertEqual(self.client.post('/api/quant/validation/studies/sealed-study-one/stress',json=self.request).status_code,409)

    def test_unavailable_regime_history_is_reported_as_unavailable_activity_not_robust_cash(self):
        definition=deepcopy(self.saved['definition']);definition['parameters']['percentile_lookback']=500
        save_version(SaveVersion(strategy_id='long-warmup',definition=definition))
        self.register();self.trial('train','unknown-regime-source',strategy_id='long-warmup')
        self.request['source_trial_id']='unknown-regime-source'
        self.request['plan']=dict(costs=[],cross_symbol=False,include_regimes=True,regime_axis='volatility')
        job=self.run_stress();self.assertEqual(job['status'],'completed',job)
        context=job['result']['baseline_regime'];self.assertEqual(context['unknown_periods'],70)
        self.assertEqual(next(g for g in context['groups'] if g['state'] is None)['native_periods'],70)
        regimes=[r for r in job['result']['cases'] if r['kind']=='regime'];self.assertEqual(len(regimes),3)
        for row in regimes:
            self.assertEqual(row['activity'],'regime_evidence_unavailable');self.assertEqual(row['fill_count'],0)
            self.assertEqual(row['regime_coverage'][0]['known_observations'],0)
            self.assertEqual(row['regime_coverage'][0]['unknown_observations'],70)
