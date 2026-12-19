# Strategy Lab research methods

## Data convention

Canonical candles cover `[open_time, end_time)` in UTC. Completed means exchange-time observation is at or after end time. No empty candle is filled automatically. Every dataset includes its content hash, precise window, source, completion state and quality report. Spot and perpetual keys are separate. Decimal strings preserve exchange precision; decimal arithmetic is mandatory for accounting and precision filters.

## Shared indicator definitions

- Simple moving average: arithmetic mean of n closes, first available at n−1.
- EMA: seed with the first n-close SMA; update `EMA += 2/(n+1) × (close−EMA)`. No values before the seed.
- ROC: `100 × (close_t / close_(t−n) − 1)`; requires n+1 closes.
- RSI: Wilder-smoothed positive and negative close changes over n changes. Flat series is 50; no losses with positive gains is 100.
- MACD: EMA_fast minus EMA_slow. Signal is an EMA of available MACD values, with independent warm-up. Histogram is MACD minus signal.
- True range: max(high−low, abs(high−previous close), abs(low−previous close)); first bar uses its open as the preceding reference. ATR uses a mean seed and Wilder recursion. NATR = 100 × ATR / close.
- Relative volume: current completed base volume divided by the mean of n **preceding**, completed bar volumes. It is not a time-of-day-adjusted equity measure and never includes the current observation in its baseline.
- Candle VWAP approximation: sum((high+low+close)/3 × base volume) / sum(base volume), resetting at UTC session start. Actual quote/base volume is preferred where both are supplied by the same venue. Neither approximation is a trade-level volume profile.
- Log-return realized volatility: sample standard deviation of n one-bar log returns. Annualization uses sqrt(365×24×60 / interval_minutes) for continuous crypto; weekly uses sqrt(365/7). Annualization is a convention, not proof of stationary returns. Do not apply it unchanged to equity trading sessions.
- Spread bps: `10,000 × (ask−bid) / ((ask+bid)/2)` for a valid positive non-crossed book. Missing or crossed depth is unavailable, not zero spread.
- Taker sell volume: total volume minus reported taker-buy volume, only when 0 ≤ buy ≤ total. Signed taker delta = buy−sell. This is exchange-specific aggressive flow, not all-market positioning.

Higher-timeframe aggregation requires every expected source candle and aligned bucket boundaries. Open/close are first/last, high/low extrema, volume and trades sums. Missing/incomplete buckets are withheld or labelled; no backfill from future data. Weekly UTC buckets begin Monday. Pivot research must timestamp confirmation separately.

## Momentum event-study increment

ROC horizons are 1, 3, 5, 10, 20 and 50 bars, in percent. Acceleration is `ROC10(t) - ROC10(t-5)` in percentage points. True Strength Index is `100 * EMA13(EMA25(delta close)) / EMA13(EMA25(abs(delta close)))`; both EMAs use SMA seeds, so the first TSI needs 37 changes. A zero denominator remains unavailable. Stochastic RSI uses a trailing window of 14 valid RSI14 values, scaled 0–100. K and D are successive 3-value simple means. A constant RSI window has no defined stochastic ratio. None-valued inputs reset smoother warm-up rather than compressing time.

Twenty-return persistence is the fraction of strictly positive one-bar log returns. Risk-adjusted return is their mean divided by their sample standard deviation, without annualization. Volatility-adjusted momentum is the 20-bar log price change divided by `sample_std(last 20 log returns) * sqrt(20)`. Both ratios are unavailable for zero volatility. All windows reset at gaps and use no future observations.

An event fires at the completed signal candle's exclusive end time. A cross requires an actual preceding contiguous, available comparison that was false. No crossover is invented at warm-up completion or after a gap. Event spacing is measured in elapsed native-bar durations. At horizon H the entry reference is the next contiguous bar's open and the exit reference is the Hth subsequent bar's close, including the entry bar. Missing paths and sample-end censoring are separately counted per horizon and per cohort.

For one unlevered long base unit, entry fill is `next_open * (1 + slippage_bps/10000)` and exit fill is `horizon_close * (1 - slippage_bps/10000)`. Each fill pays its own proportional fee. Cost-adjusted price return is `100 * (exit_fill*(1-fee) / (entry_fill*(1+fee)) - 1)`. This denominator includes the entry fee. MFE/MAE are gross extrema relative to the raw next-open reference, not realized stop/target fills. The unconditional cohort uses every decision bar where the chosen metric was available in that same sample. Dependent overlapping labels and threshold selection preclude ordinary independent-sample significance claims.

The study exports all candles, settings, causal observations, decision times, forward labels, quality evidence, dataset hash and engine-versioned analysis hash. Effective settings freeze the observed dataset's actual UTC start/end, so a replay does not silently request a moving latest window. Original request settings are retained separately. It does not model funding, leverage, margin, portfolio allocation, order precision or depth-based fills. Perpetual results are explicitly price studies, not total futures performance. Later backtest and validation phases must supply those models before making broader claims.

## Monetary calculations

For a long: unlevered marked equity = cash + quantity×mark. Realized net PnL = quantity×(exit−entry)−entry fee−exit fee−funding paid. For a short, reverse the price contribution; margin and funding are separate ledger events. Fees apply to actual fill notional. Every partial fill has its own price, quantity and fee.

Example: buy 2 units at 100, sell at 110, fee 0.1% each side: gross 20, fees 0.20+0.22=0.42, net 19.58 quote units. Quantity rounding is `floor(raw / step) × step` using Decimal; e.g. 20 at a 0.00001 step remains exactly 20. Never treat display precision as tick size.

Risk size is loss budget divided by stop loss per unit **including** anticipated adverse fills and costs, then capped by exposure, liquidity, available capital and exchange restrictions. A modeled stop is not a guaranteed fill. Live limits override strategy scores.

## Statistical safeguards

The expanded [trend, breakout, volatility and higher-timeframe methods](STRATEGY_LAB_RESEARCH_METHODS.md) define additional causal windows, state initialization, confirmation timestamps, API contracts and acceptance tests.

Forward returns are labels, never decision-time features. Fit normalizers, regressions, hedge ratios, factors and parameters on training data only. Validation is chronological and final holdout remains unused until final evaluation. Bootstrap time dependence with contiguous blocks; never ordinary random time-series shuffling. Correlation does not establish cointegration. DSR/PBO require justified inputs and adequate experiment/sample records; otherwise report unavailable. Backtest winners are not deployed automatically.

## Mean reversion diagnostics

See [Mean Reversion Lab methods](STRATEGY_LAB_MEAN_REVERSION.md) for trailing Z-scores, explicit AR(1)/ADF/Hurst definitions, validity boundaries and the configurable ADX safeguard.

## Volume and liquidity research

See [Volume Lab methods](STRATEGY_LAB_VOLUME.md) for causal participation indicators, exact anchored VWAP, UTC-slot RVOL, explicitly approximate candle profiles and mandatory historical candle-capacity screening. Current books remain separately timestamped evidence.

## Regime state and evidence

See [Regime Engine methods](STRATEGY_LAB_REGIMES.md) for independent state rules, persistence, entry/exit hysteresis, missing-evidence invalidation, transition timestamps and the distinction between evidence agreement and forecast probability.

## Confirmed market structure

See [Market Structure Lab rules](STRATEGY_LAB_STRUCTURE.md) for strict pivots, actual confirmation times, frozen ATR support/resistance zones and later break/retest/failure events.

## Cross-sectional momentum and relative strength

See [Relative Strength methods](STRATEGY_LAB_RELATIVE.md) for fixed-universe timestamp alignment, geometric benchmark-relative returns, average-rank ties, beta/correlation, complete-panel outcome comparisons and descriptive IC/rank IC.

## Shared strategy rules and immutable versions

See [Strategy contracts](STRATEGY_LAB_STRATEGIES.md) for bounded rule trees, causal temporal operators, completed higher-timeframe evidence, append-only version identity and exact-dataset rule replay. Rule truth does not establish executable orders or portfolio performance.

## Portfolio accounting foundation

See [the decimal spot simulation ledger](STRATEGY_LAB_LEDGER.md) for atomic capital/base reservations, idempotent partial fills, balanced journal postings, quote-asset isolation and independent cash/PnL reconciliation. The [historical spot runner](STRATEGY_LAB_BACKTESTS.md) integrates it with saved rules, execution, lifecycle and loss circuits; derivatives and full risk remain additional work.

## Fill and event execution assumptions

See [deterministic OHLC execution](STRATEGY_LAB_EXECUTION.md) for next-open market IOC, strict limit trade-through, explicit historical-capacity assumptions, conservative brackets, phase ordering, shared capacity and interrupted-run behavior. Exact intrabar chronology and guaranteed broker fills are not inferred from candles.

## Position lifecycle and sizing

See [position lifecycle methods](STRATEGY_LAB_POSITIONS.md) for trigger-tranche timing, average-cost campaign reconciliation, partial/latched exits, daily/pyramiding/cooldown semantics and fee-aware fixed/percentage/risk/volatility sizing. The historical runner connects these components; complete independent risk/multi-strategy execution remains open scope.

## Frozen-execution performance analytics

See [repeated-experiment diagnostics](STRATEGY_LAB_MULTIPLE_TESTING.md) for conditional DSR, exhaustive CSCV/PBO, immutable optimizer-family attempt coverage, adequacy gates and calculation replay. Independent trial counts remain explicit assumptions; adaptive or incomplete families cannot silently acquire fixed-family inference.

See [frozen execution stress](STRATEGY_LAB_STRESS.md) for actual fee/slippage/spread re-execution, isolated symbols, original-baseline prior-known regime accounting and separate counterfactual regime-entry runs.

See [conditional Monte Carlo and block-bootstrap scenarios](STRATEGY_LAB_SCENARIOS.md) for immutable training-equity sources, explicit sample/model gates, seeded scenario ranges and exact calculation replay.

See [audited parameter search](STRATEGY_LAB_OPTIMIZER.md) for bounded discrete grid/random search, immutable candidate versions, training-only execution, complete configuration audit and exact replay.

See [Performance Analytics methods](STRATEGY_LAB_PERFORMANCE.md) for independent financial reconstruction, closed versus open populations, drawdown episodes, annualization/sample gates, Sharpe/Sortino/CAGR/Calmar, empirical tails, UTC monthly returns, gross benchmarks, exposure/turnover, execution cost attribution and conservative exposure-aware price excursions. Reports remain descriptive in-sample evidence; no validation or profitability claim is inferred.

## Chronological study registration and final-segment access

See [Strategy Validation methods](STRATEGY_LAB_VALIDATION.md) for exact chronological split/embargo boundaries, causal feature prefixes, independent segment resets, accepted-attempt records, immutable candidate locking, one-use final evaluation and prior-exposure auditing. Historical application sealing is not proof of an untouched prospective holdout; full statistical/walk-forward/optimization and recovery requirements remain additional work.

See [walk-forward candidate selection](STRATEGY_LAB_WALK_FORWARD.md) for registered rolling/expanding windows, training-only objectives/gates, selection committed before later execution, complete child-attempt auditing and explicit forward coverage. Independent windows are not a continuous portfolio and do not substitute for untouched final validation or automated parameter search.
