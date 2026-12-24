# NSE intraday strategy research — progress

Last updated: 2026-12-24 (evening). Status: **PAUSED during Stage 4.** No results have been judged yet.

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
  - Only bar counts and integrity checks have touched the locked period. No returns or signals have been computed on it.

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
