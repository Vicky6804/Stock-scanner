# Trading picks from the momentum shortlist

Run on 26 December 2026. The question: at 9:55 or later, can a few stocks be picked from the shortlist and traded at a profit? **Not with anything tried here.** Most plans came out near zero before charges and lost money after them.

All tests buy only, with ₹50,000 per stock and no leverage. The signal is a closed 1-minute candle, the entry is the next open, and everything closes at 15:15. Charges are about ₹53 per round trip (0.106%). Slippage is not included.

## All 20 stocks from the 9:55 list

SMA 5/10 cross, entries from 10:00, 0.6% target, no stop. 12 Nov – 24 Dec 2026, 30 days:

- 1,267 trades, 62.7% won, −₹27,146 before charges and −₹93,358 after.
- An average win was ₹276 and an average loss ₹524.
- Buying the same stocks before 9:55 looks very profitable (87% won), but that is hindsight: they are on the 9:55 list because they had already risen.
- Nothing known at 9:55 separated winners from losers, on these days or on 242 days of 2025. 32 simple ways of picking two stocks all lost after charges in both periods.

`additions.py` replays 2,880 set-ups on both periods. After charges:

| Change | 30 days | 2025 (242 days) |
|---|---|---|
| None | −₹93,569 | −₹6,51,878 |
| Stop loss 0.5% | −₹1,98,639 | −₹15,50,573 |
| One trade per stock | −₹46,151 | −₹3,76,903 |
| Only with Nifty above yesterday's close and the price above VWAP | −₹32,171 | −₹2,71,418 |

One of the 2,880 made money in both periods, no better than luck.

## Four stocks at 9:55

Picking rules, fixed before any result was seen: price ₹100–3,000, up 1–4%, relative volume 2x or more, 0–1% above VWAP, within 0.75% of the day's high, ₹20 crore traded. Highest relative volume first. Exits: 0.6% target, 0.3% stop, 0.3% trail from 0.45% profit.

| 30 days | Trades | Won | Before charges | After charges |
|---|---|---|---|---|
| No limit on trades | 959 | 36% | −₹14,612 | −₹64,890 |
| One trade per stock | 120 | 41% | +₹660 | −₹5,636 |

## One stock at each time

The same picking rules on the list as it stood at that moment, one trade each, 0.7% target. After charges:

| Plan | 28 Sep – 11 Nov 2026 | 12 Nov – 24 Dec 2026 |
|---|---|---|
| SMA 5/10, every half hour 10:00–12:30 | −₹5,198 | −₹7,288 |
| The same with a 0.3% stop | not run | −₹8,764 |
| MACD 12/26/9, every half hour | −₹6,264 | −₹11,694 |
| SMA 5/10, every hour 10:00–14:00 | +₹1,094 | −₹3,707 |
| MACD 12/26/9, every hour | −₹1,583 | −₹11,489 |

Hourly SMA came closest. It was chosen after seeing both periods, so only new days can test it.

Figures come from the platform's strategy tester where it was run, otherwise from the replay in `picks.py`. The two differ by a few hundred rupees at most on the one-trade plans.

## Dates used

28 September – 11 November 2026 is now used as well, at the owner's request. Still unseen: 28 December 2026 onward.

## Running it again

From the project folder. Lists take about two minutes for 30 days with six parts side by side.

```bash
r=research/nse_shortlist/picks; H=10:00,10:30,11:00,11:30,12:00,12:30
for i in 0 1 2 3 4 5; do python $r/lists.py 2026-09-28 2026-11-11 --times $H --part $i/6 & done; wait
python $r/picks.py 2026-09-28 2026-11-11 --times $H --entry macd --tester
for i in 0 1 2 3 4 5; do python $r/lists.py 2026-11-12 2026-12-24 --times 09:55 --part $i/6 & done; wait
python $r/picks.py 2026-11-12 2026-12-24 --per-time 4 --target 0.6 --stop 0.3 --trail 0.3 --arm 0.45 --tester
for i in 0 1 2 3 4 5; do python $r/lists.py 2025-01-01 2025-12-23 --times 09:55 --part $i/6 & done; wait
python $r/additions.py
```

In the tester, a MACD or SMA algo also sells on the opposite cross unless that box is unticked. These tests have it off.

These scripts only read market data. Nothing here places orders.
