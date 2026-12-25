# NSE intraday strategy research — progress

Last updated: 2026-12-25 (afternoon).

## Where things stand

There are two separate pieces of work.

| Work | Status |
|---|---|
| **A. Strategies for the dashboard's momentum shortlist** (24–25 Dec 2026) | **Finished. Nothing found has been shown to make money on new days.** |
| **B. The staged brief**, strategies S1–S10, Stages 0–7 | **Finished at Stage 4: no edge found.** All 10 lost money on 2023–2025. The locked year was not opened for them. |

Part A comes first below. Everything from "The brief" onward is part B.

## A. Momentum-shortlist strategies (24–25 Dec 2026)

**Goal:** five or more strategies that together make close to 1% a day from 3–4 trades in 3–4 different stocks of the dashboard's momentum shortlist. One Rs 1,00,000 account, 5x intraday leverage, 1% risk per trade, after charges and 0.04% slippage a side. The shortlist changes all day, so every past day was tested on the list as it stood at each 5-minute close.

### What was tested

| Step | Candles | Days | Average day |
|---|---|---|---|
| Five single strategies, on the days they were chosen on | 5 min | 25 Nov – 24 Dec 2026 (22) | +0.49% to +1.01% |
| The same five, on days they had never seen | 5 min | 1 Oct – 23 Dec 2025 (56) | −0.41% to +0.08% |
| Wide searches: 25 million single strategies, teams, models, rankings, company news | 3, 5, 15 min | the same 78 | best that held up: +0.56% (a team of six) |
| **Team of six, rules frozen first, tested once** | 5 min | 1 Jan – 30 Sep 2025 (187) | **−0.43%** (−0.73 to −0.12) |
| **Last search, method fixed first: 4.8 million rules** | 3, 5, 15 min | all 265 | **−0.29%** (−0.57 to −0.00) |
| **Last search: a model that learns from every shortlist moment** | 5 min | all 265 | **−0.16%** (−0.40 to +0.08) |

### What was learned

- A stock is already up about 1.0% when it first appears on the list. From then to 15:10 it gains about 0.05% on average, and a round trip costs about 0.15%.
- Even before costs, the best picks made only about +0.2% a day with 5x leverage.
- A team near 1% a day would have shown up: hidden test teams worth +0.62% to +1.58% a day were all found. A small edge of about 0.4% a day or less can't be ruled out.
- A good backtest on the days used to choose the rules proves nothing. In hindsight the best team shows +0.86% a day over all 265 days, and scrambled data shows +0.58% to +0.81%.
- Not tested: the order book, limit-order entries, holding overnight.

### What was built in the platform (`/nse`)

- **Shortlist backtest:** algos can trade "each day's momentum shortlist" on 3-, 5- or 15-minute candles, up to 190 calendar days at a time (`app/nse_shortlist.py`).
- **Teams:** several algos share one account, with one trade per stock per day. The report shows what each strategy added.
- **Ready-made algos with their real results on the card:** five single strategies and the team of six, marked as failed (`app/nse_presets.py`).
- **Rules and exits:** 8 new indicators (change today, 5-day change, daily ATR %, volume against usual for the day so far and for this candle, highest and lowest of the last candles, last touch of an EMA), stops and trails in ATR, targets in multiples of the risk, and size by risk per trade.
- **"New days" button** in Backtest: tests a ready-made algo only on days after 24 Dec 2026.
- **Paper trading fixes:** waiting orders on the other side no longer block an order, and exits are always allowed.
- Two saved reports, "Team on unseen days", list every trade of the failed test.
- Checked on 25 Dec 2026: all 852 tests in 88 files pass.

Full write-up: [docs/NSE_SHORTLIST_STRATEGIES.md](../../docs/NSE_SHORTLIST_STRATEGIES.md). All research code: [research/nse_shortlist](../nse_shortlist/README.md). One-off browser checks of the pages: [scripts/ui_checks](../../scripts/ui_checks/README.md).

### Days that are no longer unseen

| Days | Used for |
|---|---|
| 1 Jan – 23 Dec 2025 | Part A, and then part B's test quarters. |
| 3 Jan 2022 – 31 Dec 2024 | Part B: S1–S10 chosen and judged on them. |
| 25 Nov – 24 Dec 2026 | Part A. **21 of these 22 sessions are inside the locked year of Stage 6.** |

Two more things to know:

- Older candles only fed indicators: 1-minute from 27 Nov 2024 and Oct 2026, daily from 4 Nov 2024 and Aug 2026.
- The dashboard's saved daily candles also cover the rest of the locked year, because they come in one download. No trade was tested on those days.

### Next

1. No more searching on these 265 days: it can only find luck.
2. From 28 Dec 2026, new sessions can be checked with the "New days" button. The team is expected to keep losing.
3. If the locked year is ever used, leave out the 21 used sessions.

# B. The staged brief

## The brief

The brief is a "head of NSE intraday research team" prompt:

- Find up to 5 strategies with the best walk-forward profit after costs, then confirm them on a locked final test.
- Settings: capital Rs 1,00,000, 1-minute data, long and short, intraday only, no leverage.
- Brokerage is the lower of Rs 20 or 0.03% per order. Full STT, exchange, SEBI, stamp and GST costs apply, plus 0.04% slippage per side.
- Work in stages 0–7, with fixed pass marks. "No edge found" is an acceptable answer.
- Ask again before Stage 6, the final test. Never place live orders.

## Done so far

### Stage 0 — data check (done, shown to the user, approved with "continue")

- **Source:** Upstox public historical API (`/v3/historical-candle`), no login needed. It has 1-minute candles for NSE equities and NIFTY 50 from **3 Jan 2022 to 23 Dec 2026**: 1,234 trading days. 2021 returns nothing.
- **Sample audit** (13 symbols): no missing days compared with NIFTY, no duplicates, 1 bad bar per stock (24 Jun 2024 09:15).
  - The API returns candles **newest first**; they must be sorted.
  - Timestamps mark the **candle start**. The session is 09:15–15:29.
  - Muhurat days have 60 bars; there are 7 weekend special sessions; NIFTY has a stray 09:07 bar on about 90 days in 2022.
- **Adjustment:** prices and volumes are split/bonus-adjusted (RELIANCE volume matches Yahoo within about 5%). Dividends are not adjusted. **Demergers are not adjusted**: TMPV falls 39.9% on 14 Oct 2025.
- **Survivorship bias is confirmed:** delisted and merged stocks are missing (HDFC Ltd returns no data). This must be flagged in the final report.
- **Circuit limits:** not in the data, so the "skip near circuit" rule cannot be applied.
- **Late-session change in the locked year:**
  - From Aug 2026 to 4 Dec 2026, the 15:15–15:28 bars are frozen and have zero volume.
  - From 7 Dec 2026, there are flat 15:30–15:39 bars plus a single 15:39 print, which looks like a closing auction.
  - Rule adopted: such days end at 15:15. Entries stop at 14:30 and exits happen at 14:55. This is detected automatically in `frozen_days.json`; the research period has none.
- **Locked final test:** **24 Dec 2025 – 23 Dec 2026**. It must not be used before Stage 6.
  - The engine cuts bars at `RESEARCH_END = 20251224`.
  - Part B has only run bar counts and integrity checks on the locked period, no returns or signals.
  - **Changed on 24 Dec 2026:** part A used 25 Nov – 23 Dec 2026 (21 sessions), so those days are no longer unseen.

### Stage 1 — daily stock list (data built)

- `s1_daily.py` fetched daily candles for all 3,000 catalog equities (about 10 minutes).
- Eligibility for a day uses only earlier days: previous close > Rs 100, and the previous 20-day median traded value > Rs 50 crore. Traded value = volume × typical price.
- 833 stocks are eligible on at least one day. Per research day: minimum 129, median 253, maximum 333. Yearly medians: 2022 162, 2023 176, 2024 283, 2025 281.
- `s0_bars.py` downloaded 1-minute data for the months each stock was eligible, plus the month before for warm-up: 18,873 requests in about 23 minutes. It converts them to clean 5-minute bars, one `.npz` per stock.
- RVOL = today's cumulative volume to the slot ÷ the mean of the same slot over the previous 14 sessions. In-play = the top 10 by RVOL with RVOL ≥ 1.5 (done in `wf.cross_filter`).

### Stage 2 — strategies, all coded in `engine.py`

There are 10 strategies and **187 variants** in total, each with at most 4 settings and at most 30 variants. Shorts mirror longs. Only the first signal per stock per day counts.

| # | Strategy | Settings grid | Variants |
|---|---|---|---|
| S1 | ORB; in-play top 10; close outside the range on the correct side of VWAP; entries until 11:30 | N∈{5,15} min, target k∈{1,2,3,EOD}R, stop m∈{1,1.5,2}×ATR | 24 |
| S2 | VWAP pullback; ADX>a; EMA9 above/below EMA20; low ≤ VWAP < close | a∈{20,25,30}, k∈{1,1.5,2,EOD}, m∈{1,1.5} | 24 |
| S3 | 15-min Supertrend(10,f) direction + 5-min EMA9/20 cross + ADX>a | f∈{2,3}, a∈{20,25}, exit∈{cross,2R,3R}, m∈{1.5,2} | 24 |
| S4 | Squeeze (BB inside KC in the last 6 bars) + Donchian-20 break + volume > vm × 20-bar average | kc∈{1.5,2}, vm∈{1.5,2}, k∈{1.5,2,3,EOD} | 16 |
| S5 | VWAP mean reversion; ADX<a, %B<0, RSI<r; target = VWAP | a∈{15,20}, r∈{25,30}, m∈{1,1.5,2} | 12 |
| S6 | Gap continuation; gap>g; RVOL at 09:30 ≥ rv; holds above the open after 15 min | g∈{1,2}%, rv∈{1.5,2.5}, stop∈{ATR, 15-min range}, k∈{1,2,EOD} | 24 |
| S7 | Gap fade; gap>g, RVOL<rv; breaks the 15-min low; target = previous close | g∈{1,2}%, rv∈{1.0,1.5}, m∈{1,1.5,2} | 12 |
| S8 | Previous-day high/low cross + slot volume > vm × 14-day same-slot average | vm∈{1.5,2,3}, k∈{1,2,3,EOD}, m∈{1,1.5} | 24 |
| S9 | Relative strength vs NIFTY at 10:15 (top/bottom n); break of the morning high/low; NIFTY on the same side of its TWAP; entries until 13:00 | n∈{3,5}, k∈{1,2,EOD}, m∈{1,1.5,2} | 18 |
| S10 | Late-day momentum; open→14:00 move > t and same side of VWAP; enter at 14:00 | t∈{0.5,1,1.5}%, m∈{1,1.5,2} | 9 |

### Stage 3 — engine (`engine.py`), identical for all strategies

- A signal is read on a completed 5-minute bar; entry is the next bar's open.
- 15-minute values come only from completed 15-minute bars.
- Stop and target are fixed at entry, with a default stop of 1.5 × ATR(14). If both are hit in the same bar, the stop wins. A gap through the stop fills at the open.
- No entries in the last 45 minutes; exit at the 15:10 open.
- Costs and slippage follow the brief.
- Sizing: risk Rs 500 per trade, position at most 33% of capital, at most 3 open positions.
- The day stops at −1.5% **realised**. Open positions then run to their own exits (simplification; noted for the Skeptic). When there are too many signals, the highest RVOL is taken first.
- One trade I checked by hand (360ONE, 3 May 2024, S1) matched exactly.
- A test on 4 stocks ran fine.

### Stage 4 — results (25 Dec 2026)

The judging rules were written down first, in [plan_5x.md](plan_5x.md). Settings are chosen on the 12 months before each quarter and judged only on that quarter: 12 quarters, 734 days, 2 Jan 2023 to 23 Dec 2025, 5-minute candles. The owner asked for 5x leverage, so there are two accounts: *5x* (the /nse shortlist account: 1% risk, 4 trades a day) and *brief* (no leverage).

Average per trading day in % of Rs 1,00,000, after charges and slippage:

| Strategy | 5x account | Before costs | With perfect fills (no slippage) | Trades a day | Won | Quarters in profit | Brief account |
|---|---|---|---|---|---|---|---|
| S9 Relative strength vs NIFTY | −0.08 | +0.24 | +0.05 | 2.1 | 39% | 3 of 12 | −0.07 |
| S6 Gap continuation | −0.15 | 0.00 | −0.08 | 1.6 | 38% | 2 of 12 | −0.06 |
| S5 VWAP mean reversion | −0.17 | 0.00 | −0.08 | 0.9 | 31% | 2 of 12 | −0.05 |
| S7 Gap fade | −0.19 | +0.12 | −0.03 | 1.7 | 31% | 3 of 12 | −0.06 |
| S1 Opening range breakout | −0.45 | +0.13 | −0.14 | 4.0 | 37% | 1 of 12 | −0.10 |
| S10 Late-day momentum | −0.47 | +0.21 | −0.13 | 4.0 | 39% | 1 of 12 | −0.17 |
| S3 Supertrend + EMA 9/20 cross | −0.61 | +0.10 | −0.25 | 4.0 | 29% | 1 of 12 | −0.33 |
| S4 Squeeze breakout | −0.73 | −0.02 | −0.35 | 4.0 | 28% | 1 of 12 | −0.38 |
| S2 VWAP pullback | −0.77 | −0.07 | −0.42 | 4.0 | 33% | 0 of 12 | −0.40 |
| S8 Previous-day high/low break | −0.96 | −0.26 | −0.57 | 4.0 | 25% | 0 of 12 | −0.46 |
| **Team**: each quarter, those that made money in the year before | −0.10 | +0.02 | −0.17 | 1.0 | 37% | 1 of the 5 it traded | −0.04 |

- **Even with hindsight** only 1 of the 187 settings ends above zero on the 5x account (S9, +0.02% a day).
- **S9 is the only lead.** Before costs it made +0.24% a day (95% range +0.07 to +0.41), but costs took 0.32%. With perfect fills it would have made +0.05% a day, which is too small to tell from zero.
- **Stage 5** has nothing to attack, because no strategy was positive. With entries one candle later, all 10 still lost.
- **Stages 6 and 7** were not run. The locked year stays closed for S1–S10.

### Checks made before looking at the results

- Data: 833 stocks, 222,388 eligible stock-days, 99.88% with candles (the gaps are cash-like ETFs). 89,700 candle closes match the dashboard's separate download with no difference.
- 120 random trades rebuilt from 1-minute candles with separate code: 119 the same. The other one is a rounding tie in the ADX; with prices rounded to the paisa both codes agree.
- Look-ahead: 199 signals recomputed with all later candles removed, all unchanged.
- Engine fix before the first run: a trade closed by its stop or target inside a candle frees its place only from the next candle.
- Download fix: `s1_daily.py` used to skip stocks silently when the provider refused requests (432 of 3,000 on the first try). It now retries and stops if anything is missing.

## How to run it again

The data is not in git: about 1 GB of candles, 2.6 GB with all candidate trades. From `research/nse_intraday`, in Git Bash:

```bash
bash run_all.sh 6                    # data and all candidate trades; the first download takes about an hour
python check_data.py; python check_trades.py
python stage34.py base               # the brief's own Stage 3/4 tables
python judge5x.py base 0.0004        # both accounts and the team; "base 0.0" = no slippage, "delay1 0.0004" = one candle later
```

## Next

1. No new settings on 2023–2025: they have now been seen.
2. The one open question is real entry costs. S9 with limit orders can be tried in paper trading; candles can't show whether a limit order would have been filled.

## Running log of tests

- Stage 0 audit: 13 symbols, full range (integrity only).
- Engine test: 4 stocks × 187 variants (plumbing only, no judgement).
- `stage34.py` appends every variant's result to `store/log.md` when it runs.
- Part A, 24–25 Dec 2026: 377 variants of the first strategies, 25.1 million single strategies, 13.9 million and 1.6 million team rules, 2,496 rankings and about 40 model settings on 78 days. The team of six ran once on 187 days. Then 4.8 million team rules and one model ran once on all 265 days.
- Part B, 25 Dec 2026: S1–S10, 187 settings, two accounts, walk-forward 2023 Q1 – 2025 Q4. Also run without slippage and with entries one candle later. Every setting is in `store/log.md` and `store/variants_*.csv`.
