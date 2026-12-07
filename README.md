# Momentum Scanner

A FastAPI dashboard that ranks live Binance Spot USDT pairs and selected NSE stocks by momentum. It applies price, liquidity, daily change, relative volume, and intraday high hold filters. The dashboard shows the five highest scoring results from each market.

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

Open <http://127.0.0.1:8000>. The dashboard requests a scan on load and can refresh every 1, 5, or 15 minutes. `GET /health` checks that the web server is running; `GET /api/scan` performs a fresh scan and returns JSON. For command line JSON output, run `python -m app.scanner`.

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

The score is capped at 100 and weights RVOL, change, liquidity, price range, and high hold. It is a heuristic ranking, not a backtested signal. Crypto uses a rolling 24 hour ticker and NSE uses daily candles; their values are not directly comparable. NSE data may remain on the previous session outside market hours. Provider outages, rate limits, regional restrictions, and symbol changes can interrupt scans.

## API response

`GET /api/scan` returns a timestamp, elapsed seconds, and `crypto` and `indian_stocks` arrays. Each row includes symbol, market, price, currency, change percentage, RVOL, volume, turnover, daily high/low, high hold, score, signals, and an optional risk flag. The arrays may be empty when nothing meets the filters.

## Growing the project

Keep provider requests and parsing in `app/scanner.py` for now. As more markets are added, split each provider into its own module and keep scoring in a separate module. Add a persistent cache and background jobs before serving many concurrent users: each `/api/scan` request currently fetches fresh data and can make multiple external requests. Add authentication and request limits before exposing the API publicly.

## Notes

- The NSE universe is a curated list in `app/scanner.py`, not every listed NSE stock.
- No API keys or mock data are required.
- Local reference documents are not needed to run the application.
