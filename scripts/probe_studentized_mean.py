"""Predeclared synthetic AR(1) development probe of bootstrap-t intervals.

This NumPy research probe is not a production implementation or acceptance of
arbitrary market inference. It preserves failed resamples and every outcome.
"""
import json
from math import sqrt
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import norm
from statsmodels.stats.proportion import proportion_confint


def mean_se(matrix, lags):
    n = matrix.shape[1]
    residual = matrix - matrix.mean(axis=1, keepdims=True)
    long_run = np.mean(residual * residual, axis=1)
    for lag in range(1, lags + 1):
        long_run += 2 * (1 - lag / (lags + 1)) * np.sum(residual[:, lag:] * residual[:, :-lag], axis=1) / n
    return np.sqrt(long_run / n) if np.all(long_run > 0) else None


def main():
    seed, experiments, n, replicates, block, lags = 20261220, 200, 480, 999, 20, 20
    alpha, phi, sigma = .05, .5, .01
    manifest = dict(scope='Synthetic NumPy-only studentized interval DEVELOPMENT probe, not deployed or market evidence',
                    method='Circular block bootstrap-t with analytical Bartlett HAC standard errors on every resample',
                    seed=seed, experiments=experiments, observations=n, bootstrap_replicates=replicates,
                    block_bars=block, hac_lags=lags, alpha=alpha, phi=phi, stationary_sigma=sigma,
                    source='New PCG64 synthetic draws; original failed20261219 calibration preserved unchanged',
                    plan='One stationary Gaussian AR1 null case. Fixed choices declared before execution; compare all methods without choosing a winner from these outcomes.')
    rng = np.random.Generator(np.random.PCG64(seed))
    records = []
    started = perf_counter()
    for experiment in range(experiments):
        values = np.empty(n)
        values[0] = rng.normal(0, sigma)
        for t in range(1, n):
            values[t] = phi * values[t - 1] + rng.normal(0, sigma * sqrt(1 - phi ** 2))
        sampling = np.random.Generator(np.random.PCG64(seed + 1000000 + experiment))
        starts = sampling.integers(0, n, size=(replicates, (n + block - 1) // block))
        indices = ((starts[:, :, None] + np.arange(block)) % n).reshape(replicates, -1)[:, :n]
        resamples = values[indices]
        observed = float(values.mean())
        se = mean_se(values[None, :], lags)
        replicate_se = mean_se(resamples, lags)
        if se is None or replicate_se is None or not np.all(np.isfinite(replicate_se)):
            records.append(dict(experiment=experiment, status='unavailable', reason='At least one undefined resample standard error; no resample dropped'))
            continue
        se = float(se[0])
        means = resamples.mean(axis=1)
        pivots = (means - observed) / replicate_se
        if not np.all(np.isfinite(pivots)):
            records.append(dict(experiment=experiment, status='unavailable', reason='Nonfinite bootstrap pivot; no resample dropped'))
            continue
        qlow, qhigh = np.quantile(pivots, [alpha / 2, 1 - alpha / 2], method='linear')
        studentized = [observed - qhigh * se, observed - qlow * se]
        percentile = np.quantile(means, [alpha / 2, 1 - alpha / 2], method='linear')
        normal = observed + np.array([-1, 1]) * norm.ppf(1 - alpha / 2) * se
        oracle_variance = sigma ** 2 * (n + 2 * sum((n - lag) * phi ** lag for lag in range(1, n))) / n ** 2
        oracle = observed + np.array([-1, 1]) * norm.ppf(1 - alpha / 2) * sqrt(oracle_variance)
        records.append(dict(experiment=experiment, status='available',
            studentized_covers=bool(studentized[0] <= 0 <= studentized[1]),
            percentile_covers=bool(percentile[0] <= 0 <= percentile[1]),
            hac_normal_covers=bool(normal[0] <= 0 <= normal[1]),
            oracle_covers=bool(oracle[0] <= 0 <= oracle[1]),
            studentized_interval=[float(x) for x in studentized],
            studentized_p_value=(1 + int(np.sum(pivots >= observed / se))) / (replicates + 1)))
    summary = {}
    for method in ('studentized', 'percentile', 'hac_normal', 'oracle'):
        available = [r[method + '_covers'] for r in records if r['status'] == 'available']
        if not available:
            summary[method] = dict(status='unavailable')
            continue
        low, high = proportion_confint(sum(available), len(available), alpha=.05, method='wilson')
        summary[method] = dict(covered=sum(available), available_experiments=len(available),
                              unavailable_experiments=experiments - len(available), rate=sum(available) / len(available),
                              pointwise_wilson_95=[float(low), float(high)])
    result = dict(status='development_evidence_collected', manifest=manifest, summary=summary, experiments=records,
                  seconds=round(perf_counter() - started, 6),
                  limitations=['One synthetic case does not establish nominal coverage, valid p-values or arbitrary market adequacy.',
                               'This prototype needs independent pivot/reference tests and broader fresh-seed calibration before production integration.',
                               'Simulation intervals are pointwise; selecting methods or seeds after outcomes is additional research selection.'])
    out = Path('artifacts/mean-inference/studentized-probe.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(dict(status=result['status'], seconds=result['seconds'], artifact=str(out), summary=summary)))


if __name__ == '__main__':
    main()
