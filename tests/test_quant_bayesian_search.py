from math import exp, pi, sqrt
import unittest

import numpy as np

from app.quant.bayesian_search import (BayesianSearchPlan,prepare_bayesian,propose_bayesian,
    dimension_distances,expected_improvement,cholesky,LENGTH_SCALE,NOISE)
from app.quant.portfolio_ledger import LedgerError
from test_quant_position_lifecycle import definition


class BayesianSearchTests(unittest.TestCase):
    def prepare(self,values=None,**changes):
        values=list(range(9)) if values is None else values
        plan=BayesianSearchPlan.model_validate(dict(dimensions=[dict(path='/cooldown_bars',values=values)],
            max_candidates=min(5,len(values)),seed=17,initial_points=2,**changes))
        return prepare_bayesian(definition(),plan)

    def test_seeded_pool_is_predeclared_and_large_space_is_bounded(self):
        plan=BayesianSearchPlan(dimensions=[dict(path='/risk/max_holding_bars',values=list(range(1,51))),
            dict(path='/cooldown_bars',values=list(range(50))),dict(path='/parameters/lookback',values=list(range(1,51)))],seed=17)
        first=prepare_bayesian(definition(),plan)
        self.assertEqual(first,prepare_bayesian(definition(),plan))
        self.assertEqual(first['space_combinations'],125000);self.assertEqual(len(first['pool_ranks']),512)
        self.assertEqual(len(set(first['pool_ranks'])),512)
        self.assertEqual(first['policy']['pool_coverage'],'seeded_fixed_subset')
        self.assertNotEqual(first['pool_ranks'],prepare_bayesian(definition(),plan.model_copy(update={'seed':18}))['pool_ranks'])

    def test_warmup_is_seeded_and_rejected_attempts_consume_slots(self):
        prepared=self.prepare();first=propose_bayesian(prepared,[],[])
        self.assertEqual(first['cartesian_rank'],prepared['pool_ranks'][0]);self.assertEqual(first['phase'],'seeded_warmup')
        second=propose_bayesian(prepared,[],[first['cartesian_rank']])
        self.assertEqual(second['cartesian_rank'],prepared['pool_ranks'][1]);self.assertEqual(second['observations'],[])
        self.assertEqual(second['prior_attempts'],[first['cartesian_rank']])
        with self.assertRaises(LedgerError):propose_bayesian(prepared,[],prepared['pool_ranks'][:5])

    def test_expected_improvement_matches_independent_closed_form(self):
        self.assertAlmostEqual(expected_improvement(0.,1.,0.,margin=0.),1/sqrt(2*pi),places=14)
        # z=1, Phi(1) from standard normal table; phi(1) is explicit.
        expected=.8413447460685429+exp(-.5)/sqrt(2*pi)
        self.assertAlmostEqual(expected_improvement(2.,1.,1.,margin=0.),expected,places=14)
        self.assertEqual(expected_improvement(2.,0.,1.,margin=.1),.9)
        self.assertEqual(expected_improvement(-1000.,1.,0.),0.)
        with self.assertRaises(LedgerError):expected_improvement(float('nan'),1.,0.)

    def test_posterior_and_selection_match_independent_matrix_inverse(self):
        prepared=self.prepare();attempted=[0,8];observations=[dict(cartesian_rank=0,score='-1'),dict(cartesian_rank=8,score='3')]
        proposal=propose_bayesian(prepared,observations,attempted)
        x=np.array([0.,1.]);y=np.array([-1.,1.]);matrix=np.exp(-.5*((x[:,None]-x[None,:])/LENGTH_SCALE)**2)+np.eye(2)*NOISE
        inverse=np.linalg.inv(matrix);acquisitions=[]
        for rank in range(1,8):
            kernel=np.exp(-.5*((rank/8-x)/LENGTH_SCALE)**2)
            mean=float(kernel@inverse@y);variance=float(1-kernel@inverse@kernel)
            # Independent scipy normal CDF/PDF, not implementation helper.
            from scipy.stats import norm
            delta=mean-1.-.01;sigma=sqrt(variance);ei=delta*norm.cdf(delta/sigma)+sigma*norm.pdf(delta/sigma)
            acquisitions.append((float(ei),rank,mean,variance))
        expected=min(acquisitions,key=lambda r:(-r[0],r[1]))
        self.assertEqual(proposal['cartesian_rank'],expected[1]);self.assertEqual(proposal['phase'],'expected_improvement')
        self.assertAlmostEqual(proposal['expected_improvement'],expected[0],places=12)
        self.assertAlmostEqual(proposal['posterior_mean'],expected[2],places=12)
        self.assertAlmostEqual(proposal['posterior_variance'],expected[3],places=12)
        self.assertEqual(proposal,propose_bayesian(prepared,observations,attempted))
        reversed_scores=[dict(cartesian_rank=0,score='3'),dict(cartesian_rank=8,score='-1')]
        self.assertNotEqual(proposal['cartesian_rank'],propose_bayesian(prepared,reversed_scores,attempted)['cartesian_rank'])

    def test_numeric_geometry_uses_values_not_choice_order_and_categorical_is_explicit(self):
        prepared=self.prepare(values=[0,100,10]);plan=BayesianSearchPlan.model_validate(prepared['plan'])
        distances=dimension_distances(plan.dimensions[0])
        self.assertEqual(distances[0][1],1.);self.assertAlmostEqual(distances[0][2],.01)
        categorical=plan.dimensions[0].model_copy(update={'values':[True,False,None]})
        self.assertEqual(dimension_distances(categorical),[[0.,1.,1.],[1.,0.,1.],[1.,1.,0.]])
        paired=plan.dimensions[0].model_copy(update={'values':[[0,0],[2,4],[0,4]]})
        self.assertEqual(dimension_distances(paired),[[0.,1.,.5],[1.,0.,.5],[.5,.5,0.]])

    def test_repeated_numeric_coordinates_have_positive_covariance_with_noise(self):
        prepared=self.prepare(values=[0,'0',1,2]);ranks=[0,1]
        result=propose_bayesian(prepared,[dict(cartesian_rank=r,score='1') for r in ranks],ranks)
        self.assertIn(result['cartesian_rank'],[2,3]);self.assertGreaterEqual(result['posterior_variance'],0)
        with self.assertRaises(LedgerError):cholesky([[1.,2.],[2.,1.]])

    def test_proposal_evidence_is_immutable_and_large_scores_do_not_overflow(self):
        prepared=self.prepare();observations=[dict(cartesian_rank=0,score='-1e200'),dict(cartesian_rank=8,score='1e200')]
        result=propose_bayesian(prepared,observations,[0,8]);before=list(result['observations'])
        observations.append(dict(cartesian_rank=1,score='2'))
        self.assertEqual(result['observations'],before);self.assertEqual(len(result['observations']),2)
        self.assertEqual(result['score_scale'],1e200)

    def test_nonfinite_duplicate_future_and_unknown_attempt_evidence_is_rejected(self):
        prepared=self.prepare()
        for observations,attempts in [([dict(cartesian_rank=0,score='NaN')],[0]),
            ([dict(cartesian_rank=0,score='1')],[]),([],[-1]),([],[0,0]),
            ([dict(cartesian_rank=0,score='1'),dict(cartesian_rank=0,score='2')],[0])]:
            with self.assertRaises(LedgerError):propose_bayesian(prepared,observations,attempts)

    def test_forbidden_fields_and_oversized_budgets_fail_before_any_proposal(self):
        with self.assertRaises(ValueError):BayesianSearchPlan(dimensions=[dict(path='/cooldown_bars',values=[0])],max_candidates=2)
        with self.assertRaises(ValueError):BayesianSearchPlan(dimensions=[dict(path='/cooldown_bars',values=[0,1])],acquisition_pool_size=100000)
        with self.assertRaises(LedgerError):prepare_bayesian(definition(),BayesianSearchPlan(dimensions=[dict(path='/symbols',values=['BTCUSDT'])],max_candidates=1))
