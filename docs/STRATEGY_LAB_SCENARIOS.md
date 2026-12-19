# Conditional Monte Carlo and block-bootstrap scenarios

Open `/lab#scenarios`, load a registered study and inspect one completed earlier training trial. Declare methods, paths, seed, block length, horizon and central scenario mass before running. Accepted experiments retain their exact source, policy, every path's summary/hash, numerical failures and replay evidence. No provider calls or new orders are needed to fit scenarios.

## Source and access

Only `train`, `optimizer_train` and `walkforward_train` trial roles are admitted. Metadata is checked before reading an outcome; tuning, later-test and final results are prohibited as fitting sources. The execution window must stay inside registered training. New fitted experiments are blocked after final selection and while other accepted research is running. All accepted attempts, including failures and unavailable methods, count toward the study's ten-experiment budget.

The source includes initial cash at the execution window's opening timestamp followed by every native close mark. It must exactly match the independently audited performance curve, return and native coverage. Prices/accounting remain Decimal; a return is converted to statistical float only after calculating `ln(next equity / prior equity)` with Decimal precision. Missing timestamps, nonpositive equity, nonfinite values and floating-point financial inputs are rejected.

Source costs are embedded in net marked equity, including open positions. Resampling does not rerun strategy rules, order timing, fees, liquidity, portfolio admissions, circuit breakers or margin on an alternative market path. Consequently these are conditional return scenarios, not executable alternative backtests or independent evidence of an edge.

## Circular block bootstrap

Uniformly select a starting return index, copy the next declared block in its original order, wrap at the source's end and repeat until the horizon is filled. The final block may be partial. This follows the fixed-block circular construction documented by [arch](https://arch.readthedocs.io/en/latest/bootstrap/generated/arch.bootstrap.CircularBlockBootstrap.html). Wrapping imposes an artificial last-to-first boundary, and dependence beyond the block length or new regimes can remain unrepresented.

## Gaussian AR(1) Monte Carlo

Fit `r[t] = intercept + phi*r[t-1] + innovation[t]` by OLS with an intercept, using source log returns only. Autoregressive models as lagged linear regressions are described in the [NIST time-series handbook](https://www.itl.nist.gov/div898/handbook/pmc/section4/pmc444.htm). For lagged pairs x,y, `phi = sum((x-mean(x))*(y-mean(y))) / sum((x-mean(x))²)` and `intercept = mean(y)-phi*mean(x)`. Innovation variance is residual sum of squares divided by the number of pairs minus two fitted parameters.

Simulation begins at the last observed log return. Each next return uses the fitted recursion plus an independent Gaussian draw with fitted innovation standard deviation. Methods use separate deterministic seeds derived from the declared seed and method name; changing display/order does not change their paths. Degenerate lag variance or innovations are unavailable. An application gate requires `abs(phi) < 0.99`; coefficients are rejected rather than clipped. Residual skewness and excess kurtosis are descriptive diagnostics, not tests that certify the model.

Stable linear dependence, normal homoskedastic innovations and fixed fitted parameters are assumptions. Heavy tails, changing volatility, model error and parameter-estimation uncertainty may be understated. The output does not claim the Gaussian model is calibrated.

## Gates, metrics and numerical behavior

Application research gates require at least 60 contiguous native returns. Bootstrap also requires at least 20 nominal full source blocks; this count is not an estimate of independent observations. The requested central range needs at least 20 expected simulated draws in each tail. Horizon cannot exceed twice the source span. These are explicit application thresholds, not universal sufficiency guarantees. Plans allow 200–2000 paths and at most two million path-bars across methods.

Each simulated path starts at normalized equity 100. Log returns accumulate; net return is `100*expm1(final log level)`. Maximum drawdown is the largest `100*(1-exp(log level - running log peak))`, including the initial baseline peak. Statistics use empirical linear type-7 percentiles. The fan shows the requested central range and median at up to 40 native-bar checkpoints; it is a scenario range, not a confidence interval for expected returns.

Positive-path frequency is simply the share of simulated cumulative log returns above zero. It is not a calibrated probability of future trading profit. No annualized performance, statistical significance or multiple-testing correction is inferred.

Paths leaving the declared log-equity numerical range ±700 remain explicitly unavailable. If any path fails, the method's aggregate summaries and fan are unavailable; failed paths are never clipped, dropped or replaced with zero. Complete path summaries/hashes and the first eight example traces remain in the export. The UI paginates all paths and redraws readable charts for mobile widths.

## API and verification

Use `POST /api/quant/validation/studies/{study}/scenarios` with `request_id`, `source_trial_id` and `plan`; retrieve at `GET .../scenarios/{request_id}` and replay at `POST .../{request_id}/replay`. Identical retries return accepted evidence; conflicting reuse is rejected. Replay checks the immutable financial source and recomputes the scenario calculation exactly, including unavailable diagnostics. It does not re-execute the source strategy or certify its current execution engine.

Tests independently compare OLS and percentiles to NumPy, and compounding/drawdown/log precision to Decimal worked values. They cover circular order, independent seeds, adequacy/work bounds, numerical failure retention, source/final access, race conditions, retries and tampering. The browser verifier uses real frozen BTC/ETH training equity and independently recomputes quantiles. Current observed results are recorded in `PROGRESS.md`.

Stress under changed costs/regimes/symbols, multiple-testing controls, deflated Sharpe/PBO adequacy, prospective holdout evidence, continuous portfolios and model-calibration validation remain separate required work. Scenario output does not lock a final candidate, deploy a strategy or place an exchange order.
