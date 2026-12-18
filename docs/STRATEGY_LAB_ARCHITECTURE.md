# Strategy Lab: architecture and delivery contract

The [master specification](STRATEGY_LAB_SPEC.md) is the full scope. This is a phased implementation, not a claim that all modules already exist. Current trading and scanner functionality remains available during migration. No live orders are authorized by development or by a successful backtest.

## 1. Existing system and reuse

FastAPI serves native ES modules, canvas charts and the graphite workspace. `charts.py` supplies Binance Spot/Yahoo history. `indicators.py` has causal EMA, Wilder RSI, ATR, MACD and candle-volume VWAP. `strategy.py` implements single-symbol rules, cost-aware quantity planning and deterministic simulation. `paper.py` persists forward paper sessions in SQLite. NSE validation, archives, company research, risk planning and US scanners remain intact.

Gaps: provider calls and caches are dispersed; crypto currently means spot only; no canonical versioned research dataset exists; current strategy definitions are flat; no portfolio capital ledger, historical universe membership, optimization registry, inferential statistics or exchange execution adapter exists. Existing price charts are useful presentation components, but an indicator dashboard is not a quantitative research platform.

Keep Python/FastAPI and the existing frontend. Add a modular `app/quant` package, dedicated `/api/quant` contracts and a research workspace as features become usable. Avoid replacing the application or exposing 26 empty pages. SQLite transactions initially provide local storage and job state; introduce partitioned Parquet/DuckDB when measured history size justifies that dependency. PostgreSQL is a later multi-user migration, not a prerequisite for correct local research. No Redis or microservices are needed for the current single-process application.

## 2. Component boundaries

```
Exchange REST / WebSocket adapters
       -> validated canonical events -> persistent market data store
       -> dataset quality + immutable dataset fingerprints
       -> shared causal indicator / feature definitions
       -> scanner + research labs + regime / factor analysis
       -> versioned strategy AST
       -> historical simulation / forward paper / optional execution adapter
       -> independent risk checks + atomic portfolio reservation ledger
       -> journal, experiment registry, monitoring and analytics
```

Data access never submits orders. Venue and product are part of every key: Binance spot and USD-M perpetuals cannot share a candle, position, cache key or dataset. Coin-margined contracts need a separate adapter. Shared rule evaluation must precede replacing the current paper engine; older sessions retain their original engine/version.

## 3. Models, units and API contracts

All event timestamps are UTC milliseconds. UI timezone conversion is presentation only. Prices, base quantities, quote notional, fees, funding and account balances use decimal strings. Statistical features use finite floats with `null` during warm-up or unavailability.

Core records:

- Instrument: venue, product, symbol, base/quote/margin asset, exchange status, observation time, listing time when reported, precision filters and source. Snapshot observations do not manufacture historical delisting dates.
- Candle: instrument key, interval, inclusive open/exclusive end time, decimal OHLC, base/quote volume, trade count, taker-buy base/quote volume, completed flag, source, received time. Taker-sell volume is total minus taker-buy only when both are valid.
- Quote/book: exchange event time if supplied, receipt time, bids/asks, update identifier, source. A receipt time is not a last-trade time. Depth is limited to the returned levels; derived execution cost must disclose that boundary.
- Derivatives observation: mark/index prices, latest funding rate, next funding time, open interest and their individual timestamps; unavailable spot metrics remain null. Current rates are not historical funding payments.
- Dataset: requested bounds, instrument/product, interval, ordered canonical bars, quality report, content SHA-256, source, collection time and revision evidence.
- StrategyVersion: immutable rule AST, indicator settings, universe definition, costs, independent risk configuration and schema version. Experiment and journal records reference that version and the exact dataset hash.
- Portfolio ledger: decimal capital, cash, reserved capital, fees, marked positions and transaction IDs. Atomic reservations prevent simultaneous strategies allocating the same money. Live credentials never enter this model's browser representation.

Initial endpoints:

| Contract | Purpose / invariant |
| --- | --- |
| `GET /api/quant/instruments?product=spot|perpetual` | Observed exchange instruments and precision filters; account fee tiers unavailable without authentication |
| `GET /api/quant/candles?product=&symbol=&interval=&start=&end=` | Exclusive UTC end; closed candles by default; validated persisted dataset plus gaps, revisions and hash |
| `GET /api/quant/market?product=&symbol=` | Current book, spread and derivatives observations with source-specific times; no trade recommendations |
| `GET /api/quant/monitoring` | Collection failures, cooldowns, storage coverage, freshness and live-execution disabled state |
| `WS /api/quant/stream?...` | Sequenced source events, heartbeat, reconnect/gap state; reconnect requires REST reconciliation before quality is current |

All requests validate product, symbol, intervals, bounds and resource limits. A provider failure returns a labelled unavailable response or explicitly stale cached observations, never synthetic data. GET requests perform only data collection and cache persistence. No endpoint accepts executable arbitrary code.

Scanner contracts: `POST /api/quant/scanner/runs` submits a bounded asynchronous current-universe research scan; `GET /api/quant/scanner/runs/{id}` returns its durable status and evidence. Saved configurations use `/api/quant/scanner/configs`. A condition contains `timeframe`, `field`, `operator` and `value`; groups contain `all`, `any` or unary `not` plus child conditions/groups. Missing observations propagate as unknown through NOT rather than becoming an automatic match. There are at most 20 symbols, three requested feature timeframes, depth eight and 100 rule nodes. Mandatory instrument, quality and liquidity checks run independently of this expression. Scanner history is observation history, not authorization for survivorship-free historical selection. Simultaneous scan jobs are bounded; research jobs never reserve capital or submit orders.

`GET /api/quant/overview/{scan_id}?timeframe=` derives a scoped overview from the exact completed scan's observations, including instruments rejected by a discretionary hypothesis when their data is valid. Every percentage carries its valid denominator and missing count. It never labels the selected sample as the entire crypto market. Correlations use timestamp-aligned hourly log returns captured within that scan, not a later re-fetch which might revise its data. Funding/OI observations retain their separate timestamps. Correlation is explicitly not cointegration.

## 4. Indicator and execution assumptions

All feature values at t use only data available by t. Only completed bars can generate research signals. Multi-timeframe joins use the most recent **completed** higher-timeframe bar; aggregation requires every constituent and reports missing buckets. Weekly bars align to Monday 00:00 UTC. Indicators with retrospective pivot confirmation must store both pivot and confirmation time.

Initial formulas are documented and tested in [research methods](STRATEGY_LAB_METHODS.md). Warm-ups remain null. Scanner features must carry method, lookback, timeframe and source. Statistical confidence is not inferred from technical scores.

Backtesting defaults: signal at closed bar t, earliest market fill at next bar open; adverse-direction slippage plus per-side commission; gap-through stops fill at the adverse open; ambiguous stop/target ordering resolves stop first unless finer data proves the path. Unrealized losing positions remain marked in equity. Liquidity participation caps, exchange steps and min notional constrain fills. Limit fills and partial fills need explicit data and queue assumptions. Perpetual research requires funding timestamps, margin tiers and mark-price data; absent data cannot silently become a zero funding or liquidation model. Account fee schedules must be user supplied or authenticated and labelled; public API documentation is not an account-specific fee quote.

## 5. Data limitations and controls

Public Binance access can be blocked geographically or throttled. REST order books are snapshots, not historical depth. Exchange metadata gives current/observed eligibility, not a survivorship-free historical universe. Liquidation streams and positioning ratios are exchange-specific and can be incomplete. There is no historical global liquidation tape. Trade-based volume profiles must be distinguished from candle approximations. No order-flow backtest is enabled until its actual historical evidence passes completeness checks.

Store source revisions and raw precision. Completed-candle changes create revision evidence rather than silently rewriting a reproducible experiment. Gaps, duplicates and conflicting duplicates are counted. Cached data is explicitly labelled. Rate-limit cooldown is shared by provider host and respects Retry-After. Dataset fetches have maximum bar and page budgets. WebSocket disconnects are gaps in observation, not continuous market history.

## 6. Prioritized implementation plan

| Phase | Deliverables | Completion gate | Current state |
| --- | --- | --- | --- |
| 1 | Canonical spot/perpetual data, persistence, gaps/revisions, REST/WS, shared indicators, scanner and overview | Deterministic data tests, genuine provider evidence, scanner E2E | In progress |
| 2 | Momentum, trend, mean reversion, breakout, volatility, liquidity and regime research | Formula references, causal prefix-invariance tests, meaningful event/forward-return research | Planned |
| 3 | Versioned nested builder, templates, single/multi-symbol backtests, analytics | Rule explanations, next-bar fills, costs and reproducible runs | Planned |
| 4 | Factors, experiment registry, optimization and chronological validation | Untouched holdout, sensitivity/stress/bootstrap tests, trial accounting | Planned |
| 5 | Portfolio ledger, independent risk, multi-strategy paper trading and journal | Atomic capital/order invariants and paper consistency tests | Planned |
| 6 | Order flow, derivatives, pairs and execution simulation | Historical data gates, both-leg costs, funding/margin and partial-fill tests | Planned |
| 7 | Controlled live adapter and production monitoring | Explicit risk configuration, paper gate, manual approval, reconciliation and kill-switch tests | Planned; live disabled |

## 7. Module acceptance criteria

Each row is required by the master scope. A page with only a title or invented values does not satisfy a criterion.

| Module | Required evidence before declaring complete |
| --- | --- |
| Market Overview | Defined dated universe; breadth, distributions, correlations and regimes computed from aligned genuine data with denominators and missing counts |
| Market Scanner | Saved nested AND/OR/NOT filters, requested horizons, sortable customizable columns, mandatory quality/liquidity gates, timestamped alerts and E2E |
| Momentum Lab | Documented causal indicators, horizon rankings, acceleration/persistence/exhaustion events and subsequent forward-return comparisons |
| Trend Lab | Trend indicator library, direction/strength/maturity and causal higher-timeframe confirmation research |
| Mean Reversion Lab | Z-scores, bands, stationarity/Hurst/half-life methods, trend safeguards and event-study outcomes |
| Breakout Lab | Prior-only channels/ranges, retests and false breakouts with MFE/MAE and conditional empirical estimates |
| Volatility Lab | OHLC/return estimators, normalized ATR, causal percentiles, contraction/expansion and size/stop normalization |
| Volume and Liquidity Lab | VWAP/anchored VWAP, volume indicators and disclosed profile approximation; order-size/depth cost checks |
| Market Structure Lab | Objective configurable swings/zones/BOS/CHoCH, pivot and confirmation timestamps, no retrospective signals |
| Relative Strength Lab | Benchmark-relative horizons, cross-sectional ranks, aligned rolling beta/correlation and denominators |
| Order Flow Lab | Actual trade taker classifications, cumulative delta, synchronized depth and historical-data gate |
| Derivatives Lab | Product-separated funding/OI/mark/index/basis/positioning metrics, coverage disclosures and timestamped histories |
| Statistical Arbitrage Lab | Distinct correlation/cointegration inference, fitted hedge ratios, residual stability and both-leg execution costs |
| Market Regime Engine | Independent direction/trend/volatility/liquidity dimensions, evidence, causal persistence/hysteresis and transition history |
| Factor Research Lab | Defined normalization, editable weights, redundancy, IC/rank IC, deciles, decay, turnover, ablation and net outcomes |
| Strategy Builder | Nested reusable AST and all 22 strategy settings from spec, versioning/cloning/import/export, separate exits and rejection explanation |
| Backtesting Engine | Single/multi-symbol portfolio runs with point-in-time selection, next-bar timing, realistic fills, costs and reproducibility tests |
| Strategy Optimizer | Grid/random/Bayesian trials, budgets, full experiment registry, sensitivity/stability and net-risk objectives |
| Strategy Validation | Chronological splits, walk-forward and untouched holdout, block bootstrap, stress tests, multiple-trial corrections and adequate-sample gates |
| Risk Management | Independent strategy/portfolio controls, stale/spread/depth/margin checks, overrides, circuit breakers and emergency stop |
| Portfolio Manager | Atomic shared-capital allocation, exposure/marking/risk attribution and equal/fixed/inverse-vol/risk-budget allocations |
| Paper Trading | Same versioned rules as backtest/live, deterministic lifecycle, idempotency, partial/rejected orders and reconciliation |
| Live Trading | Disabled by default; explicit config + paper prerequisite, server-only secrets, manual approval and tested recovery/kill switch; no automatic deployment |
| Trade Journal | Decision-time feature/risk snapshots for executed/rejected signals, notes/tags, fills, costs, MFE/MAE and causal replay |
| Performance Analytics | Documented equity/PnL, drawdown, risk/return/tail metrics and charts, costs and symbol/regime/timeframe breakdowns |
| System Monitoring | Live connection/freshness/rate-limit/gap/latency/worker state, recoverable failures, no invented healthy states |

## 8. Verification and delivery

Use deterministic reference data for formulas, independently worked monetary examples, prefix invariance for causality, revision/hash reproducibility and barrier-controlled concurrency tests for financial state. API contracts include invalid inputs, failures and unavailable metrics. Browser tests must verify results and flows, not merely visible page headings. Run affected tests and regressions; distinguish observed PASS from NOT RUN and blocked provider evidence. Record incremental implementation status and measured limitations rather than claiming the complete master scope from a partial phase.
