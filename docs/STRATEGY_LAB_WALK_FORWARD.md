# Candidate-cohort walk-forward research

The Strategy Validation workspace can register rolling/expanding walk-forward plans over a frozen study's **training partition**. The original tuning and sealed final segments are excluded. This adds actual chronological candidate selection and later execution, not a certificate of untouched historical data or a complete optimizer/statistical validation system.

## Registered plan and windows

A plan fixes one to ten immutable saved candidate versions, mode, initial training length, later test length, fold count, embargo, objective and eligibility gates before computation. Repeated identical content within the cohort is rejected. Candidates preserve the study's product, universe, primary timeframe and collected confirmation frames. Current execution remains unlevered spot long.

For initial training length `L`, test length `H`, embargo `G` and zero-based fold `i`, measured from the registered training start:

- Training ends at `L + i*H` candles.
- Rolling training starts at `i*H`; expanding training retains the original start.
- Later execution starts at training end plus `G` and lasts `H` candles.

Thus the final fold ends at `L + folds*H + G`. It must fit inside the study's training segment. Test windows do not overlap, and no tuning/final window can be substituted. Past embargo/history may warm causal features; all features are truncated to the current window's end before calculation. Rolling **scoring** windows do not erase valid earlier feature warm-up context. Later training may incorporate an earlier test window after that window is in the past.

Limits are 2–8 folds, 30 initial training candles, 10 later candles per fold, 20,000 evaluated symbol-candles, 100 accepted ordinary/child trials per study and 10 plans per study. Worst-case candidate-training plus selected-test attempt budget is checked before job acceptance. Actual skipped tests do not become fictitious accepted executions.

## Training-only selection

Each candidate is simulated on the earlier training window with the actual Decimal capital/execution/lifecycle/risk engine and independently verified analytics. Mandatory selection gates include maximum training drawdown and minimum closed campaigns. An optional minimum objective score is also registered.

Default score is `net_training_return_pct - drawdown_penalty * max_training_drawdown_pct`, in percentage-point units. The alternate score is sample-gated training Sharpe. Missing Sharpe, failed execution or failed gates never receive substitute scores. Ties use ascending strategy ID, version and content hash, independent of candidate list order and future data. Thresholds are research choices, not universal profitable settings.

The selection function receives only persisted training summaries. After all candidate outcomes are recorded, the chosen reference, scores, eligibility reasons, training cutoff and following-window start are committed to a selection event **before** the selected later trial is accepted. Changing a later window's candles cannot change that earlier selection; tests verify this. No eligible candidate means no later simulation and explicit missing forward coverage, not a manufactured zero return or cash-equity curve.

## Execution and audit

Every candidate-window attempt and selected later trial is accepted into the existing append-only journal before execution. Normal failures remain visible. Parent job state is separately recorded, so other study development or final-candidate locking is blocked even between child trials. SQLite immediate transactions serialize acceptance. Same request ID and same plan return the original running/terminal job; a changed plan conflicts. Accepted interrupted work is not automatically repeated. Internal child IDs use the reserved `wf_` namespace; existing accepted IDs remain readable.

The job owns one bounded research slot and executes children sequentially. Exact child reports, data prefixes, decisions, fills and financial checks remain available through the ordinary trial GET endpoint. Parent export includes registered inputs, fold selections/rankings, child references, forward summaries, failures and coverage. Parent `completed` means the plan was processed; it does **not** imply that every later fold has a verified result. `verified_forward_folds` and coverage must be inspected. A plan with no eligible candidates correctly completes its audit with zero forward results.

Each window starts flat with fresh configured cash and marks remaining positions at its end. No linked continuous portfolio, combined compounded return or execution of artificial boundary liquidations is inferred. Original full training/tuning trials are still required to lock a candidate for the study's final evaluation; walk-forward child labels do not silently satisfy those requirements. Final candidate locking prohibits new walk-forward development plans as well as ordinary tuning. Old accepted results remain readable.

## API and UI

- `POST /api/quant/validation/studies/{study_id}/walk-forward`: register/execute an idempotent candidate-cohort plan.
- `GET /api/quant/validation/studies/{study_id}/walk-forward/{request_id}`: original accepted job state and its fold audit.
- Existing `GET .../trials/{request_id}`: exact child evidence.
- Public study state includes walk-forward job summaries and all accepted children, without exposing sealed tuning/final prices through this job.

The validation UI shows plan parameters, eligibility/rank reasons, earlier/later timestamp bounds, selected versions, actual forward returns/drawdowns/campaign counts, explicit unavailable coverage and audit exports. Changing selections/inputs invalidates stale asynchronous results. A scoped dropdown width fix keeps long accepted IDs within a 320px viewport.

## Evidence and remaining scope

Unit/API tests independently check rolling/expanding/embargo boundaries, numerical score/gates/ties, unavailable-risk/failure handling, real engine selection/execution, persisted selection-before-test ordering, absence of tuning/final exposure, later-data invariance, active-job locking, retries, changed-plan conflicts and auditable parent/child failures. Real-browser QA uses BTC/ETH candles, a predeclared active-versus-cash cohort, explicit execution assumptions, two later folds, exact export/reload, identical retry, no-eligible coverage, desktop/320px layout and delayed-response invalidation. Evidence is under ignored `artifacts/strategy-walk-forward/`.

All folds are development evidence. Historical/public exposure and repeated plan choices still create selection bias; there is no independence/profitability claim. Remaining requirements include automated grid/random/Bayesian parameter generation, sensitivity/stability, statistical corrections/stress/bootstrap/Monte Carlo, prospective unseen holdout controls, continuous portfolio treatment where appropriate, full worker reconciliation and the broader master platform scope.
