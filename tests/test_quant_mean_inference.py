from copy import deepcopy
from decimal import Decimal, localcontext
from random import Random
import unittest

import numpy as np
from pydantic import ValidationError
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.sandwich_covariance import cov_hac
from scipy.stats import norm

from app.quant.mean_inference import (MeanInferencePlan, analyze_mean_inference, bootstrap_mean,
                                      circular_mean_draws, hac_mean, holm_adjust, inference_panel)
from app.quant.portfolio_ledger import LedgerError


class MeanInferenceTests(unittest.TestCase):
    def values(self, size=240, offset=0):
        rng = Random(19)
        return [Decimal(str(rng.uniform(-.02, .02) + offset)) for _ in range(size)]

    def candidate(self, name='a', size=240, duration=86400000, offset=0, flat=False):
        with localcontext() as context:
            context.prec = 50
            equity = Decimal('10000')
            points = [dict(time=0, equity=str(equity))]
            for i, value in enumerate([Decimal(0)] * size if flat else self.values(size, offset)):
                equity *= 1 + value
                points.append(dict(time=(i + 1) * duration, equity=str(equity)))
        return dict(candidate_id=name, equity=points)

    def plan(self, **kwargs):
        return MeanInferencePlan(**dict(dict(replicates=800, seed=17), **kwargs))

    def analyze(self, candidates, plan=None, **kwargs):
        return analyze_mean_inference(candidates, '1d', plan or self.plan(), **dict(dict(complete_family=True, fixed_family=True), **kwargs))

    def test_hac_covariance_matches_independent_statsmodels_ols_and_normal_tail(self):
        rng = Random(3)
        data = [.002]
        for _ in range(239):
            data.append(.0002 + .65 * data[-1] + rng.gauss(0, .01))
        fit = sm.OLS(np.array(data), np.ones((len(data), 1))).fit()
        for lags in (0, 1, 5, 20):
            result = hac_mean([str(x) for x in data], lags)
            expected_se = float(np.sqrt(cov_hac(fit, nlags=lags, use_correction=False)[0, 0]))
            self.assertEqual(result['status'], 'available', result)
            self.assertAlmostEqual(float(result['standard_error_native_pct']) / 100, expected_se, places=14)
            self.assertAlmostEqual(result['z_statistic'], data and np.mean(data) / expected_se, places=13)
            self.assertAlmostEqual(result['p_value'], norm.sf(np.mean(data) / expected_se), places=14)
            expected_ci = 100 * (np.mean(data) + np.array([-1, 1]) * norm.ppf(.975) * expected_se)
            np.testing.assert_allclose([float(x) for x in result['confidence_interval_native_pct']], expected_ci, rtol=1e-12)
        self.assertGreater(float(hac_mean([str(x) for x in data], 20)['standard_error_native_pct']),
                           float(hac_mean([str(x) for x in data], 0)['standard_error_native_pct']))

    def test_hac_autocovariances_and_bartlett_weights_have_independent_small_example(self):
        result = hac_mean(['-.03', '.01', '.02', '.04'], 1)
        # Mean=.01, centered=[-.04,0,.01,.03]; gamma0=.00065,
        # gamma1=.000075; Bartlett w1=.5; LRV=.000725.
        self.assertEqual(Decimal(result['autocovariances'][0]), Decimal('.00065'))
        self.assertEqual(Decimal(result['autocovariances'][1]), Decimal('.000075'))
        self.assertEqual(Decimal(result['long_run_variance']), Decimal('.000725'))
        self.assertEqual(result['bartlett_weights'], ['1', '0.5'])
        self.assertFalse(result['small_sample_correction'])

    def test_circular_block_sum_sampler_preserves_wrap_and_partial_last_block(self):
        class Starts:
            def __init__(self): self.values = iter([4, 1, 0, 3])
            def randrange(self, n):
                assert n == 5
                return next(self.values)
        draws = circular_mean_draws([-2., -1., 0., 1., 2.], 3, 2, Starts())
        self.assertEqual(draws, [-.4, 0.])

    def test_bootstrap_every_draw_matches_independent_naive_indices_quantiles_and_plus_one(self):
        values = self.values()
        plan = self.plan(block_bars=7)
        result = bootstrap_mean(values, plan, 'candidate')
        raw = np.array([float(v) for v in values])
        mean = raw.mean()
        scale = raw.std(ddof=0)
        standardized = (raw - mean) / scale
        rng = Random(result['candidate_seed'])
        draws = []
        for _ in range(plan.replicates):
            indices = []
            while len(indices) < len(raw):
                start = rng.randrange(len(raw))
                indices.extend((start + k) % len(raw) for k in range(min(plan.block_bars, len(raw) - len(indices))))
            draws.append(float(standardized[indices].mean()))
        np.testing.assert_allclose(result['null_mean_draws_standardized'], draws, atol=5e-16, rtol=1e-12)
        exceed = sum(v >= mean / scale for v in draws)
        self.assertEqual(result['null_exceedances'], exceed)
        self.assertEqual(result['p_value'], (exceed + 1) / 801)
        expected_ci = 100 * (mean + scale * np.quantile(draws, [.025, .975], method='linear'))
        np.testing.assert_allclose([float(x) for x in result['confidence_interval_native_pct']], expected_ci, rtol=1e-11)
        self.assertGreater(result['p_value'], 0)

    def test_holm_adjustment_matches_statsmodels_including_ties_and_unavailable_hypotheses(self):
        values = [.03, .001, .03, .5, .009]
        rows = [dict(candidate_id=str(i), p_value=p) for i, p in enumerate(values)]
        result = holm_adjust(rows, .05)
        reject, adjusted, _, _ = multipletests(values, alpha=.05, method='holm')
        np.testing.assert_allclose([r['adjusted_p_value'] for r in result['hypotheses']], adjusted)
        self.assertEqual([r['reject'] for r in result['hypotheses']], list(reject))
        rows[2]['p_value'] = None
        result = holm_adjust(rows, .05)
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(len(result['hypotheses']), 5)
        self.assertTrue(all(r['adjusted_p_value'] is None and r['reject'] is None for r in result['hypotheses']))

    def test_plan_types_alignment_insolvency_and_hurdle_contract(self):
        for kwargs in (dict(seed=True), dict(hac_lags=1.0), dict(alpha=.05), dict(annual_cash_return_pct=True), dict(block_bars=1)):
            with self.assertRaises(ValidationError): self.plan(**kwargs)
        first = self.candidate()
        for change in (lambda c:c['equity'][3].update(equity='0'), lambda c:c['equity'][3].update(time=-1),
                       lambda c:c['equity'][3].update(equity=float('nan')), lambda c:c['equity'].reverse()):
            bad = deepcopy(first)
            change(bad)
            with self.assertRaises(LedgerError): self.analyze([bad])
        shifted = self.candidate('b')
        for point in shifted['equity']: point['time'] += 86400000
        with self.assertRaises(LedgerError): self.analyze([first, shifted])
        panel, _, target = inference_panel([first], '1d', '10')
        expected = np.expm1(np.log1p(.1) / 365)
        self.assertAlmostEqual(float(target), expected, places=16)
        self.assertAlmostEqual(float(np.mean([float(v) for v in panel[0]['values']])),
                               np.mean([float(v) for v in self.values()]) - expected, places=14)

    def test_short_history_missing_family_and_bandwidth_gates_never_infer_confidence(self):
        for kwargs in (dict(complete_family=False), dict(fixed_family=False)):
            result = self.analyze([self.candidate()], **kwargs)
            self.assertEqual(result['holm']['hac']['status'], 'unavailable')
        for candidate, interval in ((self.candidate(size=119), '1d'), (self.candidate(duration=60000), '1m')):
            result = analyze_mean_inference([candidate], interval, self.plan(), complete_family=True, fixed_family=True)
            self.assertIn('60 calendar', result['candidates'][0]['hac']['reason'])
            self.assertIsNone(result['candidates'][0]['block_bootstrap']['p_value'])
        result = self.analyze([self.candidate()], self.plan(hac_lags=100, block_bars=20))
        self.assertIn('ten observations', result['candidates'][0]['hac']['reason'])
        self.assertIn('twenty nominal', result['candidates'][0]['block_bootstrap']['reason'])

    def test_confidence_tail_and_family_mc_precision_are_separate_explicit_gates(self):
        result = self.analyze([self.candidate()], self.plan(alpha='.001'))
        self.assertIn('confidence tail', result['candidates'][0]['block_bootstrap']['reason'])
        candidates = [self.candidate(str(i), offset=i / 100000) for i in range(10)]
        result = self.analyze(candidates)
        self.assertTrue(all(r['block_bootstrap']['status'] == 'available' for r in result['candidates']))
        self.assertEqual(result['holm']['block_bootstrap']['status'], 'unavailable')
        self.assertIn('alpha/family_size', result['holm']['block_bootstrap']['reason'])
        self.assertEqual(result['holm']['hac']['status'], 'available')

    def test_flat_hypothesis_does_not_disappear_from_family_denominator(self):
        result = self.analyze([self.candidate('active'), self.candidate('cash', flat=True)])
        self.assertEqual(len(result['candidates']), 2)
        self.assertEqual(result['candidates'][1]['hac']['status'], 'unavailable')
        for adjustment in result['holm'].values():
            self.assertEqual(adjustment['status'], 'unavailable')
            self.assertEqual(len(adjustment['hypotheses']), 2)

    def test_positive_negative_and_extreme_normal_tail_results_are_honest(self):
        positive = bootstrap_mean(self.values(offset=.004), self.plan(), 'positive')
        negative = bootstrap_mean(self.values(offset=-.004), self.plan(), 'negative')
        self.assertLess(positive['p_value'], .05)
        self.assertGreater(negative['p_value'], .95)
        self.assertEqual(positive['p_value'], 1 / 801)
        extreme = hac_mean([str(1 + i % 2 / 10000) for i in range(240)], 5)
        self.assertEqual(extreme['status'], 'unavailable')
        self.assertIsNone(extreme['p_value'])
        self.assertIn('underflows', extreme['reason'])

    def test_decimal_scaling_does_not_underflow_or_change_dimensionless_tests(self):
        values = self.values()
        scaled = [v * Decimal('1e-400') for v in values]
        a, b = hac_mean(values, 5), hac_mean(scaled, 5)
        self.assertAlmostEqual(a['z_statistic'], b['z_statistic'], places=13)
        self.assertAlmostEqual(a['p_value'], b['p_value'], places=14)
        a, b = bootstrap_mean(values, self.plan(), 'same'), bootstrap_mean(scaled, self.plan(), 'same')
        self.assertEqual(a['p_value'], b['p_value'])
        np.testing.assert_allclose(a['null_mean_draws_standardized'], b['null_mean_draws_standardized'], atol=1e-15)
        self.assertNotEqual(Decimal(b['confidence_interval_native_pct'][0]), 0)

    def test_replay_order_rng_separation_and_input_preservation(self):
        candidates = [self.candidate('a'), self.candidate('b', offset=.001)]
        before = deepcopy(candidates)
        first = self.analyze(candidates)
        self.assertFalse(first['calibration']['production_eligible'])
        self.assertEqual(first['calibration']['status'], 'not_accepted_detected_violation')
        self.assertEqual(first, self.analyze(list(reversed(candidates))))
        self.assertEqual(candidates, before)
        changed = self.analyze(candidates, self.plan(seed=18))
        self.assertEqual(first['candidates'][0]['hac'], changed['candidates'][0]['hac'])
        self.assertNotEqual(first['candidates'][0]['block_bootstrap']['null_mean_draws_standardized'],
                            changed['candidates'][0]['block_bootstrap']['null_mean_draws_standardized'])
        self.assertEqual(first['source']['sample_returns'], 240)


if __name__ == '__main__':
    unittest.main()
