# Central portfolio risk: implementation plan at pause

Status: architecture/code-path review completed; implementation and tests pending. The user paused the goal before any risk-policy code changes. This document is a continuation plan, not implemented functionality or acceptance evidence.

## Existing behavior verified by inspection

`SpotPortfolioLedger` owns shared quote cash/base reservations and fills under SQLite `BEGIN IMMEDIATE`. Admission checks fresh marks, available capital, position count and portfolio gross exposure. Fill checks repeat financial limits after mutation inside the transaction; a rejection rolls back cash, positions, reservations and fill evidence. Immutable fill/journal tables and independent audits reconcile balances and quantities. Legacy positions aggregate by symbol; they do not yet maintain strategy-owned balances.

`EventBroker` supplies preaccepted orders, independent loss-circuit checks and lifecycle admission before filling through the ledger. Protective exits also use the ledger directly. Therefore an external broker-only budget check would be bypassable and vulnerable to concurrent reservations. `SpotLossCircuit` separately latches UTC daily loss and portfolio drawdown and allows reducing risk. `run_backtest` currently supports one immutable strategy version on a shared unlevered spot portfolio. It explicitly discloses missing correlation/turnover controls. `BacktestRequest` propagates into chronological, optimizer, scenario and stress execution through `execute_frozen`.

Read first: `app/quant/portfolio_ledger.py`, `event_broker.py`, `risk_circuit.py`, `position_sizing.py`, `backtest_runner.py`, `backtest_api.py`, `chronological_validation.py`, `validation_api.py`, plus ledger/broker/runner/API/chronological tests. M20.04 remains pending/not-run in the task matrix.

## Proposed immutable contract

Introduce a separate versioned `PortfolioRiskPolicy`, independent of `StrategyDefinition`, so saved strategy content hashes stay intact. Proposed limits are portfolio notional exposure, per-symbol exposure, per-immutable-strategy-version exposure and optional version overrides, correlated-cluster exposure, and rolling gross turnover. Define every denominator explicitly. A proposed turnover convention is executed buy-and-sell notional during `(now - window, now]`, plus outstanding buy commitments, divided by immutable initial capital. Exits count toward turnover but must remain permitted when limits are breached; later buys are blocked.

Use optional `portfolio_risk` on `BacktestRequest` and the runner. Omit the field entirely from canonical dumps when absent, including nested study execution requests, to preserve legacy request identities and replay results. Avoid adding the option to strategy definitions. Enabled policies carry an explicit engine identity and are included in run settings/hash, portfolio limits and replay evidence. Preserve the old output shape and engine identities when the option is absent. Inspect every reconstruction/hash path before implementing this serializer change.

Risk settings must be fixed when an empty portfolio is created, idempotently compared on repeated creation, and unavailable for retroactive enabling/reconfiguration after trading. Consider a database trigger protecting immutable initial cash, limits, quote asset and engine, while allowing derived cash/equity state updates. Verify existing corruption-audit tests remain meaningful.

## Atomic enforcement and attribution

Evaluate the budget inside the same ledger transaction as order reservation and exposure-increasing fills. Reassess all existing holdings and open buy reservations; do not rely on a previously calculated in-memory preview. A proposed conservative pending-entry valuation uses the greater of reserved cap and a fresh mark, debits possible cap/mark loss and fees from projected equity, and does not credit unexecuted price improvements. Specify and independently test these conventions before coding.

Per-version exposure requires durable owned quantities. An optional-policy portfolio can maintain a derived `(portfolio, strategy_hash, symbol)` quantity cache initialized from its empty state. Under the policy, sells must reserve and reduce their owner's units, rather than spending another strategy's holdings. Partial fills, cancellation and idempotency must preserve that attribution; sum owned quantities must equal aggregate holdings. This does not by itself implement strategy-specific realized PnL, allocation or complete multi-version lifecycle management: aggregate average-cost accounting is still separate scope. Reconcile the cache independently against immutable fills joined to their order identities.

Never block a valid reducing sell solely because concentration, correlation evidence or turnover is over its entry limit. Count the realized exit so subsequent buys are correctly constrained. Mark-driven exposure drift should be visible as a breach that blocks increases; forced liquidation/rebalancing requires its own explicit policy and remains M20.06/portfolio work.

## Causal correlation evidence

Build the declared trailing window from native close-to-close simple returns using only completed prices with `end_time <= evidence_asof <= operation_time`. Default window, minimum observations, positive versus absolute-correlation mode, threshold and maximum age must be explicit. Constant, short, gapped, missing or stale windows remain undefined; never replace them with zero correlation. Independent Decimal Pearson calculations and reference tests are required.

For multiple active held/pending symbols, missing pair evidence must block increases. A single active symbol does not require a pair estimate, but its singleton cluster still obeys the correlated-exposure cap. Connected components of above-threshold pairs are a proposed conservative cluster convention; disclose transitivity and do not equate it with covariance risk decomposition. No hedge credit or VaR is implied. Full logical-strategy grouping across versions remains a separate design decision.

Publish immutable correlation observations with source-prefix identity, window/interval, available as-of, explicit undefined pairs and engine metadata. Validate chronological ordering and reject conflicting same-time revisions. Building the calculation outside the write lock and publishing under a transaction can reduce lock time if immutable settings and the exact snapshot identity are rechecked.

Historical execution needs full frozen primary price prefixes, including earlier context where the execution window starts later. A proposed `risk_history` input to the runner can use the original primary datasets before execution-window filtering. At each bar opening, publish only the preceding completed prefix; after processing the complete bar, publish the newly available closing prefix before new order reservations. Intrabar fills continue to use the last actually available prefix, with the declared age limit. Future mutations must not change earlier budgets, eligibility, source hashes or fill priority. Do not infer correlations from the current bar's later close.

## Integration and acceptance still to do

1. Finalize policy formulas/denominators and immutable API contract; document assumptions and unavailable evidence.
2. Implement pure budget/correlation calculations and independent reference tests, including constant and tiny-scale cases.
3. Add optional-policy persistence, owned quantities, atomic reservation/fill checks and immutable observations. Test competing threads and separate ledger instances/processes against the same database.
4. Verify partial fills, idempotent retry, conflicting IDs, cancellation/replacement, stale marks, same-symbol ownership, rolling-window boundaries, pending-order valuation, fee-driven breaches, rollback, restart/reopen and independent audits. Protective/reducing exits must remain permitted and counted.
5. Connect frozen runner/API execution and every chronological/optimizer/scenario/stress path. Prove omission preserves legacy canonical payloads/results; enabled policy settings and evidence must replay exactly without providers.
6. Add explicit controls/assumption display and risk evidence in the dashboard. No fabricated healthy status; no live deployment or automatic liquidation is authorized.
7. Run targeted API/concurrency/E2E/performance checks and current full regression; update `PROGRESS.md` after each verified task. Complete M20.04 only when its whole stated acceptance is met, retaining unfinished paper/live/margin/multi-strategy scope elsewhere.

The last complete implementation checkpoint remains Factor Research: 23 focused tests, full 542-test regression, isolated real spot/perpetual browser acceptance and main new/legacy checkpoint acceptance. See `PROGRESS.md` and `docs/verification/strategy_lab_checkpoint.json` for observed evidence. All 26 modules and remaining cross-cutting requirements remain in scope; the full goal is paused and incomplete.
