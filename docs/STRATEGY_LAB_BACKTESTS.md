# Saved-strategy historical spot backtests

The `/lab#backtest` workspace executes immutable Strategy Builder versions over a fixed one-to-ten-symbol universe. This is a working unlevered spot long simulation, not completion of the master backtesting, analytics, portfolio or risk requirements. It never calls an exchange order endpoint. Legacy dashboard strategies and paper sessions retain their original engines.

## Data, timing and reproducibility

The API accepts two to 1,000 primary closed candles and at most 4,000 symbol-candles. Every symbol must have the same complete, ordered native-interval panel. Gaps reject the run; they are not compressed or filled. Higher-frame rule observations are prepared with the same causal feature functions as rule preview, including completed as-of joins and warm-up rules. Missing features remain unknown. The primary window is the requested sample, so indicators may warm up inside it rather than receiving unrequested prior primary history.

The first primary candle is observed without a position. Rules evaluated at its close may queue orders for the next contiguous open. Each subsequent group resolves opening events, assumed intrabar events and protection, then completes positions/trails and evaluates rules. Exit/cancellation proposals precede new reservations across the portfolio. Allocation and same-time entry priority use ascending symbol, then known decision identity. Order IDs contain only symbol, decision boundary, action and saved strategy identity: they cannot depend on the full-run hash, which contains future market data. A regression test changes a later candle and compares entire earlier multi-symbol execution groups.

Sizing shares available cash and remaining marked gross headroom, including existing reservations. Fixed quote, equity percent, risk percent and causal volatility-target sizing use the existing Decimal sizing module. The liquidity screen uses the completed **primary candle's quote volume**, not a silently substituted rolling 24-hour volume. Market buy caps are the adverse-cost-adjusted decision close plus an explicit gap allowance, rounded upward to a tick. Limit prices apply the saved downward offset and round downward. Initial stops, actual-fill brackets, fees, trailing, re-entry, pyramiding, daily order counts, cooldown and time/rule exits use the shared lifecycle and broker.

Full-run identity includes the saved strategy ID/version and definition/hash, actual primary bars, all dataset hashes including higher frames, prepared observations, precision/capacity/cost inputs, sizing-volatility inputs and engine/backend versions. Identical cloned definitions retain their requested strategy attribution in separate experiments. Successful results are append-only SQLite records with update/delete triggers. Identical runs retain their original collection evidence. Every result exports its exact datasets, settings, decision explanations, order events, fills, equity curve, financial audit and position reconciliation.

Stored-data replay makes no market-provider calls. It rebuilds features and execution in a fresh temporary ledger and compares identity, every decision/event/fill, portfolio, equity curve, campaigns, risk events and accounting audits. A changed feature engine or differing evidence produces a conflict, never a false verified status. Older engine experiments remain inspectable; replay after an execution engine change will report an identity conflict.

## Explicit execution assumptions

Historical order books are unavailable. Each symbol requires declared fixed per-candle buy/sell base capacity, precision/minimum filters and a source/assumption description. These are assumptions, not measured historical liquidity. Zero capacity gives no fill. The optional current Binance filter loader labels its observation time and does not claim the filters were effective throughout history. Its initial one-base-unit capacities must be reviewed for the intended scenario. Current listing/status metadata is not reconstructed historical universe membership.

Spread is the full bid-ask spread in basis points; half is applied adversely on each side, plus saved per-side slippage. Saved fees are separate quote charges. Capacity is known at the opening boundary and shared across fills on each instrument/side; current-bar volume cannot increase opening capacity. Market IOC, strict limit trade-through, gap stops, conservative ambiguous-bar stop priority and intrabar timestamp assumptions follow [the execution policy](STRATEGY_LAB_EXECUTION.md). Entry sizing uses a conservative cap; actual stops are based on the actual fill.

At sample end, remaining orders are cancelled and reservations released, with those terminal events retained. Open positions remain marked, including entry costs and unrealized losses. They do not disappear or become fictional closing trades. The final equity curve point is sampled before cancellation, which does not change cash, positions, fees or equity.

## Independent loss circuits

`SpotLossCircuit` is separate from strategy signal evaluation. It observes Decimal marked equity at opening, fill and closing phases. UTC daily loss is `100 * max(0, day_start_equity - equity) / day_start_equity`. Run drawdown uses the same formula against the highest observed equity. Reaching either configured percentage halts exposure increases. Daily halt stays latched for the UTC day even after recovery, then resets at the next observed UTC boundary; drawdown halt remains latched for the run. Missing/stale marks block entries.

Immediately before each financial buy fill, projected marked equity is checked as `equity + quantity*(mark - fill_price) - quantity*fill_price*fee_fraction`. A hypothetical rejected fill does not change actual peak equity or latch a circuit. Actual fills update observations before another entry is admitted. Risk exits remain permitted. At the next completed decision after a circuit breach, pending entries are cancelled and held available quantities queue reducing exits for the next eligible open. A gap or unavailable sell capacity can exceed loss thresholds; these are circuit triggers, not guaranteed maximum losses. Intrabar checks use the explicitly assumed closing valuation phase, not an invented intrabar equity path.

Cash/base/precision/freshness/gross/position limits are also independently checked by the ledger. Correlated exposure, turnover, portfolio allocation across multiple strategy versions, emergency controls, historical membership, funding, shorts, leverage, margin, liquidation, event workers, full statistics and production recovery remain additional required work.

## API

- `POST /api/quant/strategies/{id}/versions/{version}/backtests`: bounded synchronous research run using canonical market collection, explicit assumptions and a fresh isolated ledger; shares the two-study research semaphore.
- `GET /api/quant/backtests`: most recent 100 completed immutable experiment summaries.
- `GET /api/quant/backtests/{run_hash}`: full frozen evidence.
- `POST /api/quant/backtests/{run_hash}/replay`: recompute and verify stored evidence without provider access.

Validation/provider/capacity failures stay explicit. Failed attempts are not represented as successful experiments. A complete all-attempt optimization/job registry and background worker recovery are still required in later phases. Closing a browser request may stop displaying it while server computation continues; completed evidence remains in experiment history.

## Independent examples and verification

At zero spread/slippage with a 1% gap cap, 1,000 fixed quote sizes to 9.90 units at a cap of 101. A subsequent actual open of 100 with 10 bps fee spends 990.99, leaving cash 9,009.01 and marked equity 9,999.01 from 10,000 initial capital. Selling 9.90 at a later 102 open nets 1,008.7902 after fee, giving realized campaign PnL 17.8002. A 98 stop instead gives final cash 9,978.2398. Tests independently assert these amounts and the following-open timestamps.

Other automated coverage includes shared capital/minimum orders, projected fee breaches, daily reset versus persistent drawdown, missing panel rejection before ledger mutation, explicit capacity, market gap caps, sample-end limit cleanup, unknown/warm-up rules, immutable storage, exact offline replay, version conflicts and provider-free replay. Browser verification uses actual public BTC/ETH hourly candles, current filters declared as assumptions, two-symbol shared cash, real fills, exports, immutable history reload, replay, no browser errors and a 320px layout. Browser evidence is under ignored `artifacts/strategy-backtest/`; it is an execution/QA sample, not statistical evidence of profitability.
