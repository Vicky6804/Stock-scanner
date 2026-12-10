# Momentum Desk

FastAPI day-trading research workspace for Binance Spot USDT pairs, NSE equities, and major US listed exchanges. It includes interactive price charts, market movers, session analytics, and symbol research.

## Run

Python 3.11 or newer:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Run tests with `python -m unittest discover -s tests -v`.

## Day-trading workspace

- **Market context.** Benchmarks update with the selected market, alongside links to exchange calendars, official announcements, economic release schedules, and the US trading halts page. The movers board switches between session gainers, losers, and most active. Stock activity ranks by shares traded and Binance activity ranks by rolling quote volume. Price and move filters narrow the displayed rows.
- **Session snapshot.** Select a symbol to see its latest observed price, session range, opening gap, prior-session levels, 14-session ATR, and volume versus the average of 20 completed sessions. The full-day volume ratio can compare a partial session with full sessions. For stocks, same-time relative volume uses the same number of completed five-minute bars from recent sessions when enough matching history exists. US premarket and after-hours summaries appear when Yahoo provides the bars and session boundaries. Binance uses a UTC day.
- **Chart levels.** The 1D chart can overlay the prior high, low and close, completed 5- and 15-minute opening ranges, and session VWAP where available. Stock VWAP estimates typical price weighted by five-minute share volume. Binance VWAP divides cumulative quote volume by base volume.
- **Research.** Stock company data, reported float and shares outstanding, bid and ask, earnings windows, corporate actions, and publisher headlines are shown when available. Binance Spot provides top-of-book quotes and pair details, with direct links to its announcements. Yahoo Finance Search supplies matched headlines and covers Bitcoin, Ether, and Solana through their underlying asset symbols. Quote times, receipt times, and retrieval times are labeled separately. Earnings estimates can change, and headlines can provide context for further research.
- **Trade planning.** The watchlist is stored in the current browser. The position size calculator models manually entered entry, stop, target, loss budget, position cap, fees, and slippage. For Binance Spot longs it uses the reported quantity increment and flags the reported minimum order value when available. Actual fills can differ from the entered prices.

The new routes are `GET /api/market-overview?market=...`, `GET /api/session-movers?market=...&mode=...`, `GET /api/trade-context?market=...&symbol=...`, and `GET /api/research?market=...&symbol=...`. Missing fields are shown as unavailable. Exchange-level stock order books, halt status, broker borrow/locate availability, and guaranteed real-time stock quotes require other feeds.

## Charts

Select a symbol from a results table or enter a ticker for the active market. Choose a preset or enter custom dates, then move across the chart to inspect a bar. Select two points to compare their closing prices. The range return compares the first and last available closes in the selected window. Dates without trading use the available bars within the range. Older intraday history depends on provider retention, and long windows use coarser bars. To inspect a specific older day, narrow the date range and use daily bars.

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

No API keys or mock data are required. For sustained production use, select licensed feeds with the required exchange entitlements and add centralized scan storage, deployment monitoring and access controls as appropriate.
