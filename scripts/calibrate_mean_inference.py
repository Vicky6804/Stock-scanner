"""Reproducible synthetic sampling evidence, not market/profit validation.

Reports uncertainty and detected failure as well as success; it never picks
seeds, bandwidths, models or samples after inspecting their rejection rates.
"""
import argparse
from decimal import Decimal
import json
from math import sqrt
from pathlib import Path
import platform
import sys
from time import perf_counter

import numpy as np
from scipy.stats import norm
import scipy
import statsmodels
from statsmodels.stats.proportion import proportion_confint

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.quant.mean_inference import MEAN_INFERENCE_ENGINE, MeanInferencePlan, bootstrap_mean, hac_mean, holm_adjust


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--experiments', type=int, default=200)
    parser.add_argument('--observations', type=int, default=480)
    parser.add_argument('--replicates', type=int, default=999)
    parser.add_argument('--seed', type=int, default=20261219)
    parser.add_argument('--output', default='artifacts/mean-inference/calibration-protocol-v2.json')
    args = parser.parse_args()
    if not 100 <= args.experiments <= 1000 or not 400 <= args.observations <= 2000:
        parser.error('Require 100–1000 experiments and 400–2000 observations')
    plan = MeanInferencePlan(hac_lags=20, block_bars=20, replicates=args.replicates, seed=args.seed)
    alpha = float(plan.alpha)
    if plan.replicates * alpha / 2 < 20 or plan.replicates * alpha / 3 < 10:
        parser.error('Replicates fail the confidence-tail or three-hypothesis MC precision gate')
    cases = [dict(name='iid_gaussian_null', family=1, phi=0., mean=0., distribution='normal'),
             dict(name='stationary_ar1_null', family=1, phi=.5, mean=0., distribution='normal'),
             dict(name='iid_student_t5_null', family=1, phi=0., mean=0., distribution='student_t5'),
             dict(name='correlated_gaussian_family_null', family=3, phi=0., mean=0., distribution='normal'),
             dict(name='iid_gaussian_positive_mean', family=1, phi=0., mean=.002, distribution='normal')]
    # Twenty candidate-interval checks plus eleven null-family checks. Exact
    # binomial intervals + Bonferroni tolerate dependence between these checks.
    check_count = (2 * sum(c['family'] for c in cases)
                   + sum(c['family'] for c in cases if c['distribution'] == 'normal')
                   + 2 * sum(not c['mean'] for c in cases)
                   + sum(not c['mean'] and c['distribution'] == 'normal' for c in cases))
    check_alpha = .05 / check_count
    manifest = dict(engine=MEAN_INFERENCE_ENGINE, scope='Synthetic CPU-only native-return generators; not market data or trading profitability evidence',
                    calibration_protocol='simultaneous-sampling-evidence/2', simultaneous_check_count=check_count,
                    simultaneous_interval_method='Exact Clopper-Pearson intervals at alpha=0.05/check_count',
                    maximum_accepted_simultaneous_interval_width=.06,
                    seed=args.seed, experiments_per_case=args.experiments, observations=args.observations,
                    plan=plan.model_dump(mode='json'), native_return_sigma=.01, correlated_family_rho=.5,
                    cases=cases, versions=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__, statsmodels=statsmodels.__version__),
                    policy='Cases, seeds, counts and bandwidths declared before evaluation. No model or result is silently dropped.')
    started = perf_counter()
    results = []
    for case_index, case in enumerate(cases):
        rng = np.random.Generator(np.random.PCG64(args.seed + case_index * 1000000))
        records = []
        for experiment in range(args.experiments):
            n, m = args.observations, case['family']
            sigma = .01
            if case['distribution'] == 'student_t5':
                data = rng.standard_t(5, size=(n, m)) * sigma * sqrt(3 / 5)
            elif m == 3:
                data = sigma * (sqrt(.5) * rng.normal(size=(n, 1)) + sqrt(.5) * rng.normal(size=(n, m)))
            elif case['phi']:
                data = np.empty((n, 1))
                data[0, 0] = rng.normal(0, sigma)
                for t in range(1, n):
                    data[t, 0] = case['phi'] * data[t - 1, 0] + rng.normal(0, sigma * sqrt(1 - case['phi'] ** 2))
            else:
                data = rng.normal(0, sigma, size=(n, m))
            data += case['mean']
            trial_plan = MeanInferencePlan.model_validate(dict(plan.model_dump(mode='json'), seed=(args.seed + experiment) % 4294967296))
            rows = []
            oracle = []
            for column in range(m):
                identity = 'candidate-' + str(column)
                values = [Decimal(str(v)) for v in data[:, column]]
                hac = hac_mean(values, plan.hac_lags)
                block = bootstrap_mean(values, trial_plan, identity)
                row = dict(candidate_id=identity, hac_p_value=hac.get('p_value'), bootstrap_p_value=block.get('p_value'),
                           hac_status=hac['status'], bootstrap_status=block['status'], oracle_ci_covers_true_mean=None)
                for method, report in [('hac', hac), ('bootstrap', block)]:
                    interval = report.get('confidence_interval_native_pct')
                    row[method + '_ci_covers_true_mean'] = (float(interval[0]) <= 100 * case['mean'] <= float(interval[1])) if interval else None
                rows.append(row)
                if case['distribution'] == 'normal':
                    phi = case['phi']
                    true_variance_mean = sigma ** 2 * (n + 2 * sum((n - lag) * phi ** lag for lag in range(1, n))) / n ** 2
                    oracle.append(dict(candidate_id=identity, p_value=float(norm.sf(data[:, column].mean() / sqrt(true_variance_mean)))))
                    critical = norm.ppf(1 - alpha / 2) * sqrt(true_variance_mean)
                    row['oracle_ci_covers_true_mean'] = bool(abs(data[:, column].mean() - case['mean']) <= critical)
            record = dict(experiment=experiment, candidate_results=rows)
            for method, field in [('hac', 'hac_p_value'), ('bootstrap', 'bootstrap_p_value')]:
                adjusted = holm_adjust([dict(candidate_id=r['candidate_id'], p_value=r[field]) for r in rows], alpha)
                record[method + '_family_rejected'] = any(r['reject'] for r in adjusted['hypotheses']) if adjusted['status'] == 'available' else None
            record['gaussian_known_covariance_oracle_family_rejected'] = (any(r['reject'] for r in holm_adjust(oracle, alpha)['hypotheses']) if oracle else None)
            records.append(record)
        summary = {}
        for method in ('hac', 'bootstrap', 'gaussian_known_covariance_oracle'):
            values = [r[method + '_family_rejected'] for r in records]
            known = [v for v in values if v is not None]
            if not known:
                summary[method] = dict(status='unavailable', reason='No finite-sample Gaussian oracle is asserted for Student-t means')
                continue
            rejected = sum(known)
            low, high = proportion_confint(rejected, len(known), alpha=.05, method='wilson')
            entry = dict(status='evidence_collected', observed_family_rejections=rejected, available_experiments=len(known),
                         unavailable_experiments=len(values) - len(known), rate=rejected / len(known), wilson_95=[float(low), float(high)],
                         interpretation='Power' if case['mean'] else 'Family false-positive frequency under this specified generator',
                         detected_inflation_above_nominal=bool(low > alpha) if not case['mean'] else None)
            if not case['mean']:
                joint_low, joint_high = proportion_confint(rejected, len(known), alpha=check_alpha, method='beta')
                entry.update(simultaneous_cp=[float(joint_low), float(joint_high)],
                             simultaneous_detected_inflation=bool(joint_low > alpha))
            # Correlated candidate intervals are not independent Bernoulli
            # replications: report candidate-wise coverage, never pool them.
            candidate_coverage = []
            prefix = 'oracle' if method == 'gaussian_known_covariance_oracle' else method
            for column in range(case['family']):
                sample = [record['candidate_results'][column][prefix + '_ci_covers_true_mean'] for record in records]
                sample = [x for x in sample if x is not None]
                if not sample:
                    candidate_coverage.append(dict(candidate_id='candidate-' + str(column), status='unavailable'))
                    continue
                ci_low, ci_high = proportion_confint(sum(sample), len(sample), alpha=.05, method='wilson')
                joint_low, joint_high = proportion_confint(sum(sample), len(sample), alpha=check_alpha, method='beta')
                candidate_coverage.append(dict(candidate_id='candidate-' + str(column), covered=sum(sample), experiments=len(sample),
                    rate=sum(sample) / len(sample), wilson_95=[float(ci_low), float(ci_high)],
                    detected_undercoverage_below_nominal=bool(ci_high < 1 - alpha),
                    simultaneous_cp=[float(joint_low), float(joint_high)],
                    simultaneous_detected_undercoverage=bool(joint_high < 1 - alpha)))
            entry['candidate_ci_coverage'] = candidate_coverage
            summary[method] = entry
        results.append(dict(case=case, summary=summary, experiments=records))
    joint_intervals = []
    violations = []
    unavailable = False
    for case in results:
        for method, summary in case['summary'].items():
            if summary['status'] == 'unavailable':
                continue  # The non-Gaussian oracle was explicitly not claimed.
            unavailable |= summary['unavailable_experiments'] > 0
            if 'simultaneous_cp' in summary:
                joint_intervals.append(summary['simultaneous_cp'])
                if summary['simultaneous_detected_inflation']:
                    violations.append(dict(case=case['case']['name'], method=method, check='null_family_inflation'))
            for coverage in summary.get('candidate_ci_coverage', []):
                if 'simultaneous_cp' not in coverage:
                    unavailable = True
                    continue
                joint_intervals.append(coverage['simultaneous_cp'])
                if coverage['simultaneous_detected_undercoverage']:
                    violations.append(dict(case=case['case']['name'], method=method, candidate=coverage['candidate_id'], check='interval_undercoverage'))
    assert len(joint_intervals) == check_count, 'The predeclared simultaneous check family must remain complete'
    largest_width = max(high - low for low, high in joint_intervals)
    assessment = ('not_accepted_detected_violation' if violations else 'not_accepted_unavailable_evidence' if unavailable
                  else 'not_accepted_insufficient_precision' if largest_width > .06 else 'no_detected_violation_at_declared_precision')
    result = dict(status='evidence_collected', manifest=manifest, seconds=round(perf_counter() - started, 6), cases=results,
                  assessment=dict(status=assessment, violations=violations, largest_simultaneous_interval_width=largest_width,
                                  interpretation='Finite synthetic evidence for the predeclared cases; not universal nominal calibration or a market-profit probability'),
                  limitations=['Synthetic generators and sample sizes cover only the declared cases, not arbitrary market dependence or nonstationarity.',
                               'Wilson intervals quantify finite simulation uncertainty, not uncertainty about the validity of the market model.',
                               'A non-detected deviation is not proof of nominal calibration. Reported deviations must remain visible.',
                               'HAC/bootstrap families are evaluated separately; choosing whichever rejects adds another selection layer.',
                               'Gaussian oracle knows the generator covariance; it is a reference check unavailable to a real-data analyst.'])
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(dict(status=result['status'], seconds=result['seconds'], artifact=str(path),
                         assessment=result['assessment'], rates={r['case']['name']:{k:v.get('rate') for k, v in r['summary'].items()} for r in results})))


if __name__ == '__main__':
    main()
