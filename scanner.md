# How the Momentum Shortlist Works

The Momentum shortlist is built in `app/scanner.py` and shown by `app/static/dashboard.js`. It is a separate list from **Session gainers** and from the NSE Algo Studio (`/nse`). The server rescans about every 60 seconds (15 seconds after an error).

- **NSE** uses an intraday scanner, described first below. It aims at liquid stocks that could move 0.4%–1% during the day.
- **US and crypto** still use the original daily-candle scanner, described at the end. Neither was changed.

The shortlist lists **candidates to review. It does not give buy signals or place orders**, and the score has not been tested against historical returns.

---

## NSE intraday shortlist

### Data sources (checked live before implementation)

| What | Source | Why |
|---|---|---|
| Universe, price, day change, day high/low, traded value and volume | NSE index snapshot (`/api/equity-stock-indices`, NIFTY 500 by default) | Exchange data, one request covers ~500 stocks |
| **VWAP** | NSE traded value ÷ traded volume | The exchange's own session VWAP. It counts every trade, including the pre-open auction. |
| **Bid-ask spread** | NSE quote order book (best bid / best ask) | Read only for the final shortlist, only during the live session, and only if updated in the last 3 minutes |
| **5-minute bars** (TOD-RVOL, EMA, breakouts) | Yahoo Finance 5-minute bars, about 40 days | Real time (the last bar is seconds old). Only completed bars are used, so the bar still forming is dropped. |
| **Average daily traded value** | Yahoo Finance daily candles, 20 completed sessions | A liquidity baseline only, fetched once per day |

Checks run on live data on 22 Dec 2026:

- Yahoo 5-minute volume came to about 92–94% of the NSE total. The gap is the pre-open auction plus the bar still forming. TOD-RVOL compares Yahoo with Yahoo, so this cancels out.
- TOD-RVOL, EMA 9/20 and the opening-range high were recomputed independently with pandas from Yahoo's raw chart API. All matched exactly.

### Pipeline

1. **Universe.** Every EQ-series constituent of the configured NSE index, refreshed on every scan (dynamic, not a fixed list).
2. **Price.** ₹50–₹10,000. Below ₹50, one tick is a large share of a 0.4% move.
3. **Liquidity (hard filter).** The 20-session average daily traded value must be at least ₹30 Cr.
4. **Day change.** 0% to +4%. Stocks above +4% count as too extended.
5. **Choose which stocks get the 5-minute check.** Up to 120 stocks, ranked by today's traded value ÷ average daily value. At the same clock time this is a fair "busier than usual" ranking.
6. **Evaluate each stock** on 5-minute bars (the five criteria below).
7. **Rank** all qualifying stocks: those at or above the TOD-RVOL threshold first, then by score, then by liquidity.
8. **Spread (hard filter, live session only).** Rows with a best bid-ask spread wider than 0.10% are removed. Up to **20** rows are returned.

### The five criteria

| # | Criterion | Exact rule |
|---|---|---|
| 1 | **Liquidity** | 20-session average daily traded value ≥ ₹30 Cr (hard filter), and a live spread ≤ 0.10% where a fresh order book exists (hard filter). Higher average value also scores more. |
| 2 | **TOD-RVOL** | Today's cumulative volume up to the end of the last completed 5-minute bar ÷ the **median** cumulative volume up to the same clock time over the previous **20** sessions. Sessions that did not open at 09:15 are skipped, and at least 10 are needed. The condition is met at **≥ 1.5×** (configurable). |
| 3 | **VWAP** | Met when price is above the exchange session VWAP. |
| 4 | **EMA** | EMA 9 and EMA 20 on completed 5-minute closes, carried across sessions. Met when EMA 9 > EMA 20. |
| 5 | **Breakout** | Within the last 3 completed bars (15 minutes), a bar **closed above** either the first-15-minute opening-range high (09:15–09:30, which it must cross) or the high of the previous 6 bars (30 minutes), and price is still above that level. **Volume confirmation:** that bar's volume is ≥ 1.5× the median volume of the same 5-minute slot over the previous 20 sessions. A break without that volume is shown as "weak volume" and does not meet the condition. |

**Too extended (excluded):** up more than 4% on the day, or more than 1.5% above VWAP.

**Qualifying:** passes every hard filter and meets at least **2 of the 4** soft conditions (TOD-RVOL, VWAP, EMA, breakout).

### Score (0–100)

| Part | Points |
|---|---|
| Liquidity | 0–20: log scale, 0 at ₹30 Cr average value, full at ₹300 Cr |
| TOD-RVOL | 0–30: 0 at 1×, full at 3× |
| Above VWAP | 15 |
| EMA 9 > EMA 20 | 15 |
| Breakout | 20 with volume confirmation, 8 without |

### What the dashboard shows

Each NSE row shows: symbol, price, day change, TOD-RVOL (green when at or above the threshold), VWAP status (above or below, with the VWAP value and gap), EMA 9/20 status with both values, breakout status (level type, time, volume multiple, level), turnover (₹ Cr), score, and a ✓/✗ list of the four conditions with the live spread. Hover over the conditions for full names, average daily value and RVOL timing.

The description line above the table shows the session state, snapshot time, and how many stocks passed each stage.

When the market is closed, the scan uses the last completed session, with TOD-RVOL measured to 15:30 and no spread check. Before 09:20 IST it reports that it is waiting for the first completed 5-minute bar.

### Configuration

Every threshold lives in `NseMomentumConfig` in `app/scanner.py`. Override any of them with an environment variable before starting the server:

| Variable | Default |
|---|---|
| `NSE_MOMENTUM_INDEX` | `NIFTY 500` |
| `NSE_MOMENTUM_MIN_PRICE` / `NSE_MOMENTUM_MAX_PRICE` | 50 / 10000 |
| `NSE_MOMENTUM_MIN_AVG_VALUE_CR` | 30 |
| `NSE_MOMENTUM_MAX_SPREAD_PCT` | 0.10 |
| `NSE_MOMENTUM_TOD_RVOL_MIN` | 1.5 |
| `NSE_MOMENTUM_BASELINE_SESSIONS` / `NSE_MOMENTUM_MIN_BASELINE_SESSIONS` | 20 / 10 |
| `NSE_MOMENTUM_EMA_FAST` / `NSE_MOMENTUM_EMA_SLOW` | 9 / 20 |
| `NSE_MOMENTUM_BREAKOUT_LOOKBACK_BARS` | 6 (30 minutes) |
| `NSE_MOMENTUM_BREAKOUT_RECENT_BARS` | 3 (15 minutes) |
| `NSE_MOMENTUM_BREAKOUT_VOLUME_MULT` | 1.5 |
| `NSE_MOMENTUM_MIN_DAY_CHANGE_PCT` / `NSE_MOMENTUM_MAX_DAY_CHANGE_PCT` | 0 / 4 |
| `NSE_MOMENTUM_MAX_VWAP_EXTENSION_PCT` | 1.5 |
| `NSE_MOMENTUM_MIN_CONDITIONS` | 2 |
| `NSE_MOMENTUM_INTRADAY_CANDIDATES` | 120 |
| `NSE_MOMENTUM_LIMIT` | 20 |

Example (PowerShell): `$env:NSE_MOMENTUM_TOD_RVOL_MIN = "2"` and then start the server.

### Limits to keep in mind

- **Long side only.** It looks for upside momentum. Short setups are not scanned.
- **Universe.** Only indexes the NSE snapshot endpoint serves. `NIFTY 500` was verified; the total-market and F&O lists returned no data.
- **Yahoo dependency.** If Yahoo fails for some symbols, those are skipped and retried later. If it fails completely, the dashboard keeps the last good shortlist for up to 15 minutes and then shows an error.
- **First scan of the day** takes about 30–60 seconds because it downloads the daily liquidity baseline. Later scans take about 5 seconds.
- **No profitability claim.** Before trading these rules with real money, backtest them (for example in the Strategy Lab or NSE Algo Studio) and paper-trade them.

### Tests

`tests/test_nse_momentum_scanner.py` covers, offline:

- configuration parsing;
- dropping incomplete and out-of-session bars;
- TOD-RVOL (median, 20-session window, partial sessions, minimum history);
- slot volume median and the opening-range high;
- breakouts (confirmed, weak volume, failed, too old);
- every hard filter, the minimum-conditions rule, the score and the ranking;
- spread trust rules;
- a full scan with mocked data for both an open and a closed session.

---

## US and crypto shortlist (unchanged)

These use daily data and keep the **top 5** by score.

| | US | Crypto |
|---|---|---|
| Pool | 48 hand-picked small and mid caps | Every Binance USDT pair except stablecoins |
| Price | $1–$20 | $0.05–$20 |
| Volume | ≥ 500k shares | ≥ $5M (24h) |
| Up on the day | ≥ +2% | ≥ +3% |

- **RVOL:** today's volume ÷ the average of the previous 14 days. It isn't adjusted for time of day, so it reads low early in the session.
- **Score (`_score_candidate`):**
  - RVOL: up to 35 points;
  - % change: up to 25, with a penalty above +35%;
  - liquidity: up to 15;
  - price sweet spot: 15 points, or 5 outside it;
  - high hold (where the price sits in the day's range): up to 6;
  - an unused 4-point low-supply bonus.
- **Signal tags:** 🔥 RVOL 5×+, ⚡ RVOL 2×+ (2.5× for crypto), 🚀 / 📈 for big moves, 💪 when high hold is 75% or more.
- **Risk flags:** "Extended" above +30% for US and +45% for crypto.
