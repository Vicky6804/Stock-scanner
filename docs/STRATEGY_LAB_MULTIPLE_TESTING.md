# Repeated-experiment diagnostics

Status: mathematical core, immutable optimizer-family API, isolated/main browser workflows and complete regression verified. This does not complete Statistical Validation or establish a trading edge.

`app/quant/multiple_testing.py` consumes 2–100 candidate net-equity series, each with initial cash and at most 2,000 native returns. Every timestamp must align exactly. Gaps, intersections, insolvency and duplicate identities are rejected. Accounting ratios and centering use 50-digit Decimal; dimensionless statistics use finite floats. No costs are added to the already net equity and no orders are simulated.

## DSR

The native Sharpe is mean simple return divided by sample standard deviation (`n−1`), with zero risk-free benchmark. Skewness and Pearson kurtosis use population standardized central moments. The cross-candidate Sharpe variance uses `n−1`.

For an explicitly declared independent-trial count `N`, the benchmark is

```
SR* = sd(candidate Sharpes) × [(1−γ) Φ⁻¹(1−1/N) + γ Φ⁻¹(1−1/(N e))]
z   = (SRselected−SR*) sqrt(T−1) / sqrt(1−skew SRselected+(kurtosis−1) SRselected²/4)
DSR = Φ(z), where γ = 0.5772156649015329.
```

This follows [Bailey and López de Prado, Eq. 2](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf). The count is an assumption, never estimated from a job count or correlation. Missing counts are unavailable. Project policies require at least ten measured candidate Sharpes and a declared count of at least ten for the asymptotic maximum approximation, plus at least 30 returns spanning 30 calendar days. Zero cross-trial variance and invalid sampling corrections are unavailable. These thresholds do not certify statistical adequacy. Independence, full research-history coverage and sampling assumptions remain unverified; no serial-dependence correction or calibrated future-profit probability is claimed.

## PBO / CSCV

The implementation follows [Bailey et al., Algorithm 2.3](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf). Policy requires 60 calendar days, 8–12 even chronological blocks and at least 30 native returns per block. Return count must divide exactly; no tail is discarded. All half-block combinations and their complements are evaluated (70 splits for eight blocks, 924 for twelve), preserving observation order within each side. Centered Decimal block sufficient statistics avoid rebuilding every vector per split.

For each split, select highest IS native Sharpe; ties use the smallest candidate identity. Rank that winner's OOS Sharpe among all candidates in ascending order using midranks for ties. Relative rank is `rank/(candidate_count+1)`; logit is `ln(relative_rank/(1−relative_rank))`. PBO is the fraction strictly below the median; exact median ties are reported separately. A flat or otherwise undefined candidate/split makes the aggregate unavailable. Failed splits remain in the audit and are never removed from the denominator.

This is a retrospective diagnostic on a fixed recorded selection family. It combines earlier and later blocks, so it is not chronological out-of-sample execution, model refitting, a continuous portfolio, or an untouched final holdout. Stored net returns are regrouped; strategies are not reexecuted on disconnected blocks. Whole-series variance can be positive while a half-sample is flat; that split remains unavailable. Identical series can legitimately yield median ties in every split: a strict-below value of zero then provides no evidence of candidate discrimination.

## Coverage and verification

The core defaults recorded-family completeness to false. Missing/failed candidates must not disappear to create an attractive score. Even complete local records cannot certify unknown external experiments. API integration must establish admissible training sources, exact candidate coverage and experiment provenance before setting this flag, without reading tuning/final outcomes or modifying a locked candidate.

`tests/test_quant_multiple_testing.py`: ten tests passed in 0.212 seconds. Independent NumPy/SciPy formulas verify moments, DSR, every CSCV selection, score, rank and logit. Additional checks cover precision scaling, incomplete/short/flat histories, undefined splits, ties, strict contracts, alignment, determinism and input preservation.

`tests/test_quant_multiple_testing_api.py`: initial seven cases passed in 13.414 seconds. An additional positive-path test passed in 60.451 seconds: ten saved strategies actually executed on an explicitly synthetic 240-day training window, with all 70 CSCV splits available, conditional DSR and exact replay. Synthetic prices verify functionality and do not provide market research evidence.

`tests/e2e/verify_multiple_testing.py`: isolated and main browsers passed against real frozen BTC/ETH hourly data. The short 70-return family correctly exposes unavailable inference. Verification covers exact UTF-8 export, replay, identical retry, persisted reload, 320-pixel layout, delayed-response invalidation and sealed selection. A separately labeled synthetic browser fixture verifies numerical statistic rendering and pagination through all 70 splits. The initial run found a long candidate hash overflowing methodology text on mobile; scoped wrapping fixed it. Main verification additionally exposed stale study details during a fresh load; clearing dependent data and disabling selectors until the current response arrives fixed that race. The full main browser rerun explicitly delays the study response and verifies these guards. Latest audit registration took 0.090 seconds on the two-candidate frozen family; this is one workload observation.

Full regression: **467 tests passed in 320.370 seconds**, including all eight repeated-experiment API cases and ten mathematical cases. The final frontend loading fix was subsequently verified by the full main browser path and persisted main checkpoint. Existing scenario main-browser regression also passed. Evidence: `artifacts/multiple-testing/{verification,main-verification}.json` and `artifacts/multiple-testing-full-suite.log`.

CPU-only synthetic benchmark: 100 candidates × 1,992 native returns, 12 blocks and all 924 combinations completed in 2.831257 seconds. This measures one local calculation workload, not end-to-end API capacity or market quality; evidence is in `artifacts/multiple-testing/performance.json`.

## Immutable API and dashboard

At `/lab#multiple-testing`, inspect a completed optimizer family, declare a stable audit ID, an even block count and an optional independent-trial assumption, then register the audit. Inspect the availability reasons, candidate moments, every source slot, local trial metadata and paginated split audit; export retains full per-split candidate scores and exact inputs.

Routes under `/api/quant/validation/studies/{study_id}`:

- `POST /multiple-testing`: `{request_id, source_optimizer_id, plan: {blocks: 8, independent_trials: null}}`.
- `GET /multiple-testing/{request_id}`: exact accepted source/attempt/assumption/result evidence.
- `POST /multiple-testing/{request_id}/replay`: source-equity reconciliation and exact diagnostic recalculation, with no market providers, new versions or orders. Source strategy executions are not rerun.

The original source mode is one optimizer family, not a claim of complete global research history. Every planned invalid, duplicate or failed configuration remains recorded; this conservative implementation makes an incomplete numerical matrix unavailable rather than excluding those slots. Zero or one completed candidate yields an explicit unavailable report. Grid/random families are fixed at acceptance; adaptive Bayesian families have unavailable fixed-family inference. Independent-trial estimation is not automatic: unknown independence stays unknown, and entered counts remain assumptions.

At acceptance, training-only child ownership, saved candidate/run identity, identical execution windows, initial-cash baseline, native coverage and audited performance equity are checked. All local trial metadata and optimizer slot outcomes through the accepted event sequence are recorded. Replay uses that cutoff so later research cannot rewrite an earlier audit. Tuning/final financial outcomes are not included. Duplicate audit IDs return the original report; changed source/policy conflicts. A ten-audit study budget, existing global research slots, study busy guard and final-selection lock apply. After final locking, existing audits remain readable/replayable; new fitting is prohibited. Neither creating a diagnostic nor displaying its highest-Sharpe candidate changes selection, deploys a strategy or reveals final data.

## Whole-study training census

The dashboard also offers **All study training experiments**. `GET /experiment-coverage` previews a consistent read snapshot; `POST /multiple-testing` with `source_scope: "study_training"` and `source_optimizer_id: null` accepts the complete then-current census. Supplying a subset ID in this mode is rejected. The default `optimizer` mode and all prior accepted request hashes/results/replays are preserved.

`app/quant/experiment_coverage.py` inventories ordinary training, optimizer training and earlier walk-forward training executions. Every optimizer plan slot remains in scope, including invalid, duplicate, failed and accepted-but-unexecuted slots. If a fixed search parent fails, its accepted plan and child metadata recover the slot states; if an adaptive parent fails, only its actually committed proposals are reported, alongside the larger planned count. Missing proposals are not invented. Auxiliary stress trials and other research-job states are recorded separately. Tuning, later forward and final trial records provide identity/status metadata only; their financial results never enter the fitted panel or descriptive training moments.

Each completed admissible training execution is independently reconciled to the stored performance baseline. Comparable context requires identical native interval, execution window, frozen dataset hashes, initial equity and accepted engine identities. Strategy content hashes identify hypotheses within a context. Repeated executions become aliases only after their complete canonical net-equity sequences match exactly. Conflicting executions are retained and block inference. Thus execution count, unique hypothesis-context count and alias count are distinct; none is an estimated independent-trial count.

Every distinct context stays visible with candidate descriptive moments and all execution aliases. Different windows or financial contexts are never intersected, concatenated or reduced to a favorable subgroup. Their overall pooled inference is unavailable. A whole-study numerical panel is admitted only for one compatible context without conflicting aliases. Incomplete/rejected outcomes retain the existing conservative completeness gate. The fixed-family condition additionally requires that all admissible training executions belong to one completed, supported-engine grid/random parent. Ordinary manual choices, sequential searches or adaptive proposals do not acquire jointly predeclared-family status after the outcomes are observed; fixed-family DSR/PBO remain unavailable. This is a control on unsupported inference, not a claim that such research is invalid or that there is a calibrated correction for unknown external history.

Acceptance stores the full census and its event cutoff before calculation. Later manual trials, searches and folds cannot rewrite the earlier audit; replay reconstructs the earlier snapshot rather than comparing against today's census. Preview is read-only and uses the existing two research slots; registration retains the study busy/final guards and ten-audit budget. Raw equity, context evidence, all attempt and search states, metadata-only later trials and alias reconciliation survive exact export. A heterogeneous report can reconcile seven execution series while having zero pooled candidate columns; the UI states these populations separately.

Verification: six core cases passed in 0.003 seconds and the initial seven API cases in 13.789 seconds. The full current regression passed **481 tests in 358.942 seconds**, including all eight census API cases and the guard against bypassing unsupported optimizer engines through whole-study scope. Coverage includes exact aliases, conflicts, failed fixed/adaptive parents, no later-result reads, legacy request identity/replay, immutable cutoff, real rolling context separation and final guards.

The isolated real BTC/ETH browser passed with a 0.135-second four-execution census registration. It independently checked native Sharpe with NumPy, every alias, two searches including duplicate/invalid slots, three real contexts, exact exports/replay/reload, 320-pixel layout and delayed-preview scope invalidation. After the tested backend reloaded on main, `verify_experiment_coverage_checkpoint.py` passed: both immutable cutoffs replayed; all seven training executions reconciled; five hypothesis-contexts, two aliases and three distinct contexts remained visible; exact export and sealed mobile workflow passed. The earlier single-family main checkpoint also passed unchanged. Evidence is in `artifacts/experiment-coverage/{verification,main-verification}.json` and `artifacts/experiment-coverage-full-suite.log`.

The original requirement calls for multiple-testing controls and DSR/PBO where appropriate; it does not require an automatic estimator of independent trial count. Preserving an unknown count as unavailable is part of this acceptance contract. Broader probability-model calibration, prospective validation and the remaining Statistical Validation requirements stay separate; this completed diagnostic workflow does not complete those requirements.
