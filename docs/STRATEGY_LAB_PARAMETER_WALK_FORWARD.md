# Parameter optimization inside chronological folds

Enable **Retrain parameter search before each later walk-forward fold** in `/lab#optimizer`. Set rolling or expanding windows, initial training bars, later test bars, fold count and embargo. The same declared grid, random or Bayesian policy runs afresh in each training window. Optional tested-neighborhood gates apply before a candidate may proceed to that fold's later test.

The API accepts `POST /api/quant/validation/studies/{study}/parameter-walk-forward`, retrieves exact audits at `GET .../parameter-walk-forward/{request_id}`, and verifies completed evidence at `POST .../{request_id}/replay`. The request uses ordinary optimizer fields plus `windows`, which contains `mode`, `train_bars`, `test_bars`, `folds` and `embargo_bars`.

## Chronology and execution

The parent registers the immutable base, search policy/space, all windows, gates and maximum budgets before research begins. Each fold creates an ordinary audited optimizer child whose training bounds replace the whole study training bounds. Every native timeframe is truncated to candles ending no later than that fold's training end. Earlier observations may warm indicators; execution starts at the actual window start.

Grid/random configurations follow the declared policy and seed. Bayesian fold searches share the fixed declared pool but reset their earlier observations; a later fold never inherits a surrogate trained on future outcomes. Each Bayesian proposal still commits its evidence before execution. Training searches use the same Decimal ledger, causal rules and independent risk checks as ordinary research.

When a child finishes, the parent commits its exact selected version before accepting the later trial. No eligible candidate or complete required neighborhood means no forward execution. Failures remain separate from skipped gates and verified outcomes. Another research job or final lock is blocked while a parent, child or accepted trial is running. Identical request retries return accepted state; they never restart interrupted work.

All search and later windows remain inside the registered training/development segment. Tuning and final data remain excluded. Later rolling/expanding training may use a preceding fold's history after it becomes past data. Application sealing and chronological execution do not establish that public historical data were never viewed; prior exposure labels still apply.

## Bounds and accounting

The existing window contract requires at least 30 training bars, at least 10 later test bars, two–eight folds and zero–100 embargo bars. The full plan must fit registered training coverage. Acceptance conservatively reserves `folds × (planned candidates + one possible later trial)` against the study's 100 accepted-trial budget. Fold children also count against the ten optimizer-job budget. Total planned work cannot exceed 20,000 symbol-candles.

Each training and later simulation starts flat with independent initial capital and marks remaining positions at its end. This implementation does not carry positions or cash between folds, compound fold returns, or claim a continuous deployable portfolio. Funding, leverage and broader product limitations are inherited from the actual shared executor.

## Temporal diagnostics

After all decisions, reports group identical normalized strategy content across folds. They retain every observed training state, eligibility, training score, selected flag and later return when that configuration actually received forward execution. A missing or ineligible training outcome is not zero; unselected configurations receive no hypothetical later result.

Worst, range and mean summaries use only observed eligible training scores. Complete eligible coverage is reported separately against planned folds; an apparently favorable worst score with incomplete coverage does not establish stability. Score ranges require at least two eligible observations. Switch counts compare adjacent folds only when both selected a version. Overlapping training windows remain dependent observations.

The UI exposes each child audit, exact saved references, window bounds, later net results, temporal coverage and a training-objective heatmap. An asterisk marks a candidate selected before later execution. Export contains the exact accepted parent and child-result summaries. Sources, dataset fingerprints, collection times, engine identities and limitations remain visible.

## Replay and remaining requirements

Replay regenerates policy/windows, matches each child acceptance to its parent, verifies stored-data optimizer replay, and checks search completion → committed selection → later acceptance ordering. It recomputes later executions and temporal diagnostics without provider calls or new strategy versions. Failed external execution conditions cannot be certified reproduced and return explicit unverified errors.

Tests cover grid/random/Bayesian execution, observation reset, rolling/expanding embargo bounds, independent temporal arithmetic, future-price revision invariance, study races, budgets, retry, failed training/later trials, robust no-fallback gates and tampering. Browser acceptance exercises real frozen BTC/ETH evidence, export/replay, child drilldown, reload, mobile layout and stale-response rejection. Read `PROGRESS.md` for observed results; implementation alone is not a passing test.

Continuous portfolio walk-forward, multidimensional stability beyond tested local neighborhoods, prospective final evidence, bootstrap/Monte Carlo, cost/regime/cross-symbol stress, multiple-testing correction and interrupted-worker recovery remain required work. Search results do not lock a final candidate, deploy a strategy or place exchange orders.
