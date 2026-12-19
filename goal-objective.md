# Quantitative Systematic Trading Research Platform — Master Development Prompt

## 1. Role and objective

Act as a senior quantitative researcher, experienced systematic trader, portfolio risk manager, financial data engineer, senior full-stack software architect and software quality engineer.

Design and implement a professional-grade Systematic Trading Research Platform named **Strategy Lab**.

The platform must not be a basic technical indicator dashboard or a simplistic buy/sell signal generator. It must function as a complete quantitative research, strategy development, market scanning, backtesting, optimization, risk management, portfolio management and execution-monitoring environment.

The primary objective is to discover repeatable, statistically defensible trading opportunities while controlling transaction costs, drawdowns, market exposure and execution risks.

Prioritize mathematical correctness, research integrity, reproducibility, realistic execution and capital preservation over attractive historical returns.

Initially support cryptocurrency spot and perpetual futures, particularly Binance market data, while maintaining an extensible architecture for equities, forex and other exchanges.

## 2. Dashboard navigation

Create the following independent modules:

1. Market Overview
2. Market Scanner
3. Momentum Lab
4. Trend Lab
5. Mean Reversion Lab
6. Breakout Lab
7. Volatility Lab
8. Volume and Liquidity Lab
9. Market Structure Lab
10. Relative Strength Lab
11. Order Flow Lab
12. Derivatives Lab
13. Statistical Arbitrage Lab
14. Market Regime Engine
15. Factor Research Lab
16. Strategy Builder
17. Backtesting Engine
18. Strategy Optimizer
19. Strategy Validation
20. Risk Management
21. Portfolio Manager
22. Paper Trading
23. Live Trading
24. Trade Journal
25. Performance Analytics
26. System Monitoring

Each module must have a meaningful research purpose rather than merely displaying indicator values.

## 3. Market data infrastructure

Implement a centralized market data service supporting:

- Historical and real-time OHLCV.
- Individual trades and aggregated trades.
- Bid and ask prices.
- Order book depth.
- Base asset volume and quote asset volume.
- Funding rates and funding timestamps.
- Open interest and historical changes.
- Liquidation data where available.
- Taker buy and sell volumes.
- Mark price and index price.
- Symbol status, listing dates and delisting history.
- Tick size, lot size and minimum notional.
- Exchange trading fees.

Support REST APIs and WebSocket streams.

Support timeframes including 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 12h, 1D and 1W through native intervals or correctly aggregated data.

Implement historical storage, incremental updates, caching, reconnection, duplicate detection, missing candle detection, rate-limit handling and data freshness monitoring.

Use UTC internally and configurable display timezones.

Maintain strict separation between spot and perpetual futures data.

Never silently fabricate missing market data. Display unavailable metrics as unavailable.

## 4. Market overview

Display:

- Overall market direction.
- BTC and ETH market conditions.
- Market breadth.
- Percentage of assets above EMA 20, 50 and 200.
- Advance/decline ratio.
- New highs and new lows.
- Market-wide momentum.
- Market-wide volatility.
- Sector and asset category performance where data exists.
- Relative volume distribution.
- Spot and derivatives volume.
- Funding rate heatmap.
- Open interest heatmap.
- Strongest and weakest assets.
- Correlation heatmap.
- Market regime classification.

Provide market-wide and individual-symbol regime analysis.

## 5. Advanced market scanner

Create a real-time, multi-timeframe market scanner with customizable columns, saved configurations, sorting, filtering and alerts.

Include:

- Symbol and market type.
- Current price and bid-ask spread.
- Returns over 5m, 15m, 1h, 4h, 24h, 7D and 30D.
- Quote volume.
- Relative volume.
- ATR and normalized ATR.
- Realized volatility and volatility percentile.
- RSI, ROC and MACD.
- ADX and directional movement.
- EMA alignment and slope.
- Distance from VWAP.
- Distance from recent highs and lows.
- Relative strength against BTC and configurable benchmarks.
- Funding rate and open interest change.
- Order book depth.
- Momentum, trend, liquidity and volatility scores.
- Strategy-specific opportunity scores.
- Data freshness and quality status.

Allow users to combine filters with AND, OR and NOT conditions.

Allow multi-timeframe filtering.

Example research scan:

- Positive 1h momentum.
- Positive 4h momentum.
- RVOL greater than 2.
- Price above EMA 50.
- ADX greater than 25.
- Sufficient quote volume.
- Acceptable bid-ask spread.
- Positive benchmark-relative strength.

Treat these thresholds as editable research hypotheses, not universally profitable settings.

## 6. Momentum Lab

Implement:

- Rate of Change.
- RSI.
- MACD and MACD histogram.
- Stochastic RSI.
- True Strength Index.
- Momentum acceleration.
- Volatility-adjusted momentum.
- Risk-adjusted returns.
- Cross-sectional momentum.
- Relative strength.
- Momentum persistence.
- Momentum exhaustion.
- Multi-timeframe momentum alignment.

Detect:

- Emerging momentum.
- Accelerating momentum.
- Sustained momentum.
- Decelerating momentum.
- Potential exhaustion.
- Momentum divergence.
- Relative outperformance.

Allow ranking assets based on multiple momentum horizons and compare their subsequent forward returns.

Research whether strong momentum predicts continuation, reversal or neither under different market conditions.

## 7. Trend Lab

Implement EMA, SMA, WMA, HMA, ADX, DMI, Supertrend, Ichimoku, linear regression slope, Aroon and Parabolic SAR.

Identify:

- Trend direction and strength.
- EMA alignment.
- Higher highs and higher lows.
- Lower highs and lower lows.
- Trend acceleration.
- Trend maturity.
- Pullbacks.
- Potential trend failure.

Support higher-timeframe trend filters and lower-timeframe entry conditions.

Distinguish an established trend from a temporary price spike.

## 8. Mean Reversion Lab

Implement:

- Bollinger Bands.
- Price Z-score.
- Return Z-score.
- RSI extremes.
- Distance from moving averages.
- Distance from VWAP.
- Standard deviation.
- Mean reversion half-life.
- Hurst exponent.
- Stationarity testing.

Research deviations from statistical equilibrium.

Provide configurable safeguards against entering mean reversion trades during strong directional trends.

Do not assume that an oversold asset must recover.

## 9. Breakout Lab

Implement:

- Donchian Channels.
- Rolling highs and lows.
- Consolidation ranges.
- Support and resistance.
- Opening range where appropriate.
- ATR expansion.
- Relative volume confirmation.
- Bollinger Band squeeze.
- Keltner Channel squeeze.
- Breakout retest detection.
- False breakout analysis.

Measure breakout strength, continuation probability estimates, maximum favorable excursion and maximum adverse excursion.

Only use information available when a breakout signal occurs.

## 10. Volatility Lab

Implement:

- ATR.
- Normalized ATR.
- Realized volatility.
- Rolling standard deviation.
- Bollinger Bandwidth.
- Keltner Channels.
- Volatility percentile.
- Volatility Z-score.
- Parkinson volatility.
- Garman-Klass volatility.
- Downside volatility.

Classify volatility contraction, expansion, low-volatility and high-volatility conditions.

Support volatility-normalized position sizing, stop distances and asset ranking.

Separate volatility from direction. A highly volatile asset is not automatically a good trading opportunity.

## 11. Volume and Liquidity Lab

Implement:

- Relative Volume.
- Time-of-day-adjusted relative volume where appropriate.
- Quote volume.
- OBV.
- VWAP.
- Anchored VWAP.
- Volume Profile.
- Money Flow Index.
- Chaikin Money Flow.
- Accumulation/Distribution.
- Volume acceleration.
- Bid-ask spread in basis points.
- Order book depth.
- Estimated market impact.
- Estimated execution slippage.

Detect unusual participation, abnormal activity, insufficient liquidity and potential execution risks.

Exclude assets that cannot reasonably support the intended order size.

Volume profile and similar indicators must disclose whether they use actual trade-level data or approximate candle-level data.

## 12. Market Structure Lab

Implement objective, configurable rules for:

- Swing highs and lows.
- Higher highs and higher lows.
- Lower highs and lower lows.
- Support and resistance zones.
- Break of structure.
- Change of character.
- Range boundaries.
- Trend transitions.
- Breakout and retest events.

Avoid subjective chart pattern labeling.

For indicators requiring future candles to confirm pivots, record both the pivot timestamp and actual confirmation timestamp. Never use unconfirmed pivots retrospectively as historical signals.

## 13. Order Flow and Derivatives Lab

Implement:

- Cumulative Volume Delta.
- Aggressive buy/sell volume.
- Taker buy/sell ratio.
- Order book imbalance.
- Bid and ask depth.
- Open interest change.
- Funding rates.
- Funding rate percentiles and Z-scores.
- Long/short positioning ratios.
- Liquidation activity.
- Futures basis.
- Spot versus perpetual price divergence.
- Mark price versus last traded price.

Provide combined price and open interest analysis.

Identify potential crowded positioning and leverage-related risks.

Do not present exchange-specific positioning metrics as complete global market positioning.

Only enable historical order flow backtesting when sufficient historical data exists.

## 14. Relative Strength and Statistical Arbitrage Lab

Implement:

- Asset returns relative to benchmarks.
- Cross-sectional asset rankings.
- Rolling correlation.
- Beta.
- Cointegration testing.
- Spread Z-score.
- Hedge ratio estimation.
- Mean reversion half-life.
- Pair selection.
- Residual analysis.
- Relationship stability monitoring.

Support pair-trading research with realistic execution costs and both-leg execution modeling.

Do not treat correlation as equivalent to cointegration.

## 15. Market Regime Engine

Classify market conditions along independent dimensions:

Direction:
- Bullish.
- Bearish.
- Neutral.

Trend:
- Strong trend.
- Weak trend.
- Range-bound.

Volatility:
- Low.
- Normal.
- High.
- Contracting.
- Expanding.

Liquidity:
- Healthy.
- Deteriorating.
- Insufficient.

Use configurable combinations of ADX, moving average slope, realized volatility, normalized ATR, market breadth and liquidity.

Provide regime confidence, supporting evidence, historical duration and transition history.

Prevent frequent regime switching using configurable persistence and hysteresis.

Allow different strategies to activate or deactivate under different market regimes.

## 16. Factor Research and Multi-factor Scoring

Create independent factors for:

- Momentum.
- Trend.
- Volatility suitability.
- Relative strength.
- Volume.
- Liquidity.
- Mean reversion.
- Market regime.
- Derivatives positioning.
- Execution cost.
- Risk.

Normalize factors using percentile ranks, robust Z-scores or other explicitly defined methods.

Allow configurable factor weights.

Support strategy-specific ranking models instead of a single universal score.

Include:

- Factor correlation.
- Redundant factor detection.
- Forward-return analysis.
- Information coefficient.
- Rank information coefficient.
- Factor decile performance.
- Signal decay.
- Factor turnover.
- Factor stability across regimes.
- Factor ablation testing.
- Transaction-cost-adjusted factor performance.

Do not allow favorable technical scores to override mandatory liquidity, data quality and risk filters.

Do not present composite scores as probabilities of profit unless a separately validated probability model supports that interpretation.

## 17. Visual Strategy Builder

Create a no-code strategy builder supporting nested logical conditions, reusable rule blocks and an optional advanced scripting interface.

Each strategy must contain:

1. Trading universe.
2. Market type.
3. Trading direction.
4. Timeframe.
5. Market regime filter.
6. Asset selection rules.
7. Indicator conditions.
8. Entry trigger.
9. Confirmation rules.
10. Position sizing.
11. Stop loss or alternative risk limit.
12. Take profit.
13. Trailing stop.
14. Time-based exit.
15. Signal invalidation exit.
16. Re-entry conditions.
17. Pyramiding rules.
18. Cooldown.
19. Maximum positions.
20. Maximum daily trades.
21. Portfolio exposure limits.
22. Execution settings.

Support comparisons, crossover, crossunder, rising, falling, rolling maximum, rolling minimum, percentile, between, threshold and multi-timeframe conditions.

Allow separate entry and exit logic.

Support fixed, percentage, ATR-based, risk-based and volatility-targeted position sizing.

Allow strategy versioning, cloning, import/export and parameter management.

Provide a human-readable explanation of why every signal was generated or rejected.

## 18. Built-in research strategy templates

Provide editable templates for:

- EMA crossover.
- Multi-timeframe trend following.
- Momentum continuation.
- Momentum acceleration.
- Relative strength rotation.
- Trend pullback.
- Donchian breakout.
- Volatility squeeze breakout.
- Relative volume breakout.
- Bollinger Band mean reversion.
- Statistical Z-score mean reversion.
- VWAP reversion.
- Cross-sectional momentum.
- Pairs trading.
- Funding and basis research.
- Order flow imbalance.

Every template must contain its hypothesis, required data, entry rules, exit rules, assumptions, risk conditions and known failure scenarios.

Templates are starting points for research, not claims of profitability.

## 19. Professional backtesting engine

Implement reproducible historical simulations.

Support:

- Single-symbol backtesting.
- Multi-symbol backtesting.
- Portfolio backtesting.
- Historical scanner-based asset selection.
- Long-only, short-only and both directions.
- Dynamic position sizing.
- Market and limit order simulation.
- Partial fills where sufficient data exists.
- Trading fees.
- Bid-ask spread.
- Slippage.
- Funding payments.
- Leverage and margin.
- Liquidation modeling.
- Realistic order timing.
- Exchange quantity and price precision.

Use vectorized backtesting for fast exploratory research and event-driven simulation for detailed execution-sensitive validation.

Prevent:

- Look-ahead bias.
- Survivorship bias.
- Repainting.
- Future candle leakage.
- Unrealistic fills.
- Unlimited historical liquidity.
- Using incomplete higher-timeframe candles.
- Using current symbol availability for past universe selection.
- Ignoring open losing positions.

Signals calculated at candle close must not automatically receive the same closing-price fill unless that execution assumption can be justified.

When both stop loss and take profit are reached within one candle, use higher-resolution data where available or a documented conservative execution policy.

Clearly distinguish realized PnL from unrealized PnL.

## 20. Performance analytics

Calculate and display:

- Initial and final equity.
- Gross and net profit.
- Realized and unrealized PnL.
- Total return.
- Annualized return where meaningful.
- Win rate.
- Profit factor.
- Expectancy.
- Average win and average loss.
- Payoff ratio.
- Maximum drawdown.
- Drawdown duration.
- Sharpe ratio.
- Sortino ratio.
- Calmar ratio.
- Recovery factor.
- Maximum favorable excursion.
- Maximum adverse excursion.
- Consecutive wins and losses.
- Average holding time.
- Trade frequency.
- Portfolio exposure.
- Turnover.
- Fees and funding costs.
- Slippage impact.
- Capital utilization.
- Benchmark-relative performance.
- Tail-risk metrics.

Provide equity curves, drawdown charts, return distributions, monthly return heatmaps, trade duration distributions and performance breakdowns by symbol, timeframe, direction and market regime.

Clearly document all metric formulas and annualization conventions.

## 21. Optimization and statistical validation

Implement:

- Grid search.
- Random search.
- Bayesian optimization.
- Parameter sensitivity analysis.
- Walk-forward optimization.
- Rolling out-of-sample testing.
- Chronological train, validation and test splits.
- Monte Carlo and block-bootstrap analysis.
- Transaction cost stress testing.
- Slippage stress testing.
- Market regime stress testing.
- Cross-symbol validation.
- Parameter stability heatmaps.
- Multiple-testing controls.
- Deflated Sharpe ratio where appropriate.
- Probability of backtest overfitting where sufficient data exists.

Use an untouched final holdout dataset.

Track every optimization experiment to reduce selection bias.

Never randomly shuffle time-series observations for ordinary validation.

Prefer stable parameter regions over isolated parameter combinations with exceptionally high returns.

Optimize for risk-adjusted net performance and robustness rather than profit or win rate alone.

Do not automatically deploy the best-performing backtest.

## 22. Risk management engine

Create centralized risk controls independent of individual strategies.

Support:

- Maximum risk per trade.
- Maximum position size.
- Maximum portfolio exposure.
- Maximum daily loss.
- Maximum portfolio drawdown.
- Maximum leverage.
- Maximum correlated asset exposure.
- Maximum concurrent positions.
- Volatility-adjusted exposure.
- Margin availability checks.
- Liquidation distance checks.
- Minimum liquidity requirements.
- Maximum spread.
- Maximum estimated slippage.
- Order size restrictions.
- Maximum turnover.
- Stale data protection.
- Circuit breakers.
- Emergency kill switch.

Allow configurable strategy-level and portfolio-level limits.

Risk controls must override strategy signals when necessary.

Require explicit risk configuration before live deployment.

## 23. Portfolio Manager

Support multiple strategies and asset allocations.

Display:

- Portfolio equity.
- Available and used capital.
- Gross and net exposure.
- Asset allocation.
- Strategy allocation.
- Correlation between strategy returns.
- Concentration risk.
- Realized and unrealized PnL.
- Portfolio drawdown.
- Risk contribution by strategy and symbol.
- Capital utilization.
- Aggregate leverage.
- Portfolio-level transaction costs.

Support equal-weight, fixed-weight, inverse-volatility and risk-budgeting allocation methods.

Prevent strategies from independently allocating the same available capital.

## 24. Paper trading and live execution

Paper trading must be enabled before live execution.

Ensure backtesting, paper trading and live execution share the same strategy rule definitions.

Implement:

- Signal lifecycle management.
- Order lifecycle tracking.
- Duplicate order prevention.
- Idempotency.
- Order rejection handling.
- Partial fills.
- Position reconciliation.
- Balance reconciliation.
- Exchange WebSocket reconnect handling.
- Exchange rate-limit handling.
- Stale price protection.
- Latency monitoring.
- API failure recovery.
- Emergency stop.
- Manual approval mode.

Live trading must be disabled by default.

Store API credentials securely on the server. Never expose credentials to the frontend or logs.

Respect exchange availability, account permissions and applicable jurisdictional restrictions.

## 25. Trade journal and explainability

For every trade and rejected signal, record:

- Strategy name and version.
- Symbol.
- Timestamp.
- Market regime.
- Indicator values.
- Factor scores.
- Entry reason.
- Exit reason.
- Position size.
- Requested and executed price.
- Stop loss and take profit settings.
- Trading fees.
- Funding.
- Slippage.
- Maximum favorable and adverse excursion.
- Net PnL.
- Risk checks.
- Execution errors.

Allow visual replay showing exactly what information was available when each decision occurred.

Support research notes, trade tagging and experiment comparisons.

## 26. Dashboard UI/UX

Create a modern professional quantitative research terminal with a dark/light theme.

Include:

- Collapsible navigation.
- Configurable dashboard layouts.
- Interactive candlestick charts.
- Indicator overlays.
- Multi-timeframe charts.
- Market heatmaps.
- Sortable and filterable scanner tables.
- Factor score visualization.
- Correlation matrices.
- Equity and drawdown charts.
- Strategy comparison tables.
- Parameter sensitivity heatmaps.
- Real-time alerts.
- Data connection status.
- Clear tooltips explaining financial metrics.

Avoid excessive decoration and misleading green/red indicators that imply certainty.

Every analytics page must expose its timeframe, data source, calculation methodology and last update timestamp.

## 27. Technical architecture

Inspect the existing codebase before choosing or changing the technology stack.

If this is a new application, consider:

- Frontend: React, TypeScript and a financial charting library.
- Backend: Python and FastAPI.
- Quantitative calculations: NumPy, pandas, Polars and suitable technical analysis libraries.
- Historical storage: Parquet and DuckDB for local analytical research.
- Persistent application database: PostgreSQL.
- Redis and background workers when justified by workload.
- REST and WebSocket interfaces.
- Separate asynchronous backtesting and optimization workers.

Use modular components with shared indicator definitions.

Avoid unnecessary microservices or infrastructure complexity in the initial version.

Use decimal-safe arithmetic for financial accounting and exchange-compliant quantity and price rounding.

## 28. Testing and quality assurance

Implement automated tests covering:

- Indicator mathematical correctness.
- Indicator warm-up periods.
- Candle aggregation.
- Multi-timeframe synchronization.
- Look-ahead bias prevention.
- Repainting prevention.
- Historical asset selection.
- Position sizing.
- Commission and funding calculations.
- PnL and margin calculations.
- Order precision.
- Simultaneous strategy signals.
- Duplicate orders.
- Partial fills.
- Stop loss and take profit conflicts.
- Portfolio capital allocation.
- WebSocket disconnection.
- API failures.
- Data gaps.
- Backtest reproducibility.
- Paper and live signal consistency.

Use deterministic test datasets, known reference values, unit tests, integration tests and Playwright end-to-end tests.

Explicitly test race conditions and financial accounting invariants.

No financial metric should be accepted merely because it appears correctly on the dashboard.

## 29. Implementation roadmap

Phase 1:
Market data engine, scanner, charts, indicator library and market overview.

Phase 2:
Momentum, trend, breakout, mean reversion, volatility, volume and market regime labs.

Phase 3:
Strategy builder, single-symbol and multi-symbol backtesting, performance analytics.

Phase 4:
Factor research, optimization, walk-forward testing and statistical validation.

Phase 5:
Portfolio management, advanced risk controls and paper trading.

Phase 6:
Order flow, derivatives, statistical arbitrage and advanced execution simulation.

Phase 7:
Optional controlled live execution and production monitoring.

## 30. Mandatory engineering instructions

Before implementation:

1. Inspect the existing project structure.
2. Identify existing functionality and reusable components.
3. Create the system architecture.
4. Define data models and API contracts.
5. Document indicator formulas and execution assumptions.
6. Identify unavailable historical data and limitations.
7. Create a prioritized implementation plan.
8. Define acceptance criteria for every module.

Implement incrementally with working, tested functionality.

Do not create placeholder dashboards with fabricated metrics.

Clearly label demonstration data.

Do not claim a strategy is profitable unless the corresponding evidence is available.

Do not promise guaranteed profits, perfect win rates or risk-free trading.

The final application must behave like a genuine quantitative research laboratory, allowing the user to discover, challenge, validate and monitor systematic trading hypotheses rather than blindly follow indicators. do the work