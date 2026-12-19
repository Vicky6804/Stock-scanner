# Studentized mean — scoped synthetic validation verified

The original Normal/percentile mean engine and its failed calibration artifacts remain intact. `app/quant/studentized_mean.py` adds a separate candidate, `arch-recipe-circular-bootstrap-t/1`. **Both predeclared synthetic suites and their independent audit met the declared checks. Production acceptance remains pending and `production_eligible=false`; no inference API/UI is integrated.** This is evidence for the specified generators/settings, not universal nominal coverage or a probability of trading profit.

## Reference recipe

The [ARCH studentized construction](https://arch.readthedocs.io/en/latest/_modules/arch/bootstrap/base.html) uses analytical standard errors for each bootstrap resample and the **population standard deviation of bootstrap mean estimates** for confidence-interval inversion. The original development probe used the source HAC standard error instead; its results are not evidence for this distinct recipe.

For native net excess returns, let `theta` be their exact mean and `s` their population standard deviation. Normalize `z=(r−theta)/s` before finite floating-point simulation. In each uniformly drawn circular block sample:

```
mean_b = mean(resampled z)
se_b   = analytical Bartlett HAC SE(mean_b), n denominator, no correction
t_b    = (mean_b − mean(z)) / se_b

SE_boot = s × population_SD(all mean_b)
t_obs   = theta / SE_boot
CI      = [theta − q_(1−alpha/2)(t_b) SE_boot,
           theta − q_(alpha/2)(t_b) SE_boot]
p_upper = (1 + count(t_b >= t_obs)) / (B+1)
```

Confidence bounds return decimal strings in native-percent units. The p-value is a one-sided approximate centered-bootstrap tail; the interval is two-sided. Thus their nominal tail thresholds differ. Neither is a future-profit probability. Holm adjusts every recorded candidate's p-value; it does not turn the marginal mean intervals into simultaneous confidence bands, repair invalid marginal p-values or account for unrecorded external selection.

The recipe was verified directly against **ARCH 9.0.0** and independent statsmodels OLS/HAC calculations. The published 7.2 recipe agrees with that reference. ARCH 7.2 itself could not import with this environment's pandas 3.0.0 due a decorator API change. The available, working 9.0.0 reference is pinned in `requirements-dev.txt`; it is not a production dependency. NumPy is explicit in `requirements.txt`. The local reference wheel was installed under ignored `artifacts/reference-arch9`, preserving the user's global environment.

## Engineering and audit contracts

- Native equity requires initial cash, strictly positive marks, exact timestamps, contiguous native intervals and identical candidate coverage. Existing cash-hurdle compounding and source validation are reused.
- Source centering/scaling and native confidence bounds use 50-digit Decimal; dimensionless resampling is finite float64. Candidate-dependent PCG64 seeds make candidate order irrelevant.
- Batches of at most 128 resamples bound the matrix allocation. Default batch size is 64. Changing batches preserves the random stream, audit hash and numerical result.
- A partial final block retains exactly `n` observations. SHA256 covers every uniform start as little-endian uint32 in replicate order; the report retains all resample means, HAC standard errors, pivots, failed slot indices and a labeled sampling prefix.
- A single undefined resample makes the whole result unavailable. No failed row is dropped, replaced, clipped or assigned a substitute variance.
- Family completeness, fixed-before-outcome status, sample/span, bandwidth, nominal-block and Monte Carlo tail-resolution gates remain explicit. Work is bounded by a conservative 500-million `candidate_count × replicates × n × (lags+1)` budget; no favorable hypothesis subset is selected to fit it.
- Unknown independence and stationarity remain unknown. Sample policies and successful software tests do not certify calibration.

## Observed verification

`tests/test_quant_studentized_mean.py`: **11 tests initially passed in 0.800 seconds**. Checks independently compare ARCH's complete studentized interval, every resample standard error/mean/pivot/tail against statsmodels and ARCH samples, batch sizes 1/17/64, Decimal `1e−400` scaling, positive/negative simulation tails, retained failed resamples, full-family gates and deterministic replay. Full regression then passed **504 tests in 476.798 seconds**. After adding explicit verified-synthetic-scope metadata, all eleven tests passed again in **0.856 seconds**, including accurate profile-match and production-ineligible markers. Numerical calculations did not change in that final metadata update.

Synthetic CPU-only workload: 2,000 native returns, 1,999 resamples, HAC lag 100, block 80 and batch 64 completed in **1.475945 seconds**. Peak traced Python/NumPy allocation was **4.54 MiB**. The 403,798,000 conservative observation-lag work units remain below the declared cap. Other local calibration/regression jobs were running. This is neither process RSS nor an API latency or trading-profit claim. Evidence: `artifacts/mean-inference/studentized-performance.json`.

Install development requirements for the reference tests. In the existing local reference environment:

```powershell
$env:PYTHONPATH = (Resolve-Path artifacts/reference-arch9).Path
python -m unittest discover -s tests -p test_quant_studentized_mean.py -v
```

## Predeclared fresh calibration

`scripts/calibrate_studentized_mean.py` declares both suites before either result:

| Phase | Seed | Independent experiments per case | Observations | Replicates | HAC lag / block |
| --- | ---: | ---: | ---: | ---: | --- |
| Development | 20261222 | 1,000 | 480 | 999 | 20 / 20 |
| Verification | 20261223 | 1,000 | 480 | 999 | 20 / 20 |

Both use the original five declared generators: IID Gaussian null, stationary Gaussian AR(1) phi 0.5, IID Student-t(5) null, three correlated Gaussian hypotheses with rho 0.5, and positive-mean Gaussian power. Gaussian oracles know exact finite-sample mean covariance; no Gaussian oracle is asserted for Student-t means.

There are twenty checks per suite: thirteen candidate interval-coverages and seven null-family rates. Exact Clopper–Pearson intervals use `0.05/40`, jointly covering the **forty checks across both suites** without independence between checks. Both suites must be assessed, not whichever looks favorable. Unavailable experiments, a detected violation, or maximum simultaneous interval width above 0.06 prevents acceptance. Power remains separate. Manifests are written before generation and completed output artifacts cannot be overwritten by this script.

```powershell
python scripts/calibrate_studentized_mean.py --seed 20261222 --phase development --output artifacts/mean-inference/studentized-development.json
python scripts/calibrate_studentized_mean.py --seed 20261223 --phase verification --output artifacts/mean-inference/studentized-verification.json
```

## Observed results and independent acceptance audit

Both suites completed with all twenty checks retained, no unavailable experiments and no detected violations at the declared simultaneous precision. Development took **241.204338 seconds** and verification **239.813089 seconds**, concurrently with regression work. Their maximum exact simultaneous interval widths were **0.05312538** and **0.05138280**, within the declared 0.06 limit.

| Null-family generator | Development rejection rate | Verification rejection rate |
| --- | ---: | ---: |
| IID Gaussian | 50/1000 (5.0%) | 51/1000 (5.1%) |
| Stationary AR(1), phi 0.5 | 49/1000 (4.9%) | 58/1000 (5.8%) |
| IID Student-t(5) | 52/1000 (5.2%) | 51/1000 (5.1%) |
| Three correlated Gaussian hypotheses, Holm | 59/1000 (5.9%) | 56/1000 (5.6%) |

The positive-mean power case rejected in 995/1000 and 997/1000 trials. Observed marginal interval coverages ranged from 93.0% to 94.6% in development and 93.5% to 94.8% in verification, with all reported simultaneous upper bounds including 95%. These rates and finite precision **do not prove exact nominal calibration**, and non-detection is not proof for other distributions, settings or market series.

`scripts/verify_studentized_calibration.py` independently audited both complete artifacts. It checked 14,000 candidate seed/outcome rows, recomputed 18,000 Holm family decisions, regenerated the Gaussian oracle decisions, reconstructed all forty exact intervals directly with SciPy beta quantiles, and replayed forty-two first/middle/last samples against ARCH confidence intervals with independent statsmodels resample errors. The audit passed and produced the repository-retained [validation certificate](studentized_mean_validation.json), including both artifact hashes, scoped parameters and pinned reference versions. It does not require discarding or rewriting any earlier failed result.

The reference verifier initially incurred an explicit full-GC call inside statsmodels for every small Holm family. Its updated one-hypothesis identity and scoped suppression of that nonnumerical bookkeeping preserve the independent multihypothesis statistical implementation; seven boundary/family comparisons matched the unchanged reference. A namespace error in the first optimization attempt failed startup and was corrected before the completed audit. The calibration runs and numerical core were never restarted or altered for this audit correction.

The result now reports `calibration.status="declared_synthetic_checks_verified"` and a precise `settings_match_synthetic_profile` flag for n480/lag20/block20/B999/alpha0.05/cash0/family1-or-3. A parameter match does not establish that observed market data follow a tested generator. **`production_eligible` remains false.** Broader sensitivity, immutable predeclared protocol/source/API/replay integration, browser workflows, prospective acceptance and the full M19.08 requirement remain open.

Optional `inference_protocol` settings can now be accepted on optimizer and parameter walk-forward requests before their child trials execute. The binding contains the plan, embedded validation certificate, content hashes and Python/NumPy/PCG64 environment. Replay verifies that identity and rejects a changed environment. Omitting the option preserves the original request hashes, including the distinct historical walk-forward payload format. Each fold inherits the parent plan; this does not create a pooled forward inference claim. Six dedicated tests verify binding, resource limits, chronological event ordering, inheritance, conflicting retries and provider-free replay. The [immutable evidence API and dashboard workflow](STRATEGY_LAB_MEAN_EVIDENCE.md) preserve the accepted protocol and historical exposure snapshot. See `PROGRESS.md` for observed integration acceptance; broad market/prospective validation remains open.
