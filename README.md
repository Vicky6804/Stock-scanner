# Momentum Scanner

A FastAPI dashboard that ranks live Binance Spot USDT pairs and selected NSE and US stocks by momentum. It applies price, liquidity, daily change, relative volume, and intraday high hold filters. The dashboard shows the five highest scoring results from each market.

This is a research tool, not trading advice. Data can be delayed or unavailable, and a high score does not predict a profitable trade.

## Project layout

```text
app/
  main.py           FastAPI routes
  scanner.py        Market fetch, filters, and scoring
  static/index.html Dashboard
docs/
  screenshots/      UI screenshots
  reference/        Local research PDFs (excluded from Git)
Dockerfile          Container entry point
requirements.txt    Python dependencies
```

The reference PDFs are kept locally and excluded from Git because their redistribution rights are unclear. The scanner has no runtime dependency on them.

## Run locally

Use Python 3.11 or newer. From the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. The dashboard requests a scan on load and can refresh every 1, 5, or 15 minutes. `GET /health` checks that the web server is running; `GET /api/scan` returns a scan cached for up to 60 seconds. Concurrent requests share one scan within a server process. For command line JSON output, run `python -m app.scanner`.

On macOS/Linux, use `python3 -m venv .venv`, `source .venv/bin/activate`, and `python -m uvicorn app.main:app --reload`.

## Run with Docker

```bash
docker build -t momentum-scanner .
docker run --rm -p 8000:8000 momentum-scanner
```

This starts the app on port 8000. It does not publish it to the internet. A GitHub repository stores the code; hosting the live dashboard requires a separate server or platform that runs Python and permits outbound calls to Binance and Yahoo Finance.

## Data and scoring

| Market | Source | Initial filter | RVOL baseline |
| --- | --- | --- | --- |
| Crypto | Binance public Spot REST API | USDT pairs, $0.05–$20 price, at least $5M 24 hour quote volume, at least +3% 24 hour change | Current 24 hour quote volume divided by the average of up to 14 completed daily candles |
| NSE | Yahoo Finance through `yfinance` | Curated symbols, ₹20–₹500 price, at least 300,000 shares, above +0.5% vs previous close | Latest daily share volume divided by the preceding 14 sessions' average |
| US | Yahoo Finance through `yfinance` | Curated common stocks, $1–$20 price, at least 500,000 shares, at least +2% vs previous close | Latest daily share volume divided by the preceding 14 sessions' average |

The score is capped at 100 and weights RVOL, change, liquidity, price range, and high hold. It is a heuristic ranking, not a backtested signal. Crypto uses a rolling 24 hour ticker; NSE and US stocks use daily candles. Scores across markets are not directly comparable. Stock data may remain on the previous session outside market hours. Daily RVOL compares the latest session's share volume to the preceding 14 sessions; during an open session, this is a partial-day comparison and may understate activity. Provider outages, rate limits, regional restrictions, and symbol changes can interrupt scans.

## API response

`GET /api/scan` returns a timestamp, elapsed seconds, a `cached` flag, an `errors` object, and `crypto`, `indian_stocks`, and `us_stocks` arrays. Each row includes symbol, market, price, currency, change percentage, RVOL, volume, turnover, daily high/low, high hold, score, signals, and an optional risk flag. An empty array with no market error means nothing met the filters; an entry in `errors` means that market's provider failed.

## Growing the project

### Reliability and scaling roadmap

The current design is suitable for a small dashboard. `GET /api/scan` starts a scan when its in-process 60-second cache expires, then waits for all three markets. Concurrent requests share work within one process, but each worker or server has its own cache and can make the same provider calls. A slow provider therefore delays responses, and adding web workers can multiply traffic to Binance and Yahoo Finance.

Implement the following in order:

1. **Separate scanning from requests.** Run scans on a schedule in one worker. Store the latest completed result, scan time, provider status, and duration in a shared store such as Redis. Let web workers serve that snapshot immediately. Keep the last successful result during a temporary provider failure and show its age and affected market clearly. Set a maximum acceptable age so old data is never presented as current.
2. **Bound provider work.** Set explicit timeouts for every outbound call, including the NSE Yahoo download. Limit concurrent calls, add bounded retries with backoff for transient failures, and stop retrying during sustained rate limits. Reuse HTTP connections where supported. Binance currently makes up to 26 requests per scan: one ticker request and up to 25 daily-candle requests. Check provider quotas and terms before increasing scan frequency or the symbol universe.
3. **Make failures visible.** Record per-market success, failure, duration, and last successful scan. Log exceptions with enough context to diagnose a provider failure while keeping the public API error messages safe. Add a readiness check that verifies the shared store and snapshot freshness; `/health` currently confirms only that the web process responds.
4. **Protect the public API.** Add request limits and, if the dashboard is not meant to be public, authentication. Set deployment resource limits and run multiple stateless web workers only after scan state is shared. Keep the scheduled scanner single-owner through a job queue or distributed lock.
5. **Validate before increasing load.** Add tests for cache expiry, overlapping requests, provider timeouts, partial-market failure, stale snapshots, and recovery. Load-test the snapshot-serving endpoint and measure response latency, provider request count, error rate, and snapshot age. Increase users or scan frequency only after those measures meet targets.

Data quality needs separate validation. Crypto uses a rolling 24-hour ticker against completed daily candles, so its RVOL is not a like-for-like time window. NSE and US results use daily candles and can reflect the previous session after market close. Record historical snapshots and measure forward returns, drawdown, and turnover before treating the hand-selected scores as predictive.

## Notes

- The NSE universe is a curated list in `app/scanner.py`, not every listed NSE stock.
- The US universe is a curated watchlist in `app/scanner.py`, not every listed US stock. It does not verify free float, exchange listing status, or real-time premarket activity.
- No API keys or mock data are required.
- Local reference documents are not needed to run the application.

## Two candidate profiles

The dashboard selector offers custom momentum and strict intraday evidence modes.
Stock prices must be positive and at most ₹500 (NSE) or $50 (US). Zero prices
are invalid. The universe remains the curated watchlists, not every listing.
Custom mode requires RVOL >= 1.5 and positive change, in addition to the existing
market volume thresholds. It displays reported float and headlines from the last
24 hours where available. Missing evidence is explicitly unknown.

Strict mode additionally requires RVOL >= 2, change between 2% and 20%, high hold
>= 75%, at least three five-minute regular-session bars, a latest bar no more than
15 minutes old, price above the session VWAP estimate, a recent headline, and
reported float below 20 million shares. These are provisional research thresholds,
not validated trade recommendations. News presence is not sentiment or catalyst
verification. Crypto strict results are empty until crypto intraday evidence is
implemented. Closed stock sessions normally produce no strict candidates.

Only the top five daily-ranked candidates per market are enriched to limit provider
traffic; this can miss eligible candidates elsewhere in the universe. Daily RVOL
is still a partial-day comparison rather than volume adjusted for time of day.
Yahoo float/news may be missing or delayed. Spreads, order-book depth, trading halts,
circuit limits, and execution costs are not verified. Do not interpret results as
guaranteed trades. Live provider behavior and performance have not been validated.
