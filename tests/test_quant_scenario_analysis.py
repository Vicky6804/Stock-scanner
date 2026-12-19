from copy import deepcopy
from decimal import Decimal,localcontext
from math import log,sqrt
from random import Random
import unittest

import numpy as np

from app.quant.scenario_analysis import (ScenarioPlan,scenario_source,analyze_scenarios,circular_indices,
    fit_ar1,simulate_ar1,path_statistics,distribution)
from app.quant.portfolio_ledger import LedgerError


class ScenarioAnalysisTests(unittest.TestCase):
    def points(self,count=120,flat=False):
        with localcontext() as context:
            context.prec=50;equity=Decimal('10000');points=[dict(time=0,equity=str(equity))]
            for i in range(count):
                change=Decimal(0) if flat else Decimal((i*17)%13-6)/1000
                equity*=1+change;points.append(dict(time=(i+1)*60000,equity=str(equity)))
        return points

    def plan(self,**options):return ScenarioPlan(paths=400,central_mass='.9',block_bars=3,**options)

    def test_circular_blocks_preserve_local_order_and_wrap_with_partial_last_block(self):
        class Starts:
            def __init__(self):self.starts=iter([4,1])
            def randrange(self,size):assert size==5;return next(self.starts)
        self.assertEqual(circular_indices(5,3,5,Starts()),[4,0,1,1,2])

    def test_independent_financial_path_compounding_and_peak_drawdown(self):
        summary,fan=path_statistics([log(1.1),log(.8),log(1.05)],{1,2,3})
        expected=Decimal('1.1')*Decimal('.8')*Decimal('1.05')
        self.assertAlmostEqual(summary['total_return_pct'],float(100*(expected-1)),places=11)
        self.assertAlmostEqual(summary['max_drawdown_pct'],20.,places=11)
        self.assertAlmostEqual(fan[2],88.,places=11);self.assertEqual(fan[0],100.)

    def test_empirical_quantiles_match_independent_numpy_type7(self):
        values=[-4.,-2.,0.,2.,4.];result=distribution(values,.1)
        expected=np.quantile(values,[.1,.5,.9],method='linear')
        for key,value in zip(('lower','median','upper'),expected):self.assertAlmostEqual(result[key],value,places=14)
        self.assertEqual(result['mean'],0.)

    def test_ar1_ols_and_innovation_variance_match_independent_matrix_solution(self):
        rng=Random(7);values=[.01]
        for _ in range(159):values.append(.0001+.35*values[-1]+rng.gauss(0,.002))
        model=fit_ar1(values);self.assertTrue(model['available'],model)
        x=np.column_stack([np.ones(len(values)-1),values[:-1]]);y=np.array(values[1:])
        beta=np.linalg.lstsq(x,y,rcond=None)[0];residuals=y-x@beta
        self.assertAlmostEqual(model['intercept'],beta[0],places=14);self.assertAlmostEqual(model['phi'],beta[1],places=13)
        self.assertAlmostEqual(model['innovation_sigma'],sqrt(float(residuals@residuals)/(len(values)-3)),places=14)
        self.assertEqual(model['residual_degrees_of_freedom'],157)

    def test_ar1_path_is_recursive_and_initialized_at_last_observation(self):
        class Innovations:
            def __init__(self):self.values=iter([.1,-.2])
            def gauss(self,mean,sigma):assert mean==0. and sigma==.3;return next(self.values)
        result=simulate_ar1(dict(initial_log_return=.2,intercept=.01,phi=.5,innovation_sigma=.3),2,Innovations())
        self.assertAlmostEqual(result[0],.21);self.assertAlmostEqual(result[1],-.085)

    def test_scenario_seeds_replay_exactly_and_methods_do_not_share_rng_state(self):
        points=self.points();before=deepcopy(points);plan=self.plan(seed=17)
        first=analyze_scenarios(points,'1m',plan);self.assertEqual(first,analyze_scenarios(points,'1m',plan))
        self.assertEqual(first['coverage'],'all_methods_available')
        reverse=analyze_scenarios(points,'1m',plan.model_copy(update={'methods':list(reversed(plan.methods))}))
        self.assertEqual({m['method']:m for m in first['methods']},{m['method']:m for m in reverse['methods']})
        changed=analyze_scenarios(points,'1m',plan.model_copy(update={'seed':18}))
        self.assertNotEqual(first['methods'][0]['path_audit'][0]['sampling_hash'],changed['methods'][0]['path_audit'][0]['sampling_hash'])
        self.assertEqual(points,before);self.assertTrue(all(m['paths_verified']==400 for m in first['methods']))
        self.assertEqual(first['source']['sample_returns'],120)

    def test_flat_equity_bootstrap_is_explicit_but_unidentified_ar_model_is_unavailable(self):
        result=analyze_scenarios(self.points(flat=True),'1m',self.plan())
        bootstrap,ar=result['methods'];self.assertEqual(bootstrap['status'],'available_conditional')
        self.assertEqual(bootstrap['summary']['total_return_pct']['median'],0.)
        self.assertEqual(bootstrap['summary']['max_drawdown_pct']['median'],0.)
        self.assertEqual(ar['status'],'unavailable');self.assertIsNone(ar['summary']);self.assertIn('identify',ar['reason'])

    def test_adequacy_gates_do_not_invent_sample_blocks_tail_draws_or_horizon(self):
        for points,plan,reason in [(self.points(40),self.plan(),'60 contiguous'),
            (self.points(60),self.plan().model_copy(update={'block_bars':5}),'20 nominal'),
            (self.points(),self.plan().model_copy(update={'central_mass':Decimal('.95')}),'20 expected'),
            (self.points(),self.plan(horizon_bars=241),'twice')]:
            result=analyze_scenarios(points,'1m',plan)['methods'][0]
            self.assertEqual(result['status'],'unavailable');self.assertIn(reason,result['reason']);self.assertIsNone(result['summary'])

    def test_numerical_failure_is_preserved_instead_of_clipped_or_dropped(self):
        points=[dict(time=i*60000,equity=str(Decimal(10)**(i*10))) for i in range(61)]
        result=analyze_scenarios(points,'1m',self.plan(methods=['circular_block_bootstrap']))['methods'][0]
        self.assertEqual(result['status'],'unavailable');self.assertEqual(result['paths_verified'],0)
        self.assertEqual(len(result['path_audit']),400);self.assertIsNone(result['summary']);self.assertEqual(result['fan'],[])
        self.assertTrue(all(p['total_return_pct'] is None for p in result['path_audit']))

    def test_gaps_order_nonpositive_nonfinite_and_float_accounting_are_rejected(self):
        for change in ('gap','duplicate','zero','negative','nan','float'):
            points=self.points()
            if change=='gap':points[2]['time']+=1
            elif change=='duplicate':points[2]['time']=points[1]['time']
            else:points[2]['equity']={'zero':'0','negative':'-1','nan':'NaN','float':1.5}[change]
            with self.assertRaises(LedgerError,msg=change):analyze_scenarios(points,'1m',self.plan())
        with self.assertRaises(LedgerError):analyze_scenarios(self.points(),'unknown',self.plan())

    def test_source_decimal_log_ratios_preserve_changes_below_float_equity_precision(self):
        points=[dict(time=i*60000,equity=str(Decimal('100000000000000000000')+Decimal(i)/100)) for i in range(3)]
        _,returns,source=scenario_source(points,'1m')
        self.assertGreater(returns[0],0);self.assertAlmostEqual(returns[0]/1e-22,1.)
        self.assertEqual(Decimal(source['observed_net_return_pct']),Decimal('2e-20'))

    def test_work_bounds_and_explosive_ar_parameters_fail_explicitly(self):
        with self.assertRaises(LedgerError):analyze_scenarios(self.points(),'1m',self.plan().model_copy(update={'paths':2000,'horizon_bars':2000}))
        with self.assertRaises(ValueError):ScenarioPlan(methods=['gaussian_ar1','gaussian_ar1'])
        rng=Random(12);values=[.01]
        for _ in range(70):values.append(.001+1.1*values[-1]+rng.gauss(0,.0001))
        model=fit_ar1(values);self.assertFalse(model['available']);self.assertGreater(model['phi'],1.)
        self.assertIn('not clipped',model['reason'])
