# Strategy Lab — PROGRESS

Last updated: **2026-12-25 06:06 IST**.

**Goal: PAUSED / INCOMPLETE. Continue the existing implementation; do not restart or discard the worktree.**

**Estimated overall completion: 78.6%** (planning estimate; partial scopes receive half credit).
Strictly completed and verified effort: **68.6%**. Implementation coverage estimate: **79.3%**; verification coverage estimate: **79.2%**.

Tracked scope: **26 modules + 5 cross-cutting workstreams, 230 tasks/subtasks**.

| Completed | In progress | Pending | Blocked |
| ---: | ---: | ---: | ---: |
| 171 | 42 | 3 | 14 |

## Resume from this checkpoint

Read this checkpoint first, then the task matrix and detailed handoff. Preserve the existing worktree and stored research data.

- **Current task:** Strategy Lab work is paused since 2026-12-21. Last finished: M03.04 momentum phase classification; next: other partial rows (M03.06/.07/.08, M04.03). All work since then is on NSE; its status and next steps are in research/nse_intraday/progress.md.
- **Implemented:** Strategy Lab, all committed: M12.05 conditional forward outcomes; Risk Management and Live Trading views (risk_tools.py) completing 26/26 modules; interactive charts (zoom/pan, EMA200/VWAP/Bollinger, higher-timeframe panel); overview heatmaps, snapshot market/symbol regimes, BTC/ETH conditions, market-wide momentum, funding/OI heatmaps; scanner volatility percentile, OI change, momentum/trend/liquidity/volatility and opportunity scores, configurable benchmark; global health chip, metric glossary tooltips, timezone formatter and persistence; accessibility fixes; multi_asset.py rotation/cross-sectional momentum, funding carry and order-flow imbalance engines with UI (TPL.05/.13-.16). Factor funding is committed too (85611eb). For NSE, since 2026-12-21: NSE stocks in Strategy Lab and 15s/30s/45s spot candles (7dfb3c6, e00a7bb); NSE Studio with intraday desk, algos, screener and backtests (9e1db1b); momentum shortlist and paper trading (d222c3d); leverage, shorts, paper admin page and algo charges (770a2db); shortlist backtests, teams of strategies and the shortlist strategy research (2026-12-25).
- **Verified:** Factor unit tests 23 PASS after the funding edit. Full regression on 2026-12-25 with all changes: 852 PASS in four parallel parts, 378s for the slowest. E2E PASS on real data: verify_navigation, verify_accessibility (104 checks), verify_chart_interaction, verify_timezone, verify_overview_categories, verify_overview_regime, verify_scanner_columns, verify_pairs_derivatives, verify_multi_asset. Factor funding verified on a real perpetual study (2026-12-20); the M15.02 row stays partial because historical book spreads are not available.
- **Still unverified:** 42 in-progress rows, 3 pending (ARCH.04, QA.09, QA.10), 14 blocked on live trading/credentials or unavailable historical book/listing data.
- **Next actions:** On resume: continue M10.04, M14.04, M26.03/ARCH.04 workers and the remaining partial rows; then a requirement-by-requirement audit (QA.09/QA.10).
- **Runtime and process state:** Start the dashboard with: python -m uvicorn app.main:app --host 127.0.0.1 --port 8010 (Strategy Lab at /lab, NSE Studio at /nse). No real orders authorized; live trading disabled.

## Remaining workload estimate

- **59 open tasks/subtasks**, including partial and data-blocked work.
- **119.625 remaining weighted effort points** out of 558. Weights reflect relative complexity, not file/line counts.
- Rough planning range: **239–478 engineering-equivalent hours**, using the explicitly assumed 2–4 hours per remaining point. Confidence is low for advanced execution, data acquisition and production recovery.
- This is **not an agent wall-clock ETA**. Model throughput, quota pauses, provider access, rework and acceptance failures can change it substantially. No finish time is promised.

## Tracking rules and update procedure

1. Completed means the named subtask is implemented **and** its stated scope is verified. An implemented-but-untested feature stays in progress.
2. Partial means scoped functionality/evidence exists, while part of that requirement remains. It does not complete the whole parent module.
3. Blocked rows name an external data dependency. They do not mean the entire goal is blocked; continue independent work.
4. After **every completed task**, edit `docs/strategy_lab_tasks.json` with implementation/test states, evidence and any blocker change; update the handoff as needed; run `python scripts/update_progress.py`.
5. Run `python scripts/update_progress.py --check` to verify the Markdown matches its task source. Do not change a test state to verified until its output was observed.
6. Before marking the goal complete, every mandatory requirement and module acceptance gate must pass a current requirement-by-requirement audit. The percentage and green regression suite alone are not completion proof.

Authoritative scope: [full specification](docs/STRATEGY_LAB_SPEC.md), [module acceptance criteria](docs/STRATEGY_LAB_ARCHITECTURE.md), [execution plan](docs/STRATEGY_LAB_EXECUTION_PLAN.md). Task source: [strategy_lab_tasks.json](docs/strategy_lab_tasks.json).

## Latest observed verification

- Full regression: **852 passed in 378 seconds**.
- Walk-forward targeted tests: **10 passed in 20.912 seconds**.
- Walk-forward browser: **passed_main**, 14.693 seconds; `artifacts/strategy-walk-forward/verification.json`.
- Runtime checkpoint: Verified factor build main8000/PID28084/handle79457. New factor plus mean-evidence/optimizer/multiple-testing/census main checkpoints21760 terminal0 PASS/39.214s,zeroJSerrors. Isolated31456/8010/89668 stopped after exact command/listener check. No verification job running. Prior NSE/BITF/WBD provider limitations remain explicit.
- Optimizer API: **18 passed in 46.601 seconds**; discrete generation: **7 passed**.
- Bayesian mathematical core: **9 passed in 0.777 seconds**.
- Parameter-stability mathematical core: **9 passed in 0.003 seconds**.
- Per-fold parameter optimization API: **12 passed in 60.317 seconds**.
- Conditional scenario mathematical core: **12 passed in 0.596 seconds**.
- Conditional scenario API: **8 passed in 17.406 seconds**.
- Stress planning core: **8 passed in 0.015 seconds**.
- Original-baseline regime accounting: **4 passed in 0.001 seconds**.
- Repeated-experiment mathematical core: **10 passed in 0.212 seconds**.
- Repeated-experiment API initial targeted cases: **7 passed in 13.414 seconds**.
- Repeated-experiment daily execution positive-path test: **1 passed in 60.451 seconds**.
- Last accepted optimizer browser: **passed_isolated_and_main_checkpoint**; `artifacts/strategy-optimizer/verification.json`.
- Per-fold optimization browser: **passed_isolated_and_main**; `artifacts/parameter-walk-forward/verification.json`.
- Conditional scenario browser: **passed_isolated_and_main**; `artifacts/strategy-scenarios/verification.json`.
- Execution stress browser: **passed_isolated_and_main_v2**; `artifacts/execution-stress/verification.json`.
- Repeated-experiment browser: **passed_isolated_full_main_and_checkpoint**; `artifacts/multiple-testing/main-verification.json`.
- Whole-study coverage core: **6 passed in 0.003 seconds**.
- Whole-study coverage browser: **passed_isolated_and_main_checkpoint**; `artifacts/experiment-coverage/main-verification.json`.
- Dependent-mean mathematical core: **12 passed in 0.519 seconds**.
- Original Normal/percentile calibration: **NOT ACCEPTED: five simultaneous violations in expanded predeclared calibration**; `artifacts/mean-inference/calibration-expanded.json`. Mathematical regression success does not establish calibration.
- ARCH-recipe studentized mathematical core: **11 passed in 0.856 seconds**.
- ARCH-recipe synthetic validation: **verified declared synthetic scope; both suites and independent audit met checks**. Scope/certificate: `docs/studentized_mean_validation.json`; production/API/UI acceptance remains pending.
- Pre-outcome inference protocol: **6 passed in 14.903 seconds**. Immutable pre-outcome protocol binding. Affected regression47 executed/145.507s:46 passed, one outdated legacy-schema assertion failed; corrected assertion independently rerun1 PASS/2.731s. Not a fresh all-green full-suite claim. Evidence API/UI pending.
- Conditional mean evidence API: **9 passed in 72.532 seconds**; `artifacts/mean-evidence-api.log`.
- Conditional mean evidence browser: **passed_isolated_and_main_checkpoint**; `artifacts/mean-evidence/main-verification.json`. Full isolated workflow plus exact persisted main evidence/replay/export, sealed controls and mobile; zero JS errors. Synthetic available rendering remains separately labeled.
- Factor model/report/API: **23 passed in 6.339 seconds**. Final model10/report8/API5 with same-date matched-horizon decay; final method explanation addition is nonnumeric.
- Factor Research browser: **passed_isolated_and_main_checkpoint**; `artifacts/factor-lab/main-verification.json`. Actual spot+perpetual collection in isolated verifier; main HTTP exact frozen replay and export/rendering checkpoint, matched decay and final mobile dark JSON editor; noJSerrors.
- Factor synthetic bounded-work measurement: **255000 work units, 12.568s calculation, 55,712,985 research JSON bytes**; `artifacts/factor-lab/performance.json`. Synthetic bounded directcore measurement, not production SLA; active concurrent jobs and process-lifetime peak includes imports.

## Parent task summary

| Task | Requirement/workstream | Completed / total subtasks | Estimated implementation | Estimated verification |
| --- | --- | ---: | ---: | ---: |
| DATA | Market data infrastructure | 7 / 14 | 56% | 53% |
| M01 | Market Overview | 7 / 8 | 94% | 94% |
| M02 | Market Scanner | 6 / 8 | 94% | 89% |
| M03 | Momentum Lab | 5 / 8 | 81% | 81% |
| M04 | Trend Lab | 2 / 5 | 70% | 70% |
| M05 | Mean Reversion Lab | 4 / 5 | 90% | 90% |
| M06 | Breakout Lab | 3 / 5 | 80% | 80% |
| M07 | Volatility Lab | 2 / 4 | 88% | 75% |
| M08 | Volume and Liquidity Lab | 3 / 6 | 69% | 62% |
| M09 | Market Structure Lab | 3 / 4 | 88% | 88% |
| M10 | Relative Strength Lab | 3 / 4 | 83% | 83% |
| M11 | Order Flow Lab | 3 / 5 | 66% | 66% |
| M12 | Derivatives Lab | 5 / 5 | 100% | 100% |
| M13 | Statistical Arbitrage Lab | 4 / 4 | 100% | 100% |
| M14 | Market Regime Engine | 3 / 4 | 83% | 83% |
| M15 | Factor Research Lab | 9 / 10 | 92% | 92% |
| M16 | Strategy Builder | 8 / 9 | 93% | 93% |
| TPL | Built-in research strategy templates | 16 / 16 | 100% | 100% |
| M17 | Backtesting Engine | 6 / 9 | 73% | 73% |
| M18 | Strategy Optimizer | 12 / 13 | 96% | 96% |
| M19 | Strategy Validation | 19 / 21 | 92% | 92% |
| M20 | Risk Management | 6 / 7 | 88% | 88% |
| M21 | Portfolio Manager | 4 / 6 | 82% | 82% |
| M22 | Paper Trading | 4 / 5 | 83% | 92% |
| M23 | Live Trading | 1 / 5 | 20% | 20% |
| M24 | Trade Journal | 3 / 5 | 80% | 80% |
| M25 | Performance Analytics | 6 / 8 | 85% | 85% |
| M26 | System Monitoring | 2 / 4 | 73% | 73% |
| UX | Dashboard UI/UX | 7 / 7 | 100% | 100% |
| ARCH | Architecture and mandatory engineering | 3 / 6 | 59% | 59% |
| QA | Mandatory quality and final acceptance | 5 / 10 | 53% | 58% |

## Individual tasks and subtasks

Implementation and testing are tracked separately. “Verified” applies to the named row scope, not every future market/product or the complete parent module. Full module acceptance is still required.

### DATA — Market data infrastructure

Specification sections: 3. Evidence/source references: `app/quant/market_data.py; app/quant/api.py; app/quant/stream.py; tests/test_quant*.py`.

Current subtask evidence: Aggregate trade history: app/quant/orderflow.py fetch_agg_trades (time-start then fromId paging, dedupe, truncation flag), bucketed and reconciled to klines (real 33,029 trades, 7e-13% volume difference; tests/e2e/verify_orderflow.py). Remaining: persistent storage and streaming collection.; Funding settlement history (paginated), OI history (~30-day exchange retention disclosed), mark/index klines collected per study with source hashes. Remaining: persistent incremental storage of these series in the candle store.; REST: shared per-host rate-limit cooldown honoring Retry-After (418/429), request-weight observation, prolonged-failure streak tracking and alerts, active probe with clock skew (tests/test_quant_monitoring.py PASS, verify_monitoring.py PASS). WebSocket: REST reconciliation before streaming, reconnect status and gap blocking (tests/test_quant_stream.py PASS). Freshness: closed-only candles, stale-data gates in paper/holdout ticks, store gap counts.; Shared window.labTime formatter (quant-settings.js) honoring the global selector; all eleven ISO-only module formatters (backtest, builder, mean-evidence, multiple-testing, optimizer, performance, scenarios, stress, validation, perp, scenario charts) and paper kill/holdout times now use it; selector gains London/Frankfurt/Chicago/Dubai/Singapore/Hong Kong/Tokyo/Sydney and the browser zone; choice persisted locally. Stored values remain UTC epoch ms. tests/e2e/verify_timezone.py PASS: persisted Tokyo, epoch 0 renders 09:00:00 GMT+9, data cursor switches GMT+9 to UTC live, no raw ISO-Z text in any of 26 rendered modules; static audit: no toISOString display formatter remains.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| DATA.01 | Historical/real-time OHLCV; base/quote volume; taker-buy/sell candle fields | completed | complete | verified | 2 |
| DATA.02 | Native 1m/3m/5m/15m/30m/1h/2h/4h/6h/12h/1D/1W and UTC boundaries | in-progress | complete | partial | 2 |
| DATA.03 | Spot/perpetual separation; decimal serialization; unavailable-data semantics | completed | complete | verified | 2 |
| DATA.04 | Historical storage, revisions, caching, incremental updates, duplicate/gap detection | completed | complete | verified | 3 |
| DATA.05 | REST/WebSocket reconnect, rate limits, freshness and prolonged-failure coverage | completed | complete | verified | 3 |
| DATA.06 | Individual/aggregated trade history and streaming collection | in-progress | partial | partial | 3 |
| DATA.07 | Bid/ask snapshots, depth and book execution-cost observations | completed | complete | verified | 2 |
| DATA.08 | Historical synchronized book/trade evidence for execution-sensitive replay — BLOCKER: Authoritative historical depth/trade coverage is not available in current sources; implement coverage gates/collection independently. | blocked | pending | blocked | 4 |
| DATA.09 | Funding rates/timestamps, OI history, mark/index and historical changes | in-progress | partial | partial | 3 |
| DATA.10 | Liquidation history/streams with exchange-specific coverage — BLOCKER: Binance provides no historical liquidation endpoint; the public forceOrder stream delivers at most one liquidation snapshot per symbol per second and only from subscription time, so complete history cannot be reconstructed. Liquidations are reported as unavailable in the Derivatives Lab. | blocked | blocked | not run | 3 |
| DATA.11 | Observed status/listing metadata and tick/lot/minimum filters | completed | complete | verified | 2 |
| DATA.12 | Point-in-time listings/delistings and survivorship-free membership — BLOCKER: Current exchange metadata does not reconstruct past membership; needs authoritative collected/imported history. | blocked | pending | blocked | 4 |
| DATA.13 | Account-specific exchange fees and secure authenticated acquisition — BLOCKER: Account-specific fee tiers require authenticated exchange API keys; project constraints forbid credential handling until explicitly authorized. Fees remain explicit user assumptions. | blocked | blocked | not run | 2 |
| DATA.14 | Configurable timezone display across all modules | completed | complete | verified | 1 |

### M01 — Market Overview

Specification sections: 4. Evidence/source references: `app/quant/overview.py; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: Funding and 24h open-interest-change heatmaps (blue/orange, unavailable hatched, perpetual-only with explanatory note on spot) plus timestamped derivatives table; funding display fixed (was rounded to 0). tests/e2e/verify_overview_regime.py PASS on real 6-symbol spot and perpetual scans (zero JS errors, 320px; screenshot reviewed): 6/6 funding and OI tiles from timestamp-aligned observations.; New 20-bar highs/lows (existing) plus market-wide momentum (share positive 1h/4h/24h/7d with valid/unavailable, median RSI, ROC, within-scan momentum score) and volatility (median volatility percentile and realized volatility). tests/e2e/verify_overview_regime.py PASS on real 6-symbol spot and perpetual scans (zero JS errors, 320px; screenshot reviewed).; Overall direction plus BTC/ETH conditions table with snapshot regime labels, market-wide regime (direction/trend/volatility with 60% dominance else mixed, counts, unavailable) and per-symbol regimes using Regime Engine default thresholds, disclosed as no-hysteresis snapshot. 3 unit tests PASS. tests/e2e/verify_overview_regime.py PASS on real 6-symbol spot and perpetual scans (zero JS errors, 320px; screenshot reviewed): market bullish 83%, strong trend 100%, BTC neutral/ETH bullish, ADX labels match thresholds.; Relative-volume distribution (mean/median) and product-specific rolling quote volume; spot and perpetual shown per scan, never combined (disclosed). tests/e2e/verify_overview_regime.py PASS on real 6-symbol spot and perpetual scans (zero JS errors, 320px; screenshot reviewed): both products loaded in the UI.; app/quant/overview.py category_performance: explicit unavailable status (no exchange sector taxonomy) unless the user declares a categories mapping with a required source; equal-weight 24h return, valid/missing, advances/declines, best/worst per category, unassigned symbols; API validation (422 without source). Unit test PASS; tests/e2e/verify_overview_categories.py PASS on a real 6-symbol spot scan (unavailable state, UI apply, 3 categories, 320px, zero JS errors).

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M01.01 | Scoped universe, breadth, EMA20/50/200 percentages and advance/decline denominators | completed | complete | verified | 2 |
| M01.02 | Overall/BTC/ETH direction and market-wide versus individual regime evidence | completed | complete | verified | 2 |
| M01.03 | New highs/lows; market-wide momentum and volatility | completed | complete | verified | 2 |
| M01.04 | Sector/category performance where data exists and explicit unavailable coverage | completed | complete | verified | 2 |
| M01.05 | Relative-volume distribution and spot/derivatives volume coverage | completed | complete | verified | 2 |
| M01.06 | Funding/OI heatmaps and aligned timestamp histories | completed | complete | verified | 2 |
| M01.07 | Strongest/weakest assets and return correlation heatmap | completed | complete | verified | 2 |
| M01.08 | Complete real-data overview workflow, sources, refresh and all acceptance gates | in-progress | partial | partial | 2 |

### M02 — Market Scanner

Specification sections: 5. Evidence/source references: `app/quant/scanner.py; tests/e2e/`.

Current subtask evidence: All horizons 5m/15m/1h/4h (completed 1m bars) and 24h/7D/30D (completed 1h bars) with exact-spacing checks. tests/e2e/verify_scanner_columns.py PASS on real Binance spot (5 symbols, benchmark ETHUSDT) and perpetual (3 symbols) scans: all seven horizons finite for every row; SOLUSDT 24h return matched independent Binance klines (5.890627747494285 vs 5.8906277474942925).; Funding rate, open interest, bid/ask returned depth (existing) plus perpetual open_interest_change_24h_pct from Binance hourly sumOpenInterestValue exactly 24h apart (unavailable, never zero, on failure or spot). tests/e2e/verify_scanner_columns.py PASS on real Binance spot (5 symbols, benchmark ETHUSDT) and perpetual (3 symbols) scans: OI change BTC 3.73%, ETH 7.16%, SOL 5.95%.; Momentum, trend, liquidity and volatility scores plus trend-continuation and mean-reversion opportunity scores: transparent mid-rank percentiles within the scan among instruments passing mandatory checks, every component required, method text disclaims probability. Filterable and selectable as columns. 3 new unit tests PASS (direction, ties, missing inputs, legacy hash). tests/e2e/verify_scanner_columns.py PASS on real Binance spot (5 symbols, benchmark ETHUSDT) and perpetual (3 symbols) scans: all scores within 0-100, UI column list includes them, zero JS errors.; Volatility percentile added (own trailing 20-bar realized volatility, min 50 observations, causal); existing ADX/+DI/-DI, EMA-50 slope, VWAP and 20-bar high/low distances; relative strength now against a configurable benchmark (default BTCUSDT keeps legacy config hashes). Unit tests PASS. tests/e2e/verify_scanner_columns.py PASS on real Binance spot (5 symbols, benchmark ETHUSDT) and perpetual (3 symbols) scans: percentiles in range, ETHUSDT self-relative strength exactly 0, benchmark named in methods.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M02.01 | Saved AND/OR/NOT multi-timeframe filters, sorting/custom columns and alerts | completed | complete | verified | 3 |
| M02.02 | Symbol/product, price/spread, quote/RVOL, ATR/NATR, RSI/ROC/MACD and EMA/ADX fields | in-progress | complete | partial | 2 |
| M02.03 | Every required return horizon: 5m/15m/1h/4h/24h/7D/30D | completed | complete | verified | 2 |
| M02.04 | Volatility percentile, DMI/slope, VWAP/range distances and benchmark-relative strength | completed | complete | verified | 2 |
| M02.05 | Historical OI change, funding and depth columns with coverage | completed | complete | verified | 2 |
| M02.06 | Momentum/trend/liquidity/volatility and strategy-specific opportunity scores | completed | complete | verified | 2 |
| M02.07 | Mandatory quality/liquidity/spread/order-size gates and editable hypothesis thresholds | completed | complete | verified | 3 |
| M02.08 | Extended real-time/backpressure/persistence/alerts acceptance | in-progress | partial | partial | 2 |

### M03 — Momentum Lab

Specification sections: 6. Evidence/source references: `app/quant/momentum.py; tests/test_quant_momentum_lab.py`.

Current subtask evidence: app/quant/momentum.py momentum_events: causal bearish/bullish RSI divergence (new close extreme beyond the window [i-20,i-5] extreme with RSI >= 2 points weaker) and upside/downside exhaustion (RSI 75/25, >= 2 ATR from EMA20, decelerating/accelerating ROC10); Momentum Lab metrics + UI. 2 unit tests incl. prefix-causality PASS. tests/e2e/verify_momentum_events.py PASS on 1000 real BTCUSDT 1h bars via the event study versus same-sample unconditional net returns. Event counts are small (1-23); evidence validates definitions and pipeline only, not an edge.; app/quant/momentum.py momentum_phases (causal direction from |vol-adj momentum|>=0.5; precedence exhaustion>emerging(10-bar)>accelerating/decelerating(+-10% of |ROC10|)>sustained; missing->unavailable); phase flags in event-study metrics and Momentum UI; tests/test_quant_momentum_lab.py MomentumPhaseTests 17 PASS; affected consumers 139 PASS (2026-12-21). Browser e2e of new UI field not run.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M03.01 | ROC; RSI; MACD/histogram; Stochastic RSI; TSI | completed | complete | verified | 2 |
| M03.02 | Acceleration, volatility-adjusted momentum and risk-adjusted returns | completed | complete | verified | 2 |
| M03.03 | Persistence and causal condition/forward-return event studies | completed | complete | verified | 2 |
| M03.04 | Emerging/accelerating/sustained/decelerating/exhaustion classifications | completed | complete | verified | 2 |
| M03.05 | Momentum divergence and validated exhaustion event definitions | completed | complete | verified | 2 |
| M03.06 | Cross-sectional momentum, benchmark-relative strength and horizon rankings | in-progress | partial | partial | 2 |
| M03.07 | Multi-timeframe alignment and regime-dependent continuation/reversal comparisons | in-progress | partial | partial | 2 |
| M03.08 | Complete Momentum API/UI/reproducibility/module acceptance | in-progress | partial | partial | 2 |

### M04 — Trend Lab

Specification sections: 7. Evidence/source references: `app/quant/research_features.py; tests/test_quant_research_labs.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M04.01 | EMA/SMA/WMA/HMA, ADX/DMI, regression slope/R2 and Aroon | completed | complete | verified | 2 |
| M04.02 | Parabolic SAR, Supertrend and causal Ichimoku/projected-cloud conventions | completed | complete | verified | 2 |
| M04.03 | Direction/strength, EMA alignment, maturity/age, acceleration and pullback/failure states | in-progress | partial | partial | 2 |
| M04.04 | Confirmed HH/HL/LH/LL integration and established trend versus spike research | in-progress | partial | partial | 2 |
| M04.05 | Higher-frame filters/lower-frame entries and complete real-data acceptance | in-progress | partial | partial | 2 |

### M05 — Mean Reversion Lab

Specification sections: 8. Evidence/source references: `app/quant/mean_reversion.py; tests/test_quant_mean_reversion.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M05.01 | Bollinger bands, price/return Z-score, RSI extremes and standard deviation | completed | complete | verified | 2 |
| M05.02 | Distance from moving average/VWAP with explicit definitions | completed | complete | verified | 1 |
| M05.03 | AR(1) half-life safeguards, Hurst and fixed-lag stationarity testing | completed | complete | verified | 3 |
| M05.04 | Strong-trend safeguards and statistical-equilibrium event outcomes | completed | complete | verified | 2 |
| M05.05 | Broader robustness/regime/multi-asset acceptance; no recovery assumption | in-progress | partial | partial | 2 |

### M06 — Breakout Lab

Specification sections: 9. Evidence/source references: `app/quant/research_features.py; tests/test_quant_research_labs.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M06.01 | Prior Donchian/rolling highs/lows/consolidation and causal breakout levels | completed | complete | verified | 2 |
| M06.02 | ATR/RVOL confirmation and Bollinger/Keltner squeeze measurements | completed | complete | verified | 2 |
| M06.03 | Timed retests/failures/false breakouts and horizon MFE/MAE | completed | complete | verified | 2 |
| M06.04 | Support/resistance integration and session opening range where appropriate | in-progress | partial | partial | 2 |
| M06.05 | Conditional empirical continuation estimates, calibration limits and full acceptance | in-progress | partial | partial | 2 |

### M07 — Volatility Lab

Specification sections: 10. Evidence/source references: `app/quant/research_features.py; tests/test_quant_research_labs.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M07.01 | ATR/NATR, realized/std volatility, bandwidth/Keltner and downside volatility | completed | complete | verified | 2 |
| M07.02 | Causal percentile/Z-score, Parkinson and Garman-Klass estimators | completed | complete | verified | 2 |
| M07.03 | Contraction/expansion/level classification independent of direction | in-progress | complete | partial | 2 |
| M07.04 | Volatility-normalized sizing, stop distances, rankings and full UI acceptance | in-progress | partial | partial | 2 |

### M08 — Volume and Liquidity Lab

Specification sections: 11. Evidence/source references: `app/quant/volume.py; tests/test_quant_volume.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M08.01 | Quote/RVOL/UTC-slot RVOL; OBV/MFI/CMF/accumulation-distribution/acceleration | completed | complete | verified | 2 |
| M08.02 | VWAP/anchored VWAP and disclosed candle-profile approximation | completed | complete | verified | 2 |
| M08.03 | Current spread, depth, impact and slippage observations | completed | complete | verified | 2 |
| M08.04 | Participation/deterioration and intended-order capacity exclusion | in-progress | complete | partial | 2 |
| M08.05 | Actual trade-level profile and historical depth/impact calibration — BLOCKER: Requires sufficient recorded/imported trade/depth history; candle approximations remain labeled. | blocked | pending | blocked | 3 |
| M08.06 | Full historical/live liquidity integration and stress acceptance | in-progress | partial | partial | 2 |

### M09 — Market Structure Lab

Specification sections: 12. Evidence/source references: `app/quant/structure.py; tests/test_quant_structure_lab.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M09.01 | Strict confirmed swing highs/lows with pivot and confirmation timestamps | completed | complete | verified | 2 |
| M09.02 | HH/HL/LH/LL, frozen support/resistance zones and range boundaries | completed | complete | verified | 2 |
| M09.03 | BOS/CHoCH/transitions, later breakout/retest/failure/expiry events | completed | complete | verified | 2 |
| M09.04 | Full strategy integration and complete module/API/UI acceptance | in-progress | partial | partial | 2 |

### M10 — Relative Strength Lab

Specification sections: 14. Evidence/source references: `app/quant/cross_section.py; tests/test_quant_cross_section.py`.

Current subtask evidence: app/quant/cross_section.py; tests/test_quant_cross_section.py 2026-12-20: lookbacks and horizons each configurable up to six (tests/test_quant_cross_section.py 17 PASS); rotation via multi_asset TPL.05. Remaining: dynamic historical universes need point-in-time listing data, which is unavailable.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M10.01 | Aligned benchmark-relative returns and fixed-universe cross-sectional ranks | completed | complete | verified | 2 |
| M10.02 | Rolling beta/correlation, tie ranks and complete-panel coverage | completed | complete | verified | 2 |
| M10.03 | Subsequent forward comparisons, IC/rank IC and exact exports | completed | complete | verified | 2 |
| M10.04 | Configurable broad horizons/rotation, dynamic universes and full acceptance | in-progress | partial | partial | 3 |

### M11 — Order Flow Lab

Specification sections: 13. Evidence/source references: `docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: Actual aggressor classification: per-trade /aggTrades isBuyerMaker (true = aggressive sell) bucketed into buy/sell/delta (app/quant/orderflow.py bucket_trades, unit test PASS) plus exchange taker-buy volume per kline with buy/sell ratio; real reconciliation 33,029 trades vs klines within 7e-13% (tests/e2e/verify_orderflow.py PASS).; POST /api/quant/labs/orderflow and Order Flow Lab view (price+CVD chart, forward outcomes by delta quintile, bar table, tick reconciliation, exact export). tests/e2e/verify_orderflow.py PASS on real BTCUSDT: 33,029 aggTrades paged by fromId, tick vs kline volume difference 7e-13%, zero JS errors, 320px OK.; app/quant/orderflow.py bar_flow: exchange taker-buy volume per completed kline -> buy/sell, delta, CVD, taker ratio, avg trade size, causal delta z-score, price/CVD divergence; 4 unit tests PASS.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M11.01 | Actual individual/aggregate trade taker classification and buy/sell ratio | completed | complete | verified | 3 |
| M11.02 | Cumulative volume delta and aggressive buy/sell history/research | completed | complete | verified | 3 |
| M11.03 | Synchronized depth, imbalance and bid/ask time series | in-progress | partial | partial | 3 |
| M11.04 | Historical completeness gate and execution-sensitive order-flow backtest — BLOCKER: Sufficient synchronized historical trade/book evidence is not currently present. | blocked | pending | blocked | 4 |
| M11.05 | Independent Order Flow API/UI, methods and real-data acceptance | completed | complete | verified | 3 |

### M12 — Derivatives Lab

Specification sections: 13. Evidence/source references: `docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: Basis (perp/spot), mark/last and premium (mark/index) in bps at identical bar closes; exact bps unit tests; real-data coverage 300/300 bars.; Combined price/OI quadrants and three-input crowding heuristic (existing) plus conditional_outcomes: forward net log returns by price/OI quadrant and crowding label versus the same-sample baseline (funding excluded, overlapping outcomes disclosed), request horizon/fee, Derivatives view table. Unit test PASS. tests/e2e/verify_pairs_derivatives.py PASS on real ETHUSDT 300x1h: 296 baseline outcomes over 4 quadrants (crowding extremes absent in this window, shown as such), full coverage, zero JS errors, 320px. Small samples; descriptive only.; Global account, top-trader position and taker buy/sell ratios (Binance 30-day retention disclosed, venue-specific labeling); liquidation history explicitly reported unavailable, never inferred. Tests and real-data browser PASS.; Spot and perpetual kept separate; current mark/index/funding/OI plus historical mark/index klines, funding history and OI history in the Derivatives Lab; real-data coverage 300/300.; app/quant/derivatives.py: paginated funding settlement history, inferred settlement interval and annualization, causal trailing percentile/z-score, OI history and k-bar OI change via as-of joins. Unit tests PASS; real BTC/ETH data PASS.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M12.01 | Product-separated current funding/OI/mark/index observations | completed | complete | verified | 2 |
| M12.02 | Funding timestamp history, percentiles and Z-scores; OI changes | completed | complete | verified | 3 |
| M12.03 | Exchange positioning ratios and liquidation coverage | completed | complete | verified | 3 |
| M12.04 | Basis, spot/perpetual divergence and mark/last divergence | completed | complete | verified | 3 |
| M12.05 | Combined price/OI, crowding/leverage research and full module acceptance | completed | complete | verified | 3 |

### M13 — Statistical Arbitrage Lab

Specification sections: 14. Evidence/source references: `docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: Causal trailing spread z-score/hedge ratio (future-invariance test), AR(1) half-life (synthetic phi=0.8 recovered), residual ADF, four-segment beta/cointegration stability, formation vs evaluation statistics. Tests PASS.; Decimal both-leg simulation: next-open execution, per-leg fee/slippage/half-spread, participation capacity scales both legs, below-minimum entries skipped, legging-risk scenario (second leg at close), stop/revert/max-holding exits, marked equity. Hand-calculated trade and cost/capacity tests PASS. Borrow/funding/margin disclosed as not modeled.; POST /api/quant/labs/pairs with formation-only selection and evaluation-only simulation, analysis hash replay, gap rejection; #pairs UI with screen, stability, causal z chart, trades, export. Real-data browser tests/e2e/verify_pairs_derivatives.py PASS (BTC/ETH/SOL/BNB 1h x1000, exact hash replay, export, mobile 320px, zero JS errors); artifacts/pairs-derivatives/verification.json.; app/quant/stat_arb.py: OLS log hedge ratio, Engle-Granger (MacKinnon) cointegration separate from return correlation, every-pair screen with Holm/BH (matched statsmodels multipletests), classification incl. correlated-not-cointegrated. Tests PASS.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M13.01 | Pair selection, hedge ratios, cointegration distinct from correlation | completed | complete | verified | 4 |
| M13.02 | Spread Z-score, residuals, half-life and relationship stability | completed | complete | verified | 3 |
| M13.03 | Both-leg realistic execution/cost/capital and incomplete-fill risk | completed | complete | verified | 4 |
| M13.04 | Pairs API/UI, real-data studies and complete acceptance | completed | complete | verified | 3 |

### M14 — Market Regime Engine

Specification sections: 15. Evidence/source references: `app/quant/regime.py; tests/test_quant_regime.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M14.01 | Independent direction/trend/volatility-level/motion/liquidity dimensions | completed | complete | verified | 2 |
| M14.02 | Persistence/hysteresis, missing-input invalidation, duration and transitions | completed | complete | verified | 2 |
| M14.03 | Evidence/confidence semantics and configurable causal inputs | completed | complete | verified | 2 |
| M14.04 | Breadth/market-wide regimes and full strategy activation/integration acceptance | in-progress | partial | partial | 3 |

### M15 — Factor Research Lab

Specification sections: 16. Evidence/source references: `docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: Core/report18 PASS/4.366s; after zero-decile materialization optimization,API aggregate31 PASS/11.278s included8 duplicate report discoveries, removed duplicate import. Real10asset deciles, ties/emptybins, SciPyIC/rankIC, constantpair unavailable, prefix/futuremutation/gaps. API5 finalPASS/3.651s. UI/full regression pending. Finalintegration:full542 PASS/488.196s and mainfactor+legacycheckpointchain21760 PASS/39.214s; finalmobileJSONeditor sizing/darkstyle asserted and screenshot inspected.; Independent core and matched report/API23 PASS/6.339s plus isolated real spot/perpetual GUI model settings,score/exposure diagnostics and export/replay PASS88005,zeroJSerrors. Editable name/normalization/exactweights/orientation/target and gates supported; broader module acceptance tracked separately. Finalintegration:full542 PASS/488.196s and mainfactor+legacycheckpointchain21760 PASS/39.214s; finalmobileJSONeditor sizing/darkstyle asserted and screenshot inspected.; Report8 tests included18 PASS/4.366s and aggregate31 PASS/11.278s, preservingbaseeligibility underablation, noempty-modelablation, nextopen independentfees/slippage, futuremutation/prefixinvariance, gap-reset turnover, nofuture regimes. API5 finalPASS/3.651s. Portfolio execution/production claims excluded; UI/performance/full acceptance pending. Finalintegration:full542 PASS/488.196s and mainfactor+legacycheckpointchain21760 PASS/39.214s; finalmobileJSONeditor sizing/darkstyle asserted and screenshot inspected.; docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md Factor extraction/diagnostic implementation now in app/quant/factor_research.py; integration not tested yet. 2026-12-20 audit: all eleven declared factors (momentum, trend, volatility, relative strength, volume, liquidity, mean reversion, market regime, derivatives positioning, execution cost, risk) are extracted causally in factor_research.decision_inputs; covered by sub-rows M15.03a/M15.04a/M15.05a/M15.06a, factor tests 24 PASS, real spot+perpetual browser checkpoint PASS and real perpetual funding study 900/900 non-null.; docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md Factor extraction/diagnostic implementation now in app/quant/factor_research.py; integration not tested yet. 2026-12-20 audit: correlation/redundancy, IC/rank IC, deciles and forward diagnostics verified by M15.04a core, factor API tests and real-data browser checkpoint (artifacts/factor-lab/main-verification.json).; docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md Factor extraction/diagnostic implementation now in app/quant/factor_research.py; integration not tested yet. Factor23PASS/6.339s,full542PASS/488.196s,realspot/perp isolatedbrowser and maincheckpointPASS. Named candle-derived gates/diagnostics verified; broader historical positioning/book costs/regime dimensions and full acceptance remain partial. 2026-12-20 audit: decay/turnover/known-regime/ablation/cost-adjusted outcomes verified by M15.05a core, factor API tests and real-data browser checkpoint.; docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md Factor extraction/diagnostic implementation now in app/quant/factor_research.py; integration not tested yet. Factor23PASS/6.339s,full542PASS/488.196s,realspot/perp isolatedbrowser and maincheckpointPASS. Named candle-derived gates/diagnostics verified; broader historical positioning/book costs/regime dimensions and full acceptance remain partial. 2026-12-20: funding derivatives_positioning verified on real Binance perpetual study (ETH/SOL/BNB 4h x300, 154 settlements each, 900/900 non-null values), frozen funding replay verified, spot report has no funding. Remaining gap: execution_cost is a declared fee/slippage proxy; historical order-book spreads are not available from the provider.; tests/e2e/verify_factor_lab.py88005 terminal0:passed_isolated. Real cachedBTC/ETH/SOL/BNB spot+perpetual,201eligible each,4.563/4.474s,4.04/3.93MB replies; independent ranks,exact exports/providerfree replay,requiredrisk andderivativeunknown guards,coveragepaging,staleresponses,mobile,noJSerrors. Synthetictenassetdecilerendering explicitlyseparate. Maincheckpoint/fullregression pending inQA/global acceptance; rootcurrentwork tracks. Finalintegration:full542 PASS/488.196s and mainfactor+legacycheckpointchain21760 PASS/39.214s; finalmobileJSONeditor sizing/darkstyle asserted and screenshot inspected.; tests/test_quant_factor_api.py5 PASS/3.651s. Canonical dataset hashes/product/window, fixedbounds, source/error universe, deterministic result andsnapshot hashes, providerfailure/fulluniverse unavailable, source/result/settings/status/method tamper rejection,300kworkpreflight, global429,closed-onlyvalidation,spot/perp separation. Replayisconsistency notproviderauthenticity. Dashboard/fullregressionpending. Finalintegration:full542 PASS/488.196s and mainfactor+legacycheckpointchain21760 PASS/39.214s; finalmobileJSONeditor sizing/darkstyle asserted and screenshot inspected.; tests/test_quant_factor_model.py:10 PASS/0.024s,35845 terminal0. SciPy rankdata/median_abs_deviation/Pearson/Spearman reference, independent weighted means/turnover, target/lower direction,1e-400 scale,zeroMAD/nonconstant unavailable,exactties,unknownrequired/zero-weightfactors and full-universe gates. Integration/API/UI still pending. Finalintegration:full542 PASS/488.196s and mainfactor+legacycheckpointchain21760 PASS/39.214s; finalmobileJSONeditor sizing/darkstyle asserted and screenshot inspected.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M15.01 | Independent momentum/trend/volatility/relative/volume/liquidity/MR/regime factors | completed | complete | verified | 3 |
| M15.02 | Derivatives/execution-cost/risk factors and mandatory gates | in-progress | partial | partial | 3 |
| M15.03 | Percentile/robust-Z normalization, editable weights and strategy-specific models | completed | complete | verified | 1.5 |
| M15.03a | Independent percentile/robust-Z normalization, exact editable model weights/orientations, tie handling and gate-first mathematical scoring contract | completed | complete | verified | 1.5 |
| M15.04 | Correlation/redundancy; IC/rank IC/deciles/forward-return diagnostics | completed | complete | verified | 2 |
| M15.04a | Fixed-universe factor IC/rank-IC, decile and correlation/redundancy diagnostic mathematical integration | completed | complete | verified | 1 |
| M15.05 | Decay/turnover/regime stability/ablation and cost-adjusted factor outcomes | completed | complete | verified | 2 |
| M15.05a | Causal horizon decay, target-weight turnover, known-regime breakdowns and sample-preserving factor ablation/cost-adjusted labels | completed | complete | verified | 2 |
| M15.06 | Factor API/UI, score visualization and no unsupported profit probabilities | completed | complete | verified | 2 |
| M15.06a | Bounded factor API, source provenance and exact provider-free frozen-export calculation replay | completed | complete | verified | 1 |

### M16 — Strategy Builder

Specification sections: 17. Evidence/source references: `app/quant/strategy_rules.py; tests/test_quant_strategy_rules.py; tests/e2e/verify_strategy_builder.py`.

Current subtask evidence: ATR sizing: PositionSizing method atr_risk + atr_multiple (omitted from dumps when absent; legacy definition hashes unchanged), size_position risk budget / (k*ATR + round-trip fee) with causal ATR passed to the runner only for atr_risk (settings.atr). Unit test PASS; tests/e2e/verify_atr_sizing.py PASS on real BTCUSDT 500x1h: 97/97 sized entries equal the independent formula, 13 warm-up rejections only where ATR is undefined, exact replay, Builder exposes atr_risk. Broader directions/products: perpetual long/short engine (M17.07, app/quant/perp_backtest.py).

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M16.01 | Universe/product/direction/timeframe and indicator/regime/asset-selection rules | completed | complete | verified | 2 |
| M16.02 | Nested ALL/ANY/NOT, reusable blocks, thresholds/comparisons/between/crosses | completed | complete | verified | 2 |
| M16.03 | Rising/falling/rolling extrema/percentile and completed multi-frame conditions | completed | complete | verified | 2 |
| M16.04 | Separate entry/confirmation/exit/invalidation and human-readable decisions | completed | complete | verified | 2 |
| M16.05 | Stop/target/trail/time/re-entry/pyramiding/cooldown/max positions/daily trades settings | completed | complete | verified | 2 |
| M16.06 | Fixed/equity/risk/volatility sizing and exposure/execution definitions | completed | complete | verified | 2 |
| M16.07 | ATR-based sizing/alternative risk limits and broader directions/products | completed | complete | verified | 3 |
| M16.08 | Immutable versioning/cloning/import/export/parameters and visual workflow | completed | complete | verified | 3 |
| M16.09 | All 22 setting acceptance across actual backtest/paper/live runtime | in-progress | partial | partial | 3 |

### TPL — Built-in research strategy templates

Specification sections: 18. Evidence/source references: `app/quant/strategy_registry.py; docs/STRATEGY_LAB_SPEC.md`.

Current subtask evidence: Executable StrategyDefinition template in strategy_registry.templates() with hypothesis, required data, entry/exit, assumptions and failure scenarios; model validation and catalog test PASS.; Executable cross-sectional momentum via POST /labs/rotation mode=cross_sectional (lookback with skip, top-k, equal weight). Real 1000x4h 6 symbols: -32.0% vs buy-and-hold -22.7%, turnover 67x. tests/test_quant_multi_asset.py (7) PASS; tests/e2e/verify_multi_asset.py PASS on real Binance data with identical analysis hashes on repeat runs (bars fingerprint), reconciled P&L, UI panels, zero JS errors, 320px. Results were negative in this sample and are reported as such.; Executable funding carry via POST /labs/funding-carry: long spot/short perpetual when annualized settled funding >= entry, exit below threshold or max hold, funding at settlements, basis marked, four-fill costs; margin/liquidation disclosed as not modeled. Real BTCUSDT 500x1h: 7 trades, funding +14.63, net -430.82 after costs. tests/test_quant_multi_asset.py (7) PASS; tests/e2e/verify_multi_asset.py PASS on real Binance data with identical analysis hashes on repeat runs (bars fingerprint), reconciled P&L, UI panels, zero JS errors, 320px. Results were negative in this sample and are reported as such.; Executable order-flow imbalance via POST /labs/orderflow-imbalance (kline taker delta z-score, next-open entry, fixed hold); book-imbalance variant stays blocked without historical depth; template link corrected to #orderflow. Real BTCUSDT 1000x15m: 43 trades, mean net -0.26%. tests/test_quant_multi_asset.py (7) PASS; tests/e2e/verify_multi_asset.py PASS on real Binance data with identical analysis hashes on repeat runs (bars fingerprint), reconciled P&L, UI panels, zero JS errors, 320px. Results were negative in this sample and are reported as such.; Executable relative-strength rotation via POST /labs/rotation mode=relative_strength (score minus benchmark, top-k, cash filter, next-open fills, costs, buy-and-hold comparison); panel in Relative Strength Lab; template links the engine. Real 1000x4h: -33.0% vs buy-and-hold -22.2%, 160 rebalances. tests/test_quant_multi_asset.py (7) PASS; tests/e2e/verify_multi_asset.py PASS on real Binance data with identical analysis hashes on repeat runs (bars fingerprint), reconciled P&L, UI panels, zero JS errors, 320px. Results were negative in this sample and are reported as such.; Pairs template linked to its executable engine (POST /labs/pairs: formation/evaluation split, both-leg simulation, capacity, legging scenario); verified earlier in verify_pairs_derivatives and recorded here. tests/test_quant_multi_asset.py (7) PASS; tests/e2e/verify_multi_asset.py PASS on real Binance data with identical analysis hashes on repeat runs (bars fingerprint), reconciled P&L, UI panels, zero JS errors, 320px. Results were negative in this sample and are reported as such.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| TPL.01 | EMA crossover hypothesis/rules/risks/failure scenarios | completed | complete | verified | 1 |
| TPL.02 | Multi-timeframe trend-following template | completed | complete | verified | 1 |
| TPL.03 | Momentum continuation template | completed | complete | verified | 1 |
| TPL.04 | Momentum acceleration template | completed | complete | verified | 1 |
| TPL.05 | Relative strength rotation template | completed | complete | verified | 2 |
| TPL.06 | Trend pullback template | completed | complete | verified | 1 |
| TPL.07 | Donchian breakout template | completed | complete | verified | 1 |
| TPL.08 | Volatility squeeze breakout template | completed | complete | verified | 1 |
| TPL.09 | Relative volume breakout template | completed | complete | verified | 1 |
| TPL.10 | Bollinger mean-reversion template | completed | complete | verified | 1 |
| TPL.11 | Statistical Z-score reversion template | completed | complete | verified | 1 |
| TPL.12 | VWAP reversion template | completed | complete | verified | 1 |
| TPL.13 | Cross-sectional momentum template | completed | complete | verified | 2 |
| TPL.14 | Pairs template with data/execution requirements | completed | complete | verified | 2 |
| TPL.15 | Funding/basis template with data/execution requirements | completed | complete | verified | 2 |
| TPL.16 | Order-flow imbalance template with data/execution requirements | completed | complete | verified | 2 |

### M17 — Backtesting Engine

Specification sections: 19. Evidence/source references: `app/quant/backtest_runner.py; tests/test_quant_backtest_runner.py; tests/e2e/verify_strategy_backtest.py`.

Current subtask evidence: app/quant/perp_backtest.py: single-symbol USD-M perpetual long or short from saved rules, leverage, historical funding settlements, conservative gap/intrabar liquidation forfeiting isolated margin, protective stops, pre-trade margin checks, next-open execution; immutable perp_backtests store, list/get endpoints and exact replay (matched); Backtest view panel. 6 simulation tests PASS; tests/e2e/verify_perp_backtest.py PASS on real ETHUSDT 720h short (API + UI + replay, 320px). Remaining: direction both (rule schema has no side-selecting entry) and portfolio/cross margin. 2026-12-20: direction both implemented: short_entry/short_exit rules (serialized only when present, so existing hashes are unchanged), per-position side in simulate_perp with conflict skip and next-open reversal exit; 4 simulator + schema tests PASS; tests/e2e/verify_perp_both.py PASS on real ETHUSDT 720h (45 trades, long and short, replay matched). 2026-12-20: single-symbol cross margin mode (whole wallet as collateral, full-wallet forfeiture on liquidation); 2 hand-computed tests PASS; real ETHUSDT cross run replay matched; isolated run hashes unchanged. Remaining: multi-asset cross-margin netting.; app/quant/vector_explore.py: float-array explorer (next-open entry/exit, fill-based stop/target brackets with stop_first ambiguity and gap fills, final-millisecond intrabar timestamps, time exit, cooldown from exit bar, fee+slippage+half-spread) labeled exploration-only; GET /api/quant/backtests/{run_hash}/parity. 5 unit tests PASS. tests/e2e/verify_vector_parity.py PASS on real 1000x1h data: BTCUSDT 163/163 campaigns (stop 1%, target 1.5%, cooldown 2) max net-return diff 3.5e-5 pp; ETHUSDT 135/135, 0.0013 pp. Unmodeled features (trailing, pyramiding, portfolio limits, capacity) are flagged in the report.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M17.01 | Saved single/multi-symbol spot portfolio, shared cash and dynamic sizing | completed | complete | verified | 4 |
| M17.02 | Market/limit/IOC/partial fills, fees/spread/slippage and exchange precision | completed | complete | verified | 3 |
| M17.03 | Next-open timing, gap stops, conservative bracket conflicts and trails | completed | complete | verified | 3 |
| M17.04 | Causal features/MTF, missing paths, open losing positions and independent audit | completed | complete | verified | 3 |
| M17.05 | Frozen datasets, immutable experiments and provider-free exact replay | completed | complete | verified | 3 |
| M17.06 | Historical scanner selection and survivorship-free membership — BLOCKER: Authoritative point-in-time membership/history is missing; current fixed-universe limitation is explicit. | blocked | pending | blocked | 4 |
| M17.07 | Short/both directions, perpetual funding/leverage/margin/liquidation | in-progress | partial | partial | 5 |
| M17.08 | Fast vectorized exploration versus detailed event-engine parity | completed | complete | verified | 3 |
| M17.09 | Continuous multi-version portfolios and finer-data execution validation | in-progress | partial | partial | 4 |

### M18 — Strategy Optimizer

Specification sections: 21. Evidence/source references: `app/quant/walk_forward.py; tests/test_quant_walk_forward.py; docs/STRATEGY_LAB_SPEC.md`.

Current subtask evidence: 7 generation tests; 8 API tests/13.298s; full regression 369 PASS/71.032s; main-port browser PASS: frozen BTC/ETH, grid/random, invalids, immutable versions, sealed final, sensitivity gaps, exact export/replay, retry/reload, 320px and stale-response guards. artifacts/strategy-optimizer/verification.json; docs/STRATEGY_LAB_OPTIMIZER.md; Bayesian core9 PASS/0.777s, optimizer API13 PASS/24.253s, integrated383 PASS/124.350s; isolated and main browser PASS. Immutable pre-execution proposals, causal score history, exact export/replay/reload, 320px and no browser errors. docs/STRATEGY_LAB_BAYESIAN.md; artifacts/strategy-optimizer/verification.json; Expanded fold API12 PASS/60.317s; full409 PASS/175.855s; real frozen BTC/ETH isolated browser PASS and main checkpoint PASS. Grid/Bayesian fold searches, strict prefixes, embargo, robust no-fallback selection, temporal heatmap, child drilldown, exact replay/export, reload, 320px and stale guards. Legacy optimizer main checkpoint also PASS. artifacts/parameter-walk-forward/main-verification.json; Grid/random/Bayesian search and parameter walk-forward (all optimizer methods in goal-objective.md section 21) with persistent append-only audit, API/UI, retry/busy guards and no automatic deployment (verified earlier); interrupted-worker recovery: startup reconcile_interrupted closes unresolved optimizer_started/trial jobs as failed with an explicit interruption message, unlocking the study (tests/test_quant_job_reconciliation.py PASS; real startup observed).; Local sensitivity, tested-neighborhood core and API/UI verified in M18.05a/b. Broader temporal stability and distant/diagonal parameter interactions remain unverified; no complete robustness claim.; Optimizer API18 PASS/39.239s; full397 PASS/138.251s; isolated full browser PASS and main persisted checkpoint PASS. Complete-neighbor gates, no isolated fallback, exact export/replay/reload, 320px and sealed final. docs/STRATEGY_LAB_STABILITY.md; artifacts/strategy-optimizer/main-verification.json; app/quant/bayesian_search.py; 9 tests PASS/0.777s: independent NumPy inverse/SciPy normal formulas, immutable prior evidence, extreme score normalization; grid/random generation 7 PASS/0.010s; app/quant/parameter_search.py; 7 targeted tests passed in 0.010s, tests/test_quant_parameter_search.py; app/quant/parameter_stability.py; tests/test_quant_parameter_stability.py: 9 PASS/0.003s; plateau beats spike, missing/failed/gated neighbors unavailable, numeric aliases/categorical/pair topology, multidimensional coverage, exact Decimal gates; tests/test_quant_parameter_walk_forward.py:12 PASS/60.317s; grid/random/Bayesian, reset observations, causal revision invariance, expanding embargo, failures, budgets, retries, races, tamper rejection and independent temporal arithmetic.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M18.01 | Fixed saved-cohort net-risk selection with auditable attempts/budgets | completed | complete | verified | 3 |
| M18.02 | Grid candidate execution, persistent jobs and optimizer API/UI | completed | complete | verified | 2 |
| M18.03 | Seeded random candidate execution and optimizer API/UI | completed | complete | verified | 1 |
| M18.04 | Bayesian optimizer sequential execution, audit replay and API/UI | completed | complete | verified | 2 |
| M18.05 | Complete parameter sensitivity/stability, including temporal and multidimensional interaction validation | in-progress | partial | partial | 2 |
| M18.06 | Complete optimizer API/UI/job recovery and no automatic deployment | completed | complete | verified | 4 |
| M18.02a | Typed full-grid generation with invalid/duplicate/contract evidence | completed | complete | verified | 1 |
| M18.03a | Seeded discrete random generation without replacement or full-grid allocation | completed | complete | verified | 1 |
| M18.04a | Bayesian GP expected-improvement proposals with declared bounded pool and independent formula verification | completed | complete | verified | 2 |
| M18.05a | Conservative local parameter-neighborhood scoring with complete evidence and independent Decimal assertions | completed | complete | verified | 1 |
| M18.05b | Predeclared local robust-region selection API/UI, complete coverage heatmap and exact replay | completed | complete | verified | 1 |
| M18.07 | Per-fold grid/random/Bayesian optimization with pre-forward committed selection and exact causal API replay | completed | complete | verified | 1 |
| M18.07a | Fold-search UI, temporal parameter evidence heatmaps, browser/main acceptance and integrated regression | completed | complete | verified | 2 |

### M19 — Strategy Validation

Specification sections: 21. Evidence/source references: `app/quant/validation_api.py; app/quant/walk_forward_api.py; tests/test_quant_chronological_validation.py; tests/test_quant_walk_forward.py`.

Current subtask evidence: All original failures retained; distinct ARCH-recipe correction met both predeclared1000experiments/case suites seeds20261222/20261223,n480,B999,L20/block20,40combined exactCP/Bonferroni checks,widths.053125/.051383<=.06,zero detected violations. Independent verifier32635 terminal0 checked14kseed/outcome rows,18kHolmdecisions,40bounds,42ARCH CI replays. Finite declared synthetic scope only, not universal market/profit calibration; production/API/UI pending. docs/studentized_mean_validation.json; All8 API cases included in full467 PASS/320.370s. Initial7 targeted PASS/13.414s plus positive synthetic daily10strategy/240day shared-ledger API/replay test PASS/60.451s. Coverage, failures/duplicates, adaptive unavailable, idempotency/cutoff replay, busy/final guards; no final fitting. app/quant/multiple_testing_api.py; Conditional DSR/CSCV independent formulas and complete study/optimizer coverage accepted. Full481 PASS/358.942s; real BTC/ETH isolated and main census + legacy checkpoints PASS. Adequacy, unknown trial count, missing/adaptive/posthoc combined-family and incompatible-context gates explicit. Original spec requires DSR/PBO where appropriate, not an automatic independent-trial estimator; unknown counts are unavailable. Broader statistical/prospective acceptance remains M19.08. docs/STRATEGY_LAB_MULTIPLE_TESTING.md; Conditional bootstrap/AR1 core12 PASS/0.596s; API8 PASS/17.406s with independently audited initial-cash/native-window reconciliation. Integrated429 PASS/189.960s; real frozen BTC/ETH browser and main checkpoint PASS: independent NumPy percentiles, responsive charts, all-path pagination, adequacy/unavailable states, exact export/replay, retry/reload/stale guards, final sealed. Max two-million path-bar synthetic benchmark1.957657s. Model calibration/significance remain separate pending M19.08. docs/STRATEGY_LAB_SCENARIOS.md; artifacts/strategy-scenarios/main-verification.json; Core6 PASS/0.003s; initial7 API PASS/13.789s; all8 API including engine guard in full481 PASS/358.942s. Isolated real BTC/ETH browser + main persisted checkpoint PASS:7 training executions/5 hypothesis-contexts/2 exact aliases/3contexts;2searches5planned slots incl duplicate/invalid;3later outcomes metadata-only; independent NumPy native Sharpe; exact exports/cutoff replay/reload/mobile320/stale scope/final lock. Legacy main checkpoint unchanged PASS. artifacts/experiment-coverage/main-verification.json; Current full467 PASS/320.370s. Real frozen BTC/ETH isolated + fullmain browser + persistedmain checkpoint PASS. Source baseline, unavailable70hour inference, exact UTF-8 export/replay/retry/reload, mobile320px, delayed-study disabled-selector guard, stale parent response and sealed selection. Separately labeled synthetic numeric DSR/PBO rendering with all70 splits paginated. artifacts/multiple-testing/{verification,main-verification}.json; Independent formulas/gates core12 initialPASS/0.584s; included full493 PASS/477.458s. After statistical calibration failure, result marks production_eligible=False/not_accepted_detected_violation; targeted12 rerun PASS/0.519s. Numeric correctness is distinct from calibration; no inferenceAPI/UI deployed. tests/test_quant_mean_inference.py; Initial11 PASS/0.800s and full504 PASS/476.798s; final scoped synthetic-validation metadata targeted11 PASS/0.856s. Direct ARCH9.0.0 CI +every statsmodels resample SE/pivot/tail, batch/hash, Decimal1e-400, full failure retention, family/work gates. Synthetic highwork benchmark1.475945s/4.54MiB traced. Exact40check certificate preserves production_eligible=False. No inferenceAPI/UI. docs/STRATEGY_LAB_STUDENTIZED_MEAN.md; Main real-browser PASS, 14.693 seconds, two verified folds plus no-eligible coverage; artifacts/strategy-walk-forward/verification.json; Original Normal/percentile method retains failed calibration. Separate ARCH-recipe bootstrap-t numerical11 PASS, full504 PASS/476.798s, finalscope metadata targeted11 PASS/0.856s. Both fresh1000-case synthetic suites met40combined exactCP checks and independent audit verified14krows/18kfamily decisions/42ARCH replays. Limited synthetic scope only; production-ineligible. Remaining predeclared protocol/source/API/replay/UI, broader calibration and prospective/full acceptance pending. docs/STRATEGY_LAB_STUDENTIZED_MEAN.md Pre-outcome optimizer/PWF protocol binding now implemented; focused6 PASS/14.903s. Evidence API, source aggregation, UI and broader acceptance remain pending. Immutable mean-evidence API9 PASS/72.532s including actual480daily/3candidate/999replicate persistence and exact replay. UI/browser/full integration pending. Integration checkpoint:full519 PASS/566.159s,new and legacy main browser checkpoints PASS; full goal still incomplete/paused.; Stress planning8 PASS/0.015s; original-baseline context4 PASS/0.001s; current full449 PASS/274.397s includes8 stress API cases. Real frozen BTC/ETH v2 browser and main checkpoint PASS: baseline finances reproduced, real adverse cost/slip/symbol/regime execution, independent receipt fees, prior-open baseline regime PnL reconciliation, invalid/unknown states, exact UTF-8 exports/replay, mobile/reload/stale guards. Scenario main regression also PASS. docs/STRATEGY_LAB_STRESS.md; artifacts/execution-stress/main-verification.json; Untouched prospective holdouts: app/quant/holdout.py (immutable registration with strategy hash, assumptions and lock at the next bar boundary; evaluation refused until min post-lock bars; same frozen engine over [lock,end]; append-only idempotent evaluations; content-change rejection) + Paper view panel. 2 unit tests incl. engine equality PASS; tests/e2e/verify_holdout.py PASS on real BTCUSDT 1m (early refusal, 2-bar evaluation, audit verified, 320px). Remaining: continuous walk-forward portfolios.; app/quant/scenario_analysis.py; tests/test_quant_scenario_analysis.py:12 PASS/0.596s. Independent NumPy quantiles/OLS, Decimal compounding/drawdown/log precision, circular order, seed isolation, adequacy/work bounds and numerical failure preservation.; app/quant/stress_testing.py; tests/test_quant_stress_testing.py:8 PASS/0.015s; independent Decimal costs, original regime conjunction/future exclusion, symbol capital/instrument isolation, caps and zero-cost duplicates.; tests/e2e/verify_mean_evidence.py98760 terminal0 passed_isolated,artifacts/mean-evidence/verification.json. Actual frozenBTC/ETH GUIoptimizer policy, unavailable shortsource, exact export/replay/retry/reload, missing legacy-policy guard, lockedholdout, pendingstudy and stalejob guards,mobile and zeroJSerrors. Separately labeled synthetic core-rendering fixture covers3available rows and all999resamples plus failedjob display. Screenshot visually inspected. Maincheckpoint/fullregression remainpending. Integration checkpoint:full519 PASS/566.159s,new and legacy main browser checkpoints PASS; full goal still incomplete/paused.; tests/test_quant_inference_protocol.py:6 PASS/14.903s. Bound certificate/environment/settings, tamper and work gates, exact legacy optimizer/PWF payload formats, accepted-event ordering, fold inheritance, conflicting retry409 and provider-free replay. Broader optimizer regressions pending; no evidence API/UI deployed. Affected regression2694 terminal1:47 executed/145.507s,46 PASS and one outdated legacy-schema expectation. Corrected that test to remove both optional fields from the historical schema; exact failed test rerun PASS/2.731s. No production behavior changed for that correction. Integration checkpoint:full519 PASS/566.159s,new and legacy main browser checkpoints PASS; full goal still incomplete/paused.; tests/test_quant_mean_evidence_api.py9 PASS/72.532s,34712 terminal0. Real saved strategy/execution/performance positive synthetic480daily/3candidate/999draws; no-provider exact replay, short/empty/adaptive/incomplete families, preserved failures, pre-outcome policy, idempotency/conflict, terminal failure, budget/global slots and selection locks. Whole-study census records new metadata; UI/browser/integrated regression pending. Integration checkpoint:full519 PASS/566.159s,new and legacy main browser checkpoints PASS; full goal still incomplete/paused.; tests/test_quant_multiple_testing.py:10 PASS/0.212s; independent NumPy/SciPy complete split matrix, moments, DSR formulas, ties, undefined folds, alignment and short history. app/quant/multiple_testing.py; docs/STRATEGY_LAB_MULTIPLE_TESTING.md

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M19.01 | Chronological splits, causal prefixes, embargo and accepted failures | completed | complete | verified | 3 |
| M19.02 | Immutable candidate lock, one-use historical final and prior-exposure labels | completed | complete | verified | 3 |
| M19.03 | Rolling/expanding cohort selection committed before later fold execution | completed | complete | verified | 3 |
| M19.04 | Untouched prospective holdout controls and continuous walk-forward portfolios | in-progress | partial | partial | 4 |
| M19.05 | Immutable Monte Carlo/block-bootstrap API/UI, exact replay and complete acceptance | completed | complete | verified | 2 |
| M19.06 | Frozen cost/slippage, original-baseline regime context, causal regime-entry and cross-symbol stress API/UI acceptance | completed | complete | verified | 2 |
| M19.07 | Multiple-testing controls, deflated Sharpe and PBO adequacy gates | completed | complete | verified | 0.5 |
| M19.07a | Independent DSR/CSCV mathematical core with alignment, missing-family and sample adequacy gates | completed | complete | verified | 1 |
| M19.07b | Immutable training optimizer-family audit/API/replay with complete attempt coverage and sealed-data guards | completed | complete | verified | 1 |
| M19.07c | Repeated-experiment browser workflow, exact export and replay, persisted reload, mobile, stale guards and source availability | completed | complete | verified | 1 |
| M19.07d | Whole-study training census, exact execution alias reconciliation, pooled/manual coverage and incompatible-context inference guards with API/UI acceptance | completed | complete | verified | 0.5 |
| M19.08 | Statistical validation/calibration and complete acceptance beyond descriptive studies | in-progress | partial | partial | 0.25 |
| M19.08a | Independently verified dependent native-mean HAC/block-bootstrap and Holm mathematical core with sample/family/numerical gates | completed | complete | verified | 1 |
| M19.08b | Reproducible synthetic sampling calibration, retained failure evidence and independent revised-method verification | completed | complete | verified | 0.5 |
| M19.08c | Independently verified bounded ARCH-recipe studentized bootstrap-t candidate with full resample/family/numerical audit | completed | complete | verified | 0.5 |
| M19.08d | Predeclare immutable inference settings before optimizer outcomes, propagate to chronological folds and preserve legacy request identities | completed | complete | verified | 0.25 |
| M19.08e | Immutable source-owned conditional mean evidence API with historical cutoff replay, no post hoc settings and sealed-holdout/concurrency gates | completed | complete | verified | 0.25 |
| M19.08f | Dashboard pre-outcome protocol declaration and conditional mean evidence inspection, sampling pagination/export/replay with isolated browser acceptance | completed | complete | verified | 0.25 |
| M19.09 | Walk-forward plan/ranking/no-eligible/export/reload/mobile/stale-response UI on main dashboard | completed | complete | verified | 2 |
| M19.05a | Conditional circular-block bootstrap and Gaussian AR(1) Monte Carlo core with independent financial/statistical checks | completed | complete | verified | 1 |
| M19.06a | Predeclared exact adverse-cost, confirmed-regime entry and isolated-symbol case planning with preserved invalid/duplicate evidence | completed | complete | verified | 1 |

### M20 — Risk Management

Specification sections: 22. Evidence/source references: `app/quant/portfolio_ledger.py; app/quant/risk_circuit.py; tests/test_quant_strategy_broker.py`.

Current subtask evidence: Circuit breakers: SpotLossCircuit + portfolio risk budget; emergency kill switch (app/quant/paper_trading.py kill_switch_events append-only): engage halts all active paper sessions terminally in one transaction, blocks ticks/new sessions (423); release requires exact acknowledgement; liquidation policy = freeze at last evidenced state, no fabricated forced-exit prices. 2 unit tests PASS; tests/e2e/verify_kill_switch.py PASS (UI engage, tick 423, bad ack rejected, release, 320px).; Implemented: app/quant/portfolio_risk.py (versioned PortfolioRiskPolicy; Decimal Pearson; causal correlation snapshots; transitive clusters; half-open turnover incl. pending buys; conservative projected-equity budgets; reducing sells always allowed). Ledger: immutable sim_risk_policies/sim_correlations (triggers), strategy-owned quantities (sim_owned), budget checks inside BEGIN IMMEDIATE at submit and post-fill recheck with rollback, ownership audit rebuilt from immutable fills. Runner/API: optional portfolio_risk + risk_history; correlation published per completed close; omitted policy removed from canonical dumps. Tests: test_quant_portfolio_risk 14 PASS, test_quant_portfolio_risk_ledger 12 PASS (6-instance concurrency, rollback, ownership, turnover, stale/conflicting evidence), test_quant_backtest_risk_budget 5 PASS (legacy shape, rejection reason, exact replay, future-bar invariance). Legacy run_hash and full result byte-identical vs HEAD a831425. Backtest UI policy editor (disabled by default) and evidence panel; browser presence check PASS. Not covered: forced liquidation/rebalancing (M20.06), margin (M20.05), enabled-policy browser run on a saved strategy.; Spot backtest/paper/holdout (one engine): risk_percent/volatility_target/atr_risk sizing, max_quote, gross exposure headroom, min_quote_volume, max_spread_bps entry limit (event broker), max data age, explicit capacity, central portfolio budget (M20.04). Perpetual engine v2: half-spread cost per side, max_spread_bps and min_quote_volume entry limits, leverage cap, minimum liquidation distance, stop-beyond-liquidation and available-margin checks. Perp unit tests 8 PASS incl. spread/liquidity rejections; verify_perp_backtest.py re-PASS on real ETHUSDT (spread now charged; replay matched).; app/quant/perp_margin.py: initial/maintenance margin, isolated liquidation price (exchange single-position formula; reference values 100*0.9/0.996 and 110/1.004), margin ratio == 1 at liquidation, funding sign, pre-trade checks for available margin+fee, leverage cap, minimum liquidation distance and stop-beyond-liquidation. 7 PASS; enforced in perpetual backtests (real 30x/4% stop entries rejected).

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M20.01 | Independent cash/base/gross/position/precision/freshness ledger gates | completed | complete | verified | 3 |
| M20.02 | Independent daily-loss/drawdown latches and pre-fill projected-cost checks | completed | complete | verified | 3 |
| M20.03 | Risk-per-trade/size/volatility/liquidity/spread restrictions across all paths | completed | complete | verified | 3 |
| M20.04 | Correlated exposure, turnover and full portfolio/strategy risk budgets | completed | complete | verified | 4 |
| M20.05 | Margin availability, leverage and liquidation-distance checks | completed | complete | verified | 4 |
| M20.06 | Circuit breakers, emergency kill switch and coherent liquidation policy | completed | complete | verified | 4 |
| M20.07 | Explicit live configuration and independent override/acceptance tests — BLOCKER: Blocked by project constraint: no real orders are authorized and live trading must stay disabled by default (goal-objective.md / PROGRESS.md). Requires explicit owner authorization, server-only credentials and venue eligibility before any implementation. GET /api/quant/live/status reports disabled with these prerequisites. | blocked | blocked | not run | 3 |

### M21 — Portfolio Manager

Specification sections: 23. Evidence/source references: `app/quant/portfolio_ledger.py; docs/STRATEGY_LAB_SPEC.md`.

Current subtask evidence: POST /api/quant/portfolio/allocate + #portfolio UI (selection, methods, allocation, risk contribution, correlation heatmaps, equity, export); real browser PASS incl. 320px. Remaining: multi-worker capital reconciliation for live/paper portfolios.; Portfolio Manager combines immutable backtests, each attributed to strategy_id/version/strategy_hash/timeframe/symbols, with per-strategy capital and asset sleeves. Remaining: continuous multi-version live/paper portfolios and shared-symbol netting. 2026-12-20: paper portfolios (app/quant/paper_portfolio.py) group 2-10 paper sessions running different strategy versions on separate capital sleeves; combined totals equal the exact sum of sleeves, per-strategy capital weight/contribution, shared-symbol net exposure (reporting only), tick-all with per-member outcomes; 2 tests PASS; Paper Trading UI panel. Remaining: shared-capital netting of orders across strategies.; Strategy-return correlation (estimation and holding), marginal and component risk contributions summing to sigma, weight and risk concentration (HHI, effective N); correlation matches numpy; heatmap UI with numeric labels. Browser PASS.; app/quant/portfolio_manager.py combine(..., exposures, fee_paths): portfolio gross exposure, utilization and leverage per point (sleeve exposure scaled by the same buy-and-hold factor as equity), exact holding-window fees by strategy and total (cumulative-fee change), fees as % of capital, drawdown series and max drawdown; Portfolio view metrics. Hand-computed unit test PASS (40% utilization at 80% invested x 50% exposure; exact fee sum). tests/e2e/verify_pairs_derivatives.py PASS on 3 real stored backtests: mean utilization 19.66%, max leverage 0.34x, holding fees 1512.79 on 100000.; app/quant/portfolio_manager.py equal/fixed/inverse-volatility/risk-budget (Spinu fixed point) long-only weights estimated on an earlier segment only; capital split once (allocated + cash == capital). Tests: equal risk contributions, custom budget 50%, diagonal ERC == inverse vol, holding-data invariance, exact sleeve scaling (9 PASS). Browser PASS on saved backtests.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M21.01 | Atomic shared capital and marked cash/equity/exposure/realized/unrealized PnL | completed | complete | verified | 3 |
| M21.02 | Multi-strategy version attribution and asset/strategy allocations | in-progress | partial | partial | 4 |
| M21.03 | Equal/fixed/inverse-volatility/risk-budget allocations | completed | complete | verified | 4 |
| M21.04 | Strategy-return correlation, concentration and marginal risk contribution | completed | complete | verified | 4 |
| M21.05 | Portfolio drawdown/utilization/leverage/aggregate transaction costs | completed | complete | verified | 3 |
| M21.06 | Independent manager API/UI and multi-worker capital reconciliation | in-progress | partial | partial | 4 |

### M22 — Paper Trading

Specification sections: 24. Evidence/source references: `app/paper.py; docs/STRATEGY_LAB_SPEC.md`.

Current subtask evidence: #paper UI (create/open/tick/auto-tick/stop, balances/positions/fills/decisions, live status); real-data browser PASS incl. 320px, zero JS errors; artifacts/paper-trading/verification.json. Remaining: formal paper-before-live prerequisite enforcement tied to a live adapter.; Latency: per-route API latency (p50/p95/max) and exchange round-trip/clock-skew probe (M26.01 evidence). Emergency: terminal per-session stop and global kill switch halting all sessions and blocking ticks (M20.06, verify_kill_switch.py PASS). Manual controls: manual tick, optional auto-tick, stop, acknowledged kill-switch release. Backtest-paper parity: identical run_hash/equity test PASS. Per-order manual approval applies to real orders and is part of the blocked live adapter (M23.05).; Partial/rejected fills and stale-data protection via the shared engine (existing). Server-side scheduler (app/quant/paper_trading.py run_due/scheduler, started in the app lifespan): opt-in per session, ticks after every new completed bar, exponential backoff 30 s..15 min honoring provider Retry-After, retryable 409/422/429/503 and ProviderError, schedule disabled on terminal/non-retryable errors, kill switch skips all; stop/kill disable schedules. 3 scheduler tests + boundary regression PASS. Fixed a false divergence: fills at exactly the previous tick end (next-open of the sample-end decision) were wrongly treated as prior evidence. tests/e2e/verify_paper_scheduler.py PASS on real BTCUSDT 1m (2 server ticks 60 s apart with the browser closed, none after stop, schedule disabled); verify_paper_trading.py and verify_kill_switch.py re-PASS.; Persistent sessions and append-only immutable ticks (SQLite triggers), idempotent per completed bar, signal/order/fill/position/balance evidence per tick with ledger audit and lifecycle reconciliation. Tests PASS; real BTCUSDT 1m session PASS (fill, audit verified).; app/quant/paper_trading.py: paper sessions bind an immutable strategy version (content hash rechecked every tick) and forward-replay through the identical execute_frozen engine used by backtests. Parity test: paper run_hash/equity == direct execute_frozen on the same window. Legacy app/paper.py retained. 2026-12-20: multi-symbol sessions use an even split of the 4000 symbol-bar panel with a fixed per-session warm-up (replay_budget); 6-symbol session test PASS.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M22.01 | Legacy paper retained; shared versioned strategy signal integration | completed | complete | verified | 3 |
| M22.02 | Persistent paper order/signal/position/balance lifecycle and idempotency | completed | complete | verified | 4 |
| M22.03 | Partial/rejected fills, reconnect/rate-limit/failure/stale protection | completed | complete | verified | 4 |
| M22.04 | Latency/emergency/manual controls and backtest-paper parity | completed | complete | verified | 4 |
| M22.05 | Paper prerequisite gate and complete API/UI/live consistency acceptance — BLOCKER: Remaining scope requires a live order adapter, which project constraints forbid (no real orders; live disabled by default). Backtest/paper portions are complete and verified. | blocked | blocked | partial | 3 |

### M23 — Live Trading

Specification sections: 24. Evidence/source references: `docs/STRATEGY_LAB_SPEC.md; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: GET /api/quant/live/status: live disabled by default and always disabled in this build (no exchange order adapter); environment request reported, prerequisites listed; test PASS. No real orders possible. Disabled-by-default status endpoint and prerequisites verified; this is the required end state under the no-real-orders constraint.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M23.01 | Disabled-by-default adapter and explicit paper/risk/approval prerequisites | completed | complete | verified | 4 |
| M23.02 | Secure server-only credentials, account/exchange/jurisdiction eligibility — BLOCKER: Blocked by project constraint: no real orders are authorized and live trading must stay disabled by default (goal-objective.md / PROGRESS.md). Requires explicit owner authorization, server-only credentials and venue eligibility before any implementation. GET /api/quant/live/status reports disabled with these prerequisites. | blocked | blocked | not run | 3 |
| M23.03 | Idempotent order/rejection/partial-fill and balance/position reconciliation — BLOCKER: Blocked by project constraint: no real orders are authorized and live trading must stay disabled by default (goal-objective.md / PROGRESS.md). Requires explicit owner authorization, server-only credentials and venue eligibility before any implementation. GET /api/quant/live/status reports disabled with these prerequisites. | blocked | blocked | not run | 5 |
| M23.04 | Reconnect/rate-limit/stale/latency/failure recovery and emergency stop — BLOCKER: Blocked by project constraint: no real orders are authorized and live trading must stay disabled by default (goal-objective.md / PROGRESS.md). Requires explicit owner authorization, server-only credentials and venue eligibility before any implementation. GET /api/quant/live/status reports disabled with these prerequisites. | blocked | blocked | not run | 5 |
| M23.05 | Manual approval, no automatic optimizer deployment and acceptance gates — BLOCKER: Blocked by project constraint: no real orders are authorized and live trading must stay disabled by default (goal-objective.md / PROGRESS.md). Requires explicit owner authorization, server-only credentials and venue eligibility before any implementation. GET /api/quant/live/status reports disabled with these prerequisites. | blocked | blocked | not run | 3 |

### M24 — Trade Journal

Specification sections: 25. Evidence/source references: `app/quant/backtest_runner.py; app/quant/strategy_preview.py; docs/STRATEGY_LAB_SPEC.md`.

Current subtask evidence: Append-only notes (DB triggers) with superseding edits, normalized tags and tag filtering, experiment-level and entry-level notes, side-by-side experiment comparison; #journal UI. tests/test_quant_journal.py 3 PASS; tests/e2e/verify_journal.py PASS incl. 320px; artifacts/trade-journal/verification.json.; Per fill: requested limit/cap and phase, executed price, quantity, fee, assumed spread/slippage, realized PnL, position after, exit reason; execution errors appear as rejected signals. Tests + browser PASS.; app/quant/journal.py entries: strategy/version from the immutable run, symbol, time, decision-time rule evidence, sizing and decision/rejection reasons for every fill and rejected signal (backtest and paper). Tests + browser PASS.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M24.01 | Strategy/version/symbol/time, entry/exit decisions, rules/features and risk evidence | completed | complete | verified | 3 |
| M24.02 | Requested/executed prices, sizes/brackets/fees/slippage/PnL/execution errors | completed | complete | verified | 3 |
| M24.03 | Regime/factors/funding and exposure-aware MFE/MAE across products | in-progress | partial | partial | 3 |
| M24.04 | Visual decision-time replay and linked research/trade evidence | in-progress | partial | partial | 3 |
| M24.05 | Notes/tags/experiment comparisons and independent journal API/UI | completed | complete | verified | 3 |

### M25 — Performance Analytics

Specification sections: 20. Evidence/source references: `app/quant/performance.py; tests/test_quant_performance.py; tests/e2e/verify_strategy_performance.py`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M25.01 | Independent equity/gross/net/realized/unrealized/fees accounting reconstruction | completed | complete | verified | 3 |
| M25.02 | Win rate/PF/expectancy/win-loss/payoff/streaks/holding/frequency populations | completed | complete | verified | 2 |
| M25.03 | Drawdown/depth/duration/recovery and sample-gated CAGR/Sharpe/Sortino/Calmar/tails | completed | complete | verified | 3 |
| M25.04 | Equity/drawdown/return/monthly/holding plots and benchmark comparisons | completed | complete | verified | 2 |
| M25.05 | Exposure/turnover/utilization and covered execution-cost attribution | completed | complete | verified | 2 |
| M25.06 | Symbol/timeframe/direction/retained-regime breakdowns and exact exports | completed | complete | verified | 2 |
| M25.07 | Exact finer/net campaign excursions and broader funding/product analytics | in-progress | partial | partial | 3 |
| M25.08 | Full comparative/portfolio/regime/benchmark-execution acceptance | in-progress | partial | partial | 3 |

### M26 — System Monitoring

Specification sections: 24,26. Evidence/source references: `app/quant/api.py; docs/STRATEGY_LAB_SPEC.md`.

Current subtask evidence: GET /api/quant/monitoring/health derives alerts (provider unavailable, rate-limit cooldown, paper diverged=critical, paper stale>3 bars, route 5xx, slots saturated, unknown provider health) and overall status; System view health panel with auto-refresh; tests/e2e/verify_monitoring.py PASS incl. 320px; real stale-paper alert observed. Remaining: external alert delivery (email/webhook) and production deployment checks. 2026-12-20: outbound alert delivery (app/quant/notify.py): Telegram and/or webhook from server-only environment, 30-minute key dedupe, append-only delivery log, background health watcher (critical/warning), paper fills, divergence and kill-switch alerts; 2 tests PASS with a fake transport; Monitoring UI panel with test send. Live delivery not exercised: no channel configured.; Interrupted-job reconciliation: validation_registry.reconcile_interrupted appends a failed terminal event (explicit interruption message, never re-run) for every unresolved trial/holdout/walk-forward/optimizer/parameter-walk-forward/scenario/stress/mean-evidence/multiple-testing job at app startup, unlocking the study; idempotent and append-only (tests/test_quant_job_reconciliation.py PASS; real startup observed: 0 orphans). Scanner runs reconcile lazily as interrupted; paper sessions are tick-idempotent. Remaining: durable multi-worker capacity supervision (single API process assumed).; Provider health: per-product request/failure/consecutive-failure/last-success tracking in BinancePublic; prolonged-failure (>=3 consecutive for 5 min) critical alert; request-weight usage vs published limits (80% warning); rate-limit cooldown alerts; stored-series internal gap counts; POST /api/quant/monitoring/probe with round trip and exchange clock skew +/- RTT/2 uncertainty; stream REST reconciliation on reconnect (existing). 5 monitoring unit tests PASS; tests/e2e/verify_monitoring.py PASS (UI probe on real spot+perpetual, provider table, 320px). Observed: local clock ~1.0 s behind exchange (+/-0.13 s), below the uncertainty-adjusted alert threshold.; app/quant/monitoring.py: per-route rolling latency p50/p95/max and 5xx counts via HTTP middleware (route templates, API only), research-slot backpressure, paper-session state. Unit tests 3 PASS; browser PASS.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| M26.01 | Live connection/data freshness/gaps/rate limits/provider failures | completed | complete | verified | 3 |
| M26.02 | Latency, worker/job state, backpressure and recovery observability | completed | complete | verified | 3 |
| M26.03 | Interrupted-job reconciliation and durable multi-worker capacity supervision | in-progress | partial | partial | 4 |
| M26.04 | Production alerting and complete monitoring API/UI acceptance | in-progress | partial | partial | 3 |

### UX — Dashboard UI/UX

Specification sections: 2,26. Evidence/source references: `app/static/quant.html; app/static/quant*.js; tests/e2e/`.

Current subtask evidence: All 26 modules of goal-objective.md section 2 have independent hash routes, navigation links, headings and views; added Risk Management (controls-in-force summary, kill-switch status, spot risk-per-trade sizing and perpetual margin/liquidation calculators via app/quant/risk_tools.py using engine formulas; 3 unit tests PASS) and Live Trading (disabled status and prerequisites). tests/e2e/verify_navigation.py PASS: 26/26 routes, one visible view each, calculators exercised (50x check blocked on leverage, liquidation distance and stop beyond liquidation), live DISABLED, zero JS errors, no 320px overflow on any module.; Canvas candlesticks with pointer/keyboard inspection, wheel and +/− zoom, PageUp/PageDown pan; overlays EMA 20/50/200, VWAP and Bollinger from shared causal features; multi-timeframe context panel (15m–1w completed bars) shading the lower-timeframe window. tests/e2e/verify_chart_interaction.py PASS on real BTCUSDT 1h/4h: zoom 181→145 bars, pan moved selection, 4h panel painted, zero JS errors, no 320px overflow; screenshot reviewed.; Factor visualizations: shaded factor-correlation matrix, decile return bar chart (unavailable labeled, never zero), matched-horizon rank-IC decay chart; parameter sensitivity: optimizer pair-sensitivity and stability heatmaps with exact-value tooltips; strategy-correlation heatmap in Portfolio Manager. verify_factor_lab.py PASS (real spot+perp, zero JS errors) and decay chart render check PASS.; Global header chip (app/static/quant-status.js) on every module: provider connection state from provider_stats (failing providers named, last response age), live alert counts by severity with top alerts in the tooltip, refresh every 60 s while visible, links to System Monitoring. Static audit: every analytics view has source/provenance, method and status containers (calculators and records excepted). tests/e2e/verify_navigation.py PASS: chip text agrees with /monitoring/health (1 stored critical paper replay alert shown), 26/26 modules, zero JS errors, 320px.; Market heatmap (overview: every requested symbol, blue/orange diverging shade relative to largest move, unavailable hatched, sorted, colour labelled descriptive), sortable/filterable scanner tables (aria-sort), correlation matrices (overview/pairs/factors/portfolio), equity and drawdown charts (performance/portfolio/validation), strategy comparison tables (performance), and a shared glossary (app/static/quant-glossary.js) attaching plain-language definitions to metric labels across all views including dynamically rendered ones. tests/e2e/verify_overview_categories.py PASS on a real 6-symbol scan: 6 tiles, ordering matches API, missing count matches, 15 defined terms with tooltips, zero JS errors, 320px; screenshot reviewed. Earlier view verifications (strategy-performance, pairs-derivatives, factor-lab, strategy-optimizer) cover the remaining charts.; app/static/quant-theme.css + quant-settings.js: dark (default, unchanged) and light themes following OS preference unless chosen, applied before first paint; collapsible lab navigation (aria-expanded, keyboard); comfortable/compact density; all persisted locally. tests/e2e/verify_display_prefs.py: automated WCAG text-contrast scan 0 failures across 510 elements x 2 themes x 4 views (fixed a pre-existing 4.47:1 primary button to 5.0:1), persistence across reload, keyboard toggle, 320px, zero JS errors.; tests/e2e/verify_accessibility.py audits all 26 modules in dark and light themes at 1280px and 320px (104 checks): every visible control labelled, every button/link named, no duplicate ids, WCAG AA text contrast computed against composited backgrounds, no horizontal overflow; plus a simulated 503 provider outage (visible error state, no exception) and a two-request race where the last request wins. Found and fixed light-theme critical/warning status contrast (2.39:1). PASS: 0 problems, zero JS errors. Earlier per-module e2e scripts cover module-specific error and race paths.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| UX.01 | Independent meaningful navigation for all 26 modules | completed | complete | verified | 3 |
| UX.02 | Dark/light theme, collapsible navigation and configurable layouts | completed | complete | verified | 3 |
| UX.03 | Interactive candles/overlays/multi-frame charts | completed | complete | verified | 3 |
| UX.04 | Heatmaps/scanner tables/correlation/equity/drawdown/comparisons/tooltips | completed | complete | verified | 3 |
| UX.05 | Factor visualizations and parameter sensitivity heatmaps | completed | complete | verified | 3 |
| UX.06 | Real-time alerts/connection state and source/timeframe/method/update provenance | completed | complete | verified | 3 |
| UX.07 | Responsive/accessibility/error/race acceptance across every module | completed | complete | verified | 4 |

### ARCH — Architecture and mandatory engineering

Specification sections: 1,27,30. Evidence/source references: `docs/STRATEGY_LAB_ARCHITECTURE.md; docs/STRATEGY_LAB_METHODS.md; docs/STRATEGY_LAB_EXECUTION_PLAN.md`.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| ARCH.01 | Inspect architecture/reuse existing functionality and document design/contracts | completed | complete | verified | 2 |
| ARCH.02 | Document formulas, assumptions, unavailable data and prioritized acceptance plan | completed | complete | verified | 2 |
| ARCH.03 | Shared modules/rules, Decimal money and exchange rounding | completed | complete | verified | 3 |
| ARCH.04 | Persistent asynchronous backtest/optimizer workers and suitable recovery/storage scaling | pending | pending | not run | 4 |
| ARCH.05 | Extensible products/providers and complete production/security architecture | in-progress | partial | partial | 4 |
| ARCH.06 | No fabricated metrics/profit guarantees; explicit demo/uncertainty provenance | in-progress | partial | partial | 2 |

### QA — Mandatory quality and final acceptance

Specification sections: 28,30. Evidence/source references: `tests/; docs/STRATEGY_LAB_ARCHITECTURE.md`.

Current subtask evidence: Backtest/paper share one engine; exact run_hash parity test PASS. Live consistency remains (no live adapter).; Independent reference cases: liquidation prices and margin ratio identity, funding direction, hand-calculated long/short perpetual PnL, liquidation forfeiture, funding totals; pairs hand-calculated trade, Holm/BH vs statsmodels, cointegration recovery on synthetic data.

| ID | Task/subtask | Status | Implemented | Tested | Effort |
| --- | --- | --- | --- | --- | ---: |
| QA.01 | Reference indicator math, warm-ups, causal prefixes/MTF and gap/repainting tests | completed | complete | verified | 3 |
| QA.02 | Spot sizing/commission/PnL/precision/brackets/partial/duplicate/capital invariants | completed | complete | verified | 3 |
| QA.03 | Barrier-controlled races, fail-closed interrupted runs and exact reproducibility | completed | complete | verified | 3 |
| QA.04 | API/provider/WebSocket failure and real browser/export/mobile/stale-response checks | completed | complete | verified | 3 |
| QA.05 | Historical selection and aggregation coverage across all required markets/frames | in-progress | partial | partial | 3 |
| QA.06 | Funding/margin/liquidation/pairs correctness and independent reference cases | completed | complete | verified | 4 |
| QA.07 | Shared backtest/paper/live signal/execution consistency — BLOCKER: Remaining scope requires a live order adapter, which project constraints forbid (no real orders; live disabled by default). Backtest/paper portions are complete and verified. | blocked | blocked | partial | 4 |
| QA.08 | Representative load/latency/resource/connection resilience acceptance | in-progress | partial | partial | 3 |
| QA.09 | All 26 module acceptance criteria and security/accessibility regression audit | pending | pending | not run | 5 |
| QA.10 | Final requirement-by-requirement completion proof; no mandatory gaps or failed gates | pending | pending | not run | 5 |

## Continuation checkpoint and operational details

The task matrix above is the current tracker. The detailed handoff below preserves implementation context; inspect current files/runtime before acting on any older snapshot.

# Strategy Lab progress and continuation checkpoint

Last synchronized with the verified walk-forward main-server delivery on **2026-12-18**. See root `PROGRESS.md` for the current timestamp, task states and estimates.

**The full goal is ACTIVE and INCOMPLETE.** Continue from the current working tree. Do not restart the project, replace the stack, discard local changes, or treat the latest increment as completion of the master objective. Update this file after meaningful implementation/verification and before a pause or handoff.

## Start here in another local Codex session

1. Open this same repository/worktree: `D:\Ross cameron`.
2. Read this file, [the full master specification](docs/STRATEGY_LAB_SPEC.md), [architecture and acceptance criteria](docs/STRATEGY_LAB_ARCHITECTURE.md), [execution plan](docs/STRATEGY_LAB_EXECUTION_PLAN.md), and [.agents/skills/trading-platform-expert/SKILL.md](.agents/skills/trading-platform-expert/SKILL.md).
3. Inspect `git status --short` and relevant source/tests. Files and current runtime are authoritative; checkpoints can become stale.
4. Continue automated optimization/statistical validation and every remaining task in the root tracker. The walk-forward increment is verified on main; do not restart or reimplement it. Preserve verified functionality.
5. Keep the original seven-phase/26-module objective intact. It is not complete. No actual exchange orders are authorized.

Suggested continuation prompt:

> Read PROGRESS.md and docs/STRATEGY_LAB_SPEC.md. Inspect the current worktree and task manifest, continue the next open implementation/acceptance task without restarting, verify actual behavior, update the tracker after every completed task, and continue toward every remaining master requirement.

The original attached goal also exists locally at `C:\Users\Asus\.codex\attachments\1acac13c-9b31-4679-9151-0bf6994f138e\goal-objective.md`; use the repository specification when that attachment is unavailable on another computer.

## User steering and pause/resume request

- User wants the entire platform finished, without losing progress or starting over after a token/context/usage limit.
- User requests a pause when the five-hour usage warning reaches **10% remaining**.
- **Account quota/warnings are not observable through the available tools.** Do not invent a remaining percentage or infer it from this goal's token count. If the user supplies that warning, pause the goal through its actual control, report the returned status, and stop work.
- User selected **4am IST on December 19, 2026** as the resume priority, even if that is less than a full five-hour break.
- Available goal controls cannot resume a paused goal or schedule that resume. This limitation was explained; the user needs to send `resume` at the chosen time. No resume automation was created (automation lookup found none, and no creation control is available).
- This request is conditional; the user has not supplied the 10% warning or requested an immediate pause at this checkpoint. Continue authorized work until an actual pause instruction/trigger is supplied.

## Repository and environment

| Item | Last observed state |
| --- | --- |
| Repository | `https://github.com/Vicky6804/Stock-scanner` |
| Workspace | `D:\Ross cameron` |
| Branch / HEAD | `main` / `c9948d071f19e6b9905434ed639c8372d27c6e11` |
| Working tree | Large set of modified/untracked Strategy Lab files. **Uncommitted and not pushed. Preserve them.** |
| Shell | Windows PowerShell |
| Python | `C:\Users\Asus\AppData\Local\Programs\Python\Python311\python.exe` |
| Frontend | Existing FastAPI/native ES modules/CSS/canvas/SVG; no React migration |
| Research persistence | `data/quant.sqlite3`; canonical candles, immutable strategies/backtests/validation records |
| Local QA artifacts | Ignored `artifacts/` directories; exports, screenshots, verification JSON |
| Current app | `http://127.0.0.1:8000/lab` |
| Main server last verified | PID **25596**, Python `-m uvicorn app.main:app --host 127.0.0.1 --port 8000`; HTTP 200 observed after browser acceptance |
| Current agent server handle | Exec session **97105**; handles are not portable. If the tool handle is absent, inspect actual PID/port/HTTP before treating the server as stopped. |
| Port 8010 | Isolated walk-forward server PID 17084 was stopped during verified main reload. |

**Runtime:** main has loaded and passed the current walk-forward API/UI. Final main browser verification passed with two selected later folds and an explicit zero-forward/no-eligible plan; no browser errors. No unnecessary reload is required for tracker/documentation edits.

Do not stop an arbitrary PID based only on this file. Inspect the actual process command line and listening port first. Do not restart a job merely because a tool observation times out; poll the same confirmed live handle or inspect authoritative process state.

Default sandbox shell setup has repeatedly failed with `helper_unknown_error: setup refresh had errors`. Authorized shell commands have worked using `sandbox_permissions: require_escalated` and a clear justification. `apply_patch` works within the workspace. Network access is restricted by the environment. Do not compose destructive Windows filesystem operations through mixed shells.

Playwright Python/Chromium and statsmodels are installed. Requirements contain `statsmodels>=0.14,<0.15`. Existing requests dependency and Starlette test-client deprecation warnings are not new failures. Tests intentionally log provider-down/offline exceptions in fault-injection cases; inspect the final unittest result.

## Full goal and important engineering rules

The goal is the professional **Strategy Lab** systematic trading research platform: market data/scanner/overview; all research labs; versioned strategy builder; realistic historical execution; analytics; factor research; optimization; chronological/statistical validation; independent risk; attributed portfolio and paper trading; advanced order flow/derivatives/pairs; optional disabled-by-default controlled live execution and monitoring.

All 26 modules and seven phases in the specification remain required. Implement incrementally with actual functionality and evidence; do not narrow the target to whatever currently passes.

- Understand existing architecture before edits and preserve legacy functionality.
- Use Decimal financial accounting, actual fill prices/fees and independently checked monetary examples.
- Causal features and completed higher-frame joins only. Missing data stays unavailable; never fabricate markets/history/liquidity.
- Price signals are not executions. Model next-open timing, spread, slippage, tick/lot/minimum constraints, shared capital, partial fills and explicit capacity.
- Every accepted experiment and failed attempt must be auditable. Idempotent retries must not spend capital or re-expose a final segment twice.
- Do not claim profitability, statistical independence, an untouched public historical holdout, exact intrabar chronology or full completion without corresponding evidence.
- No actual exchange orders have been authorized or submitted. Existing legacy paper services retain their original engine.
- Do not spawn sub-agents unless the user or applicable repository instructions explicitly authorize them. None are authorized here.
- Run checks appropriate to material changes. Avoid repeating broad tests without a new change/failure/reason.

## Implemented and previously verified foundations

These are working scoped implementations, **not proof that every requirement of each master module is complete**. Detailed history/evidence: [docs/STRATEGY_LAB_PROGRESS.md](docs/STRATEGY_LAB_PROGRESS.md).

| Area | Current implementation / source |
| --- | --- |
| Canonical data | `app/quant/market_data.py`, `api.py`, existing stream/scanner/overview modules: Decimal candles, UTC native intervals, separate spot/perpetual, SQLite revisions/quality/hash exports, REST/WebSocket collection, bounded scanner/scoped breadth/correlation overview |
| Shared causal research | `features.py`, `momentum.py`, `research_features.py`, `research_contract.py`, `event_study.py`, `labs_api.py`; next-contiguous-open labels, costs, horizon censoring, exact studies |
| Research labs | Momentum, Trend, Breakout, Volatility, Mean Reversion, Volume/Liquidity, Regime, Structure, Relative Strength views; specialized `mean_reversion.py`, `volume.py`, `regime.py`, `structure.py`, `cross_section.py` |
| Strategy definitions | `strategy_rules.py`: bounded typed nested ALL/ANY/NOT/references; temporal operators; immutable observation snapshots; three-valued unknown logic; causal as-of higher frames; strategy risk/sizing/execution definitions |
| Strategy registry/builder | `strategy_registry.py`, `strategy_preview.py`, `quant-builder.js`: append-only versions, parent-hash conflicts, clone/import/export, visual nested rules, actual saved-rule explanations and exact preview replay; currently four templates |
| Spot ledger | `portfolio_ledger.py`: atomic shared quote/base reservations, Decimal fills/fees/average cost/realized PnL, balanced immutable journal, precision/minimum/freshness/gross/position checks, durable fill/order idempotency and independent audit |
| Execution/broker | `execution_model.py`, `event_broker.py`: finite buy caps, next-open market IOC, strict limit trade-through/lifetime, known side capacities, partial fills, gap stops, conservative stop-first ambiguity, no impossible same-bar target, shared capacity, fail-closed interruption, exact group replay |
| Lifecycle/sizing | `position_lifecycle.py`, `position_sizing.py`: actual-fill trigger tranches, owned exit allocations, financial average-cost reconciliation, latched partial exits, daily/pyramiding/re-entry/cooldown/holding rules, fee-aware fixed/equity/risk/volatility sizing; broker callbacks and protection are integrated |
| Loss circuits | `risk_circuit.py`: independent observed-equity UTC daily-loss and run-drawdown latches; projected entry fees/mark impact checked before buy fills; reducing exits allowed |
| Historical portfolio runner | `backtest_runner.py`, `backtest_api.py`, `quant-backtest.js`: saved spot-long fixed-universe runs, actual rules/sizing/shared cash/protection/risk, immutable frozen experiments, provider-free exact replay, UI/export/history; order priority uses only decision-time IDs, not future dataset hashes |
| Performance analytics | `performance.py`, `performance_api.py`, `quant-performance.js`: independent per-fill cash/quantity/average-cost/PnL/fee/final-equity reconstruction, marked open positions, closed-campaign populations, drawdown episodes, sample-gated annual/tail statistics, benchmarks, monthly boundaries, exposure/turnover/cost attribution, conservative tranche excursions, scoped comparisons, charts/exports |
| Sealed chronological studies | `chronological_validation.py`, `validation_registry.py`, `validation_api.py`, `quant-validation.js`: fixed train/tuning/final split and embargo, private final data, causal prefixes, accepted successes/failures, immutable selection, one final evaluation, duplicate/concurrent/failure guards, declared/known prior exposure and UI/export/history |

Working views include `/lab#momentum`, `#trend`, `#mean-reversion`, `#breakout`, `#volatility`, `#volume`, `#regime`, `#structure`, `#relative`, `#builder`, `#backtest`, `#performance`, `#validation`, plus existing data/scanner/overview/liquidity/monitoring.

Important limitations already surfaced in the product/docs:

- Historical books/depth, true historical membership and account fee schedules are not reconstructed. Fixed capacities/current filters are explicit research assumptions.
- Historical executed portfolios currently support unlevered spot long, one immutable version per run. Derivatives research data does not imply a margin/funding/liquidation execution model.
- Current labels/analytics are descriptive; unknown warm-ups and short annualization/tail samples are not converted into attractive metrics.
- Entry/exit-bar high/low chronology can be ambiguous. Excursions are conservative gross observed bounds per actual entry fill, not exact net campaign MFE/MAE.
- Sealed historical segments are not certified unseen. Known prior evaluated overlap is audited with explicit bounded coverage.
- Segment simulations start flat with fresh cash. Returns are not silently concatenated into a continuous portfolio.
- Research workers are synchronous/bounded; interrupted accepted work remains unresolved, not automatically declared terminal or rerun. Full supervision/reconciliation remains open scope.

## Latest verified evidence

- Latest **full regression**: `python -m unittest discover -s tests` — **354 tests passed in 60.736 seconds**, including the current walk-forward backend/integration changes. The earlier sealed-validation milestone had 344 passing tests.
- Real browser backtest verification passed: actual BTC/ETH candles, shared cash, independent reconstruction, immutable export/history, provider-free replay, desktop/320px, stale-response invalidation. Script: `tests/e2e/verify_strategy_backtest.py`.
- Performance browser verification passed on real frozen execution: independent PnL/profit factor/drawdown, appropriate unavailable Sharpe, charts/distributions/monthly heatmap, comparisons, export, 320px and delayed-response guard. Script: `tests/e2e/verify_strategy_performance.py`.
- Chronological validation browser verification passed on main: real BTC/ETH hourly 30/20/20 partitions, earlier output contains no later candles/features, accepted train/tuning results, immutable candidate lock, one-use final reveal, explicit prior-exposure labels, exact exports, persisted reload, 320px and delayed-response guard. Script: `tests/e2e/verify_strategy_validation.py`.
- Last validation browser study: `study-verify-acaa72f4dc83`; strategy `validation-verify-289f1db36243`; final run `444ef0d2f61cf5345edef0446b29f31b105a45568dcf38ddb6c77ad412941a08`. Registration/train/tuning/final measured `0.710/1.599/1.329/1.267` seconds; no browser errors. Four known prior overlapping evaluations were labeled, **not** presented as a pristine holdout.
- Last whitespace check passed: `git diff --check`.

QA artifacts are ignored local evidence, not independent profitability validation. Monetary reference tests include a 9.90-unit actual open at 100 with 10 bps fee leaving cash 9,009.01/equity 9,999.01; a later 102 exit yielding 17.8002 net PnL; 98 stop final cash 9,978.2398; partial-stop/next-open retry final cash 10,007.592. Analytics independently test 110-to-88 as 20%/22-quote drawdown and exact denominator/annualization/tail conventions.

## Latest increment: candidate-cohort walk-forward research

### Current in-progress successor: automated discrete parameter search

`app/quant/parameter_search.py` now implements typed bounded full-grid/discrete-random generation, seeded sampling without replacement, protected pointers, full cross-field validation and recorded invalid/normalized-duplicate slots. **Seven pure tests passed in 0.010s.**

`app/quant/optimizer_api.py` now accepts audited search jobs within registered training data, creates immutable generated strategy versions, records every execution/failure, selects only using predeclared training gates, exposes marginal/pair sensitivity with missing coverage, and verifies completed results by stored-data replay without provider calls/new versions. **Eight API tests passed in 13.298s.**

`walk_forward.py` now shares `TrainingSelection` without changing existing window semantics. `validation_registry.py` tracks optimizer parents and includes them in cross-job busy guards; ordinary `opt_` IDs are reserved. Validation UI also blocks while optimizer parents run. `app/main.py` imports optimizer routes.

New independent view/source: `/lab#optimizer`, `app/static/quant-optimizer.js`, plus HTML/CSS/routing changes. **Full integrated regression: 369 tests PASS in 71.032s.** Browser 45112 found only a parameter-pair dropdown overflow; scoped CSS fixed it and DOM confirmed viewport/scroll320. Rerun 24711 then reached persisted reload but its test predicate dereferenced a not-yet-rendered tbody. The verifier now waits for a visible result with null-safe lookup and registers its own fresh study/budget for each run. Both old handles are terminal. Rerun the full verifier. Isolated server: **8010/PID19484/handle66811**. Main PID25596 still serves the prior verified build and lacks optimizer routes.

Next: run optimizer source/API/full checks as appropriate, start isolated 8010 only if no live listener exists, add/run real browser grid/random/replay/invalid/sensitivity/export/reload/mobile/stale-response verification, document scope, reload verified main, update the task manifest and regenerate `PROGRESS.md` after each completed task. Bayesian/continuous search and full statistical/robustness corrections remain unimplemented.

**Backend/full regression and isolated/main real-browser checks passed.** This increment does not complete the full goal. Continue the remaining task matrix rather than repeating delivered work.

New/current files:

- `app/quant/walk_forward.py`: `WALK_FORWARD_ENGINE='chronological-candidate-walk-forward/1'`, `WalkForwardPlan`, pure rolling/expanding windows and training-only ranking.
- `app/quant/walk_forward_api.py`: registered cohort/plan, audited subtrials, persisted selection before later-window execution, idempotent job states.
- `tests/test_quant_walk_forward.py`: **10 targeted tests passed in 29.366 seconds**; full regression **354 passed in 60.736 seconds**. Handle 11989 is terminal.
- `app/quant/chronological_validation.py`: extracted reusable `evaluate_window`; ordinary `evaluate_partition` wraps the same logic.
- `app/quant/validation_registry.py`: `walk_forward_jobs`, `research_is_running`; public study now includes parent jobs.
- `app/quant/validation_api.py`: new ordinary IDs starting `wf_` reserved for internal subtrials; active parent research blocks tuning/selection/reveal races (existing accepted retries still readable).
- `app/main.py`: walk-forward routes are loaded on the verified main server.
- `app/static/quant.html`, `quant.css`, **`quant-validation.js`**: walk-forward form/list/fold/ranking/export. An observed 543px dropdown overflow was fixed and verified at 320px. Isolated browser run 52034 passed in 6.452 seconds; **main browser run 27161 passed in 14.693 seconds**, including exact export/reload, identical retry, no-eligible coverage and stale-response checks. Both handles are terminal. Evidence: `artifacts/strategy-walk-forward/verification.json`.

Current design and invariants:

1. A job predeclares 1–10 immutable saved candidate versions, rolling/expanding mode, training/test lengths, 2–8 folds, embargo, objective and gates. Identical content repeated in a cohort is rejected.
2. All folds stay **inside the registered training partition**. Original tuning/final data are not evaluated. Causal historical feature context can precede the scoring window; later candles are truncated before feature preparation.
3. Rolling training has fixed length and advances by `test_bars`; expanding training retains the original start. Test starts at training end plus embargo. Following test windows do not overlap. Plan must fit; work is capped at 20,000 symbol-candles.
4. Default objective is net training return percentage minus `drawdown_penalty * max_drawdown_pct`; alternate is sample-gated training Sharpe. Training drawdown/campaign-count/min-score gates override rank. Unavailable Sharpe gets no fallback score. No eligible candidate yields no forward execution/result, not invented cash performance.
5. Ties use saved ID/version/content hash. `choose_training_candidate` accepts training summaries only. A `walkforward_selection` event is committed **before** that fold's selected test subtrial starts.
6. Each window uses actual shared runner/performance checks with fresh cash/flat state. No continuous portfolio or aggregate compounded return is claimed. Later training may use previously observed forward history once its timestamps are past.
7. Parent job and every accepted train/test subtrial, including failures, are journaled. Maximum 100 ordinary/subtrial attempts and 10 plans per study. Plan reserves worst-case remaining subtrial budget at acceptance. Parent active state blocks other development/locking even between child trials.
8. Same job request ID + same plan returns original running/terminal result; changed plan conflicts. Internal `wf_...` subtrial IDs are deterministic. Interrupted work is not silently resumed/recomputed.

Routes in source:

- `POST /api/quant/validation/studies/{study_id}/walk-forward`
- `GET /api/quant/validation/studies/{study_id}/walk-forward/{request_id}`
- Exact child evidence remains available through existing validation trial GET routes.

Targeted tests already observed PASS:

- Rolling/expanding and embargo bounds.
- Independently calculated training score, mandatory gates and deterministic ties.
- Unavailable risk ratios and failed trials do not get fallback scores.
- Actual candidate training/select/forward execution; final/tuning stay sealed; selection sequence precedes accepted test.
- All-ineligible cohorts skip forward execution explicitly.
- Altering forward prices does not change the earlier selection.
- Active job blocks candidate lock/competing development; identical retry returns running/result without another execution.

Immediate next actions:

1. Read the current root task matrix and choose the next mandatory open requirement; prioritize automated grid/random/Bayesian parameter generation, sensitivity/statistical validation and remaining templates/factor research according to dependencies.
2. Reuse the tested walk-forward cohort evaluator and append-only trial registry. Preserve the sealed final segment and record every accepted parameter experiment/failure; no automatic deployment.
3. Full regression is observed complete (354 PASS), and main browser acceptance is PASS. Repeat broad checks only after material changes/failures justify it.
4. Update `docs/strategy_lab_tasks.json`, evidence/handoff and run `python scripts/update_progress.py` after every completed task. `--check` verifies the generated tracker is current.
5. Preserve the main dashboard; verify PID/command/port before any future reload. Do not delete databases, research evidence or local uncommitted work.
6. Continue the complete master goal: fixed candidate-cohort selection is **not** automated parameter search, complete statistical validation or the whole platform.

## Major remaining requirements (not exhaustive; specification is authoritative)

- Finish/verify current walk-forward API/UI; continuous portfolio handling and appropriate rolling/expanding validation beyond independent windows.
- Automated grid/random/Bayesian optimization, complete all-trial experiment budgets, sensitivity/stability, chronological holdouts, prospective/unexposed final data controls.
- Bootstrap/Monte Carlo, cost/slippage/regime/cross-symbol stress, multiple-testing controls, deflated Sharpe and PBO with adequacy gates.
- Factor Research Lab: normalization, configurable models, redundancy, IC/deciles/decay/turnover/stability/ablation/net outcomes.
- Remaining built-in strategy templates (currently four), broader scanner/market-wide regime/overview and full multi-timeframe/cross-sectional module acceptance.
- Attributed multi-version portfolios/allocations, complete independent risk (correlation/turnover/etc.), versioned paper trading and journal/replay consistency.
- Historical-data-gated order flow, derivatives/funding/OI/basis/liquidations, margin/leverage/short/liquidation execution, pairs/cointegration and both-leg simulation.
- Persistent worker supervision, interrupted-job reconciliation, production monitoring and optional disabled-by-default controlled live adapter with paper prerequisite/manual approval/secure credentials/kill switch. Real orders still require explicit authorization.
- Complete UI/UX/module acceptance and requirement-by-requirement completion audit across the full original scope.

## Useful commands

Run from `D:\Ross cameron` in PowerShell:

```powershell
& 'C:\Users\Asus\AppData\Local\Programs\Python\Python311\python.exe' -m unittest discover -s tests
& 'C:\Users\Asus\AppData\Local\Programs\Python\Python311\python.exe' -m unittest discover -s tests -p test_quant_walk_forward.py -v
& 'C:\Users\Asus\AppData\Local\Programs\Python\Python311\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8010
& 'C:\Users\Asus\AppData\Local\Programs\Python\Python311\python.exe' tests/e2e/verify_strategy_validation.py --base-url http://127.0.0.1:8010
git status --short
git diff --check
```

Other browser scripts: `verify_strategy_builder.py`, `verify_strategy_backtest.py`, `verify_strategy_performance.py` under `tests/e2e/`. Their default base URL is 8010; main is 8000. Reuse existing evidence unless new changes justify rerunning the relevant flow. Synthetic/unit fixtures and QA-named real-data studies are not production strategies.

Do not delete `data/`, overwrite `.git`, reset the worktree, remove immutable research records, blindly pull/checkout over local work, or launch duplicate servers merely to resume. Another local Codex can continue from these files; transferring to another laptop additionally requires preserving/committing/pushing the actual source changes, and local ignored databases/artifacts are not automatically in GitHub.


## Latest optimizer acceptance checkpoint

Optimizer E2E passed first on isolated 8010 and then on reloaded main 8000. Main run handle69210 exited0; study optimizer-verify-dd93941b3ba6; grid19.378s; four planned/two verified/two invalid, random two verified, no browser errors. Exact replay/export, persisted reload, idempotency, sealed final, sparse sensitivity, 320px and delayed-response rejection passed. Artifact: artifacts/strategy-optimizer/verification.json. Main PID23308/port8000 (server handle84005); old PID25596 and isolated PID19484 stopped after identity checks. Earlier instructions describing main as the old walk-forward build are superseded. Full suite remains observed369 PASS/71.032s; subsequent changes are documentation and verifier synchronization.

Optimizer methods documented in docs/STRATEGY_LAB_OPTIMIZER.md and linked from README/methods. M18.02/.03 verified; sensitivity and complete optimizer remain partial. Next implement Bayesian search with predeclared budget, causal proposal history and immutable all-trial audit, then robust-region/statistical validation. Preserve prior work; do not restart the platform. Goal remains active/incomplete. Quota warning has not been supplied; conditional pause remains pending.


Bayesian core checkpoint: app/quant/bayesian_search.py implements fixed seeded finite pool, numeric/categorical RBF GP, expected improvement, explicit prior-observation hashes and rejection-budget accounting. Eight independent core tests PASS/0.774s, existing generation seven PASS/0.010s after extracting candidate_at_rank. No API/UI integration yet; M18.04a complete, M18.04 pending. Next integrate sequential proposals persisted before child execution and verify causal replay. Main PID23308 remains last verified grid/random build.


Bayesian integration now implemented: OptimizerRequest discriminated grid/random/Bayesian plans (legacy omitted method still grid); fixed policy/pool accepted first, optimizer_proposed events committed before child acceptance, only earlier eligible scores, failed/invalid/duplicate slots consumed. GET exposes full proposal chronology; public study strips it. Replay regenerates policies/proposals, verifies proposal-before-child-before-next-proposal ordering, authoritative trial summaries and exact execution. UI exposes warmup/pool settings and proposal evidence; browser verifier expanded. Core9 PASS/0.777s, API13 PASS/24.253s. Full regression handle67200 and browser76151 running against isolated8010/PID20844/handle80380. Main8000/PID23308 still grid/random Python build. Poll live handles; do not restart on observation timeout.


Bayesian acceptance: integrated383 tests PASS/124.350s (handle67200 terminal0). Isolated browser76151 terminal0 PASS on study optimizer-verify-1ede249e3d0a, four verified Bayesian executions with two adaptive EI proposals, exact export/replay/reload and no browser errors. Maximum-pool acquisition benchmark: 2048 ranks/31 prior synthetic scores/2017 comparisons in0.144655s; proposal calculation only. Main reloaded after identity checks: PID13472/port8000/handle18663; isolated20844 stopped. Main browser22760 running; poll before declaring main acceptance. Docs STRATEGY_LAB_BAYESIAN.md contain formulas and scope.


Main Bayesian acceptance COMPLETE: browser22760 exited0, study optimizer-verify-ba70140aa6ed; grid4 planned/2 verified/2 invalid, random2 verified, Bayesian4 verified including2 EI proposals; export/replay/reload/mobile/stale guards PASS, no browser errors. Full regression383 PASS/124.350s. Main PID13472/port8000/handle18663, isolated8010 stopped. M18.04 now verified; whole goal remains incomplete. Next mandatory priority: parameter stability and robust-region selection (M18.05), bootstrap/stress/multiple-testing validation, optimizer worker recovery and remaining full master scope. Existing work is uncommitted; preserve it.


Local parameter-stability core implemented: app/quant/parameter_stability.py, RobustRegionPolicy, numeric-adjacent/categorical-all-alternative neighborhoods, complete eligible neighbor evidence, exact Decimal worst/range/mean, no interpolation, deterministic stable-region ranking. Nine tests PASS/0.003s, including plateau vs spike, gaps/failures/gates, aliases, pair/category/multidimensional geometry and independent Decimal arithmetic. M18.05a verified; full M18.05 remains partial. NEXT: integrate optional predeclared robust policy into OptimizerRequest/accepted job and result/replay/UI; preserve legacy request hashes when policy absent. Prefer eligible robust regions over isolated score when requested, and return no selection if coverage/gates fail. Temporal/cross-regime stability still separate unmet requirement. Main PID13472 still verified Bayesian build; this new pure module is not yet used by the dashboard.


Stability integration implemented: optional robust_region accepted before execution with STABILITY_ENGINE, absent policy preserves legacy request hashes. Complete local coverage/range/worst gates replace selected pointwise winner, never fallback; Bayesian proposals still use causal individual scores. Replay checks authoritative child outcomes and recomputes stability. UI includes settings, coverage table and eligible-neighborhood heatmap. API18 PASS/39.239s; core9 PASS/0.003s. Full regression66003 and expanded browser53847 running against isolated8010/PID2580/handle8465. Main13472/8000 is still verified Bayesian Python build. Poll live checks before updating verification claims. Methods: docs/STRATEGY_LAB_STABILITY.md. Temporal/cross-regime/cross-symbol stability remains pending.


LOCAL STABILITY ACCEPTANCE VERIFIED: full regression397 PASS/138.251s (66003 terminal0); isolated browser53847 terminal0 PASS on optimizer-verify-27159a004ba3, including complete3-point neighborhood selecting center2, sparse2-point no fallback, heatmap holes, exact export/replay/reload, 320px and no errors. Main reloaded after checking process identities: PID10588/8000/handle94259; old13472 and isolated2580 stopped. Main checkpoint12089 exited0 PASS, exact grid/Bayesian/stability persisted audits, three-candidate stored replay, exact export, correct panels, 320px and finalsealed. Evidence artifacts/strategy-optimizer/main-verification.json. M18.05b verified, M18.05 remains partial for broader temporal/interactions. Whole goal active/incomplete; no quota warning supplied. Next priorities: chronological parameter stability, adaptive parameter search within walk-forward folds, bootstrap/MonteCarlo and stress/multiple-testing controls, worker recovery, then remaining master scope. No source changes committed or pushed.


Per-fold parameter optimization backend VERIFIED: new app/quant/parameter_walk_forward_api.py, POST/GET/replay /validation/studies/{study}/parameter-walk-forward. Predeclared rolling/expanding windows and budgets; each fold starts an ordinary grid/random/Bayesian optimizer child on its strict earlier prefix, resets surrogate observations, commits selection before later test, honors robust no-fallback gates. Parent busy guards cover all research. Append-only child and forward events and provider-free exact causal replay. Descriptive per-configuration temporal coverage/ranges and parameter switches are computed after decisions; no continuous portfolio claim. Seven API tests PASS/42.696s. Shared optimizer_input/hash helpers extracted with legacy semantics preserved; WalkForwardWindows extracted. Targeted old/full regressions and UI still pending. Main PID10588/8000/handle94259 still previous verified local-stability build. M18.07/07a refine the already mandatory adaptive walk-forward requirement; total planning weights increased by3 for this previously underrepresented requirement, not a new goal. Next implement integrated optimizer UI controls/history/fold tables and run browser/main/full acceptance.


## USER PAUSE CHECKPOINT

Goal explicitly PAUSED by user; stop implementation and resume only when authorized. Current uncommitted work preserved. Per-fold backend initial7 tests PASS/42.696s; existing saved-cohort10 PASS/20.912s (44764 terminal0). Subsequently added random/expanding/embargo, budget, forward-failure, parent-retry and pure temporal diagnostics tests: NOT RUN. UI implemented in app/static/quant-optimizer-folds.js plus quant-optimizer.js/quant.html/validation busy guards: NOT browser-verified. New parent API module imported by main; mainPID10588 still serves prior verified local-stability Python build while static sources are newer. Isolated PID18772/8010/handle66073 was started but no browser verifier or broad suite launched; stopped for pause. Last full regression remains397 PASS/138.251s BEFORE these fold changes.

Resume next: inspect worktree/runtime, run expanded test_quant_parameter_walk_forward.py and existing optimizer targeted tests; fix observed failures, run full integrated regression. Create/run real frozen BTC/ETH browser verification for grid/Bayesian fold searches, no-eligible path, committed selections, strict prefixes, temporal heatmap, child drilldown, exact export/replay, reload, 320px and stale-response guards. Main requires controlled reload only after isolated acceptance; preserve data and old audits. No tests currently known running. Keep full master goal incomplete, do not restart the implementation.


User explicitly resumed the goal; ACTIVE again. Continue existing implementation from the pause checkpoint. Expanded fold-search tests handle85444 running; existing optimizer regression started. No restart or reset of source/data.


Resumed verification: expanded fold API12 PASS/60.317s (85444 terminal0), existing optimizer18 PASS/46.601s (29307 terminal0); existing saved-cohort10 PASS/20.912s already observed. New browser tests/e2e/verify_parameter_walk_forward.py running handle40270; full regression91651 running. Isolated8010/PID22344/handle41585 live, main10588/8000 previous build unchanged. Fold methods documented in docs/STRATEGY_LAB_PARAMETER_WALK_FORWARD.md. Poll exact handles before any retries or main reload; no full/browser PASS claim yet.


Per-fold isolated browser40270 exited0 PASS: parameter-wf-qa-fd4fe95fc04d, grid2 verified later folds, Bayesian2 verified later folds with reset observations, grid selection uses required stable neighborhood, skipped-region no forward fallback, embargo/rolling/expanding, strict BTC/ETH prefixes, exact export/replay, immutable retry, child drilldown, reload, 320px and stale-response guard. No browser errors. Artifacts/parameter-walk-forward/verification.json and desktop/mobile screenshots observed; mobile visually inspected. Full regression91651 still running; do not infer completion from polling timeouts. UI temporal summary labels clarified to eligible-score summaries; method docs disclose missing/gated coverage. Main10588 has not been reloaded.


Full regression409 PASS/175.855s (91651 terminal0). Main reloaded after PID identity checks: PID14752/8000/handle3508; old10588 and isolated22344 stopped. First main verifier exited1 on title-case inner_text assertion; actual DOM independently inspected: text_content correct, inner_text uppercased by CSS. Fixed verifier to inspect semantic thead text_content; main rerun88534 running. Existing optimizer checkpoint also started to cover shared UI regressions. No main fold PASS yet. Do not restart live jobs on polling timeout.


## Verified per-fold optimization checkpoint

Goal ACTIVE/INCOMPLETE. Main88534 exited0 PASS after semantic label assertion fix; previous failure was verifier CSS case sensitivity only, no product failure. Exact persisted grid/Bayesian parent audits, eligible-score coverage labels, exact export, two training searches plus two later folds replayed, Bayesian child proposal drilldown, 320px and sealed final all passed. Legacy optimizer checkpoint88870 exited0 PASS for existing grid/Bayesian/local-stability audits, replay/export and mobile layout. Full regression409 PASS/175.855s; targeted fold12 PASS/60.317s, optimizer18 PASS/46.601s. M18.07 and M18.07a verified; broader M18.05 remains partial. Main PID14752/port8000/handle3508; isolated stopped. No verification jobs remain running. Sources, tests and docs uncommitted; no push performed.

Next mandatory priority: M19.05 Monte Carlo and time-series block-bootstrap with explicit sample adequacy, reproducible seeds, independently verified formulas and clear conditional-scenario interpretation; use immutable development/training results and preserve final sealing. Then cost/slippage/regime/cross-symbol stress, multiple-testing/DSR/PBO adequacy, broader interaction stability, prospective/continuous portfolios and worker recovery, plus remaining master modules/templates/data/risk/execution. Do not call descriptive resampling a validated future probability or shrink the full goal. Keep updating PROGRESS.md after completed subtasks and inspect runtime before any reload. No quota warning has been supplied since explicit user resume; do not pause based only on wall-clock estimates.


Scenario mathematical core VERIFIED: app/quant/scenario_analysis.py, explicit ScenarioPlan, exact Decimal input/log ratios, circular fixed blocks, OLS Gaussian AR(1), sample/tail/block/horizon gates, seeded method-isolated paths, central scenario bands, normalized equity fan, all-path hashes/audit and numerical-unavailable preservation. Twelve tests PASS/0.596s against independent NumPy quantiles/OLS and Decimal worked financial values. No provider/order calls; frequencies are conditional model descriptions, not future profit probabilities. Primary method references inspected: arch CircularBlockBootstrap docs and NIST univariate AR/OLS handbook. M19.05a verified; M19.05 remaining API/UI not implemented. Main14752/8000 still verified per-fold build. Next accept immutable training trial sources, record every scenario attempt/budget, preserve sealed final, exact replay and UI acceptance.


Scenario API/UI implementation checkpoint: app/quant/scenario_api.py, scenario_started/finished append-only events, public summaries and cross-research busy guards. Training roles only, completed/immutable source, no tuning/later/final fitting, locked-final prohibition, ten-experiment and two-million path-bar budgets, exact scenario-only replay. API initial run72406 failed one assertion exposing a genuine omitted initial-cash baseline (69 vs70 returns); corrected source construction to include window-open cash and independently reconcile curve/return to performance. API rerun19544:8 PASS/17.406s; added full native-window coverage check afterward (included in current full suite). UI /lab#scenarios implemented in quant-scenarios.js and responsive SVG chart helper, route/nav, conditional-method coverage, paginated complete audit, export/replay/reload guards. Core12 PASS/0.596s. Browser72959 and full5086 currently running against isolated4692/8010/handle8516; main14752 still previous verified fold build. Methods docs STRATEGY_LAB_SCENARIOS.md include source/formulas/gates and primary references. Poll live handles, no browser/full/main PASS yet.


Scenario isolated browser72959 exited0 PASS on scenario-qa-2fae0f0ec689. Both methods available, 400 paths each, request0.267s, independent NumPy percentiles, audited initial-cash70-return source, fan/histogram/pagination, conditional-frequency wording, export/replay, immutable retry, unavailable adequacy clearing plots, reload, responsive320px and stale-response rejection passed. Mobile screenshot visually inspected: chart axes readable after responsive redraw. Final sealed; no browser errors. Full5086 still running; main14752 not reloaded. Main checkpoint script tests/e2e/verify_scenario_checkpoint.py created, not yet run.


## Verified conditional-scenario checkpoint

Goal ACTIVE/INCOMPLETE. M19.05 and M19.05a verified for conditional circular-block bootstrap and Gaussian AR(1), immutable training-only API/UI and exact scenario replay; broader statistical calibration/significance remain pending separately. Full429 tests PASS/189.960s (5086 terminal0), scenario core12 PASS/0.596s and API8 PASS/17.406s. Isolated browser72959 PASS: both methods400 paths, actual BTC/ETH equity, audited baseline, independent NumPy percentiles, responsive fan/histograms, all-path pagination, unavailable gates, export/replay/retry/reload/stale guards, no errors/final exposure. Main scenario checkpoint exited0 PASS; persisted exact audit, both charts/replay/export, responsive320px and unavailable state clears old plots. Existing fold checkpoint75048 and optimizer52031 both exited0 PASS. Max admitted synthetic two-million path-bar benchmark1.957657s; no market/profit claim.

Main PID29284/port8000/handle29354, old14752 and isolated4692 stopped after identity checks. No test jobs remain running. /lab#scenarios available; source and docs remain uncommitted/unpushed. References and formulas: docs/STRATEGY_LAB_SCENARIOS.md; primary arch circular-block and NIST AR/OLS references linked there. First API baseline omission was corrected before real acceptance; source now matches audited performance curve/return and full native window exactly.

NEXT mandatory work: M19.06 actual re-execution under cost/slippage stress, chronological regime and cross-symbol diagnostics with frozen provenance, accepted all-attempt budgets and no hidden favorable exclusions. Then M19.07 multiple-testing/deflated Sharpe/PBO adequacy; M19.08 calibration beyond descriptive scenarios; continuous portfolios/prospective holdouts, interaction stability, factor research, worker recovery and every remaining master module/template/risk/data/execution requirement. Do not present conditional scenario frequencies as future profit probabilities, conflate scenario replay with source execution replay, or mark the whole goal complete. Preserve current worktree/data; continue rather than restarting. No quota warning has been supplied since user resume.


Stress planning core VERIFIED: app/quant/stress_testing.py. Predeclared baseline, separate fee/slippage/all-cost cases, all fixed-universe isolated-symbol cases and every confirmed regime state; exact Decimal adverse multipliers/additions, execution caps, immutable source copies, invalid/financial duplicate slots preserved, planned20000 symbol-candle budget. Regime cases add a causal per-symbol entry conjunction; do not slice retrospective episodes or force exits on state changes. Unknown regime coverage explicit; isolated symbols retain full starting capital and are not additive attribution or unseen symbols. Eight tests PASS/0.015s. M19.06a verified, M19.06 re-execution API/UI pending. Main29284/8000 still verified scenarios/fold build. Next: immutable training source, baseline financial reproduction, actual shared-ledger child trials and all-case replay/plots/UI.


Stress execution API implemented in app/quant/stress_api.py: immutable training source, baseline reproduction against every portfolio/equity/decision/fill/position/risk/audit field and independent performance, predeclared fee/slip/spread/cross-symbol/causal regime cases, global immutable versions, stress_train children, all failed/invalid/duplicate/inactive coverage retained. Baseline failure stops later comparisons. Readonly exact re-execution replay, study busy guards and str_ internal trial reservation added. Targeted test_quant_stress_api.py running handle71863; no full/API success claimed yet. UI pending. Main29284 remains verified previous build; no new server launched.


Stress targeted verification: first API71863 had6 PASS and one test schema error (fill fields live under receipt, not event root); corrected independent fee formula to receipt.quantity*receipt.price*declared rate, focused6093 PASS/12.213s. Expanded full targeted87012:8 PASS/73.086s, including explicit unavailable500-bar volatility warmup on70-bar source. UI /lab#stress implemented: actual-case matrix, baseline comparability, interactive real equity overlay, invalid/duplicate/missing-regime state, selected full financial audit export, parent export/replay, stale-detail generation guards and existing-module busy controls. Shared chart helper only gains drawEquityComparison; old scenario functions unchanged. Browser63539 and full15802 running. Isolated28340/8010/handle56595, main29284/8000 previous verified build. No browser/full stress PASS claimed yet.


Stress v1 intermediate verification: browser63539 failed export comparison because Windows read_text default decoded UTF-8 using cp1252. Independent comparison with explicit UTF-8 proved export exactly equals immutable server job. Fixed verifier read_text encodings; rerun89255 exited0 PASS, real BTC/ETH9 planned/8 verified/1 invalid, case-audit export, independent fees, replay, missing regimes, mobile, stale detail/parent and sealed final. Full15802 terminal0:445 PASS/281.568s.

Before main release, adding scientific scope completion: entry-gated regime cases are counterfactual strategies, so original unchanged portfolio regime-context diagnostics are now separate. app/quant/regime_stress.py assigns each native return using reference-symbol confirmed state at bar OPEN, keeps unknown/unobserved states explicit, preserves full-path drawdown and reconciles grouped exact PnL. First sorted registered symbol is predeclared reference; not a global or causal market label. Pure4 tests PASS/0.001s, including independent100?110?99?108 PnL/drawdown and future-confirmation invariance. STRESS_ENGINE bumped to /2; oldv1 audits immutable, oldv1 replay rejected. API/report/UI include baseline_regime; v2 tests and fresh browser/full still pending. Target41615 running; one context assertion initially landed in wrong zero-cost test, corrected on disk, so collect then rerun affected cases/full. Isolated reloaded only after v1 checks terminal and PID identity verified: PID22344/8010/handle96993, old28340 stopped. Main29284/8000/29354 still verified scenarios/fold build.


Stress v2 current checks: browser2622 and full45955 running, new isolated22344/8010/96993 live. Target41615 terminal1:7 tests PASS and zero-cost test had the wrongly placed unknown-context assertion; moved to proper unavailable-regime test before the fresh full suite. No underlying financial failure observed. New main tests must use fresh v2 exported artifacts, not older v1 reports; v1 replay is intentionally rejected by engine version. Methods STRATEGY_LAB_STRESS.md now document original baseline prior-open regime context versus counterfactual entry-gated cases, cost dynamics, isolated capital, limits and exact replay. Main29284/8000/29354 unchanged until current acceptance passes.


Stress-v2 isolated browser2622 terminal0 PASS: stress-qa-8b9de55e621c, job stress-9b7f80ea-2b60-4c6b-91fd-c1f0c6737c22,9 planned/8 verified/1 invalid, request37.543s. Added original-baseline prior-open context/reconciliation assertion, all other fee/symbol/regime/financial export/replay/mobile/stale checks passed. Mobile screenshot visually inspected: separate unchanged-baseline context panel shows18 known/52 unknown periods, actual source PnL reconciled with residual0; unknown/unobserved states not replaced by neutral0. Full45955 still running, no current full/main PASS yet. Main verifier tests/e2e/verify_execution_stress_checkpoint.py created, NOT RUN. Main29284/8000/29354 unchanged, isolated22344/8010/96993 live. Poll full before main reload.


## Verified execution-stress checkpoint

Goal ACTIVE/INCOMPLETE. M19.06 and M19.06a verified for current spot-long frozen execution contract. Current full449 PASS/274.397s (45955 terminal0), including corrected eight stress API tests and four independent baseline-regime tests. V2 real browser2622 PASS:9 planned/8 executed/1 invalid, independent receipt-fee sum, source financial reproduction, original unchanged portfolio regime context at bar OPEN, PnL reconciliation, counterfactual per-symbol entry gates, full-capital isolated symbols, unknown history, exports, exact shared-ledger replay, UTF-8, mobile/reload/stale-detail/parent guards. Main6131 exited0 PASS for persisted v2 audit, eight financial replays, original regime reconciliation and explicit missing history; scenario checkpoint also exited0 PASS. Main PID24628/port8000/handle27322; prior29284 and isolated22344 stopped after identity checks. No verification jobs remain running. /lab#stress available. Source/docs remain uncommitted/unpushed.

Important scope: baseline context uses the first sorted registered symbol as a declared reference, not a global market label or causal PnL attribution. Original marked PnL groups reconcile; counterfactual entry-gated strategies are explicitly separate. Unknown/unobserved states are retained, not neutral0. Independent native returns are not assumed; no noncontiguous compounding, unseen-symbol claim, significance or deployment follows. Source scenario replay remains calculation-only, while stress replay actually reruns execution. Stress engine2 rejects legacyv1 replay instead of silently changing meaning.

NEXT: M19.07 recorded-experiment multiple-testing controls, deflated Sharpe and probability of backtest overfitting with strict chronological/sample/trial adequacy and independently verified formulas; do not manufacture inferential metrics from short QA histories. Then M19.08 calibration beyond descriptive studies, prospective/continuous portfolios, interaction stability, factor research, worker recovery and all remaining master modules/templates/data/risk/execution requirements. Keep goal active, preserve source/data and update PROGRESS.md per completed subtask. No quota warning has been supplied since user resume; do not pause on elapsed-time guesses.

## Progress-tracking continuity checkpoint

The user's ongoing tracking requirements are enforced by the root PROGRESS.md renderer: all 26 modules and five cross-cutting workstreams remain in scope, implementation and verification are separate, and completion is rejected while any mandatory task remains open. Latest read-only tracker validation passed: 216 tasks, 86 completed, 63 in progress, 62 pending, five blocked; estimated 47.5%, 293 weighted effort points remain. Previously recorded 449-test regression evidence is retained; no new application regression run is claimed by this documentation checkpoint.

Resume the existing implementation at M19.07 (repeated-experiment controls/DSR/PBO). Definition/source research was started but no M19.07 implementation or verification has been completed. Verify primary mathematical sources, recorded trial coverage and sample adequacy before coding; short existing histories must produce explicit unavailable inference. Preserve all uncommitted source changes and research data. Runtime identifiers in earlier entries are historical checkpoints: inspect live processes before managing them. After every completed task update docs/strategy_lab_tasks.json, append material handoff details, regenerate PROGRESS.md and run --check. The full goal remains ACTIVE and INCOMPLETE.


## Repeated-experiment core checkpoint

M19.07a complete: app/quant/multiple_testing.py adds conditional DSR and exhaustive CSCV/PBO, exact aligned positive net equity, sample/time/coverage gates and no implicit independent-trial estimate. Primary author PDFs inspected; formulas independently tested against NumPy/SciPy for all70 splits. Ten targeted tests PASS/0.212s. Uses centered Decimal block sufficient statistics, bounded2-100 candidates/2000returns/8-12blocks. Failed splits retained, any undefined split makes aggregate unavailable, median ties explicit, no discarded tail. Core family completeness defaults false. DSR sampling/independence assumptions remain conditional; no serial correction or profit calibration claim. Parent M19.07 remains partial; next implement immutable training-family coverage/API/replay/UI with all optimizer attempts/failures/adaptive scope explicit, then acceptance. No new full-regression/API/browser verification or runtime reload occurred in this checkpoint. Docs STRATEGY_LAB_MULTIPLE_TESTING.md contain formulas/limits. Full goal ACTIVE/INCOMPLETE; existing work preserved.


M19.07b API checkpoint: seven targeted tests PASS/13.414s. First isolated test invocation failed404 because optimizer router was not imported by this new fixture (no app failure); explicitly imported optimizer_api and reran allseven successfully. New POST/GET/replay /validation/studies/{study}/multiple-testing consume one completed optimizer family, reconcile each net equity to independent performance with initial cash, record every planned invalid/duplicate/failed outcome and all local trial/search metadata at accepted sequence cutoff. Later work cannot rewrite old audit; replay uses original cutoff. Grid/random fixed families only; adaptive Bayesian inference explicitly unavailable. Busy/final guards and10job budget enforce existing protocol, no execution/candidate-lock changes. Registry/publicstudy and main imports extended. UI and full regression still pending; existing main runtime unchanged.


Repeated-experiment UI isolated checkpoint: tests/e2e/verify_multiple_testing.py latest76442 terminal0 PASS, real BTC/ETH family/source + unavailable70hour inference, exact UTF-8 export/replay/retry/reload, stale accepted-response invalidation, sealed final lock. Initial browser18071 failed320px overflow from selected hash in methodology; confirmed screenshot and scoped overflow-wrap fixed. Latest rerun also separately labels synthetic available-statistics fixture and paginates all70splits. Positive synthetic DAILY ledger/API test22466 terminal0 PASS/60.451s with10saved strategies/240training days and available DSR/all70CSCV. CPU synthetic100x1992/12blocks924splits PASS/2.831257s. Complete test_*.py regression currently31225 (explicit subprocess logging prevents PowerShell stderr exit ambiguity); previous quant-only35451 printed375OK/266.287s but terminal1, not fullsuite. Main remains24628/8000/27322 previous backend; isolated16732/8010/40875 currentbackend with lifespan off. Main new verifier created but NOT RUN; poll full before main reload, verify process identity before stopping. Parent M19.07 remains partial for pooled/manual-family controls and effective independence; total scope preserved. Docs updated and README/architecture/methods linked.


## Verified repeated-experiment checkpoint

Goal ACTIVE/INCOMPLETE. Mathematical M19.07a, immutable optimizer-family API M19.07b, and browser workflow M19.07c complete for the documented conditional single-family scope. Parent M19.07 remains partial: pooled/manual-family controls and defensible effective independence are next; do not claim calibrated probabilities or complete Statistical Validation. Current complete regression31225 terminal0:467 PASS/320.370s (323.316s subprocess wall); all8new API and10core cases included. Earlier quant-only375OK/266.287s with PowerShell terminal1 is superseded by explicit subprocess full evidence. Synthetic daily API positive path22466 PASS/60.451s:10actual saved strategies,240day training, available DSR/all70CSCV, exact replay. CPU synthetic100candidates x1992returns/12blocks924splits2.831257s. Real BTC/ETH70hour evidence correctly unavailable for inference; no thresholds relaxed.

Browser evidence: isolated PASS; main initial80579 caught a real stale-study-loading race (old details/options remained while fresh response pending). Fixed clearStudy/disabled dependent selectors; checkpoint passed after fix. Added explicit delayed-study guard acceptance to full browser and reran main71899 terminal0 PASS, request0.090s, zero errors. Latest QA study multiple-qa-4a998720c54e, job multiple-5d33c1a4-05c7-4df2-abfd-be114329da07. Main persisted verifier subsequently terminal0 PASS; exact export/replay, sealed selection,320px. Separately labeled synthetic UI fixture confirms available numbers and all70split pagination, not market research evidence. Existing scenarios main checkpoint also PASS. Artifacts/multiple-testing/{experiment,verification,main-verification,performance}.json and fullsuite log preserve evidence. Last changes after fullsuite were frontend loading guards plus verifier/docs, verified by full main browser and checkpoint.

Current main PID13728/port8000/exec23060 serves tested backend; old24628 stopped only after identity/listener checks and after fullsuite green. Isolated16732/8010/40875 stopped after all verification; no test job remains running. Main background NSE feed unavailable/Yahoo symbol logs are preexisting provider limitations, not fabricated replacements. All source and docs remain uncommitted/unpushed; preserve worktree/data. Next continue full original scope from parent M19.07 remaining controls, then M19.08 calibration/factor/portfolio/other mandatory tasks in tracker. No actual orders authorized, no goal completion claimed.


Whole-study coverage work IN PROGRESS. app/quant/experiment_coverage.py implemented: every accepted primary training trial plus optimizer planned slot, exact content/context aliases after audited equity reconciliation, no intersection/concatenation across windows/frozen contexts, all failures/rejections/auxiliary stress metadata retained, later/tuning/final financial results never read. Failed parents recover accepted fixed slots or Bayesian proposals rather than fabricating missing outcomes. Core6 tests PASS/0.003s. Existing multiple_testing_api extended with source_scope optimizer(defaultlegacy) or study_training(no subset ID); legacy hashes omit new default field. GET experiment-coverage is bounded slot-controlled snapshot read; new POST/replay reuse accepted cutoff. API and UI verification pending, frontend not yet changed. Existing main13728/8000/23060 remains previous verified backend; no new server launched. M19.07d partial; do not claim newwhole-study acceptance.


Whole-study API initial7 tests PASS/13.789s. Added source optimizer-engine support guard and eighth regression to prevent whole-study scope bypassing legacy source-engine checks; full test_*.py regression63400 currently running. New UI scope selector, complete census preview, all contexts/moments, reconciled alias rows, raw attempt/search/job coverage, exact export/replay implemented; legacy optimizer default preserved. Full browser verification pending. Main13728/8000/23060 unchanged; isolated new8010 process/session is starting, inspect tool output for actual PID/handle. Progress remains partial until acceptance.


Whole-study isolated browser96327 terminal0 PASS (request0.135s). Real BTC/ETH manual same-version reruns + grid =>4accepted executions/3unique hypotheses/1exact alias. After second20/20/-1search plus real rolling WF and tuning =>7training executions/5unique hypothesis-contexts/2aliases/3contexts,5planned optimizer slots retained including duplicate+invalid,3later outcomes metadata-only. Independently checked native Sharpe with NumPy and every alias equity equality. Whole-study fixed-family inference unavailable for manual/sequential history; heterogeneous contexts never intersected. Exact exports, old-cutoff replay after later work, reload/mobile320, delayed-preview scope invalidation, final lock all PASS/noerrors. Artifacts/experiment-coverage/{initial-experiment,experiment,verification}.json and mobile.png. New isolatedPID11972/8010/31832. Full63400 stillrunning; main13728/8000/23060 unchanged. Legacy single-family checkpoint now running onisolated; collect actualhandle. ParentM19.07 wording in originalspec requires controls + DSR/PBO adequacy, not an automatic effective-independent-count estimator. Unknown independence must remain explicit, and full statistical acceptance is separate M19.08.


## Verified whole-study census checkpoint

Goal ACTIVE/INCOMPLETE. Full63400 terminal0:481 PASS/358.942s (361.869s subprocess wall), including6census core and8API cases. Isolated96327 real BTC/ETH browser PASS/0.135s registration. Main reload first was NOT executed because automatic approval review failed due usage limit (not a safety determination). User explicitly set goal ACTIVE; fresh review subsequently succeeded, old13728 identity/listener verified then stopped, new mainPID9588/8000/exec23105 started and listener observed. No bypass was used. Main census57873 terminal0 PASS: both accepted cutoffs exact/replayed, all7sources reconciled with5hypothesis-contexts/2aliases/3contexts, full export, metadata-only later trials, sealed mobile. Legacy single-family main checkpoint also terminal0 PASS; original accepted hashes/results unchanged. Legacy verifier now labels actual base_url so an isolated run cannot be mislabeled main. Isolated11972/8010/31832 stopped only after main acceptance and identity check. No test job remains running.

M19.07 and M19.07d now complete for original stated requirement: multiple-testing controls, conditional DSR/PBO and adequacy gates. Automatic effective-independent-trial estimation was not in original spec; unknown count stays unknown, explicit counts remain assumptions, and manual/sequential histories never gain fixed-family proof retrospectively. This does NOT complete M19.08 probability/statistical calibration, untouched prospective testing, broader optimizer stability or any remaining module gate. No mandatory original scope removed. Matrix preserves26modules +5workstreams. All source/docs remain uncommitted/unpushed; preserve worktree and data.

Next: M19.08 independently validated statistical/sampling controls and calibration evidence beyond conditional descriptive studies, then remaining factor research/portfolio/products/production requirements. Read original spec and task matrix rather than treating a green481 suite as whole-goal completion. Runtime main9588/8000/23105 current verified build; startup NSE/Yahoo availability errors are preexisting provider/data limitations. Artifacts/experiment-coverage/{initial-experiment,experiment,verification,main-verification}.json, main-mobile.png and fullsuite log hold evidence.


M19.08a mathematical core COMPLETE: app/quant/mean_inference.py adds exact-centered native excess-mean Bartlett/Newey-West HAC (n-denom autocovariances, no small-sample multiplier), standardized circular block bootstrap meanCI/centered-null plusone tail, and full-family Holm adjustments. Mean excess is against immutable declared compounded cash hurdle, not a profit probability. Gates120returns/60calendar days,10observations per lag+intercept,20nominal blocks,20expected confidence-tail draws,10expected alpha/family MC draws; forty-million block-draw work cap. Missing hypotheses block adjusted decisions; no dropped failed draws, posthoc/missingfamily evidence unavailable, extreme Normal tail underflow returns unavailable instead of0. Decimal1e-400 invariance avoids underflow. Core12 tests PASS/0.584s independent statsmodels/Scipy/naive bootstrap/quantiles/Holm and seed/order/input integrity. Newcore not imported into running app; no new inferenceAPI/UI exists yet. Synthetic calibration scripts/calibrate_mean_inference.py currently91376 runs predeclared200experiments per5Gaussian/AR1/t5/correlatedfamily/null/positive cases,480returns,999resamples,lag20/block20,seed20261219. Collect actual result; no calibration success claimed yet. Main9588/8000/23105 remains verified census backend.


Sampling calibration91376 terminal0 collected evidence in22.933115s, NOT calibration acceptance: AR1phi.5 nominal95% meanCI coverage180/200=90% for bothHAC and percentile block bootstrap; pointwiseWilson95[.850594,.934330]. Correlated-family bootstrap candidate0 coverage182/200=91%, Wilsonupper.942313. Null family rejection frequencies HAC7%,5.5%,7%,5%; bootstrap5.5%,6%,6%,5%; Gaussianknown-cov oracle5.5%,3.5%,unavailablet5,5%. PositiveGaussianmean .002 power200/200 allmethods. Original artifact retains all experiments, no samples/seeds/models dropped. Formula12PASS doesnotcertify CI calibration. docs/STRATEGY_LAB_MEAN_INFERENCE.md now contains formulas, gates, exact failure summary and reproduction commands. M19.08b remainspartial, notblocked; there is meaningful method work available. No new inferenceAPI/UI is deployed or imported by app.

Next scientific correction: established studentized circular bootstrap with analytical HAC SE is documented by arch CircularBlockBootstrap.conf_int(method=studentized,std_err_func=...). Readprimarydocs alreadywebview16: std_err_func(params,*args,**kwargs) avoids nestedbootstrap. No implementation/proof or correctedcalibration claimed. Preserve v1failedartifact; predeclare newverificationseed before revisedmethod evaluation, donot relabel developmentseed20261219 untouched. Full newcore regression78488 stillrunning. Main9588/8000/23105 verified census build unchanged.


Studentized NumPy DEVELOPMENT probe66516 terminal0/14.144223s: predeclaredseed20261220 AR1phi.5,n480,B999,L20/block20,200experiments. Coverage studentized183/200=.915, percentile182/200=.91,HAC178/200=.89,knowncovarianceORACLE183/200=.915. Thus pointwise200run screens can also flag an exact oracle through simulation chance; do not claim universal method failure or a successful studentization correction. Prototype is scripts/probe_studentized_mean.py, not production core; independent pivot tests pending. Preserve artifacts/mean-inference/studentized-probe.json and initialcalibration.json.

Stronger protocol added in scripts/calibrate_mean_inference.py: oracle CI coverage,31predeclared checks(20candidateCI +11nullfamilyrates),exactCP binomial intervals at.05/31 withBonferroni, no dependence assumption acrosschecks, maxsimultaneouswidth.06 predeclaredprecision; missingexperiments/detectedviolations preventacceptance. Expanded1000experiments per5samegenerators,seed20261221,n480,B999,L20/block20 now running66298, writescalibration-expanded.json. No result claimed yet. Newscriptdefaultcalibration-protocol-v2.json avoids overwriting initialartifact. Full newcore regression78488 stillrunning. Productionmath core remains /1 unchanged; no inferenceAPI/UI imported; main9588/8000/23105 existing census unaffected. Docs STRATEGY_LAB_MEAN_INFERENCE.md captures all observed rates and pendingchecks.


Full newcore regression78488 terminal0:493 PASS/477.458s,482.603s subprocesswall. No production inferenceAPI/UI or runtime reload occurred; main9588/8000/23105 stillverifiedcensus. Expanded calibration66298 remainslive atlastpoll; do not restart based on observation timeout. Collect its exact assessment and all31simultaneousintervals before any calibrationclaim. Full493math/software success doesnotresolve statisticalacceptance.


## Verified sampling-core checkpoint ? calibration NOT accepted

Goal ACTIVE/INCOMPLETE. Full regression78488 terminal0:493 PASS/477.458s. Expanded calibration66298 terminal0/130.985153s:1000experiments per5cases,seed20261221,n480,B999,lag20/block20,31predeclared simultaneous exactCP/Bonferroni checks. All31present; no unavailable model runs; maximumintervalwidth.056920<=declared.06, so precision met. Assessment NOT_ACCEPTED_DETECTED_VIOLATION with5violations: IIDGaussian95CI HAC918/1000(.918), bootstrap914/1000(.914), simultaneousupper.942894/.939517<.95; AR1phi.5 null5% rejectionHAC75/1000(.075),bootstrap78/1000(.078), simultaneouslower.051243/.053748>.05; ARbootstrap95CI921/1000(.921) upper.945414<.95. ARHACCI928/1000 upper.951250 not a simultaneousviolation. KnownGaussianoracle has no detected simultaneousviolations; IID/ARoracleCI.935/.945 and nullrejection.056 both. Correlatedfamily Holmfalsepositives HAC.05/boot.042/oracle.041; t5 .061/.062 no detectedinflation. Positivepower.998/.998/.999. Alloriginal artifacts retained; no seed/model/sample dropped.

Core result now explicitly carries calibration.status=not_accepted_detected_violation and production_eligible=False. This additive metadata guard was added after full493 and all12targeted tests rerun PASS/0.519s. Mathematicalmethods still compute research statistics; no API/UI imports/exposes them. Do not promote formula/regressiongreen to calibrationgreen. Main9588/8000/23105 remains verified census backend unchanged; no verification/calibration process remains live. PROGRESS about48.6%; M19.08 andbpartial, notblocked: next availablework is correcting finite-sample inference using established method, independent pivot tests, then newly predeclared multi-case calibration. Studentized probe onlyonecase hadoraclealso.915 and is NOT a validatedcorrection; readwholefailurehistory beforechangingmethods.

Artifacts/mean-inference/calibration.json(initial200cases),studentized-probe.json(newseed20261220development),calibration-expanded.json(newseed20261221/1000casecontrolledchecks) and fullsuite logfile preserve evidence. Code reproduction and allnegative summarynumbers are in docs/STRATEGY_LAB_MEAN_INFERENCE.md. Calibration script default nowcalibration-protocol-v2.json so it doesnot overwriteinitialartifact. Do not reuse theseobservedstreams as untouchedverification after methodchanges. Allworktreechanges uncommitted/unpushed; preserve files/data. No realordersauthorized. Fullgoal remainsall26modules/5workstreams and allmandatoryacceptances, farfromcomplete.


Studentized correction mathematical core implemented in app/quant/studentized_mean.py, distinct engine arch-recipe-circular-bootstrap-t/1; originalfailedcore unchanged. Important reference finding: ARCH studentized intervals scale reversed pivotquantiles with bootstrap POPULATION SD of meanestimates, not the original HAC SE used in oldprobe. Newrecipe matchesreferenceexactly. Numerical11tests PASS/0.800s against ARCH9.0.0 CI and independentstatsmodels everyresampleHACSE/pivot/mean/tail; batch1/17/64 equality, littleendianuint32 startshash, partialblocks, allfailedresamples retained, Decimal1e-400, no zeroMCtail, family/work/samplegates and production-ineligible marker. numpy explicitruntime dep; arch9.0.0 devonly. ARCH7.2 couldnotimportwithpandas3.0.0 (deprecate_kwarg signature); attempted9.0.1 unavailableinindex; installed9.0.0 successfully into artifacts/reference-arch9, verified9.0.0 matchespublished7.2recipe. Do not use old artifacts/reference-libs ARCH7.2. Runnewtests with PYTHONPATH artifacts/reference-arch9 or installrequirements-dev. No globalpackages changed.

New scripts/calibrate_studentized_mean.py predeclares BOTH developmentseed20261222 and independentverificationseed20261223 before either result:1000experiments/case,5sameGaussian/AR1/t5/correlatedfamily/positivecases,n480,B999,lag20/block20,20checks each,40combinedexactCPBonferroni intervals andmaximumwidth.06. Both suites mustbeassessed, no bestseedselection. Newartifactpaths required(nooverwrites); manifests writtenbeforeexecution. Calibration NOTSTARTED yet; codecoreproduction_eligible=False/pending_predeclared_validation, no API/UI. Currentmain9588/8000/23105 remainsverifiedcensus. Fullregressionnewcandidatepending.


Both predeclaredstudentizedcalibrations nowrunning: development30495(seed20261222) and verification7865(seed20261223),1000experiments/case,n480,B999,lag20/block20,40combinedCPBonferroni checks,precisionwidth.06. Manifests on disk before results. Fullregression23232 also running with PYTHONPATH artifacts/reference-arch9; do not restart any merely on observation timeout. No outcomes claimed yet. Syntheticboundedperformance workloadn2000,B1999,L100,block80,batch64 PASS/1.475945s and4.54MiBtracemallocpeak; conservativework403798000<500m, concurrenttest/calib jobs active; not API/RSS/profit evidence. Artifacts/mean-inference/studentized-performance.json. New docs/STRATEGY_LAB_STUDENTIZED_MEAN.md records exactrecipe, referenceversion,pandascompatibility, failure/no-dropping contracts, allpredeclaredsettings and reproduction commands. Existingmain9588/8000/23105 unchanged.


Studentized calibration development30495 terminal0/241.204338s and verification7865 terminal0/239.813089s: BOTH no_detected_violation_at_declared_precision,20checks retainedeach/40combined,zero violations,maximumCP widths.05312538/.05138280<=.06. Developmentnullfamily rates IID.05,AR.049,t5.052,correlated3Holm.059; verification .051,.058,.051,.056. Positivepower .995/.997. MeanCI observedcoverages mostly.93-.948, all40CP intervals metdeclared checks; this is finite synthetic evidence, NOT universal nominal95% or tradingprofit certification. Original3failedartifacts unchanged. Full regression23232 terminal0:504 PASS/476.798s(484.111s wall) using pinnedARCH9reference.

Independent audit scripts/verify_studentized_calibration.py nowrunning32315. It reconstructs all14000candidate seed/outcome identities, all18000Holmfamily decisions via statsmodels, Gaussianoracleoutcomes fromregenerateddata, all40exactCP bounds directlyusingScipy beta, plus42first/middle/last sampleCIreplays againstARCH/std_errstatsmodels. Certificate docs/studentized_mean_validation.json onlywrittenoncompletepass; no audit successclaimedyet. Sourceproductionguard remainspending/False; no API/UI and main9588/8000/23105 unchanged. Collectaudit exacthandle beforepromoting scopedcalibration status.


Audit execution update: original32315/PID2336 confirmedlivewith>500s CPU. Inspectedinstalledstatsmodels multipletests Holmbranch: forcedgc.collect() oneverycall, unnecessaryfor18000smallfamilies. Optimized one-H0 identity(p<=.05) plus scoped suppression of GC BOOKKEEPING around unmodified multihypothesis reference math;7boundary/family cases matchedreference. Originalread-onlyaudit intentionallystopped after exactPID/commandmatch toapplythisverifiedperformancecorrection, notbecauseobservationexpired. No completedcertificate existed; no calibrationdata changed. Firstpatch usedreference_multitest.gc butgc islocallyimportedinsidefunction, causingaudit28962startupAttributeError; correctedtostandardgc module,7checksthenPASSbeforecurrentrun. Currentindependentaudit32635 running. Preserveallcalibrawfiles; no numericalcore/methodchangeorcalibrationrestart. Main9588/8000/23105 unchanged.


## Verified ARCH-recipe synthetic scope checkpoint

Goal ACTIVE/INCOMPLETE. Independent artifact audit32635 terminal0 PASS wrote docs/studentized_mean_validation.json: all14000candidate identities/outcomes,18000Holmfamily decisions, Gaussianoracle decisions,40exactCP bounds checked;42first/middle/last samples independentlyreplayedagainstARCH9.0.0 CI withstatsmodelsHACerror. Both originalcalibrationartifacts havehashesincertificate; all40retained, bothpredeclaredsuiteassessments no_detected_violation_at_declared_precision,zero unavailableexperiments. Development241.204338s,width.05312538; verification239.813089s,width.05138280; nullfamilyrates devIID.05/AR.049/t5.052/corr3.059; verify.051/.058/.051/.056. Power.995/.997. ObservedmarginalCIcoverageranges .93-.946/.935-.948; do not turn finite no-detected-violation into universal nominal95% proof. Model/settingsscope remainsn480/lag20/block20/B999/alpha.05/cash0/family1or3, ascertificate.

M19.08b scoped synthetic calibration +revisedindependentverification complete; M19.08c numericalcore complete. M19.08 parent remainsPARTIAL: protocol/source/API/replay/UI plusbroader/prospectiveacceptance open. Source StudentizedMean aggregate nowmarks declared_synthetic_checks_verified, settings_match_synthetic_profile accurately, production_eligible=False. This finalmetadata-only change afterfull504 hadtargeted11 PASS/0.856s including match/nonmatch/ineligible checks. Full23232 terminal0:504 PASS/476.798s(484.111s wall) beforethatnonnumericlabelupdate. OldNormal/percentilecore remainsNOTACCEPTED andall3failed/developmentartifacts preserved. No newinferenceAPI/UI imported, no mainreload. Main9588/8000/23105 previousverifiedcensus backend remainslive. No test/calibration/audit job remainsrunning.

Auditperformancehistory: original32315/PID2336 stopped onlyafterconfirming referencefullGConeveryHolmcall andmatchingexactprocess; revised28962startupfailedgcnamespace(notmathdata), fixedstandardgcscopedpatch,7boundarycases matchedbefore32635completion. The successfulaudituses mathematicallyexactone-H0identity andunmodifiedstatsmodelsforotherfamilies withonlyGCbookkeeping suppressedscoped; allstatisticalchecks preserved. No calibrationrun was repeated ordataoverwritten. New docs STRATEGY_LAB_STUDENTIZED_MEAN.md include formulas, packagecompatibility, bothsuitecounts, limitations, certificates andcommands.

NEXT implementation: bind an optionalimmutable StudentizedMeanPlan analysisprotocol BEFORE sourceoptimizer financialchildrenexecute (preserveoldrequesthasheswhenNone). New evidencePOST shouldrefer only toacceptedsource/policy, neverletuserschoosealpha/block/seed afterseeingoutcomes whilecallingitpredeclared. Reuse existing authorizedtraining-source baseline/frozenprefix reconciliation, allfamilyfailure/adaptive/missingdata gates,500mworkcap,global slots,studybusy/final-lock andhistoricalcutoffreplay. Add registry/publicsummaries +UIstale guards/export/replay afterAPIverification. Prospective/dataexposurelimits andcalibration scope mustremain explicit; no profitprobabilities orautomaticdeployment. PWF inheritance/protocol propagation needsinspection beforechanges. Allsource/docs remainuncommitted/unpushed; preserveworktree/data andfull26module scope. No realordersauthorized.


## Pre-outcome protocol binding checkpoint

User requires PROGRESS.md maintained after every completed task, separate implementation/testing, full mandatory scope and workload estimates. Continue existing worktree; no reset/reclone. New app/quant/inference_protocol.py binds StudentizedMeanPlan, embedded synthetic certificate/hash and Python/NumPy/PCG64 environment before optimizer_started/trial execution. OptimizerRequest optional inference_protocol omitted from legacy hashes when None; PWF legacy payload retains robust_region=None, omits only new field. PWF parent propagates protocol into each training search and preflights work. Replay checks immutable binding/request identity and environment. Six focused tests PASS/14.903s (24556 terminal0), including actual optimizer/PWF execution/replay, event ordering, conflicting retry and no providers. No mean-evidence API or UI implemented/deployed. Main prior census runtime unchanged. Affected regression next; do not label old full504 as covering these changes. M19.08d scoped binding complete, parent still partial; total558 weighted scope preserved by splitting .25 from parent. No orders authorized, all files remain uncommitted/unpushed.


Progress checkpoint finalized: root PROGRESS.md now has a concise Resume section before workload/task matrix, fed by current_work in task JSON. 224 unique tasks, total558 unchanged,95 completed/64 in progress/60 pending/5 blocked;48.7% estimated,286.375 remaining points. Renderer --check PASS; explicit guard test rejects premature goal_complete=True. Affected regression2694 terminal1:47 tests/145.507s,46passed; sole failure was old test_absent_optional_stability_preserves_legacy_request_hash reconstructing legacy payload with new inference_protocol=None still present. Corrected test removes BOTH fields absent in historical schema; isolated rerun1 PASS/2.731s. No production change for this test correction; do not call original47 run all-green or earlier504 current full acceptance. Dedicated6 binding tests passed; no live verification job. NEXT evidence API/source/replay then UI tests; preserve full goal and all worktree data.


Mean-evidence API checkpoint: app/quant/mean_evidence_api.py now supports POST/GET/replay under study/mean-evidence. Only source optimizer and request IDs accepted, never posthoc settings. Verifies source protocol/request/environment, ordering, all child ownership/equity/performance via family_source; retains incomplete/adaptive/failed slots with unavailable inference; snapshot hash and historical exposure cutoff frozen. Registry compact summary, global research busy and census job metadata integrated. Nine API tests PASS/72.532s,34712 terminal0,including real synthetic daily saved/executed3strategies*480returns,all999draws and exact persisted replay. Missing policy/override422,conflict409,global429,budget422,locked409,concurrency and terminalfailure retained verified. UI markup/optimizer protocol fields/router added but quant-mean-evidence.js not yet implemented; browser/full integration pending. M19.08e complete scoped API .25 split fromparent;558 scope unchanged. Main old census8000 not reloaded.


Isolated mean-evidence UI checkpoint98760 terminal0 PASS: real frozenBTC/ETH studymean-qa-fde64061fa65,source mean-source-fde64061fa65,jobmean-48a49613-eb3d-4f0f-9379-ea64e6688a77. Request.223s; bothcandidates correctlyunavailable shortsource. GUIoptimizer predeclared999replicatepolicy, exact export/replay/retry/reload, legacy missingprotocol blocked, lockedselection/run disabled but historicalreplay allowed, delayedstudy controls/stalejob ignored,mobile390px no documentoverflow,zeroJSerrors. Explicit syntheticavailable-result renderer calls actualcore and verifies3rows/all999resamplepages and retainedfailedjob. Not marketcalibration. Screenshotsealed-mobile visuallyinspected. New source/API/UI guide docs/STRATEGY_LAB_MEAN_EVIDENCE.md and READMElink. M19.08f scopedUI complete; fullgoalparent remainspartial withbroadacceptancepending,558weights unchanged. Full75360 stillrunning; main9588/8000 previouscensus build commandline+listenerverified, isolated31088/8010/22792 verified newbuild. NEXT collectfull then reloadmain and run tests/e2e/verify_mean_evidence_checkpoint.py plus legacyoptimizer/multipletesting/censuscheckpoints; no newfinancialruns needed forcheckpoint.


## Explicit user pause and GitHub publication checkpoint

User requested pause and push everything. Goal control returned status paused; no further implementation authorized until resume. Full regression75360 terminal0:519 PASS/566.159s (572.845s wall). New isolated mean-evidence browser98760 PASS; main saved-evidence checkpoint plus legacy optimizer/multiple-testing/whole-study census checkpoints92496 terminal0 PASS/37.357s,allzeroJSerrors, exact exports/replays, sealed mobile workflows. Newmain32628/8000/13884 replaces prior9588 after exactcommand/listenerverification; old23105 terminal1 from intentionalstop. Isolated31088/8010/22792 intentionallystopped aftermatchingexactcommand/listener. No live verificationjob. Existing NSE feed andYahooBITF/WBD startup limitations remain explicit; no missingdata fabricated. No realorders authorized.

All source,tests,docs,requirements and rootPROGRESS are being committed/pushed to origin/main at explicit user request. Gitignored runtime databases,cache,artifacts/reference dependencies,logs and generated evidence remain local; do not force-add secrets or runtime stores. Repository-retained synthetic certificate/docs summarize numerical evidence; scripts regenerate fresh artifacts. Inspect git HEAD/origin/main to verify publication. Continue from this codebase when user resumes; do not reset/reclone over files. Remaining fullgoal acceptance stays in taskmatrix: broader stats/prospective validation and independent M15 factor research/risk/portfolio/paper/products/recovery/module audits, not complete.


Resumed explicitly by user after push667e7b5; sourceworktreeclean atstart. No process32628 or8000listener existed; priorruntime notassumedlive. Factor Research underway: docs/STRATEGY_LAB_FACTORS.md defines exactmodelnormalization/gates/diagnostics. app/quant/factor_model.py10 independenttests PASS/0.024s(handle35845 terminal0), SciPyreferences andexactweights/ties/Decimal1e-400/missingMAD/mandatorygates. Split1.5effort fromM15.03 intoverifiedM15.03a,total558preserved; API/UI parent remainsopen. app/quant/factor_research.py implements causal sharedfeatureextractor, sameuniverseforward labels/IC/rankIC/deciles, correlations,redundancy,targetturnover,benchmark-knownregimes andsample-preservingablation; currentlyUNTESTED integration. No factorAPI/UI yet; nextverifycausality/calculations beforeexposing. Runtimeoff, nojobsrunning, norealorders.


Factor integration checkpoint: app/quant/factor_model.py +factor_research.py18tests PASS/4.366s aftercaught weightedmeanfinaldigitrounding fixed using80digitguard +single50digitoutputround. Originalreport8 had1assertionfailure on exactidenticalnormalizedcomponents with3:1weights; fixedmathnotloosenedtest, then18PASS. Added factor_api.py GET/labs/factors/schema,POST/labs/factors,POST/labs/factors/replay; mainimportregistered. Canonicalschema1venuebinance datasetfingerprints/product/window checked, source_snapshot_hash andanalysis/result identities, full fixeduniverse failedprovidersretained, 300kworkunitcap beforeprovider andcore, max3downloads/twoglobalslots, replayfrozencandlesnoorders/providers/authenticityclaim. Aggregate31 PASS/11.278s redundantlyincluded8importedTestCase reporttests; replacedclassimportwithmodule,finalAPI5 PASS/3.651s afternewsource/provenance/status/methodtamperchecks. No currentfullregressionclaim beyondold519. UI notyetimplemented. NewM15.04a/.05a/.06a scopedverified subtaskssplitoriginalweights,total558preserved. Runtimeoff;nofactorverificationjobslive. NextfactorUI/browser/performancethenfullregression.


Factor UI integrated at /lab#factors withglobalproduct/frame/bars, editablemodelJSON/weights/gates/params,sourcehashes,decisiontime scores/exposures,IC/rankIC/deciles,correlationmatrix,knownregime,coveragepagination,turnover,export/replay andstaleguards. Samplingreview caught unequal decision dates acrossforwardhorizons; addedmatched_horizon_decay usingonlydates whereALLdeclaredhorizonscomplete, retainingfullperH summariesseparately. Final23 PASS/6.339s(model10/report8/API5),thenmethodtextonlyaddedtodocumentmatchedsample. Initialfull73737/PID18412 intentionallystoppedafteridentitycheck becausebackendcontractchanged,notobservationtimeout; preserveabortedartifacts/factor-full-regression.log. Firstbrowser9020 faileddatetime-local fill withredundantseconds beforeAPI; harnessnowusesminuteformatforhourboundaries. Isolated12652/8010/94390 stoppedafteridentity+listenercheck; fresh31456/8010/89668 startedcurrentmatched-decaybuild. Fullv2 andbrowserrevised running; mainoff. Needcollectexactcurrenthandles andresults; nofeaturebrowser/fullsuccessclaim yet.


Factor isolatedbrowser88005 terminal0 PASS: actualcached BTC/ETH/SOL/BNB spot+perpetual201eligible each,4.563/4.474s request,4,039,266/3,933,041bytes,18000workunits. Independentmidrankvalues,exactJSONexport/providerfreereplay, initialwarmupunavailable, pagination, mandatoryNATRceilingblocksall,requiredunknown derivativesnotimputed, stalerequestignored,mobile390nooverflow,zeroJSerrors. Synthetic10assetdecileUIseparatelylabeled, explicit h3counts7 thenh1counts9; no marketclaims. Earlierharness failures:9020 datetime inputsecondsnormalization;14850 editcollapsedgates;53711 assumedh3whileh1selected. Correctedtestharness withoutlooseningproductassertions. Finalartifact artifacts/factor-lab/verification.json. M15.03remainingeditablemodel integration andM15.06UI scope nowverified;full/mainQA stillpending.

Syntheticboundedprofile72251 terminal0:10assets+benchmark,500candles,4factors,5horizons,255000/300000workunits,498eligible/478matcheddecaydates.12.5679599s calculation,.832609sJSON,55,712,985researchJSONbytes; processworking-setbefore176,095,232B,after398,348,288B,lifetimepeak455,704,576B (includesimports). Actualmeasurementunderconcurrentbrowser/fullregression,notSLA/API/productionloadcertification;largeexports/workerstreaming remainQAwork. scripts/benchmark_factor_research.py +artifacts/factor-lab/performance.json. Full89910stillrunning,mainoff,isolated31456/8010/89668live. NEXT collectfullthenmainfactor+legacycheckpoints.


## Verified Factor Research main checkpoint ? goal ACTIVE/INCOMPLETE

Currentfullregression89910 terminal0:542PASS/488.196s(495.494s wall),logartifacts/factor-full-regression-v2.log. Earlier73737/PID18412 intentionallyaborted for actualmatched-decaycontractchange, nottimeout; abortedlogretained. No repeatcalibration involved. Finalfactor model/report/API23PASS/6.339s. Isolated browser88005 terminal0PASS onrealcached spot+perpetualBTC/ETH/SOL/BNB,201eligible each, independentpercentileranks,exactexport/replay,knownNATRgateoverridesfavorabletechnicalscore,derivativeunknowncannotpass, warmups,coveragepagination, staleinputresponseguard, mobile andzeroJSerrors. Synthetic10assetdecilerender separate from marketevidence. Harnessfailures and corrections retained above; allfinalassertions pass.

Mainnewbuild28084/8000/79457 started afterconfirmingportabsent; commandline/listenernowverified. Mainfactorcheckpointpluslegacymean-evidence/optimizer/multiple-testing/whole-study-census checkpointchain21760 terminal0 PASS/39.214s,zeroJSerrors. Bothreal factorproductexports revalidatedviaactualmainHTTPproviderfree replay; collection response rendering intercepted fromthese verifiedexports,clearlyscopedno newprovidercalls. Matcheddecayidenticalcounts andfinaldarkfull-widthmobileJSONeditors asserted. Initialmobilevisualreviewfoundunstylednarrowtextarea; fixedscopedfactorCSS,mainmobile screenshot visuallyinspectedandpassed. Isolated31456/8010/89668 intentionallystopped afterexactcommand/listenercheck. No verificationjob remainslive. ExistingmarketproviderNSE/BITF/WBDstartup limitations unchanged.

Implementedfactorfiles: app/quant/factor_model.py,factor_research.py,factor_api.py,app/static/quant-factors.js; routing/main/staticHTML/CSS integrated. Sourcecanonicalbinancehash/product/windowchecked; exactanalysis,resultandsourcesnapshothashes; frozenreplayclaimsconsistency,notproviderauthenticity orfutureprofit. MAX300k asset-diagnosticworkunits and2global researchslots/3providerworkers. Perfsynthetic255kwork:12.5679599scalc,.832609sserialize,55,712,985researchJSONbytes,455,704,576B lifetimepeakWSincludingimports;thisisnotSLA/loadcertification. Largeexports/asyncstreaming remain QA work. Dataarefixedselecteduniverse; risk/liquidityarecandleproxiesanddeclaredfees/slip. Commonquote/investor-currencycomparability, historicalmembership/book/spread/funding/OI, allregimedimensions and broaderproduction acceptance remain explicitlimits,notfabricatedmetrics. No realordersauthorized.

Tasktracker230tasks,total558weights preserved,scope26modules+5crosscutting. M15.03normalization/editablemodels andM15.06API/UI scopedrequirementsverified; M15.01/.02/.04/.05partial andfullgoalnotdone. CurrentprogresssourceJSON+PROGRESS refreshed. Newfactorchanges uncommitted/unpushed; prior667e7b5pausecheckpoint ispushed. NEXTindependentwork: readM20.04 requirement plusportfolio_ledger.py,risk_circuit.py,position_sizing.py,backtest_runner.py and frozenvalidationcontracts. Buildcentralcorrelated-exposure/turnover/portfolio-strategyriskbudgets withatomicadmission,sharedcapital anddeterministicindependentfinancialtests; do notrestart/discardexistingimplementation orenableliveorders. KeepbroaderM15/M19 acceptance open.


## Explicit pause and publication after Factor Research

User requested finishcurrentwork,pause,updateeverythingandpushGitHub. Goalcontrolreturnedpaused. VerifiedFactorincrementiscompleteatnamedscopes (full542/488.196s,focused23/6.339s,realspot/perpUI201eligibleeach,mainfactor+legacychain39.214s,zeroJSerrors). CurrentM20.04wasarchitecture/codepathreviewonly; NO riskpolicycodewaswritten. Fullreviewcapturedin docs/STRATEGY_LAB_PORTFOLIO_RISK_PLAN.md: optionalimmutablepolicy withlegacyserializercompatibility,atomicledgeradmission/fill,ownedquantityattribution,turnoverinitialcapitaldenominator/protectedexits,causalcompleted-pricecorrelations/freshness/sourceidentity andallpath/concurrency/replayacceptance. This ispendingwork,notcompletedriskfeature.

Pausemain28084/8000/79457 command/listenerrechecked,stillrunning; isolatedstopped,noliveverificationjob. CurrentFactorchangesandalltracking/docs/testsbeingcommitted/pushedtoorigin/main. Preservegitignoredlocaldatabases,caches/artifacts/exports/dependencies; selectedverificationJSONsummariesarenowtrackedindocs/verification/strategy_lab_checkpoint.json forportablehandoff. Goalpaused/incomplete50.7%;donotresumeimplementationwithoutuserinstruction. Gitcommitcontainingthischeckpointrecordsfinalpublication;inspectHEAD/origin/main.
