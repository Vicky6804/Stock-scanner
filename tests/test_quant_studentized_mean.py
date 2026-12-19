from copy import deepcopy
from decimal import Decimal, localcontext
from random import Random
import unittest

import arch
from arch.bootstrap import CircularBlockBootstrap
import numpy as np
import statsmodels.api as sm
from statsmodels.stats.sandwich_covariance import cov_hac

from app.quant.studentized_mean import (StudentizedMeanPlan, analyze_studentized_mean, hac_se_batch,
                                        studentized_draws, studentized_mean)
from app.quant.portfolio_ledger import LedgerError


class StudentizedMeanTests(unittest.TestCase):
    def values(self, count=240, offset=0):
        rng = Random(39)
        return [Decimal(str(rng.uniform(-.02, .02) + offset)) for _ in range(count)]

    def plan(self, **kwargs):
        return StudentizedMeanPlan(**dict(dict(replicates=800, hac_lags=5, block_bars=7, seed=23), **kwargs))

    def candidate(self, name='a', count=480, offset=0, duration=86400000):
        with localcontext() as context:
            context.prec = 50
            equity = Decimal(10000)
            points = [dict(time=0, equity=str(equity))]
            for index, value in enumerate(self.values(count, offset)):
                equity *= 1 + value
                points.append(dict(time=(index + 1) * duration, equity=str(equity)))
        return dict(candidate_id=name, equity=points)

    def reference_se(self, data, lags):
        fitted = sm.OLS(np.array(data), np.ones((len(data), 1))).fit()
        return float(np.sqrt(cov_hac(fitted, nlags=lags, use_correction=False)[0, 0]))

    def test_batched_hac_standard_errors_match_independent_ols_for_every_row(self):
        rng = np.random.default_rng(5)
        data = rng.normal(0, 1, size=(5, 240))
        data[1, 1:] += .5 * data[1, :-1]
        for lags in (0, 1, 5, 20):
            actual = hac_se_batch(data, lags)
            for row, standard in zip(data, actual):
                self.assertAlmostEqual(standard, self.reference_se(row, lags), places=13)
        self.assertTrue(np.isnan(hac_se_batch(np.ones((1, 20)), 1)[0]))

    def test_confidence_interval_matches_pinned_arch_studentized_implementation(self):
        self.assertEqual(arch.__version__, '9.0.0', 'Install pinned development reference requirements')
        values = self.values()
        plan = self.plan()
        actual = studentized_mean(values, plan, 'reference')
        reference = CircularBlockBootstrap(plan.block_bars, np.array([float(v) for v in values]), seed=actual['candidate_seed'])
        def error(params, sample):
            return np.array([self.reference_se(sample, plan.hac_lags)])
        interval = reference.conf_int(lambda sample:np.array([sample.mean()]), reps=plan.replicates,
                                      method='studentized', size=.95, std_err_func=error)
        self.assertEqual(actual['status'], 'available', actual)
        np.testing.assert_allclose([float(v) / 100 for v in actual['confidence_interval_native_pct']],
                                   interval[:, 0], rtol=1e-11, atol=1e-15)

    def test_every_pivot_standard_error_mean_and_tail_matches_independent_arch_samples(self):
        values = self.values()
        plan = self.plan(block_bars=11)
        actual = studentized_mean(values, plan, 'every-replicate')
        raw = np.array([float(v) for v in values])
        normalized = (raw - raw.mean()) / raw.std(ddof=0)
        reference = CircularBlockBootstrap(plan.block_bars, normalized, seed=actual['candidate_seed'])
        means, errors, pivots = [], [], []
        for args, _ in reference.bootstrap(plan.replicates):
            sample = args[0]
            se = self.reference_se(sample, plan.hac_lags)
            means.append(sample.mean())
            errors.append(se)
            pivots.append((sample.mean() - normalized.mean()) / se)
        np.testing.assert_allclose(actual['resample_mean_standardized'], means, atol=5e-16, rtol=1e-11)
        np.testing.assert_allclose(actual['resample_hac_se_standardized'], errors, atol=5e-16, rtol=1e-12)
        np.testing.assert_allclose(actual['null_pivots'], pivots, atol=1e-13, rtol=1e-10)
        observed = raw.mean() / (np.std(means, ddof=0) * raw.std(ddof=0))
        exceed = sum(t >= observed for t in pivots)
        self.assertEqual(actual['null_exceedances'], exceed)
        self.assertEqual(actual['p_value'], (exceed + 1) / 801)
        self.assertAlmostEqual(actual['observed_statistic'], observed, places=13)

    def test_batch_partition_changes_neither_sampling_hash_nor_financial_result(self):
        values, plan = self.values(), self.plan()
        first = studentized_mean(values, plan, 'batch', batch_size=64)
        self.assertEqual(first, studentized_mean(values, plan, 'batch', batch_size=1))
        self.assertEqual(first, studentized_mean(values, plan, 'batch', batch_size=17))

    def test_undefined_resample_is_retained_and_makes_whole_bootstrap_unavailable(self):
        result = studentized_mean(['0', '0', '0', '1'], self.plan(hac_lags=0, block_bars=2), 'flat-resamples')
        self.assertEqual(result['status'], 'unavailable')
        self.assertIsNone(result['p_value'])
        self.assertGreater(len(result['failed_replicates']), 0)
        self.assertEqual(len(result['null_pivots']), 800)
        self.assertEqual(result['replicates_verified'] + len(result['failed_replicates']), 800)
        for index in result['failed_replicates']:
            self.assertIsNone(result['null_pivots'][index])
            self.assertIsNone(result['resample_hac_se_standardized'][index])
        self.assertNotIn('confidence_interval_native_pct', result)

    def test_flat_source_and_invalid_sampler_inputs_have_no_substitute_variance(self):
        self.assertIsNone(studentized_mean(['0'] * 240, self.plan(), 'flat')['p_value'])
        for data, plan, batch in (([0, float('nan')], self.plan(block_bars=2), 64),
                                  ([0, 1], self.plan(block_bars=2), 0),
                                  ([0, 1], self.plan(block_bars=3), 64)):
            with self.assertRaises(LedgerError): studentized_draws(data, plan, 1, batch)

    def test_decimal_small_scale_does_not_underflow_or_change_studentization(self):
        values, plan = self.values(), self.plan()
        first = studentized_mean(values, plan, 'scale')
        second = studentized_mean([v * Decimal('1e-400') for v in values], plan, 'scale')
        self.assertEqual(first['p_value'], second['p_value'])
        self.assertEqual(first['sampling_sha256'], second['sampling_sha256'])
        np.testing.assert_allclose(first['null_pivots'], second['null_pivots'], rtol=1e-12, atol=1e-13)
        self.assertNotEqual(Decimal(second['confidence_interval_native_pct'][0]), 0)

    def test_positive_negative_and_simulation_resolution_are_explicit(self):
        positive = studentized_mean(self.values(offset=.1), self.plan(), 'positive')
        negative = studentized_mean(self.values(offset=-.1), self.plan(), 'negative')
        self.assertEqual(positive['p_value'], 1 / 801)
        self.assertEqual(positive['minimum_mc_p_value'], 1 / 801)
        self.assertEqual(negative['p_value'], 1.)

    def test_family_sampling_and_work_gates_preserve_all_hypotheses(self):
        candidates = [self.candidate('a'), self.candidate('b', offset=.001)]
        for kwargs in (dict(complete_family=False, fixed_family=True), dict(complete_family=True, fixed_family=False)):
            report = analyze_studentized_mean(candidates, '1d', self.plan(), **kwargs)
            self.assertEqual(len(report['candidates']), 2)
            self.assertTrue(all(r['studentized']['p_value'] is None for r in report['candidates']))
        huge = [self.candidate('a', 2000), self.candidate('b', 2000)]
        report = analyze_studentized_mean(huge, '1d', self.plan(hac_lags=100, block_bars=50, replicates=9999), True, True)
        self.assertIn('five hundred million', report['candidates'][0]['studentized']['reason'])
        short = analyze_studentized_mean([self.candidate('a', 119)], '1d', self.plan(), True, True)
        self.assertIn('60 calendar days', short['candidates'][0]['studentized']['reason'])

    def test_mc_family_resolution_is_not_confused_with_marginal_availability(self):
        candidates = [self.candidate(str(i), count=240, offset=i / 100000) for i in range(10)]
        report = analyze_studentized_mean(candidates, '1d', self.plan(), True, True)
        self.assertTrue(all(r['studentized']['status'] == 'available' for r in report['candidates']))
        self.assertEqual(report['holm']['status'], 'unavailable')
        self.assertEqual(len(report['holm']['hypotheses']), 10)
        self.assertTrue(all(h['adjusted_p_value'] is None for h in report['holm']['hypotheses']))

    def test_order_seed_input_integrity_and_limited_calibration_scope(self):
        candidates = [self.candidate('a'), self.candidate('b', offset=.001)]
        before = deepcopy(candidates)
        first = analyze_studentized_mean(candidates, '1d', self.plan(), True, True)
        self.assertEqual(first, analyze_studentized_mean(list(reversed(candidates)), '1d', self.plan(), True, True))
        self.assertEqual(candidates, before)
        self.assertFalse(first['calibration']['production_eligible'])
        self.assertEqual(first['calibration']['status'], 'declared_synthetic_checks_verified')
        self.assertFalse(first['calibration']['settings_match_synthetic_profile'])
        matched = analyze_studentized_mean([candidates[0]], '1d', self.plan(hac_lags=20, block_bars=20, replicates=999), True, True)
        self.assertTrue(matched['calibration']['settings_match_synthetic_profile'])
        self.assertFalse(matched['calibration']['production_eligible'])
        changed = analyze_studentized_mean(candidates, '1d', self.plan(seed=24), True, True)
        self.assertNotEqual(first['candidates'][0]['studentized']['sampling_sha256'], changed['candidates'][0]['studentized']['sampling_sha256'])


if __name__ == '__main__':
    unittest.main()
