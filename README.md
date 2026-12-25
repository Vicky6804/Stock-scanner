# Momentum Desk

FastAPI day-trading research workspace for Binance Spot USDT pairs, NSE equities, and major US listed exchanges. It includes interactive price charts, market movers, session analytics, and symbol research.

Read the [Momentum Desk user guide](docs/USER_GUIDE.md) for navigation, worked examples, trading calculations, strategy and paper-session instructions, daily archive behavior, and troubleshooting.

The incremental [Strategy Lab research platform](docs/STRATEGY_LAB_ARCHITECTURE.md) is available at `/lab`. Its current data foundation separates Binance Spot from USD-M perpetuals, stores decimal-preserving candles and source revisions, reports missing data, exports hashed datasets, and supports a bounded multi-timeframe scanner. The complete [master specification](docs/STRATEGY_LAB_SPEC.md) remains a phased development scope; the current build does not implement every research module or live execution.

[Conditional mean evidence](docs/STRATEGY_LAB_MEAN_EVIDENCE.md) at `/lab#mean-evidence` uses statistical settings accepted before optimizer trial results. It preserves source ownership, every attempt slot, sampling audits and historical replay. Short or unsuitable sources remain unavailable; limited synthetic calibration does not establish future trading profitability. See [PROGRESS.md](PROGRESS.md) for current acceptance and remaining work.

[Factor Research](docs/STRATEGY_LAB_FACTORS.md) at `/lab#factors` supports editable weighted percentile/robust-Z models, mandatory gates, IC/rank IC, deciles, matched-sample signal decay, turnover, regime breakdowns and ablation. Frozen exports retain source data and support provider-free calculation replay. Scores describe research exposures rather than probabilities of future profit.

For continuation on another machine, read [PROGRESS.md](PROGRESS.md), the [portable verification checkpoint](docs/verification/strategy_lab_checkpoint.json), and the [next centralized-risk implementation plan](docs/STRATEGY_LAB_PORTFOLIO_RISK_PLAN.md). The plan is pending work. Runtime databases, raw research exports, caches and generated artifacts are kept locally under the repository's ignore rules.

## Run

The [Strategy Builder](http://127.0.0.1:8000/lab#builder) supports visual nested rules, reusable blocks, immutable versions, clone/import/export and exact-data decision explanations. Sizing and risk settings are definitions; rule replay does not simulate trades or enforce portfolio execution. See [the strategy contract](docs/STRATEGY_LAB_STRATEGIES.md).

The [Backtesting Engine](http://127.0.0.1:8000/lab#backtest) runs saved long versions (Binance spot in USDT, or NSE cash equities in INR) across a fixed universe with shared cash, fee-aware sizing, next-open execution, protective exits, independent daily-loss/drawdown circuits and marked open positions. Declare exchange-filter and per-side capacity assumptions, then inspect fills, decisions, equity and immutable experiment history. Export includes exact datasets; stored-data replay verifies results without provider calls. See [the execution scope and methods](docs/STRATEGY_LAB_BACKTESTS.md). NSE strategies use 1m, 5m, 15m or 1d Yahoo Finance candles; nights, weekends and holidays are session breaks rather than data gaps, so orders placed at the close fill at the next session's open. Binance Spot strategies can also use 15s, 30s and 45s candles, which are aggregated from 1-second klines (seconds without trades are absent at the source). Perpetuals and NSE have no sub-minute source. Historical books, point-in-time universes, derivatives and complete analytics remain in development.

The [Performance Analytics workspace](http://127.0.0.1:8000/lab#performance) derives equity/drawdown, closed-campaign statistics, benchmark comparisons, exposure, turnover, execution cost attribution and conservative entry-fill excursions from saved backtests. It includes return/holding distributions, partial-month heatmaps, experiment comparisons and exact exports. Short samples and missing denominators keep unsupported metrics unavailable. See [the formulas, population definitions and limits](docs/STRATEGY_LAB_PERFORMANCE.md).

The [Strategy Validation workspace](http://127.0.0.1:8000/lab#validation) registers chronological train/tuning/final splits, preserves causal warm-up history, records accepted attempts and failures, locks one immutable candidate, then permits one final-segment evaluation. It labels declared and known prior exposure rather than certifying public history as unseen. See [the protocol, privacy boundary and remaining validation scope](docs/STRATEGY_LAB_VALIDATION.md).

Within a registered training segment, [walk-forward candidate research](docs/STRATEGY_LAB_WALK_FORWARD.md) supports rolling/expanding earlier windows, predeclared net-return/drawdown or sample-gated Sharpe selection, then actual later-window execution. It retains every accepted attempt and selection audit, excludes tuning/final data, and reports skipped/failed coverage explicitly. Automated parameter search and complete statistical validation remain in development.

The [Relative Strength Lab](http://127.0.0.1:8000/lab#relative) compares timestamp-aligned fixed-universe momentum and benchmark-relative rankings, with beta/correlation, forward-outcome comparisons and exact exports. Read the [methods and coverage limits](docs/STRATEGY_LAB_RELATIVE.md); these descriptive studies are not portfolio simulations.

The Strategy Lab [Momentum Lab](http://127.0.0.1:8000/lab#momentum) supports editable completed-bar hypotheses, next-bar forward outcomes, explicit commission/slippage assumptions, conditional versus unconditional comparisons and exact reproducible exports. It is an initial single-symbol research increment; the full multi-phase platform remains in development. See [implementation evidence](docs/STRATEGY_LAB_PROGRESS.md) and [the execution plan](docs/STRATEGY_LAB_EXECUTION_PLAN.md).

Daily archive maintains today and the preceding 29 calendar dates. On startup and every 30 minutes while running, it reconstructs opening and closing rankings from provider candles in `data/archive.sqlite3`. Startup backfills after downtime. Initial downloads can take several minutes; each market appears when its download completes. Recorded live scans remain separately labeled.

Opening means the first completed five-minute regular-session candle: 09:15 NSE, 09:30 New York for US stocks, and 00:00 UTC for crypto. Change compares with the preceding session close. Opening RVOL compares the opening interval with the matching intervals from 14 preceding sessions; closing RVOL compares full-session volume with 14 preceding full sessions. Crypto uses quote volume, stocks use shares. Opening minimum liquidity is scaled by five minutes divided by regular session length. Opening scores therefore apply an explicit historical rule rather than the live daily cutoff.

Historical rankings cover current provider-discovered candidates plus stock watchlists, or up to 80 currently liquid Binance pairs. They are not exhaustive historical market rankings; current selection introduces survivorship bias. Missing bars, holidays, pending sessions and insufficient RVOL history remain unavailable, with coverage and provider failures displayed. Provider session schedules determine stock opening and closing times, including half days; regular hours are the fallback when a schedule is absent. The database and downloaded candle caches stay local and are excluded from Git.

NSE historical opening candles come from Upstox, because Yahoo often reports zero volume for the opening interval. Symbols are matched exactly against Upstox's NSE equity instrument catalog. Opening prices, volumes and preceding daily closes use Upstox, while closing snapshots use Yahoo daily candles; each phase labels its source. Different providers can report slightly different prices. Upstox history is fetched in bounded date chunks and cached. Its endpoints currently accept historical requests in this environment; `UPSTOX_ACCESS_TOKEN` can supply authorization if required. If opening data cannot be obtained, provider errors are displayed and usable prior results are retained; zero volume is never invented into a valid RVOL score.

Python 3.11 or newer:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Run tests with `python -m unittest discover -s tests -v`.

## Day-trading workspace

The NSE **Momentum shortlist** is an intraday scanner over a dynamic NIFTY 500 universe. Liquid stocks (≥ ₹30 Cr average daily value; spread ≤ 0.10% on a live order book) are ranked on four conditions: time-of-day RVOL (≥ 1.5× against the median of 20 sessions), price above exchange VWAP, 5-minute EMA 9 above EMA 20, and a volume-confirmed break of the opening-range or 30-minute high. Stocks that are already extended are excluded, and up to 20 candidates are returned. It produces candidates for review, not buy signals. Every threshold can be set with an `NSE_MOMENTUM_*` environment variable. See [scanner.md](scanner.md) for exact rules, data sources and configuration.

**Backtesting the shortlist** (`/nse` → Algos): an algo can trade each day's own momentum shortlist. The backtest rebuilds the list for every past day and only trades stocks that were on it at that moment. A **team** runs several algos in one shared account. The ready-made algos show their test results on the card. None has been shown to make money on days it had never seen. See [the strategies, tests and limits](docs/NSE_SHORTLIST_STRATEGIES.md).

**NSE paper trading** (`/nse` → Paper trading) is a simulated account with a full order book. The watchlist covers every NSE-listed equity (the exchange's EQUITY_L list, about 2,650 symbols), with the momentum scanner list shown first; **B** / **S** on any row opens an order ticket. It shows the live NSE price, the bid and ask, the exact charges, and your balance before and after the order. Market orders fill at the live best ask (buy) or best bid (sell). Limit orders block cash and fill when the live price reaches them. Delivery orders are fully paid: buying debits the balance and selling credits the proceeds. Intraday (MIS) orders block only the margin, at 5x leverage by default, and can be sold short. NSE intraday or delivery charges are deducted on every fill. Intraday positions are squared off automatically from 15:20. Leverage, short selling, square-off time, charges and risk limits are set on the admin page (`/nse/paper-admin`). The tab shows funds (available, blocked, equity, realized and unrealized P&L, charges), positions, open, executed and cancelled orders, and a trade book you can export. Nothing is sent to an exchange or broker. Data is kept in `data/nse_paper.sqlite3`.

The NSE **Session gainers** board now validates exchange quotes against main-board EQ metadata, official previous-close/adjusted references, session timestamps, reported turnover, price bands and order-book queues. Defaults are ₹20 minimum LTP, 3% gain, ₹10 crore turnover and 2× same-time RVOL where available. Use its NSE filter controls to require RVOL, exclude circuit locks, or change numerical sorting. Coverage is explicitly limited to NIFTY 500 constituents; Yahoo is used only for optional aligned historical five-minute RVOL. See the [NSE scanner guide](docs/USER_GUIDE.md#nse-session-gainers-validation) for validation rules and provider limitations.

- **Market context.** Benchmarks update with the selected market, alongside links to exchange calendars, official announcements, economic release schedules, and the US trading halts page. The movers board switches between session gainers, losers, and most active. Stock activity ranks by shares traded and Binance activity ranks by rolling quote volume. Price and move filters narrow the displayed rows.
- **Session snapshot.** Select a symbol to see its latest observed price, session range, opening gap, prior-session levels, 14-session ATR, and volume versus the average of 20 completed sessions. The full-day volume ratio can compare a partial session with full sessions. For stocks, same-time relative volume uses the same number of completed five-minute bars from recent sessions when enough matching history exists. US premarket and after-hours summaries appear when Yahoo provides the bars and session boundaries. Binance uses a UTC day.
- **Chart levels.** Intraday charts can overlay the prior high, low and close, completed 5- and 15-minute opening ranges, and session VWAP where available. Stock VWAP estimates typical price weighted by five-minute share volume. Binance VWAP divides cumulative quote volume by base volume.
- **Research.** Stock company data, reported float and shares outstanding, bid and ask, earnings windows, corporate actions, and publisher headlines are shown when available. Binance Spot provides top-of-book quotes and pair details, with direct links to its announcements. Yahoo Finance Search supplies matched headlines and covers Bitcoin, Ether, and Solana through their underlying asset symbols. Quote times, receipt times, and retrieval times are labeled separately. Earnings estimates can change, and headlines can provide context for further research.
- **Trade planning.** The watchlist is stored in the current browser. The position size calculator models manually entered entry, stop, target, loss budget, position cap, fees, and slippage. For Binance Spot longs it uses the reported quantity increment and flags the reported minimum order value when available. Actual fills can differ from the entered prices.

The new routes are `GET /api/market-overview?market=...`, `GET /api/session-movers?market=...&mode=...`, `GET /api/trade-context?market=...&symbol=...`, and `GET /api/research?market=...&symbol=...`. Missing fields are shown as unavailable. Exchange-level stock order books, halt status, broker borrow/locate availability, and guaranteed real-time stock quotes require other feeds.

## Strategy lab

The dashboard's Strategy lab evaluates configurable entry rules and runs a single-symbol historical simulation on the same provider candles as the charts. Select a market and symbol, set the history window and candle interval, then choose **Evaluate rules & backtest**.

Entry triggers include MACD signal-line crossover, fast/slow EMA crossover, and a close beyond the preceding breakout range. Optional filters require EMA trend alignment, session bar VWAP alignment, an RSI band, and a minimum volume ratio. Short RSI limits mirror the long limits around 50. Indicator warmup uses only the selected sample, and signals use completed candles.

Risk controls include equity-based risk per trade, an exposure cap, quantity increments and minimum order value, modeled percentage fees and slippage, minimum net reward/risk, daily trade and loss limits, cooldown, and a drawdown circuit breaker. Exits include ATR or percentage stops, a target in risk units, break-even, ATR trailing, opposite rules, time in trade, and exchange-local session clocks. Review the stock clock settings when switching markets. Daily candles require session exits to be disabled.

Settings are saved in the current browser and can be imported or exported as JSON. The latest completed bar shows each rule's result and indicator values. Matched rules show a reference position plan. The historical report includes an equity curve, signal matches, trade log, modeled P&L, drawdown, win rate, profit factor, and average R. Export a run to retain its exact settings and calculations. An optional one-minute monitor refreshes the analysis while the page is visible.

After evaluating your rules, **Start paper session with evaluated rules** creates a forward paper ledger. The server checks for new completed candles every minute, retains the initial indicator warmup, and appends future observations. It excludes earlier entries and any next-candle open preceding the session's creation time. Modeled entries, stops, targets and account limits use the saved settings. A session continues while the server runs and resumes from its stored ledger after a restart. Processing after an interruption models the subsequently received candles at bar resolution.

Paper history is stored locally in `data/paper.sqlite3`. One paper session runs at a time. The dashboard shows realized equity, marked equity, open positions, observed timestamps, pending signals and the ledger. Stopping a session models a close at its last stored candle, whose timestamp may be old. Provider failures retain state for retry. A data gap that prevents reliable replay changes the session to **needs_review**, and the capacity limit is 20,000 bars. Review and export it before starting a replacement session. Each new session has its own capital.

The paper endpoints are `POST /api/paper/start`, `GET /api/paper`, `GET /api/paper/{id}`, and `POST /api/paper/{id}/stop`.

`POST /api/strategy/evaluate` accepts market, symbol, range, interval, optional custom dates, and a settings object. Signals form at bar close, with simulated entry at the following bar open. Stop gaps use the opening price, ambiguous candles resolve stop first, and trailing/break-even changes apply on the next bar. Positions still open at the sample end are valued with an end-of-sample close. The execution model and data timestamps are shown with every report.

All defaults are editable examples. Historical results are hypothetical and depend on the selected sample, data quality, costs and fill assumptions. Short availability, portfolio-wide exposures, market impact, variable spreads, taxes and broker orders require separate handling. Monitoring refreshes research signals and historical simulations. Broker execution is a separate integration.

## Strategy Lab alerts

Strategy Lab (`/lab`) pushes paper fills, halted or diverged paper sessions, the emergency kill switch and critical or warning health alerts to Telegram and/or a webhook. Configure channels in the server environment before starting it; they are never sent to the browser:

```bash
STRATEGY_LAB_TELEGRAM_BOT_TOKEN=...   # from @BotFather
STRATEGY_LAB_TELEGRAM_CHAT_ID=...     # your chat or group id
STRATEGY_LAB_WEBHOOK_URL=https://...  # optional: receives JSON {key, severity, title, message, time}
```

Open **System monitoring** to see the configured channels, send a test alert and review the delivery log. The same alert is not repeated within 30 minutes.

## Chart interaction

Every page uses the same chart (`app/static/tv/`): 29 indicators with editable settings, 13 drawing tools, seven candle styles, date ranges, replay, chart settings and full screen. Indicator formulas match the ones the NSE backtests use, checked by `tests/test_chart_indicators.py`. See the [user guide](docs/USER_GUIDE.md#4-use-the-interactive-chart).

Charts are drawn with [TradingView Lightweight Charts](https://www.tradingview.com/lightweight-charts/) 5.4.0, used under the Apache 2.0 licence and stored in `app/static/vendor/`. This project is not connected to TradingView.

`GET /api/chart` accepts `market`, `symbol`, `range`, and an optional `interval` from one minute to one month where supported. Custom ranges use inclusive `start` and `end` dates in `YYYY-MM-DD` format. Binance supplies spot candles and Yahoo Finance supplies stock candles. A point's day change compares its close with the previous session close when available.

```bash
docker build -t momentum-desk .
docker run --rm -p 8000:8000 momentum-desk
```

## Data coverage

| View | Source and coverage | Timing |
| --- | --- | --- |
| Crypto gainers | Binance USDT pairs excluding known stablecoins; minimum $1M quote volume | Rolling 24-hour change; quote close time |
| NSE gainers | Yahoo equity screener, NSE exchange | Regular-session quotes; may be delayed |
| US gainers | Yahoo equity screener, Nasdaq / NYSE / NYSE American | Regular-session quotes; may be delayed |
| 60-day gainers | Daily candles for screened liquid Binance pairs and liquid Yahoo-listed equities, plus the stock watchlists | Latest completed session, with baseline and end dates shown |
| Momentum | Binance candidates and curated NSE / US watchlists in scanner.py | Crypto rolling 24h; stocks daily candles |

Gainers show the ten highest positive changes in provider coverage, without the momentum price restrictions. No promise of complete exchange coverage or guaranteed real-time stock data is made. Outside trading hours the latest session remains visible with its quote time. Quotes can contain corporate-action distortions. Turnover is an estimate of price times share volume for stocks, in millions of local currency. Crypto turnover is actual quote volume in USDT millions.

`GET /api/gainers/60d` reports 60-calendar-day price performance. For each market it takes the latest completed session and divides its close by the last trading close on or before the cutoff, then subtracts 1 and multiplies by 100. The board compares securities with sufficient history and reports its actual coverage. Stock returns use Yahoo's split-adjusted close without dividends. On the first request, each market may show a loading state while its history is fetched.

Historical coverage includes up to 80 liquid Binance USDT pairs and up to 50 liquid screener picks per stock market plus the existing watchlists. Rankings are cached for 30 minutes. Each market reports its coverage and refresh state independently.

Momentum filters: crypto $0.05-$20, $5M volume, +3%; NSE INR20-INR500, 300k shares, above +0.5%; US $1-$20, 500k shares, +2%. RVOL compares current volume with 14 completed daily sessions. Intraday stock volume is partial; crypto uses a rolling window against calendar days. Scores are heuristic, with each market ranked separately. Float, headlines and bid/ask are available in symbol research where the provider supplies them.

## Refresh and failures

`GET /api/scan` immediately returns a snapshot, or a loading response during the first scan. One background scan runs per process; requests share it. A new scan starts on a request after the 60-second cache expires. Failures retry after 15 seconds. Each failed section retains its last successful results for at most 15 minutes and is explicitly marked stale; older rows are hidden. A stalled scan does not prevent cached HTTP responses. The dashboard polls during refresh and normally checks once per minute. Turning auto refresh off stops periodic checks, although an already requested scan is polled until complete.

`GET /health` reports process health and snapshot availability, not provider readiness. API timestamps use UTC; the browser displays local times. Error details are kept out of public responses. Stock gainers are provider quotes, not a licensed exchange streaming feed. Regional restrictions and rate limits can interrupt feeds.

The cache is in memory and resets on restart. Run one web worker for this small deployment. Multiple instances need a shared snapshot store and a single scheduled scanner to avoid multiplying provider traffic. Provider calls have timeouts, but total scan duration can exceed an individual timeout because symbol requests run in batches. No trading orders or account connections exist.

## Files

- app/main.py: HTTP routes, background refresh, cache and stale data policy
- app/scanner.py: providers, filters, scoring and gainers
- app/charts.py: symbol history, time frames, and chart returns
- app/gainers.py: 60-day ranking and history cache
- app/market_overview.py: benchmark quotes, official reference links, and session mover endpoint
- app/trade_context.py: session statistics, opening ranges, and liquidity and volatility metrics
- app/research.py: provider company information, quotes, events, and headlines
- app/static/: responsive dashboard and interactive charts
- tests/: provider parsing, rankings, isolation, cache and stale expiry tests
- docs/screenshots/: dashboard captures

Strategy Lab's [audited optimizer](docs/STRATEGY_LAB_OPTIMIZER.md) is available at `/lab#optimizer` for registered training-only grid, seeded random and Bayesian searches. Track implemented features, acceptance evidence and remaining platform requirements in [PROGRESS.md](PROGRESS.md).

[Conditional Monte Carlo and block-bootstrap analysis](docs/STRATEGY_LAB_SCENARIOS.md) is available at `/lab#scenarios` for immutable training-equity results, with explicit adequacy gates, complete path audits and exact scenario replay. These results describe model-conditional scenarios and do not establish future profitability.

[Execution stress testing](docs/STRATEGY_LAB_STRESS.md) at `/lab#stress` reruns fees/slippage/spreads, isolated symbols and causal regime-entry cases after proving baseline financial reproduction. It separately reconciles the unchanged baseline's PnL by prior-known regime context and retains every invalid, duplicate and inactive case.

[Repeated-experiment audits](docs/STRATEGY_LAB_MULTIPLE_TESTING.md) at `/lab#multiple-testing` cover one optimizer family or the complete study training census. They retain all attempts, reconcile repeated executions as aliases, separate incompatible windows, and calculate conditional DSR/CSCV where evidence permits. Short, incomplete, adaptive or unregistered combined-family evidence stays unavailable; replay does not certify independence or future profitability.

No API keys or mock data are required. For sustained production use, select licensed feeds with the required exchange entitlements and add centralized scan storage, deployment monitoring and access controls as appropriate.
