# Dependent-return sampling evidence — under development

**Status: mathematical verification passed; calibration acceptance has not passed. No inference API or dashboard view is deployed.**

This page preserves the rejected Normal/percentile candidate. The separate [ARCH-recipe studentized candidate](STRATEGY_LAB_STUDENTIZED_MEAN.md) has since met its two predeclared synthetic suites and independent audit. Its limited evidence does not change the failures recorded here, and production/API/UI acceptance remains pending.

`app/quant/mean_inference.py` is a research core for the native mean of already net marked-equity returns, minus a declared compounded cash hurdle. It is not a profitability classifier, forecast equity model or untouched validation procedure. Prices, means, covariance accumulation, standardization and cash compounding use 50-digit Decimal arithmetic. Dimensionless simulation values and distribution functions use finite floats. Confidence bounds are decimal strings, preserving small-scale inputs.

## Implemented mathematical scope

For native excess returns `r`, `e_t = r_t − mean(r)` and a declared highest lag `L`:

```
gamma(h) = sum(e_t e_(t−h), t=h..n−1) / n
w(h) = 1 − h/(L+1)
LRV = gamma(0) + 2 sum(w(h) gamma(h), h=1..L)
SE(mean) = sqrt(LRV/n)
z = mean(r)/SE(mean)
one-sided p = 0.5 erfc(z/sqrt(2))
```

This is an intercept-only Bartlett/Newey–West covariance with no finite-sample covariance multiplier. The independent reference explicitly calls [statsmodels `cov_hac`](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html) with `use_correction=False`. The Normal interval is asymptotic, not a finite-sample guarantee. Nonpositive variance and Normal-tail underflow are unavailable; zero is not substituted for an unrepresentable measured tail.

The circular bootstrap draws uniform starting positions, preserves order within each block and wraps at the end, following the [circular block construction](https://arch.readthedocs.io/en/latest/bootstrap/generated/arch.bootstrap.CircularBlockBootstrap.html). The final block is truncated only to produce an exact `n`-observation sample. Cached block sums reproduce the same index law without revisiting every bar. Values are centered and standardized before floating-point simulation; exact Decimal scaling reconstructs native mean intervals. Candidate seeds derive deterministically from the accepted seed and candidate identity, so candidate order cannot change its draws.

The current prototype uses a **percentile mean interval** and the centered-null upper-tail count with `(exceedances+1)/(replicates+1)`. The [plus-one Monte Carlo reference](https://gksmyth.github.io/pubs/PermPValuesPreprint.pdf) motivates avoiding zero simulation tails; it does not establish exactness for a fitted block-bootstrap null. A one-sided null states mean excess `<=0`. Neither a confidence interval nor a null tail is a probability of future profit.

[Holm step-down Bonferroni adjustment](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html) runs across every recorded hypothesis separately for the HAC and bootstrap method families. Missing marginal evidence makes the whole adjusted family unavailable. Its error-control theorem requires valid marginal p-values; it cannot repair inaccurate sampling approximations. Selecting whichever of the two methods rejects adds another uncorrected selection step.

Project gates require complete evidence of a family declared before outcomes; exact positive aligned native equity including initial cash; at least 120 returns spanning 60 calendar days; ten observations per declared HAC lag plus intercept; twenty nominal complete source blocks; twenty expected resamples per reported confidence tail; and ten expected resamples at `alpha/family_size` before bootstrap-adjusted decisions are reported. A forty-million block-draw budget is explicit. These are resource/adequacy policies, not proofs of stationarity, independence or calibrated coverage.

## Observed verification

`tests/test_quant_mean_inference.py`: **12 tests initially passed in 0.584 seconds**. Independent references cover statsmodels intercept-only HAC, a hand-derived covariance example, SciPy tails/intervals, every naive circular-bootstrap index draw, NumPy type-7 quantiles, statsmodels Holm, exact hurdle compounding, source alignment, missing/flat hypotheses, MC precision, deterministic order/seed behavior and Decimal `1e−400` scaling. Full regression then passed **493 tests in 477.458 seconds**. After the expanded calibration result, an explicit `production_eligible=False`/`not_accepted_detected_violation` result marker was added and all twelve targeted tests passed again in **0.519 seconds**. This proves the stated formulas, gates and ineligibility marker; it does not prove nominal confidence coverage.

## Calibration result retained, including failure

`scripts/calibrate_mean_inference.py` declares five synthetic cases before execution, with 200 independent experiments per case, 480 observations, 999 resamples, HAC lag 20, block length 20, alpha 0.05 and seed 20261219. It reports every experiment, unavailable states, pointwise Wilson intervals, false-positive rates and power. The Gaussian reference knows the generator covariance, including exact finite-sample AR(1) mean variance; that oracle information is unavailable to a market analyst. Student-t means have no claimed finite-sample Gaussian oracle.

Observed runtime: **22.933115 seconds**. These are synthetic native-return inputs, not market data or execution evidence.

| Declared generator | HAC false-positive rate | Bootstrap false-positive rate | Gaussian oracle rate |
| --- | ---: | ---: | ---: |
| IID Gaussian null | 14/200 (7%) | 11/200 (5.5%) | 11/200 (5.5%) |
| Stationary Gaussian AR(1), phi 0.5 | 11/200 (5.5%) | 12/200 (6%) | 7/200 (3.5%) |
| IID Student-t, 5 degrees of freedom | 14/200 (7%) | 12/200 (6%) | Unavailable |
| Three correlated Gaussian hypotheses, rho 0.5, Holm family | 10/200 (5%) | 10/200 (5%) | 10/200 (5%) |

The positive-mean Gaussian case has 200/200 observed rejections for all methods; this measures power under that generator, not trading profitability. Zero unavailable experiments occurred in the specified method runs.

**The initial pointwise calibration screen failed; overall acceptance remains incomplete.** In the AR(1) case, both nominal 95% intervals covered the true mean in **180/200 experiments (90%)**, with pointwise Wilson 95% interval **[0.850594, 0.934330]**. One candidate in the correlated-family bootstrap case covered in 182/200 (91%), with pointwise Wilson interval [0.862234, 0.942313]. These observations remain visible despite passing formula tests and broadly compatible one-sided rejection frequencies. They are not proof of universal method failure. Pointwise simulation intervals are not simultaneous certification across all checks, and non-detection of a problem in other cases is not proof of calibration.

Full evidence: ignored local `artifacts/mean-inference/calibration.json`; the script and summary above are retained in the repository for reproducibility on another laptop. The artifact includes environment versions, all seeds/policies and individual outcomes. Reproduce with:

```powershell
python scripts/calibrate_mean_inference.py --output artifacts/mean-inference/calibration-reproduced.json
python -m unittest discover -s tests -p test_quant_mean_inference.py -v
```

## Remaining acceptance work

- Investigate finite-sample interval undercoverage without changing or hiding the original artifact. The established [studentized circular bootstrap](https://arch.readthedocs.io/en/latest/bootstrap/generated/generated/arch.bootstrap.CircularBlockBootstrap.conf_int.html) supports an analytical standard-error function. A development probe exists below; independent pivot verification and broader evaluation remain pending. No corrected production implementation or improvement is claimed.
- Independently verify any replacement statistic/interval and its handling of undefined resample standard errors. Do not drop failed resamples.
- Declare fresh verification seeds and cases before evaluating the revised procedure. The current seed is development evidence and cannot become an untouched verification sample by relabeling it.
- Establish suitable scope/limitations for dependence, heteroskedasticity, heavy tails, block/bandwidth choices and wider selection. Preserve uncertainty about calibration outside the tested cases.
- Add immutable training-family API, exact replay and browser workflows only after the statistical acceptance contract is clear. Preserve tuning/final sealing, all candidate attempts and existing source-accounting checks.
- Complete the remaining Statistical Validation and full-platform acceptance requirements; this core does not complete M19.08 or the goal.

## Follow-up development probe and stronger calibration protocol

`scripts/probe_studentized_mean.py` evaluated an explicitly experimental NumPy bootstrap-t implementation on a new predeclared AR(1) stream: seed 20261220, 200 experiments, 480 observations, 999 resamples and lag/block 20. It is not integrated into the mathematical core, API or UI, and independent pivot-reference tests remain pending. Runtime was 14.144223 seconds, with no undefined resamples. Observed coverage was 183/200 (91.5%) for the studentized interval, 182/200 (91%) for the percentile interval, 178/200 (89%) for the HAC Normal interval, and **183/200 (91.5%) for the known-covariance oracle**. The oracle also lying below 95% in this small stream demonstrates why pointwise calibration checks need simulation uncertainty and multiplicity controls. It does not establish that the oracle mathematics or studentization is incorrect. Every result remains in `artifacts/mean-inference/studentized-probe.json`; no method improvement is claimed from this probe.

A stronger, separately declared protocol now retains the original generators and mathematical core and adds known-covariance oracle **interval coverage**, not only oracle rejection rates. There are **31** predeclared checks: twenty candidate interval-coverages and eleven null-family rejection rates. Each receives an exact Clopper–Pearson binomial interval at `0.05/31`, providing Bonferroni simultaneous coverage across those simulation probabilities without assuming independence between checks. Power is reported separately. An explicit precision screen requires all simultaneous interval widths to be at most 0.06; any unavailable experiment or detected simultaneous violation prevents acceptance. Even a clean outcome would support only these declared generators, not universal market calibration.

The expanded experiment was declared before execution: **1,000 experiments per case, seed 20261221**, otherwise the same 480-observation/999-resample/lag20/block20 settings. It writes a new artifact and preserves both earlier files:

```powershell
python scripts/calibrate_mean_inference.py --experiments 1000 --seed 20261221 --output artifacts/mean-inference/calibration-expanded.json
```

**Expanded calibration did not pass.** Runtime was **130.985153 seconds**. All 31 checks were present, all specified experiments available, and the largest simultaneous interval width was **0.056920**, meeting the declared 0.06 precision screen. The failure is statistical, not a missing simulation budget.

| Generator / check | HAC observation | Bootstrap observation | Simultaneous result |
| --- | ---: | ---: | --- |
| IID Gaussian, nominal 95% CI coverage | 918/1000 (91.8%) | 914/1000 (91.4%) | Both undercovered: exact simultaneous upper bounds 0.942894 and 0.939517 |
| AR(1), nominal 5% one-sided false-positive rate | 75/1000 (7.5%) | 78/1000 (7.8%) | Both inflated: exact simultaneous lower bounds 0.051243 and 0.053748 |
| AR(1), nominal 95% CI coverage | 928/1000 (92.8%) | 921/1000 (92.1%) | Bootstrap undercovered: exact simultaneous upper bound 0.945414; HAC upper bound 0.951250 does not establish violation |

These are **five detected simultaneous violations**. Other checks remain reported without silently turning non-detection into proof of calibration. The Gaussian known-covariance oracle had no detected simultaneous violations: its IID/AR CI coverages were 93.5%/94.5%, with simultaneous intervals including 95%, and null rejection rates were 5.6% in each. The correlated three-hypothesis Holm family had observed false-positive rates 5.0% HAC, 4.2% bootstrap and 4.1% oracle. Student-t null rejection rates were 6.1%/6.2% for HAC/bootstrap; the simultaneous checks did not detect inflation there. Positive-mean power was 99.8%/99.8%/99.9%. These observations support diagnosing finite-sample approximation issues within the declared settings; they do not certify any untested market process.

The core therefore explicitly reports `calibration.status = "not_accepted_detected_violation"` and `production_eligible = false`. The new inference code remains unconnected to the app's API/UI. A method correction, independent numerical verification and newly predeclared multi-case calibration are required before that changes. `calibration-expanded.json`, the original `calibration.json`, and `studentized-probe.json` are all retained. The script's new default artifact is `calibration-protocol-v2.json`, preserving the original failed-screen artifact.
