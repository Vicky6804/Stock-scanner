"""Two predeclared fresh-seed suites for the ARCH-recipe bootstrap-t candidate.

All results, unavailable draws, exact simultaneous intervals and original failed
methods remain separate. A passed synthetic suite is not market calibration.
"""
import argparse
import json
from math import sqrt
from pathlib import Path
import platform
import sys
from time import perf_counter

import numpy as np
from scipy.stats import norm
import scipy
from statsmodels.stats.proportion import proportion_confint

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.quant.mean_inference import holm_adjust
from app.quant.studentized_mean import STUDENTIZED_ENGINE, StudentizedMeanPlan, studentized_mean


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=int, choices=[20261222, 20261223], required=True)
    parser.add_argument('--phase', choices=['development', 'verification'], required=True)
    parser.add_argument('--experiments', type=int, default=1000)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if (args.seed == 20261222) != (args.phase == 'development') or not 100 <= args.experiments <= 1000:
        parser.error('Predeclared development seed20261222 or verification seed20261223 and100–1000experiments required')
    output = Path(args.output)
    if output.exists():
        parser.error('Preserve existing evidence: use a new output path rather than overwriting')
    plan = StudentizedMeanPlan(hac_lags=20, block_bars=20, replicates=999, seed=args.seed)
    n, sigma, rho, alpha = 480, .01, .5, .05
    cases = [dict(name='iid_gaussian_null', family=1, phi=0., mean=0., distribution='normal'),
             dict(name='stationary_ar1_null', family=1, phi=.5, mean=0., distribution='normal'),
             dict(name='iid_student_t5_null', family=1, phi=0., mean=0., distribution='student_t5'),
             dict(name='correlated_gaussian_family_null', family=3, phi=0., mean=0., distribution='normal'),
             dict(name='iid_gaussian_positive_mean', family=1, phi=0., mean=.002, distribution='normal')]
    # Thirteen interval-coverages + seven null-family rates per suite. Both
    # suites were declared before either result, so use forty simultaneous checks.
    per_suite = sum(c['family'] for c in cases) + sum(c['family'] for c in cases if c['distribution'] == 'normal')
    per_suite += sum(not c['mean'] for c in cases) + sum(not c['mean'] and c['distribution'] == 'normal' for c in cases)
    assert per_suite == 20
    interval_alpha = .05 / (2 * per_suite)
    manifest = dict(engine=STUDENTIZED_ENGINE, phase=args.phase, seed=args.seed, experiments_per_case=args.experiments,
        observations=n, native_return_sigma=sigma, correlated_family_rho=rho, plan=plan.model_dump(mode='json'), cases=cases,
        predeclared_suite_seeds=[20261222, 20261223], checks_per_suite=per_suite, combined_check_family=40,
        simultaneous_interval='Exact Clopper-Pearson at0.05/40; no independence between checks assumed',
        maximum_simultaneous_width=.06, scope='Synthetic native-return validation for these fixed settings, not trading or universal market evidence',
        numerical_versions=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
        original_failed_artifacts=['calibration.json', 'studentized-probe.json', 'calibration-expanded.json'])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.with_name(output.stem + '-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    started = perf_counter()
    results = []
    for case_index, case in enumerate(cases):
        generator = np.random.Generator(np.random.PCG64(args.seed + case_index * 1000000))
        records = []
        for experiment in range(args.experiments):
            m = case['family']
            if case['distribution'] == 'student_t5':
                data = generator.standard_t(5, size=(n, m)) * sigma * sqrt(3 / 5)
            elif m == 3:
                data = sigma * (sqrt(rho) * generator.normal(size=(n, 1)) + sqrt(1 - rho) * generator.normal(size=(n, m)))
            elif case['phi']:
                data = np.empty((n, 1))
                data[0, 0] = generator.normal(0, sigma)
                for t in range(1, n):
                    data[t, 0] = case['phi'] * data[t - 1, 0] + generator.normal(0, sigma * sqrt(1 - case['phi'] ** 2))
            else:
                data = generator.normal(0, sigma, size=(n, m))
            data += case['mean']
            trial_plan = StudentizedMeanPlan.model_validate(dict(plan.model_dump(mode='json'), seed=(args.seed + experiment) % 4294967296))
            rows, oracle = [], []
            for column in range(m):
                identity = 'candidate-' + str(column)
                report = studentized_mean([str(v) for v in data[:, column]], trial_plan, identity)
                interval = report.get('confidence_interval_native_pct')
                row = dict(candidate_id=identity, status=report['status'], p_value=report['p_value'],
                    failed_replicates=report.get('failed_replicates', []),
                    covers=(float(interval[0]) <= 100 * case['mean'] <= float(interval[1])) if interval else None,
                    oracle_covers=None, candidate_seed=report.get('candidate_seed'), sampling_sha256=report.get('sampling_sha256'))
                if case['distribution'] == 'normal':
                    phi = case['phi']
                    true_var_mean = sigma ** 2 * (n + 2 * sum((n - lag) * phi ** lag for lag in range(1, n))) / n ** 2
                    oracle.append(dict(candidate_id=identity, p_value=float(norm.sf(data[:, column].mean() / sqrt(true_var_mean)))))
                    row['oracle_covers'] = bool(abs(data[:, column].mean() - case['mean']) <= norm.ppf(.975) * sqrt(true_var_mean))
                rows.append(row)
            adjusted = holm_adjust([dict(candidate_id=r['candidate_id'], p_value=r['p_value']) for r in rows], alpha)
            records.append(dict(experiment=experiment, candidate_results=rows,
                studentized_family_rejected=any(r['reject'] for r in adjusted['hypotheses']) if adjusted['status'] == 'available' else None,
                oracle_family_rejected=any(r['reject'] for r in holm_adjust(oracle, alpha)['hypotheses']) if oracle else None))
        results.append(dict(case=case, experiments=records))
    checks, violations, unavailable = [], [], False
    for result in results:
        case, records = result['case'], result['experiments']
        summary = {}
        for method in ('studentized', 'oracle'):
            if method == 'oracle' and case['distribution'] != 'normal':
                summary[method] = dict(status='unavailable', reason='No finite-sample Gaussian oracle claimed for Student-t means')
                continue
            rejections = [r[method + '_family_rejected'] for r in records]
            known = [x for x in rejections if x is not None]
            unavailable |= len(known) != args.experiments
            report = dict(family_rejections=sum(known), available_experiments=len(known),
                          unavailable_experiments=args.experiments - len(known), rate=sum(known) / len(known) if known else None)
            if not case['mean']:
                if known:
                    bounds = [float(x) for x in proportion_confint(sum(known), len(known), alpha=interval_alpha, method='beta')]
                    report['simultaneous_cp_family_rate'] = bounds
                    checks.append(bounds)
                    if bounds[0] > alpha:
                        violations.append(dict(case=case['name'], method=method, check='null_family_inflation'))
                else:
                    checks.append([0., 1.])
            coverages = []
            for column in range(case['family']):
                field = 'covers' if method == 'studentized' else 'oracle_covers'
                sample = [r['candidate_results'][column][field] for r in records]
                known = [x for x in sample if x is not None]
                unavailable |= len(known) != args.experiments
                bounds = [float(x) for x in proportion_confint(sum(known), len(known), alpha=interval_alpha, method='beta')] if known else [0., 1.]
                checks.append(bounds)
                coverage = dict(candidate_id='candidate-' + str(column), covered=sum(known), available_experiments=len(known),
                    rate=sum(known) / len(known) if known else None, simultaneous_cp=bounds,
                    detected_undercoverage=bool(bounds[1] < .95))
                if coverage['detected_undercoverage']:
                    violations.append(dict(case=case['name'], method=method, candidate=coverage['candidate_id'], check='interval_undercoverage'))
                coverages.append(coverage)
            report['candidate_ci_coverage'] = coverages
            summary[method] = report
        result['summary'] = summary
    assert len(checks) == per_suite, 'No predeclared calibration check may be dropped'
    width = max(high - low for low, high in checks)
    assessment = ('not_accepted_detected_violation' if violations else 'not_accepted_unavailable_evidence' if unavailable
                  else 'not_accepted_insufficient_precision' if width > .06 else 'no_detected_violation_at_declared_precision')
    final = dict(status='evidence_collected', manifest=manifest, cases=results, seconds=round(perf_counter() - started, 6),
        assessment=dict(status=assessment, violations=violations, checks_retained=len(checks), maximum_simultaneous_width=width),
        limitations=['Both predeclared suites must be assessed, not whichever has a more attractive result.',
            'Even clean declared synthetic evidence does not calibrate arbitrary market dependence, nonstationarity, other settings or external strategy selection.',
            'No live orders, provider data or source strategy executions occur in this synthetic experiment.'])
    output.write_text(json.dumps(final, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(dict(status=final['status'], phase=args.phase, seconds=final['seconds'], artifact=str(output),
        assessment=final['assessment'], rates={r['case']['name']:{method:s.get('rate') for method, s in r['summary'].items()} for r in results})))


if __name__ == '__main__':
    main()
