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

## Monetary calculations

For a long: unlevered marked equity = cash + quantity×mark. Realized net PnL = quantity×(exit−entry)−entry fee−exit fee−funding paid. For a short, reverse the price contribution; margin and funding are separate ledger events. Fees apply to actual fill notional. Every partial fill has its own price, quantity and fee.

Example: buy 2 units at 100, sell at 110, fee 0.1% each side: gross 20, fees 0.20+0.22=0.42, net 19.58 quote units. Quantity rounding is `floor(raw / step) × step` using Decimal; e.g. 20 at a 0.00001 step remains exactly 20. Never treat display precision as tick size.

Risk size is loss budget divided by stop loss per unit **including** anticipated adverse fills and costs, then capped by exposure, liquidity, available capital and exchange restrictions. A modeled stop is not a guaranteed fill. Live limits override strategy scores.

## Statistical safeguards

Forward returns are labels, never decision-time features. Fit normalizers, regressions, hedge ratios, factors and parameters on training data only. Validation is chronological and final holdout remains unused until final evaluation. Bootstrap time dependence with contiguous blocks; never ordinary random time-series shuffling. Correlation does not establish cointegration. DSR/PBO require justified inputs and adequate experiment/sample records; otherwise report unavailable. Backtest winners are not deployed automatically.
