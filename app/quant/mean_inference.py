"""Conditional dependent-return mean inference; never a profit probability.

HAC uses an intercept-only Bartlett/Newey–West covariance without a finite-sample
multiplier. Circular bootstrap centers under the zero-excess-mean null. Neither
approximation is an exact randomization test or a prospective validation result.
"""
from decimal import Decimal
from math import ceil, erfc, fsum, isfinite, sqrt
from random import Random
from statistics import NormalDist

from pydantic import Field, field_validator

from app.quant.market_data import INTERVAL_MS
from app.quant.multiple_testing import unavailable
from app.quant.performance import DAY, YEAR, number
from app.quant.portfolio_ledger import LedgerError, decimal_math, digest, text, timestamp
from app.quant.scenario_analysis import percentile
from app.quant.strategy_rules import StrictModel

MEAN_INFERENCE_ENGINE = 'conditional-dependent-mean-inference/1'
CALIBRATION_STATUS = 'not_accepted_detected_violation'
NORMAL = NormalDist()


class MeanInferencePlan(StrictModel):
    hac_lags: int = Field(default=5, ge=0, le=100, strict=True)
    block_bars: int = Field(default=5, ge=2, le=200, strict=True)
    replicates: int = Field(default=1999, ge=800, le=9999, strict=True)
    seed: int = Field(default=0, ge=0, le=4294967295, strict=True)
    alpha: Decimal = Field(default=Decimal('.05'), ge=Decimal('.001'), le=Decimal('.1'))
    annual_cash_return_pct: Decimal = Field(default=Decimal(0), ge=Decimal('-50'), le=Decimal(100))

    @field_validator('alpha', 'annual_cash_return_pct', mode='before')
    @classmethod
    def exact_decimal_inputs(cls, value):
        if isinstance(value, (float, bool)):
            raise ValueError('Financial hurdle and alpha require decimal strings, integers or Decimal')
        return value


@decimal_math
def hac_mean(values, lags, alpha=.05):
    """gamma(h)=sum e[t]e[t-h]/n; Var(mean)=Bartlett long-run variance/n."""
    values = [number(v) for v in values]
    n = len(values)
    if not 0 <= lags < n or n < 2:
        raise LedgerError('HAC lag count must be below the observation count')
    mean = sum(values, Decimal(0)) / n
    centered = [v - mean for v in values]
    covariance = [sum((centered[t] * centered[t - lag] for t in range(lag, n)), Decimal(0)) / n
                  for lag in range(lags + 1)]
    weights = [Decimal(1) - Decimal(lag) / (lags + 1) for lag in range(lags + 1)]
    long_run = covariance[0] + 2 * sum((w * c for w, c in zip(weights[1:], covariance[1:])), Decimal(0))
    evidence = dict(sample_returns=n, mean_native_excess_pct=text(100 * mean),
                    long_run_variance=text(long_run), autocovariances=[text(v) for v in covariance],
                    bartlett_weights=[text(v) for v in weights], small_sample_correction=False)
    if covariance[0] <= 0 or long_run <= 0:
        return unavailable('Zero return variance or nonpositive long-run variance; no standard-error denominator', p_value=None, **evidence)
    standard_error = (long_run / n).sqrt()
    z = float(mean / standard_error)
    if not isfinite(z):
        return unavailable('Nonfinite HAC statistical representation', p_value=None, **evidence)
    p_value = .5 * erfc(z / sqrt(2))
    if p_value == 0:
        return unavailable('Normal-tail probability underflows finite representation; zero is not reported as a measured p-value', p_value=None, **evidence)
    critical = Decimal(str(NORMAL.inv_cdf(1 - alpha / 2)))
    return dict(status='available', reason=None, p_value=p_value, z_statistic=z,
                standard_error_native_pct=text(100 * standard_error),
                confidence_interval_native_pct=[text(100 * (mean - critical * standard_error)), text(100 * (mean + critical * standard_error))],
                interpretation='Asymptotic one-sided mean-excess test under weak-dependence/HAC assumptions; lag choice and stationarity are not certified', **evidence)


def circular_mean_draws(centered, block_bars, replicates, rng):
    """Exact circular index law via block sums, including the partial last block."""
    n = len(centered)
    if not n or not 1 <= block_bars <= n or not all(isfinite(v) for v in centered):
        raise LedgerError('Invalid finite circular-block source')
    full, remainder = divmod(n, block_bars)
    sums = [fsum(centered[(start + k) % n] for k in range(block_bars)) for start in range(n)]
    tails = ([fsum(centered[(start + k) % n] for k in range(remainder)) for start in range(n)]
             if remainder else None)
    draws = []
    for _ in range(replicates):
        chunks = [sums[rng.randrange(n)] for _ in range(full)]
        if remainder:
            chunks.append(tails[rng.randrange(n)])
        draws.append(fsum(chunks) / n)
    return draws


@decimal_math
def bootstrap_mean(values, plan, candidate_id):
    values = [number(v) for v in values]
    mean = sum(values, Decimal(0)) / len(values)
    if min(values) == max(values):
        return unavailable('Zero return variance; resampling a flat series does not establish sampling evidence', p_value=None)
    exact_centered = [v - mean for v in values]
    scale = (sum((v * v for v in exact_centered), Decimal(0)) / len(values)).sqrt()
    centered = [float(v / scale) for v in exact_centered]
    location = float(mean / scale)
    if not isfinite(location) or not all(isfinite(v) for v in centered):
        return unavailable('Nonfinite bootstrap statistical representation', p_value=None)
    seed = int(digest(dict(seed=plan.seed, candidate_id=candidate_id))[:16], 16)
    null_draws = circular_mean_draws(centered, plan.block_bars, plan.replicates, Random(seed))
    if not all(isfinite(v) for v in null_draws):
        return unavailable('Nonfinite bootstrap replicate; no failed draw is dropped', p_value=None)
    exceedances = sum(v >= location for v in null_draws)
    alpha = float(plan.alpha)
    return dict(status='available', reason=None, p_value=(exceedances + 1) / (plan.replicates + 1),
                mean_native_excess_pct=text(100 * mean),
                confidence_interval_native_pct=[text(100 * (mean + scale * Decimal(str(percentile(null_draws, p))))) for p in (alpha / 2, 1 - alpha / 2)],
                replicates=plan.replicates, null_exceedances=exceedances, minimum_mc_p_value=1 / (plan.replicates + 1),
                candidate_seed=seed, nominal_full_blocks=len(values) // plan.block_bars,
                return_scale_native=text(scale), standardized_observed_mean=location,
                null_mean_draws_standardized=null_draws,
                interpretation='Approximate centered circular-block-bootstrap null tail with a plus-one Monte Carlo convention; not an exact permutation test or a calibrated probability of future profit')


def holm_adjust(rows, alpha):
    """No hypothesis with an unavailable marginal p-value can disappear."""
    if not rows:
        return unavailable('No recorded hypotheses', hypotheses=[])
    ids = [r['candidate_id'] for r in rows]
    if len(ids) != len(set(ids)):
        raise LedgerError('Holm hypothesis identities must be unique')
    if any(r['p_value'] is None for r in rows):
        return unavailable('Every recorded hypothesis needs an available marginal p-value; no failed candidate is excluded',
                           hypotheses=[dict(candidate_id=r['candidate_id'], raw_p_value=r['p_value'], adjusted_p_value=None, reject=None) for r in rows])
    if any(isinstance(r['p_value'], bool) or not isfinite(r['p_value']) or not 0 <= r['p_value'] <= 1 for r in rows):
        raise LedgerError('Marginal p-values must be finite numbers between zero and one')
    output = []
    running = 0.
    for index, row in enumerate(sorted(rows, key=lambda r: (r['p_value'], r['candidate_id']))):
        running = max(running, min(1., (len(rows) - index) * row['p_value']))
        output.append(dict(candidate_id=row['candidate_id'], raw_p_value=row['p_value'],
                           adjusted_p_value=running, reject=running <= alpha))
    return dict(status='available', reason=None, hypotheses=sorted(output, key=lambda r:r['candidate_id']),
                interpretation='Holm step-down Bonferroni adjustment within this recorded family. Its error-control guarantee requires valid marginal p-values; approximations and unknown wider research history are not repaired by adjustment.')


@decimal_math
def inference_panel(candidates, interval, annual_cash_return_pct):
    if interval not in INTERVAL_MS or not 1 <= len(candidates) <= 100:
        raise LedgerError('Mean inference requires 1–100 candidates and a known native interval')
    duration = INTERVAL_MS[interval]
    target = (1 + number(annual_cash_return_pct) / 100) ** (Decimal(duration) / YEAR) - 1
    panel = []
    identities = set()
    reference = None
    for candidate in candidates:
        identity = candidate['candidate_id']
        if not isinstance(identity, str) or not identity or len(identity) > 128 or identity in identities:
            raise LedgerError('Mean-inference candidate identities must be nonempty and unique')
        identities.add(identity)
        points = candidate['equity']
        if not 3 <= len(points) <= 2001:
            raise LedgerError('Mean inference needs initial equity and 2–2000 native returns')
        times = [timestamp(p['time']) for p in points]
        equity = [number(p['equity']) for p in points]
        if any(v <= 0 for v in equity) or any(b - a != duration for a, b in zip(times, times[1:])):
            raise LedgerError('Equity must be positive, ordered and natively contiguous')
        if reference is not None and reference != times:
            raise LedgerError('Every candidate must have identical coverage; no intersection or tail truncation')
        reference = times
        values = [b / a - 1 - target for a, b in zip(equity, equity[1:])]
        panel.append(dict(candidate_id=identity, values=values,
                          series_hash=digest([dict(time=t, equity=text(v)) for t, v in zip(times, equity)])))
    return sorted(panel, key=lambda row:row['candidate_id']), reference, target


@decimal_math
def analyze_mean_inference(candidates, interval, plan, complete_family=False, fixed_family=False):
    if type(complete_family) is not bool or type(fixed_family) is not bool:
        raise LedgerError('Family completeness and fixed status require explicit evidence booleans')
    panel, times, target = inference_panel(candidates, interval, plan.annual_cash_return_pct)
    count = len(times) - 1
    elapsed = times[-1] - times[0]
    alpha = float(plan.alpha)
    common = None
    if not complete_family or not fixed_family:
        common = 'Requires complete evidence of a candidate family declared before its outcomes; missing or post hoc selections are not inferred away'
    elif count < 120 or elapsed < 60 * DAY:
        common = 'Requires at least 120 native returns spanning 60 calendar days'
    hac_reason = common or ('Requires at least ten observations per declared HAC lag plus intercept' if count < 10 * (plan.hac_lags + 1) else None)
    block_reason = common or ('Requires at least twenty nominal complete source blocks; they are not certified independent' if count // plan.block_bars < 20 else None)
    if block_reason is None and plan.replicates * alpha / 2 < 20:
        block_reason = 'Requires at least twenty expected Monte Carlo draws per reported confidence tail'
    block_work = len(panel) * plan.replicates * ceil(count / plan.block_bars)
    if block_reason is None and block_work > 40000000:
        block_reason = 'Bootstrap work exceeds forty million block draws; hypotheses are not dropped to fit the budget'
    rows = []
    for candidate in panel:
        values = candidate['values']
        mean = sum(values, Decimal(0)) / len(values)
        rows.append(dict(candidate_id=candidate['candidate_id'], source_series_hash=candidate['series_hash'],
                         sample_returns=count, mean_native_excess_pct=text(100 * mean),
                         hac=unavailable(hac_reason, p_value=None) if hac_reason else hac_mean(values, plan.hac_lags, alpha),
                         block_bootstrap=unavailable(block_reason, p_value=None) if block_reason else bootstrap_mean(values, plan, candidate['candidate_id'])))
    adjustments = {method:holm_adjust([dict(candidate_id=r['candidate_id'], p_value=r[method]['p_value']) for r in rows], alpha)
                   for method in ('hac', 'block_bootstrap')}
    if adjustments['block_bootstrap']['status'] == 'available' and plan.replicates * alpha / len(rows) < 10:
        adjustments['block_bootstrap'] = unavailable('At least ten expected null draws at alpha/family_size are required for reported family-adjusted bootstrap decisions',
            hypotheses=[dict(candidate_id=r['candidate_id'], raw_p_value=r['block_bootstrap']['p_value'], adjusted_p_value=None, reject=None) for r in rows])
    return dict(engine=MEAN_INFERENCE_ENGINE, plan=plan.model_dump(mode='json'), candidates=rows, holm=adjustments,
                calibration=dict(status=CALIBRATION_STATUS, production_eligible=False,
                    reason='Expanded predeclared synthetic calibration detected interval undercoverage and null-tail inflation; mathematical availability is not calibration acceptance'),
                source=dict(interval=interval, start=times[0], end=times[-1], sample_returns=count,
                            elapsed_ms=elapsed, native_cash_hurdle_pct=text(100 * target),
                            complete_recorded_family=complete_family, fixed_family=fixed_family),
                hypothesis='One-sided H0: native net-equity mean return minus the declared cash hurdle <= 0; H1: mean excess > 0',
                conventions=dict(annual_cash_hurdle='Compounded over 365 calendar days at the native interval',
                    hac='Bartlett/Newey–West autocovariances use n denominator; no finite-sample covariance multiplier; asymptotic Normal tails',
                    bootstrap='Uniform circular blocks of centered excess returns; exact n-length samples with partial final block; percentile mean CI and (exceedances+1)/(replicates+1)',
                    multiplicity='Holm step-down across every recorded candidate, separately for HAC and bootstrap; no combined two-method discovery decision'),
                limitations=['Neither method gives a probability of future trading profit or validates a strategy selected outside this recorded family.',
                    'Weak dependence, stationarity, bandwidth/block length and validity of the null approximations are assumptions, not certified by sample gates.',
                    'Plus-one simulation tails do not make the fitted block-bootstrap null an exact randomization test.',
                    'Holm controls a family only when its marginal p-values are valid; approximate sampling models and wider repeated research remain limitations.',
                    'Confidence intervals describe a native mean, not compounded future equity, a Sharpe ratio or an annualized return.',
                    'The two method families are parallel sensitivity evidence; picking whichever rejects would add an uncorrected selection step.',
                    'Synthetic calibration evidence, source execution replay and untouched prospective testing are separate acceptance requirements.'])
