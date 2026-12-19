from copy import deepcopy
from decimal import Decimal, localcontext
from itertools import combinations
from math import log, sqrt
from random import Random
import unittest

import numpy as np
from pydantic import ValidationError
from scipy.stats import kurtosis, norm, rankdata, skew

from app.quant.multiple_testing import (MultipleTestingPlan, aligned_panel, analyze_multiple_testing,
                                      cscv, deflated_sharpe, return_moments)
from app.quant.portfolio_ledger import LedgerError


class MultipleTestingTests(unittest.TestCase):
    def candidate(self, name, returns, duration=86400000):
        with localcontext() as ctx:
            ctx.prec = 50
            equity = Decimal('10000')
            points = [dict(time=0, equity=str(equity))]
            for i, value in enumerate(returns):
                equity *= 1 + Decimal(str(value))
                points.append(dict(time=(i + 1) * duration, equity=str(equity)))
        return dict(candidate_id=name, equity=points)

    def family(self, size=240, count=10, duration=86400000):
        rng = Random(18)
        return [self.candidate(f'candidate-{j:02}', [str(rng.uniform(-.03, .03) + j * .0001)
                                                for _ in range(size)], duration) for j in range(count)]

    def test_moments_match_independent_numpy_scipy_and_native_units(self):
        raw = ['-.03', '.02', '.012', '-.008', '.04', '.001', '.004']
        result = return_moments(raw)
        values = np.array(raw, dtype=float)
        self.assertAlmostEqual(result['sharpe_native'], values.mean() / values.std(ddof=1), places=14)
        self.assertAlmostEqual(result['skewness'], skew(values, bias=True), places=14)
        self.assertAlmostEqual(result['kurtosis'], kurtosis(values, fisher=False, bias=True), places=13)
        scaled = return_moments([Decimal(v) * Decimal('1e-100') for v in raw])
        self.assertEqual(scaled['sharpe_native'], result['sharpe_native'])
        self.assertEqual(scaled['kurtosis'], result['kurtosis'])
        self.assertEqual(return_moments(['0'] * 30)['status'], 'unavailable')

    def test_dsr_formula_matches_separate_scipy_normal_implementation(self):
        moments = dict(status='available', sharpe_native=.12, skewness=-.7, kurtosis=5., sample_returns=1250)
        sharpes = [-.12, -.08, -.04, 0., .01, .03, .04, .05, .07, .12]
        result = deflated_sharpe(moments, sharpes, 100)
        gamma = 0.5772156649015329
        expected_threshold = np.std(sharpes, ddof=1) * ((1 - gamma) * norm.ppf(.99)
                                                      + gamma * norm.ppf(1 - 1 / (100 * np.e)))
        expected_z = (.12 - expected_threshold) * np.sqrt(1249) / np.sqrt(1 + .7 * .12 + .12 ** 2)
        self.assertAlmostEqual(result['benchmark_sharpe_native'], expected_threshold, places=14)
        self.assertAlmostEqual(result['z_statistic'], expected_z, places=13)
        self.assertAlmostEqual(result['value'], norm.cdf(expected_z), places=14)
        more = deflated_sharpe(moments, sharpes, 1000)
        self.assertGreater(more['benchmark_sharpe_native'], result['benchmark_sharpe_native'])
        self.assertLess(more['value'], result['value'])

    def test_dsr_unknown_trial_count_missing_variance_and_invalid_correction_are_unavailable(self):
        m = dict(status='available', sharpe_native=.1, skewness=0., kurtosis=3., sample_returns=100)
        self.assertIn('unknown', deflated_sharpe(m, list(range(10)), None)['reason'])
        self.assertIsNone(deflated_sharpe(m, list(range(9)), 10)['value'])
        self.assertIsNone(deflated_sharpe(m, [1.] * 10, 10)['value'])
        m.update(sharpe_native=1., skewness=10.)
        self.assertIn('correction', deflated_sharpe(m, list(range(10)), 10)['reason'])
        for bad in (True, 2, 1.2, 1000001):
            with self.assertRaises(LedgerError): deflated_sharpe(m, list(range(10)), bad)

    def test_exhaustive_cscv_matches_independent_matrix_selection_ranks_and_logits(self):
        candidates = self.family(count=5)
        panel, _ = aligned_panel(candidates, '1d')
        result = cscv(panel, 8)
        self.assertEqual(result['status'], 'available')
        self.assertEqual(result['planned_splits'], 70)
        matrix = np.array([[float(v) for v in row['returns']] for row in panel]).T
        expected = []
        for fold, blocks in zip(result['folds'], combinations(range(8), 4)):
            mask = np.isin(np.arange(240) // 30, blocks)
            train = matrix[mask].mean(axis=0) / matrix[mask].std(axis=0, ddof=1)
            test = matrix[~mask].mean(axis=0) / matrix[~mask].std(axis=0, ddof=1)
            winner = int(np.argmax(train))
            rank = rankdata(test, method='average')[winner]
            omega = rank / 6
            self.assertEqual(fold['selected_candidate'], panel[winner]['candidate_id'])
            self.assertEqual(fold['test_rank'], rank)
            self.assertAlmostEqual(fold['logit'], log(omega / (1 - omega)), places=14)
            for score, a, b in zip(fold['scores'], train, test):
                self.assertAlmostEqual(score['train_sharpe'], a, places=13)
                self.assertAlmostEqual(score['test_sharpe'], b, places=13)
            expected.append(omega < .5)
        self.assertEqual(result['value'], sum(expected) / 70)

    def test_tied_candidates_use_stable_is_identity_and_oos_midranks(self):
        first = self.family(count=2)[0]
        other = deepcopy(first)
        first['candidate_id'] = 'z'
        other['candidate_id'] = 'a'
        panel, _ = aligned_panel([first, other], '1d')
        result = cscv(panel, 8)
        self.assertEqual(result['median_tie_splits'], 70)
        self.assertEqual(result['value'], 0)
        self.assertTrue(all(f['selected_candidate'] == 'a' and f['logit'] == 0 for f in result['folds']))

    def test_failed_split_is_not_removed_from_pbo_denominator(self):
        raw = [Decimal(0)] * 120 + [Decimal('.01') if i % 2 else Decimal('-.01') for i in range(120)]
        family = [self.candidate('intermittent', raw), self.family(count=2)[1]]
        panel, _ = aligned_panel(family, '1d')
        result = cscv(panel, 8)
        self.assertEqual(result['status'], 'unavailable')
        self.assertIsNone(result['value'])
        self.assertLess(result['available_splits'], 70)
        self.assertEqual(len(result['folds']), 70)
        self.assertTrue(any(f['status'] == 'unavailable' for f in result['folds']))

    def test_sampling_coverage_and_span_gates_prevent_short_history_inference(self):
        short = self.family(size=70, count=2, duration=3600000)
        report = analyze_multiple_testing(short, '1h', MultipleTestingPlan(), complete_family=True)
        self.assertIn('30 calendar', report['deflated_sharpe']['reason'])
        self.assertIsNone(report['pbo']['value'])
        report = analyze_multiple_testing(self.family(), '1d', MultipleTestingPlan(independent_trials=10))
        self.assertIn('incomplete', report['pbo']['reason'])
        report = analyze_multiple_testing(self.family(size=31), '1d', MultipleTestingPlan(), complete_family=True)
        self.assertIn('60 calendar', report['pbo']['reason'])
        panel, _ = aligned_panel(self.family(size=241, count=2), '1d')
        self.assertIn('equally', cscv(panel, 8)['reason'])
        panel, _ = aligned_panel(self.family(size=232, count=2), '1d')
        self.assertIn('30 native', cscv(panel, 8)['reason'])

    def test_flat_candidates_and_unknown_count_are_not_implicitly_validated(self):
        family = self.family()
        family.append(self.candidate('cash', [0] * 240))
        report = analyze_multiple_testing(family, '1d', MultipleTestingPlan(independent_trials=10), complete_family=True)
        self.assertIn('undefined', report['deflated_sharpe']['reason'])
        self.assertIsNone(report['pbo']['value'])
        report = analyze_multiple_testing(self.family(), '1d', MultipleTestingPlan(), complete_family=True)
        self.assertIn('unknown', report['deflated_sharpe']['reason'])
        self.assertEqual(report['pbo']['status'], 'available')

    def test_input_integrity_and_strict_plan_contracts(self):
        for kwargs in (dict(blocks=9), dict(blocks=True), dict(independent_trials='10'), dict(independent_trials=9)):
            with self.assertRaises(ValidationError): MultipleTestingPlan(**kwargs)
        base = self.family(count=2)
        mutations = [lambda x:x[1].update(candidate_id=x[0]['candidate_id']),
                     lambda x:x[1]['equity'][3].update(time=42),
                     lambda x:x[1]['equity'][3].update(equity='0'),
                     lambda x:x[1]['equity'][3].update(equity=float('nan')),
                     lambda x:x[1]['equity'].reverse(),
                     lambda x:x[1]['equity'].pop()]
        for mutate in mutations:
            data = deepcopy(base)
            mutate(data)
            with self.assertRaises(LedgerError): aligned_panel(data, '1d')

    def test_complete_report_is_deterministic_input_preserving_and_order_independent(self):
        family = self.family()
        before = deepcopy(family)
        plan = MultipleTestingPlan(independent_trials=100)
        first = analyze_multiple_testing(family, '1d', plan, complete_family=True)
        self.assertEqual(first, analyze_multiple_testing(list(reversed(family)), '1d', plan, complete_family=True))
        self.assertEqual(before, family)
        self.assertEqual(first['deflated_sharpe']['status'], 'available')
        self.assertEqual(first['source']['sample_returns'], 240)
        self.assertEqual(first['source']['recorded_candidates'], 10)
        self.assertEqual(first['pbo']['status'], 'available')


if __name__ == '__main__':
    unittest.main()
