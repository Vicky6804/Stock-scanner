# NSE intraday strategy research — progress

Last updated: 2026-12-25 (morning).

## Where things stand

There are two separate pieces of work.

| Work | Status |
|---|---|
| **A. Strategies for the dashboard's momentum shortlist** (24–25 Dec 2026) | **Finished. Nothing found has been shown to make money on new days.** |
| **B. The staged brief**, strategies S1–S10, Stages 0–7 | **PAUSED during Stage 4.** No results have been judged yet. |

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
| 1 Jan – 23 Dec 2025 | Part A. S1–S10 have not been run on them, but part B's 2025 test quarters are no longer fully blind. |
| 25 Nov – 24 Dec 2026 | Part A. **21 of these 22 sessions are inside the locked year of Stage 6.** |

Two more things to know:

- Older candles only fed indicators: 1-minute from 27 Nov 2024 and Oct 2026, daily from 4 Nov 2024 and Aug 2026.
- The dashboard's saved daily candles also cover the rest of the locked year, because they come in one download. No trade was tested on those days.

### Next

1. No more searching on these 265 days: it can only find luck.
2. From 28 Dec 2026, new sessions can be checked with the "New days" button. The team is expected to keep losing.
3. Before Stage 6, decide what to do with the 21 used sessions. Leaving them out is the clean choice.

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

## Where it stopped

- `run_pass.py base`, then `run_pass.py delay1 --delay 1`, were running over all 833 stocks (about 15 minutes each) when work paused. They wrote to the **scratchpad copy**, which may be gone. **Rerun them.**
- Stages 3, 4 and 5 have **not produced any results yet**. Nothing has been judged.

## How to continue

The data (about 1 GB) is not in git. Rebuild it from the repo root:

```powershell
$py = ".\.venv\Scripts\python.exe"
cd research\nse_intraday
& $py s1_daily.py ..\..\data\archive-nse\catalog.json   # ~10 min, writes store/daily.pkl, universe.json
# build store/dailymeta.npy (snippet below), then:
& $py s0_bars.py 6                                        # ~25 min, writes store/bars5/*.npz + frozen_days.json
& $py run_pass.py base                                    # candidate trades, all 187 variants
& $py run_pass.py delay1 --delay 1                        # Skeptic: entries one candle later
& $py stage34.py base                                     # Stage 3 + Stage 4 tables (walk-forward)
& $py stage5.py specs                                     # +/-20% settings for the chosen variants
& $py run_pass.py pm08 --specs store/specs_pm08.json
& $py run_pass.py pm12 --specs store/specs_pm12.json
& $py stage5.py random 100                                # random-entry runs
& $py stage5.py report <total_variants_tried>             # pass marks, deflated Sharpe, bootstrap, splits
```

The `dailymeta.npy` snippet (run once inside `research/nse_intraday`, after `s1_daily.py`):

```python
import pandas as pd, numpy as np, json
d = pd.read_pickle('store/daily.pkl'); uni = json.load(open('store/universe.json'))
d = d[d.sym.isin(uni)].copy(); g = d.groupby('sym')
d['prev_h'] = g.h.shift(1); d['prev_l'] = g.l.shift(1); d['dint'] = d.day.dt.strftime('%Y%m%d').astype(int)
out = {s: dict(day=x.dint.values.astype(np.int32), elig=x.eligible.values, prev_c=x.prev_c.values,
               prev_h=x.prev_h.values, prev_l=x.prev_l.values, med20=x.med20_prev.values) for s, x in d.groupby('sym')}
np.save('store/dailymeta.npy', out, allow_pickle=True)
```

Note: `s0_bars.py` writes NIFTY last. To test the engine before it finishes, NIFTY can be built separately.

## Still to do

1. Stage 3/4 tables. Walk-forward: tune on 12 months, test on the next 3, roll 3. Test quarters are 2023Q1–2025Q4. Settings are picked from a stable region (grid-neighbour smoothed train P&L, at least 30 train trades).
2. Stage 5 attacks:
   - `stage5.py` covers doubled slippage, one-candle delay, ±20% settings, removing the best 5 days and the best stock, splits by year, side and regime, random entries, bootstrap and deflated Sharpe.
   - **Still needed:** separate Skeptic and Risk Manager sub-agents. The Skeptic audits the code for lookahead and hand-checks 10 random trades against raw 1-minute data. The Risk Manager checks sizing, limits and correlation.
3. Show a short table after each stage, then **ask the user before Stage 6**.
4. Stage 6: run once on the locked year, with code and settings frozen. Run the pass with `--end 20261224` and slice the dates from 20251224. Pass = profitable, PF > 1.15, drawdown < 15%.
5. Stage 7 ranking, the correlation filter (> 0.6), a combined portfolio, the final report, and a 60-day paper-trading plan.

## Running log of tests

- Stage 0 audit: 13 symbols, full range (integrity only).
- Engine test: 4 stocks × 187 variants (plumbing only, no judgement).
- `stage34.py` appends every variant's result to `store/log.md` when it runs.
- Part A, 24–25 Dec 2026: 377 variants of the first strategies, 25.1 million single strategies, 13.9 million and 1.6 million team rules, 2,496 rankings and about 40 model settings on 78 days. The team of six ran once on 187 days. Then 4.8 million team rules and one model ran once on all 265 days.
