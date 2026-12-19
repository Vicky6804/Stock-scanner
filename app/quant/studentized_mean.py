"""Bounded circular bootstrap-t with the ARCH 7.2 interval recipe.

The original rejected Normal/percentile core remains unchanged. This candidate
uses an analytical HAC SE per resample and the bootstrap population SE for the
original estimate, matching ARCH's studentized confidence-interval construction.
"""
from decimal import Decimal
import hashlib
from math import ceil, isfinite

import numpy as np
from pydantic import Field

from app.quant.mean_inference import MeanInferencePlan, holm_adjust, inference_panel
from app.quant.multiple_testing import unavailable
from app.quant.performance import DAY, number
from app.quant.portfolio_ledger import LedgerError, decimal_math, digest, text
from app.quant.scenario_analysis import percentile

STUDENTIZED_ENGINE = 'arch-recipe-circular-bootstrap-t/1'


class StudentizedMeanPlan(MeanInferencePlan):
    hac_lags: int = Field(default=20, ge=0, le=100, strict=True)
    block_bars: int = Field(default=20, ge=2, le=200, strict=True)
    replicates: int = Field(default=1999, ge=800, le=9999, strict=True)


def hac_se_batch(matrix, lags):
    """Intercept-only Bartlett HAC, n denominator, no correction or clipping.

    Undefined rows retain NaN here and become explicit None in the audit; the
    complete bootstrap result is unavailable if even one row is undefined.
    """
    matrix = np.asarray(matrix, dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] < 2 or not 0 <= lags < matrix.shape[1] or not np.all(np.isfinite(matrix)):
        raise LedgerError('HAC batch requires finite native rows and a valid lag count')
    n = matrix.shape[1]
    residual = matrix - matrix.mean(axis=1, keepdims=True)
    long_run = np.sum(residual * residual, axis=1) / n
    for lag in range(1, lags + 1):
        long_run += 2 * (1 - lag / (lags + 1)) * np.sum(residual[:, lag:] * residual[:, :-lag], axis=1) / n
    answer = np.full(matrix.shape[0], np.nan)
    valid = np.isfinite(long_run) & (long_run > 0)
    answer[valid] = np.sqrt(long_run[valid] / n)
    return answer


def studentized_draws(standardized, plan, seed, batch_size=64):
    data = np.asarray(standardized, dtype=np.float64)
    if data.ndim != 1 or not 2 <= len(data) <= 2000 or not np.all(np.isfinite(data)):
        raise LedgerError('Studentization requires 2–2000 finite native observations')
    if not 1 <= batch_size <= 128 or not 1 <= plan.block_bars <= len(data) or plan.hac_lags >= len(data):
        raise LedgerError('Invalid studentized batch, block or lag size')
    n = len(data)
    width = ceil(n / plan.block_bars)
    rng = np.random.Generator(np.random.PCG64(seed))
    mean = float(data.mean())
    means, errors, pivots, failures, traces = [], [], [], [], []
    sampling = hashlib.sha256()
    for begin in range(0, plan.replicates, batch_size):
        count = min(batch_size, plan.replicates - begin)
        starts = rng.integers(0, n, size=(count, width), dtype=np.int64)
        sampling.update(starts.astype('<u4', copy=False).tobytes(order='C'))
        indices = ((starts[:, :, None] + np.arange(plan.block_bars)) % n).reshape(count, -1)[:, :n]
        resamples = data[indices]
        sample_means = resamples.mean(axis=1)
        sample_errors = hac_se_batch(resamples, plan.hac_lags)
        for offset, (location, se) in enumerate(zip(sample_means, sample_errors)):
            index = begin + offset
            valid = bool(np.isfinite(se) and se > 0)
            pivot = float((location - mean) / se) if valid else None
            if pivot is not None and not isfinite(pivot):
                valid = False
                pivot = None
            means.append(float(location))
            errors.append(float(se) if valid else None)
            pivots.append(pivot)
            if not valid:
                failures.append(index)
            if index < 8:
                traces.append(dict(replicate=index, block_starts_prefix=starts[offset, :20].tolist(),
                                   total_blocks=width, prefix_truncated=width > 20))
    return dict(replicates_requested=plan.replicates, replicates_verified=plan.replicates - len(failures),
                numerics=dict(numpy=np.__version__, generator='PCG64', sampling_index_dtype='uint32 little-endian hash'),
                failed_replicates=failures, null_pivots=pivots, resample_mean_standardized=means,
                resample_hac_se_standardized=errors, candidate_seed=seed,
                sampling_sha256=sampling.hexdigest(), sampling_trace=traces,
                sampling_convention='PCG64 uniform starts; chronological circular blocks; partial final block; SHA256 of little-endian uint32 starts in replicate order')


@decimal_math
def studentized_mean(values, plan, candidate_id, batch_size=64):
    values = [number(v) for v in values]
    if not 2 <= len(values) <= 2000:
        raise LedgerError('Studentized mean requires 2–2000 native returns')
    mean = sum(values, Decimal(0)) / len(values)
    centered = [v - mean for v in values]
    variance = sum((v * v for v in centered), Decimal(0)) / len(values)
    if variance <= 0:
        return unavailable('Zero source variance; bootstrap-t has no sampling denominator', p_value=None)
    scale = variance.sqrt()
    normalized = [float(v / scale) for v in centered]
    seed = int(digest(dict(engine=STUDENTIZED_ENGINE, seed=plan.seed, candidate_id=candidate_id))[:16], 16)
    audit = studentized_draws(normalized, plan, seed, batch_size)
    evidence = dict(mean_native_excess_pct=text(100 * mean), return_scale_native=text(scale),
                    standard_error_recipe='Population SD of all bootstrap mean estimates for interval inversion; per-resample analytical Bartlett HAC SE without finite-sample multiplier', **audit)
    if audit['failed_replicates']:
        return unavailable('At least one undefined resample standard error or pivot; all replicate slots retained and the family is unavailable', p_value=None, **evidence)
    # ARCH conf_int(method=studentized): original-estimate SE is bootstrap
    # population covariance, not the source analytical HAC SE from the probe.
    standard = float(np.std(np.array(audit['resample_mean_standardized']), ddof=0))
    if not isfinite(standard) or standard <= 0:
        return unavailable('Bootstrap mean variance is degenerate or nonfinite', p_value=None, **evidence)
    native_se = scale * Decimal(str(standard))
    observed = float(mean / native_se)
    if not isfinite(observed):
        return unavailable('Nonfinite observed studentized statistic', p_value=None, **evidence)
    pivots = audit['null_pivots']
    exceedances = sum(v >= observed for v in pivots)
    alpha = float(plan.alpha)
    lower, upper = (Decimal(str(percentile(pivots, p))) for p in (alpha / 2, 1 - alpha / 2))
    return dict(status='available', reason=None, p_value=(exceedances + 1) / (plan.replicates + 1),
                null_exceedances=exceedances, minimum_mc_p_value=1 / (plan.replicates + 1),
                observed_statistic=observed, bootstrap_mean_se_native_pct=text(100 * native_se),
                confidence_interval_native_pct=[text(100 * (mean - upper * native_se)), text(100 * (mean - lower * native_se))],
                interpretation='ARCH-recipe bootstrap-t with analytical HAC resample errors; conditional approximate inference, not a probability of future profit', **evidence)


@decimal_math
def analyze_studentized_mean(candidates, interval, plan, complete_family=False, fixed_family=False):
    if type(complete_family) is not bool or type(fixed_family) is not bool:
        raise LedgerError('Family evidence must be explicit booleans')
    panel, times, target = inference_panel(candidates, interval, plan.annual_cash_return_pct)
    n = len(times) - 1
    reason = None
    if not complete_family or not fixed_family:
        reason = 'Complete predeclared-family evidence is required; missing or post hoc hypotheses cannot be excluded'
    elif n < 120 or times[-1] - times[0] < 60 * DAY:
        reason = 'Requires at least 120 native returns spanning 60 calendar days'
    elif n < 10 * (plan.hac_lags + 1):
        reason = 'Requires at least ten observations per HAC lag plus intercept'
    elif n // plan.block_bars < 20:
        reason = 'Requires at least twenty nominal source blocks; independence is not certified'
    elif plan.replicates * float(plan.alpha) / 2 < 20:
        reason = 'Requires twenty expected Monte Carlo draws per reported confidence tail'
    work = len(panel) * plan.replicates * n * (plan.hac_lags + 1)
    if reason is None and work > 500000000:
        reason = 'Work exceeds five hundred million HAC observation-lag products; no hypothesis is dropped'
    rows = [dict(candidate_id=c['candidate_id'], source_series_hash=c['series_hash'], sample_returns=n,
                 studentized=unavailable(reason, p_value=None) if reason else studentized_mean(c['values'], plan, c['candidate_id'])) for c in panel]
    adjustment = holm_adjust([dict(candidate_id=r['candidate_id'], p_value=r['studentized']['p_value']) for r in rows], float(plan.alpha))
    if adjustment['status'] == 'available' and plan.replicates * float(plan.alpha) / len(rows) < 10:
        adjustment = unavailable('Requires ten expected null draws at alpha/family_size for family-adjusted decisions',
            hypotheses=[dict(candidate_id=r['candidate_id'], raw_p_value=r['studentized']['p_value'], adjusted_p_value=None, reject=None) for r in rows])
    return dict(engine=STUDENTIZED_ENGINE, plan=plan.model_dump(mode='json'), candidates=rows, holm=adjustment,
                source=dict(interval=interval, start=times[0], end=times[-1], sample_returns=n,
                            native_cash_hurdle_pct=text(100 * target), complete_recorded_family=complete_family, fixed_family=fixed_family),
                calibration=dict(status='declared_synthetic_checks_verified', production_eligible=False,
                    certificate='docs/studentized_mean_validation.json', simultaneous_checks=40,
                    settings_match_synthetic_profile=(n == 480 and plan.hac_lags == 20 and plan.block_bars == 20
                        and plan.replicates == 999 and plan.alpha == Decimal('.05')
                        and plan.annual_cash_return_pct == 0 and len(panel) in (1, 3)),
                    scope='Two predeclared synthetic suites only; a settings match does not prove that a market series follows those generators',
                    production_acceptance='Research-only estimates; market-model validation and trading deployment are separate requirements'),
                hypothesis='One-sided H0: native net mean excess over the declared cash hurdle <= 0',
                conventions=dict(interval='ARCH 7.2 bootstrap-t recipe: mean minus reversed pivot quantiles times bootstrap population SE',
                    resample_error='Analytical Bartlett HAC, n-denominator autocovariances, no finite-sample multiplier',
                    p_value='Centered bootstrap pivot tail with plus-one simulation convention; no exact randomization claim',
                    multiplicity='Holm over every recorded candidate; unavailable hypotheses prevent adjusted decisions'),
                limitations=['Independent formula/reference tests do not prove calibration; prospective market validation remains separate.',
                    'Weak dependence, stationarity, block and bandwidth choices are assumptions; sample gates do not certify them.',
                    'This candidate does not erase the original rejected method or its failed calibration artifacts.',
                    'No failed resample is dropped, replaced, clipped or assigned a substitute standard error.',
                    'A conditional mean interval or null tail is not a calibrated probability of future trading profit.'])
