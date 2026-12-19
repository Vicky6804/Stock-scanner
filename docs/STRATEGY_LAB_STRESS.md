# Frozen execution stress and regime diagnostics

Open `/lab#stress`, inspect an immutable completed training trial, and declare cost levels, isolated-symbol runs and a confirmed regime dimension. Every case is accepted before outcomes. The engine then reproduces the original baseline, reruns the actual ledger under each valid perturbation, and retains failures, invalid cases and financial duplicates.

This is execution research on inspected training data. It does not expose tuning/final outcomes, establish statistical significance, prove future robustness or deploy orders.

## Baseline and execution integrity

Sources use the same training-role, initial-cash, native-window and independently audited performance checks as conditional scenarios. The original saved strategy, source window, frozen primary/higher-timeframe prefixes and explicit instrument/capacity assumptions are retained. New stress jobs are blocked during accepted research and after final candidate selection.

Before comparisons, the baseline must reproduce every original portfolio, equity point, decision, execution group, order/fill, position, risk event, ledger audit and reconciliation, plus independent performance totals. Only experiment reference metadata/run identity changes. Baseline failure stops later cases and remains a failed immutable experiment. No favorable fallback baseline is substituted.

Each unique valid variant receives an immutable saved research version and a `stress_train` child trial. It runs through the shared causal rules, exchange precision, capacities, sizing, next-bar execution, fees, stops and independent risk gates in a fresh isolated portfolio. This is not a subtraction from already-observed PnL. All regimes and symbols retain original exits and risk controls.

## Cost stress

Separate default cases increase fees, slippage, or all costs. Explicit nonnegative additions and multipliers of at least one allow adverse hypotheses even when baseline costs are zero. Values are exact Decimal strings/integers; floating-point financial assumptions are rejected. Full spread is distinguished from per-side fees and slippage; the shared execution engine applies half the full spread on each side.

Existing execution caps still apply. Unsupported fees/spreads/slippage remain invalid proposed cases, not clipped values. Multiplying zero costs may create an unchanged financial case; it remains a duplicate rather than silently receiving invented friction. Assumption provenance is retained separately from the financial duplicate identity.

Higher friction can change order acceptance, quantity, fill timing, stop outcomes and trade counts. Returns therefore need not decline monotonically across cost levels: avoiding losing trades can improve a particular historical result. The report shows actual fills, fees, campaigns, net return and drawdown rather than asserting monotonicity or profitability.

## Original baseline in regime context

The unchanged original portfolio has a separate regime-context report. The reference is the first sorted registered symbol, declared before outcomes. Its regime model uses the saved strategy's existing shared parameters, persistence and hysteresis on frozen data. This is a reference-symbol context, not a global market classification or causal assignment of PnL to an asset/regime.

Each native portfolio return is grouped using the most recent confirmed reference state known **at that bar's open**. Current or future close confirmations cannot label that return. Stale/missing states remain an explicit unknown group. Earlier warm-up observations may be used when genuinely available. No unobserved state receives fabricated zero performance.

Group PnL is the sum of original marked-equity changes, including realized/unrealized results and costs. Known and unknown groups must reconcile to original final minus initial equity within the shared ledger tolerance. Means/worst returns are descriptive native observations with counts. Noncontiguous state returns are not compounded into a tradable regime curve. Drawdown retains the full original peak history; it is not reset within each state.

## Counterfactual regime-entry runs

Separate regime cases add a condition to each symbol's existing regime filter, preserving its original condition through AND. Every possible state of the chosen dimension is proposed. The shared model uses completed evidence and confirmed state transitions only. Existing positions and exits continue naturally after a state changes; there is no forced retrospective episode reset.

These are counterfactual entry-gated strategies, not the original portfolio's regime performance. They are deliberately separated from the baseline-context report. A missing warm-up/feature state blocks entries and yields `regime_evidence_unavailable`; available states without admitted fills yield `no_activity`. Flat cash in either case is not robustness evidence.

## Cross-symbol runs

Every registered symbol is rerun separately without retuning parameters, with its own frozen native/higher-timeframe data and instrument filters. Each starts with the full original initial capital. These returns are not additive portfolio attribution and are not called unseen-symbol holdouts: the assets belong to the already inspected fixed universe. A one-symbol universe can produce a recorded duplicate of baseline.

## Audit, budgets and replay

Use `POST /api/quant/validation/studies/{study}/stress` with a stable request ID, training source ID and `StressPlan`; retrieve at `GET .../stress/{request_id}` and verify at `POST .../{request_id}/replay`. Identical retries return accepted work; conflicting reuse is rejected. Internal `str_` trial IDs are reserved. Plans allow at most six adverse cost levels, count all proposed work against 20,000 symbol-candles, and reserve valid executions against the study's 100 accepted-trial budget. Ten parent stress jobs are allowed per study.

The UI shows every planned outcome, actual financial metrics, costs, activity and regime evidence. Selecting a case loads its complete immutable financial audit and an actual equity overlay against baseline. Invalid/unverified cases do not receive charts or fake returns. Parent reports and selected financial audits can both be exported; UTF-8 decoding preserves their exact text and data across laptops.

Replay regenerates every proposal, checks saved versions/source hashes, reruns completed cases from stored prefixes, verifies baseline reproduction, and recomputes comparisons plus baseline regime accounting. Invalid/duplicate metadata is regenerated. Failed external execution environments remain recorded but are not certified reproduced. No providers or new strategy versions are used during replay.

Stress engine version two adds original-baseline regime context. Earlier version-one audits remain immutable; replay rejects engine changes rather than silently reinterpreting old reports. Current observed tests and browser/main acceptance belong in `PROGRESS.md`.

Independent tests cover exact cost arithmetic, source reproduction, receipt-based fee sums, regime as-of timing, PnL/drawdown reconciliation, unknown states, financial caps/duplicates, isolated capital, concurrency, failures and tampering. Wider calibration, multiple-testing corrections, prospective holdouts, historical-universe completeness and continuous portfolio validation remain required work.
