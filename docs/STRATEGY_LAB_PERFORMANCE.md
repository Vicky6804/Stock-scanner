# Performance Analytics methods

`/lab#performance` derives versioned reports from immutable saved backtests. It makes no market-provider calls and does not alter execution evidence. The report identity includes the source run, a hash of the financial/decision/market evidence used, analytics engine, annual risk-free target and benchmark choice. Exports retain exact Decimal outputs; UI numbers are rounded for display with exact values/reasons in tooltips. No report is a profitability forecast or out-of-sample validation.

## Financial evidence and populations

Before accepting a report, the module reconstructs cash, base quantities, entry-fee-inclusive average cost, per-fill realized PnL, fees and final marked equity from fills. Sales cannot exceed owned base. Every fill's cash, position quantity/cost and realized PnL must reconcile, and its fee must match the saved strategy. Portfolio realized/unrealized PnL and campaign fees/PnL must reconcile independently. Altered or duplicated fill evidence fails explicitly.

Portfolio returns use marked equity, including all open positions and costs. Net profit is final equity minus initial cash. Realized and unrealized PnL remain separate and sum to net profit. `gross_profit_before_fees_quote` adds paid quote fees back to net profit; **execution price costs remain included**. This is not a simulation of a cost-free alternative strategy.

A campaign is one symbol's flat-to-flat position, potentially containing additions and partial exits. Closed-campaign statistics exclude still-open campaigns, including any partial realized PnL in them. Entry frequency counts both closed and open campaigns divided by elapsed calendar days. Holding time is actual modeled final exit timestamp minus first entry timestamp; intrabar timestamps inherit the execution model's explicitly assumed timing.

For closed net PnLs `p_i`:

- Win rate: strictly positive campaigns divided by all closed campaigns. Break-even campaigns remain in the denominator.
- Profit factor: sum of positive PnLs divided by absolute sum of negative PnLs. No loss denominator returns unavailable, not infinity.
- Expectancy: arithmetic mean net PnL including zero results.
- Average win/loss: means conditional on positive/negative PnL; average loss stays negative.
- Payoff ratio: average win divided by absolute average loss, requiring both populations.
- Streaks follow exit timestamp, then symbol/campaign ID for ties. A zero result breaks either streak. Concurrent campaigns are not independent observations.

Breakdowns use symbol, long direction, primary timeframe and retained **signal-time** regime dimensions. A limit entry's regime belongs to the original signal decision, not a later execution or future label. Missing retained labels remain unavailable; neutral regimes are not fabricated.

## Equity, drawdown and return conventions

The initial cash observation is prepended at the first sample open. Subsequent observations are the frozen completed-candle portfolio values. They must be positive and natively contiguous. Native simple return is `r_t = E_t/E_(t-1) - 1`.

The running peak starts at initial equity. Drawdown is `100*(E_t/peak_t - 1)` for plotting; summary maximum drawdown is its positive loss magnitude. Maximum quote drawdown is the largest observed `peak_t - E_t`; its time can differ from the largest percentage drawdown. An episode starts at the last peak preceding a decline and ends at the first equal-or-higher recovery. Unrecovered episodes end provisionally at sample end. Longest underwater duration measures peak-to-recovery/end time, not merely the number of negative return bars. Recovery factor is net profit divided by maximum quote drawdown; a missing denominator is unavailable.

These metrics describe **completed-close** portfolio values. They do not reconstruct a hidden intrabar portfolio equity path or guarantee that true drawdown was no worse.

Annualization uses 365 calendar days, appropriate to the current continuously traded crypto sample. For interval length `d` milliseconds, periods per year are `A = 365*86400000/d`. The annual risk-free input is a percentage; native target is `m = (1 + annual_target/100)^(1/A) - 1`.

- Sample native volatility uses standard deviation with denominator `n-1`. Annualized volatility is `100*s*sqrt(A)`.
- Sharpe is `(mean(r) - m)/s * sqrt(A)`.
- Sortino uses the root mean squared negative target shortfall across **all** observations: `D = sqrt(mean(min(r-m,0)^2))`. Sortino is `(mean(r)-m)/D * sqrt(A)`.
- CAGR is `100*((final/initial)^(365days/elapsed)-1)`.
- Calmar is fractional CAGR divided by fractional maximum drawdown.

Annualized volatility/Sharpe/Sortino require at least 30 native returns spanning 30 calendar days. CAGR requires 365 elapsed days; Calmar also requires positive drawdown. Zero standard deviation, absent downside deviation or absent drawdown denominators return unavailable with reasons. These gates are minimum presentation rules, not evidence of statistical reliability. Square-root annualization is a stability/independence approximation; serial correlation and regime changes can invalidate its predictive interpretation. In-sample selection effects remain.

Native-period 95% historical VaR uses the negative 5th-percentile return, floored at zero. The percentile is linear type 7: interpolate sorted returns at index `(n-1)*0.05`. Expected shortfall is the negative mean of the worst exactly `0.05*n` empirical observations, using a fractional weight on the boundary observation, floored at zero. Both require 100 returns spanning 30 days. Their horizon is the displayed native timeframe; hourly values are not labeled daily VaR. They are empirical descriptive estimates without tail-extrapolation or confidence claims.

Monthly returns chain observed equity changes within UTC months. A candle ending exactly at next month's midnight belongs to the preceding month. Start/end values and a partial-month flag are retained. Weekly candles cannot establish exact month-boundary marks, so monthly returns are unavailable rather than interpolated. Heatmap color only encodes observed sign/magnitude.

## Benchmark, turnover, exposure and execution attribution

Choose a saved universe symbol or `equal_weight`. The reference buys equal initial quote allocations at first sample opens and holds fixed base quantities without rebalancing. It is a **gross price-only** benchmark with no modeled fees, slippage or capacity. Strategy results remain net. The report provides net-strategy-minus-gross-benchmark percentage points and geometric relative growth `(strategy_growth/benchmark_growth - 1)*100`. The first strategy observation can be flat while its rules warm up; the benchmark begins at sample open.

Beta is sample covariance of aligned native returns divided by benchmark sample variance. Correlation divides covariance by both sample standard deviations. Three aligned returns and nonzero necessary variances are required. These are descriptive, not relationship stability or causation claims.

Two-sided turnover is the sum of absolute quote notionals of every buy and sell fill. Its multiple divides by mean start-of-period portfolio equity, including the initial cash baseline and excluding the final endpoint. It does not halve buys plus sells. Mean/max exposure use observed completed-close market value divided by equity. Capital utilization adds pending buy quote reservations at those same broker snapshots. A position opened and closed intrabar can have zero closing exposure; no intrabar time-weighted utilization is inferred.

For opening fills and market-triggered protective exits, adverse price cost is `side * quantity * (fill - reference)`, with buy side `+1` and sell side `-1`. It includes full modeled spread/slippage effects and adverse tick rounding. Modeled spread component is `q*reference*full_spread_bps/20000`; slippage is `q*reference*slippage_bps/10000`; the residual is adverse rounding. Resting intrabar limit candidates use candle extremes only for eligibility, so those extremes are not treated as executable midpoint references: these fills are excluded and counted in attribution coverage. Attribution is already reflected in fills/PnL and is not charged again. It does not estimate the counterfactual effect of changing costs on future strategy decisions. Funding is explicitly not applicable to this unlevered spot engine.

## Exposure-aware price excursion bounds

The module reconstructs each actual entry-fill tranche and its original owned exit allocations, including partial exits. Gross observed MFE/MAE are the maximum nonnegative / minimum nonpositive percentage price differences from that actual entry fill price. Entry and actual exit fill prices are retained. Opening prints are admissible for exposure present at that opening. Full candle highs/lows are used only when some tranche quantity remains exposed across the full candle. A same-candle intrabar entry cannot use earlier highs/lows; a complete intrabar exit cannot use later highs/lows. If an exit is only partial, remaining exposure can legitimately see subsequent candle extremes.

Each row includes full exposure candle count and ambiguous boundary count. These are conservative observed price bounds per entry fill, not exact net campaign excursions or weighted-return performance. Exact entry/exit-bar extrema and net campaign MFE/MAE need finer execution evidence; unavailable chronology is not fabricated.

## API and verification

`GET /api/quant/backtests/{run_hash}/performance` accepts `risk_free_pct` and `benchmark`. `POST /api/quant/performance/compare` accepts two to five distinct saved run hashes and those same parameters. Reports share the bounded research semaphore. Comparisons explicitly test exact primary candle panels, fixed universes and timeframes. Differing samples cannot be presented as a controlled ranking. Even same-sample comparison is not independent validation and does not select or deploy a strategy.

Deterministic tests independently verify a 110-to-88 peak/trough as 20%/22 quote drawdown; equal-peak recovery and unrecovered duration; sample Sharpe/Sortino and risk-free conversion; fractional empirical tails; 365-day CAGR gates; UTC month boundaries; win/loss denominators/streaks; fees and marked open positions; average-cost pyramiding and capacity-limited exits; exclusion of impossible pre-entry/post-exit extremes; source corruption; missing regimes; offline API reports and comparison scope. Browser checks on real frozen BTC/ETH execution independently calculate PnL/profit factor/drawdown, verify charts and short-sample unavailable labels, export exact reports, compare stored runs, check 320px layout and invalidate delayed responses. Evidence is under ignored `artifacts/strategy-performance/`.

This implements scoped backtest performance analytics. Untouched holdouts, statistical validation/multiple-testing control, benchmark execution models, finer excursion evidence, attributed multi-strategy portfolios, derivatives/funding metrics and the remaining master platform scope still require work.
