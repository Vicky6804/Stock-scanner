"""Conditional DSR and exhaustive CSCV diagnostics on aligned net equity.

No strategy selection, execution, holdout reveal or provider access occurs here.
Completeness of the recorded family and independence remain caller evidence and
explicit assumptions, never inferred from a successful mathematical calculation.
"""
from decimal import Decimal
from itertools import combinations
from math import comb, exp, fsum, isfinite, log, sqrt
from statistics import NormalDist

from pydantic import Field, model_validator

from app.quant.market_data import INTERVAL_MS
from app.quant.performance import DAY, number
from app.quant.portfolio_ledger import LedgerError, decimal_math, digest, text, timestamp
from app.quant.strategy_rules import StrictModel

MULTIPLE_TESTING_ENGINE = 'conditional-multiple-testing/1'
NORMAL = NormalDist()
EULER = 0.5772156649015329


class MultipleTestingPlan(StrictModel):
    blocks: int = Field(default=8, ge=8, le=12, strict=True)
    independent_trials: int | None = Field(default=None, ge=10, le=1000000, strict=True)

    @model_validator(mode='after')
    def even_blocks(self):
        if self.blocks % 2:
            raise ValueError('CSCV requires an even number of chronological blocks')
        return self


def unavailable(reason, **evidence):
    return dict(status='unavailable', value=None, reason=reason, **evidence)


@decimal_math
def return_moments(values):
    """Exact centering/scaling before finite floating-point dimensionless moments."""
    values = [number(v) for v in values]
    if len(values) < 2:
        return unavailable('At least two returns are required')
    count = len(values)
    mean = sum(values, Decimal(0)) / count
    sum_squares = sum(((v - mean) ** 2 for v in values), Decimal(0))
    if not sum_squares:
        return unavailable('Zero return variance; a flat candidate has no Sharpe ratio', sample_returns=count)
    sample_std = (sum_squares / (count - 1)).sqrt()
    population_std = (sum_squares / count).sqrt()
    scaled = [float((v - mean) / population_std) for v in values]
    sharpe = float(mean / sample_std)
    skew = fsum(z ** 3 for z in scaled) / count
    kurtosis = fsum(z ** 4 for z in scaled) / count
    if not all(isfinite(v) for v in (sharpe, skew, kurtosis)):
        return unavailable('Nonfinite standardized return statistics', sample_returns=count)
    return dict(status='available', reason=None, sample_returns=count, sharpe_native=sharpe,
                skewness=skew, kurtosis=kurtosis, mean_return=text(mean), sample_std=text(sample_std))


def deflated_sharpe(moments, trial_sharpes, independent_trials):
    """Paper Eq. 2, native-period SR and Pearson (not excess) kurtosis.

    Project policy requires >=10 measured trials and N>=10 for the asymptotic
    expected-maximum approximation. N is declared, not estimated from correlation.
    """
    if moments.get('status') != 'available':
        return unavailable(moments.get('reason', 'Selected return moments are unavailable'))
    if independent_trials is None:
        return unavailable('Independent trial count is unknown; no count is inferred from recorded jobs')
    if isinstance(independent_trials, bool) or not isinstance(independent_trials, int) or not 10 <= independent_trials <= 1000000:
        raise LedgerError('Independent trial assumption must be an integer between 10 and 1000000')
    if len(trial_sharpes) < 10:
        return unavailable('At least ten measured candidate Sharpes are required for cross-trial variance')
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v) for v in trial_sharpes):
        raise LedgerError('Trial Sharpe estimates must be finite statistical numbers')
    count = len(trial_sharpes)
    mean = fsum(trial_sharpes) / count
    variance = fsum((v - mean) ** 2 for v in trial_sharpes) / (count - 1)
    if variance <= 0:
        return unavailable('Zero cross-trial Sharpe variance; no multiplicity benchmark is identifiable')
    threshold = sqrt(variance) * ((1 - EULER) * NORMAL.inv_cdf(1 - 1 / independent_trials)
                                + EULER * NORMAL.inv_cdf(1 - 1 / (independent_trials * exp(1))))
    sr = moments['sharpe_native']
    denominator = 1 - moments['skewness'] * sr + (moments['kurtosis'] - 1) * sr ** 2 / 4
    if denominator <= 0 or not isfinite(denominator):
        return unavailable('Nonpositive or nonfinite Sharpe sampling-variance correction')
    z = (sr - threshold) * sqrt(moments['sample_returns'] - 1) / sqrt(denominator)
    if not all(isfinite(v) for v in (variance, threshold, z)):
        return unavailable('Nonfinite DSR approximation')
    return dict(status='available', reason=None, value=NORMAL.cdf(z), z_statistic=z,
                benchmark_sharpe_native=threshold, cross_trial_sharpe_sample_variance=variance,
                measured_trials=count, independent_trial_assumption=independent_trials,
                interpretation='Conditional asymptotic DSR under declared trial-count and sampling assumptions; not a probability of future trading profit')


@decimal_math
def aligned_panel(candidates, interval):
    if interval not in INTERVAL_MS or not 2 <= len(candidates) <= 100:
        raise LedgerError('Multiple-testing panel requires 2–100 candidates and a known native interval')
    duration = INTERVAL_MS[interval]
    identities = set()
    panel = []
    reference_times = None
    for candidate in candidates:
        identity = candidate['candidate_id']
        if not isinstance(identity, str) or not identity or len(identity) > 128 or identity in identities:
            raise LedgerError('Candidate identities must be nonempty and unique')
        identities.add(identity)
        points = candidate['equity']
        if not 3 <= len(points) <= 2001:
            raise LedgerError('Each candidate needs initial cash and 2–2000 native equity observations')
        times = [timestamp(p['time']) for p in points]
        equities = [number(p['equity']) for p in points]
        if any(v <= 0 for v in equities):
            raise LedgerError('Equity must stay strictly positive; insolvency is not dropped')
        if any(b - a != duration for a, b in zip(times, times[1:])):
            raise LedgerError('Equity must be chronologically ordered and natively contiguous')
        if reference_times is not None and times != reference_times:
            raise LedgerError('Candidate equity must have identical timestamps; intersections are prohibited')
        reference_times = times
        returns = [b / a - 1 for a, b in zip(equities, equities[1:])]
        canonical = [dict(time=t, equity=text(v)) for t, v in zip(times, equities)]
        panel.append(dict(candidate_id=identity, returns=returns, moments=return_moments(returns),
                          series_hash=digest(canonical)))
    return sorted(panel, key=lambda row: row['candidate_id']), reference_times


@decimal_math
def cscv(panel, blocks):
    """Exhaust all chronological block combinations; never discard failed folds."""
    size = len(panel[0]['returns'])
    if size % blocks:
        return unavailable('Native return count must divide equally into blocks; no observations are discarded', folds=[])
    width = size // blocks
    if width < 30:
        return unavailable('Policy requires at least 30 native returns per chronological block', folds=[])
    # Reuse centered exact block sufficient statistics instead of rebuilding
    # every candidate vector for every split (up to 924 * 100 * 2000 values).
    block_stats = []
    for candidate in panel:
        values = candidate['returns']
        center = sum(values, Decimal(0)) / size
        chunks = []
        for block in range(blocks):
            raw = values[block * width:(block + 1) * width]
            shifted = [v - center for v in raw]
            chunks.append((sum(shifted, Decimal(0)), sum((v * v for v in shifted), Decimal(0)), min(raw), max(raw)))
        block_stats.append((center, chunks))

    def pooled_sharpe(center, chunks, indices):
        n = width * len(indices)
        total = sum((chunks[i][0] for i in indices), Decimal(0))
        square = sum((chunks[i][1] for i in indices), Decimal(0))
        if min(chunks[i][2] for i in indices) == max(chunks[i][3] for i in indices):
            return None
        variance = (square - total * total / n) / (n - 1)
        if variance <= 0:
            return None
        value = float((center + total / n) / variance.sqrt())
        return value if isfinite(value) else None

    folds = []
    for chosen in combinations(range(blocks), blocks // 2):
        selected = set(chosen)
        complement = [i for i in range(blocks) if i not in selected]
        scores = []
        for candidate, (center, chunks) in zip(panel, block_stats):
            scores.append(dict(candidate_id=candidate['candidate_id'],
                               train_sharpe=pooled_sharpe(center, chunks, chosen),
                               test_sharpe=pooled_sharpe(center, chunks, complement)))
        if any(s['train_sharpe'] is None or s['test_sharpe'] is None for s in scores):
            folds.append(dict(train_blocks=list(chosen), status='unavailable', reason='At least one candidate has undefined split Sharpe', scores=scores))
            continue
        # Stable identity breaks tied IS winners; midrank handles OOS ties.
        winner = min(scores, key=lambda s: (-s['train_sharpe'], s['candidate_id']))
        value = winner['test_sharpe']
        lower = sum(s['test_sharpe'] < value for s in scores)
        equal = sum(s['test_sharpe'] == value for s in scores)
        rank = lower + (equal + 1) / 2
        omega = rank / (len(scores) + 1)
        logit = log(omega / (1 - omega))
        folds.append(dict(train_blocks=list(chosen), status='available', selected_candidate=winner['candidate_id'],
                          test_rank=rank, relative_rank=omega, logit=logit, below_median=omega < .5,
                          median_tie=omega == .5, scores=scores))
    available = sum(f['status'] == 'available' for f in folds)
    evidence = dict(folds=folds, planned_splits=comb(blocks, blocks // 2), available_splits=available,
                    block_returns=width)
    if available != len(folds):
        return unavailable('Every CSCV split must be defined; failed splits are not excluded from the denominator', **evidence)
    return dict(status='available', reason=None, value=sum(f['below_median'] for f in folds) / len(folds),
                median_tie_splits=sum(f['median_tie'] for f in folds), **evidence,
                interpretation='Fraction of exhaustive block selections whose IS winner ranks strictly below the OOS median; conditional on this fixed recorded family, not prospective chronological validation')


def analyze_multiple_testing(candidates, interval, plan, complete_family=False):
    if type(complete_family) is not bool:
        raise LedgerError('Family coverage must be an explicit boolean evidence state')
    panel, times = aligned_panel(candidates, interval)
    count = len(times) - 1
    elapsed = times[-1] - times[0]
    selected = min((r for r in panel if r['moments']['status'] == 'available'),
                   key=lambda r: (-r['moments']['sharpe_native'], r['candidate_id']), default=None)
    reason = None
    if not complete_family:
        reason = 'Recorded candidate family is incomplete; missing/failed outcomes must not be silently excluded'
    elif count < 30 or elapsed < 30 * DAY:
        reason = 'Requires at least 30 native returns spanning 30 calendar days'
    elif any(r['moments']['status'] != 'available' for r in panel):
        reason = 'At least one recorded candidate has undefined Sharpe; no candidate is silently excluded'
    dsr = unavailable(reason) if reason else deflated_sharpe(selected['moments'], [r['moments']['sharpe_native'] for r in panel], plan.independent_trials)
    pbo_reason = reason or ('CSCV policy requires at least 60 calendar days of aligned observations' if elapsed < 60 * DAY else None)
    pbo = unavailable(pbo_reason, folds=[]) if pbo_reason else cscv(panel, plan.blocks)
    return dict(engine=MULTIPLE_TESTING_ENGINE, plan=plan.model_dump(mode='json'),
                source=dict(interval=interval, start=times[0], end=times[-1], sample_returns=count,
                            elapsed_ms=elapsed, recorded_candidates=len(panel), complete_recorded_family=complete_family,
                            series_hashes={r['candidate_id']:r['series_hash'] for r in panel}),
                candidates=[dict(candidate_id=r['candidate_id'], moments=r['moments']) for r in panel],
                selected_candidate=selected['candidate_id'] if selected else None, deflated_sharpe=dsr, pbo=pbo,
                conventions=dict(returns='Simple native net marked-equity returns, including initial cash; zero risk-free benchmark',
                                 sharpe='Native mean divided by sample standard deviation (n-1); no annualized inputs',
                                 moments='Population standardized central third and fourth moments; Pearson kurtosis',
                                 rank='Ascending OOS midranks/(candidate_count+1); strictly below 0.5 counts as overfit; median ties reported separately',
                                 winner='Highest native IS Sharpe; exact ties use lexicographically smallest candidate identity'),
                limitations=['Independent trial count is an explicit assumption, not an estimate or verified independence.',
                             'Recorded-family completeness cannot certify unseen external or earlier research history.',
                             'DSR uses an asymptotic expected-maximum approximation and unverified sampling assumptions; serial dependence is not corrected.',
                             'CSCV keeps observations within blocks ordered but mixes earlier/later blocks for a retrospective selection diagnostic; it is not a walk-forward execution or untouched holdout.',
                             'Block size and minimum-span gates are project policies, not proofs of sample sufficiency or calibrated probabilities.',
                             'Scores are recomputed from stored net returns, not from reexecuting strategies independently on disconnected blocks.'])
