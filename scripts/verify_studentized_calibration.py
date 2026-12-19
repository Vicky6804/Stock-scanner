"""Independently audit both predeclared suites and selected ARCH replays."""
import hashlib
import gc
import json
from math import sqrt
from pathlib import Path
import sys
from unittest.mock import patch

import arch
from arch.bootstrap import CircularBlockBootstrap
import numpy as np
from scipy.stats import beta, norm
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.sandwich_covariance import cov_hac

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.quant.studentized_mean import STUDENTIZED_ENGINE, StudentizedMeanPlan, studentized_mean


def exact_interval(successes, total, alpha):
    return [float(beta.ppf(alpha / 2, successes, total - successes + 1)) if successes else 0.,
            float(beta.ppf(1 - alpha / 2, successes + 1, total - successes)) if successes != total else 1.]


def reference_holm_decision(pvalues):
    # Holm with one hypothesis is exactly the unadjusted threshold. Avoid
    # thousands of statsmodels full-GC calls for this identity; multi-candidate
    # families still use the independent library implementation.
    if len(pvalues) == 1:
        return bool(pvalues[0] <= .05)
    # The reference's explicit full GC has no numerical role. Scope suppression
    # to this call and restore it immediately; all statistical branches remain
    # the unmodified independent implementation.
    with patch.object(gc, 'collect', return_value=0):
        return bool(multipletests(pvalues, alpha=.05, method='holm')[0].any())


def main():
    assert arch.__version__ == '9.0.0', 'Use pinned development reference requirements'
    output = Path('artifacts/mean-inference')
    inputs = [(output / 'studentized-development.json', 'development', 20261222),
              (output / 'studentized-verification.json', 'verification', 20261223)]
    certificates = []
    total_checks = references = candidates = family_decisions = 0
    for path, phase, seed in inputs:
        artifact = json.loads(path.read_text(encoding='utf-8'))
        manifest = artifact['manifest']
        assert artifact['assessment']['status'] == 'no_detected_violation_at_declared_precision'
        assert manifest['phase'] == phase and manifest['seed'] == seed
        assert manifest['predeclared_suite_seeds'] == [20261222, 20261223]
        assert manifest['experiments_per_case'] == 1000 and manifest['observations'] == 480
        assert manifest['combined_check_family'] == 40 and manifest['checks_per_suite'] == 20
        assert manifest['plan']['hac_lags'] == manifest['plan']['block_bars'] == 20
        assert manifest['plan']['replicates'] == 999 and manifest['plan']['alpha'] == '0.05'
        assert manifest['engine'] == STUDENTIZED_ENGINE
        assert [c['case'] for c in artifact['cases']] == manifest['cases']
        assert [c['name'] for c in manifest['cases']] == ['iid_gaussian_null', 'stationary_ar1_null',
            'iid_student_t5_null', 'correlated_gaussian_family_null', 'iid_gaussian_positive_mean']
        checks = []
        for case_index, case in enumerate(artifact['cases']):
            config, records = case['case'], case['experiments']
            assert len(records) == 1000 and [r['experiment'] for r in records] == list(range(1000))
            rng = np.random.Generator(np.random.PCG64(seed + case_index * 1000000))
            derived = {'studentized':dict(rejected=[], coverage=[[] for _ in range(config['family'])]),
                       'oracle':dict(rejected=[], coverage=[[] for _ in range(config['family'])])}
            for index, record in enumerate(records):
                n, m, sigma = 480, config['family'], .01
                if config['distribution'] == 'student_t5':
                    data = rng.standard_t(5, size=(n, m)) * sigma * sqrt(3 / 5)
                elif m == 3:
                    data = sigma * (sqrt(.5) * rng.normal(size=(n, 1)) + sqrt(.5) * rng.normal(size=(n, m)))
                elif config['phi']:
                    data = np.empty((n, 1))
                    data[0, 0] = rng.normal(0, sigma)
                    for t in range(1, n):
                        data[t, 0] = config['phi'] * data[t - 1, 0] + rng.normal(0, sigma * sqrt(1 - config['phi'] ** 2))
                else:
                    data = rng.normal(0, sigma, size=(n, m))
                data += config['mean']
                rows = record['candidate_results']
                assert len(rows) == m and [r['candidate_id'] for r in rows] == ['candidate-' + str(i) for i in range(m)]
                for column, row in enumerate(rows):
                    candidates += 1
                    assert row['status'] == 'available' and row['failed_replicates'] == []
                    assert 0 < row['p_value'] <= 1 and abs(row['p_value'] * 1000 - round(row['p_value'] * 1000)) < 1e-9
                    identity = dict(engine=STUDENTIZED_ENGINE, seed=(seed + index) % 4294967296, candidate_id=row['candidate_id'])
                    expected_seed = int(hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16], 16)
                    assert row['candidate_seed'] == expected_seed
                    derived['studentized']['coverage'][column].append(row['covers'])
                    if index in (0, 499, 999):
                        plan = StudentizedMeanPlan.model_validate(dict(manifest['plan'], seed=(seed + index) % 4294967296))
                        raw = data[:, column]
                        replay = studentized_mean([str(v) for v in raw], plan, row['candidate_id'])
                        assert replay['p_value'] == row['p_value'] and replay['sampling_sha256'] == row['sampling_sha256']
                        reference = CircularBlockBootstrap(20, raw, seed=expected_seed)
                        def se(params, sample):
                            fit = sm.OLS(sample, np.ones((len(sample), 1))).fit()
                            return np.sqrt(np.diag(cov_hac(fit, nlags=20, use_correction=False)))
                        interval = reference.conf_int(lambda sample:np.array([sample.mean()]), reps=999,
                            method='studentized', size=.95, std_err_func=se)[:, 0]
                        np.testing.assert_allclose([float(x) / 100 for x in replay['confidence_interval_native_pct']], interval, rtol=1e-10, atol=1e-14)
                        assert bool(interval[0] <= config['mean'] <= interval[1]) == row['covers']
                        references += 1
                decision = reference_holm_decision([r['p_value'] for r in rows])
                assert decision == record['studentized_family_rejected']
                derived['studentized']['rejected'].append(decision)
                family_decisions += 1
                if config['distribution'] == 'normal':
                    phi = config['phi']
                    var_mean = sigma ** 2 * (n + 2 * sum((n - lag) * phi ** lag for lag in range(1, n))) / n ** 2
                    oracle_p = []
                    for column, row in enumerate(rows):
                        location = data[:, column].mean()
                        oracle_p.append(float(norm.sf(location / sqrt(var_mean))))
                        cover = bool(abs(location - config['mean']) <= norm.ppf(.975) * sqrt(var_mean))
                        assert cover == row['oracle_covers']
                        derived['oracle']['coverage'][column].append(cover)
                    oracle_decision = reference_holm_decision(oracle_p)
                    assert oracle_decision == record['oracle_family_rejected']
                    derived['oracle']['rejected'].append(oracle_decision)
                    family_decisions += 1
                else:
                    assert record['oracle_family_rejected'] is None and all(r['oracle_covers'] is None for r in rows)
            for method in ('studentized', 'oracle'):
                summary = case['summary'][method]
                if method == 'oracle' and config['distribution'] != 'normal':
                    assert summary['status'] == 'unavailable'
                    continue
                outcomes = derived[method]
                assert summary['available_experiments'] == 1000 and summary['unavailable_experiments'] == 0
                assert summary['family_rejections'] == sum(outcomes['rejected'])
                assert summary['rate'] == sum(outcomes['rejected']) / 1000
                if not config['mean']:
                    bounds = exact_interval(sum(outcomes['rejected']), 1000, .05 / 40)
                    np.testing.assert_allclose(summary['simultaneous_cp_family_rate'], bounds, atol=1e-14)
                    assert bounds[0] <= .05
                    checks.append(bounds)
                assert len(summary['candidate_ci_coverage']) == config['family']
                for column, coverage in enumerate(summary['candidate_ci_coverage']):
                    covered = sum(outcomes['coverage'][column])
                    assert coverage['covered'] == covered and coverage['available_experiments'] == 1000
                    assert coverage['rate'] == covered / 1000
                    bounds = exact_interval(covered, 1000, .05 / 40)
                    np.testing.assert_allclose(coverage['simultaneous_cp'], bounds, atol=1e-14)
                    assert bounds[1] >= .95 and not coverage['detected_undercoverage']
                    checks.append(bounds)
        assert len(checks) == 20 and max(hi - lo for lo, hi in checks) <= .06
        assert artifact['assessment']['violations'] == []
        total_checks += len(checks)
        certificates.append(dict(phase=phase, seed=seed, artifact=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            checks=len(checks), maximum_simultaneous_width=max(hi - lo for lo, hi in checks)))
    assert total_checks == 40 and references == 42 and candidates == 14000 and family_decisions == 18000
    certificate = dict(status='verified_declared_synthetic_checks', engine=STUDENTIZED_ENGINE, production_eligible=False,
        suites=certificates, simultaneous_checks=total_checks, candidate_seed_and_outcome_rows_checked=candidates,
        independently_recomputed_holm_family_decisions=family_decisions, independently_arch_replayed_samples=references,
        scope=dict(observations=480, hac_lags=20, block_bars=20, replicates=999, alpha='.05', family_sizes=[1, 3]),
        reference=dict(arch=arch.__version__, numpy=np.__version__),
        limitations=['Limited to the two predeclared synthetic suites and specified settings; no arbitrary-market or profit-probability certification.',
                     'Calibration records and all earlier failures remain preserved; no inference API/UI or whole-goal completion is implied.'])
    destination = Path('docs/studentized_mean_validation.json')
    destination.write_text(json.dumps(certificate, indent=2), encoding='utf-8')
    print(json.dumps(dict(status=certificate['status'], certificate=str(destination), simultaneous_checks=total_checks,
        candidate_rows=candidates, independent_family_decisions=family_decisions, arch_samples=references)))


if __name__ == '__main__':
    main()
