# NSE momentum-shortlist strategies

Strategies for stocks on the NSE momentum shortlist, all on **5-minute candles**. They are in `/nse` under Algos: a team of six that shares one account ("Shortlist team"), and five earlier single strategies ("Shortlist: ...").

**None of these strategies has been shown to make money on new days.** The team looked like +1.6% a day on the days it was picked from and +0.56% a day in a fair test. On 187 days it had never seen, it lost 0.43% a day. A last search over all 265 days, with the method fixed in advance, found nothing either, and it would have found a team that makes close to 1% a day. Everything here is a record of what was tried, not something to trade.

## The team of six

One ₹1,00,000 account with 5x intraday leverage. At most 4 trades a day, each in a different stock. Results are after charges and slippage; the range is two standard errors either side.

| Days | What it measures | Average day | Trades | Days in profit |
|---|---|---|---|---|
| 1 Oct – 23 Dec 2025 | Hindsight: the team was picked on these days | +1.58% (+1.06 to +2.09) | 198 | 43 of 56 |
| 25 Nov – 24 Dec 2026 | Hindsight: the team was picked on these days | +1.63% (+0.78 to +2.49) | 84 | 17 of 22 |
| All 78 days | Fair test: each week is traded by a team picked on the other weeks | +0.56% (+0.03 to +1.10) | 292 | 48 of 78 |
| 1 Jan – 30 Sep 2025 | **Never seen:** tested once, with the rules frozen | **−0.43%** (−0.73 to −0.12) | 682 | 64 of 187 |

| Strategy | Side | Enters when all are true at the 5-minute close | Hours | Exit |
|---|---|---|---|---|
| VWAP reclaim after a dip | Buy | Close crosses above VWAP, MACD below 0, EMA 9 below EMA 20 | 10:00–13:00 | Stop 3 × ATR |
| Pullback in a fast mover | Buy | Up less than 1% today, daily ATR over 4%, EMA 9 above EMA 20, touched EMA 20 within the last 3 candles, close crosses back above EMA 9 | 10:00–11:30 | Stop and trailing stop 3 × ATR |
| VWAP lost in a fast mover | Short | Close crosses below VWAP, daily ATR over 4%, ADX over 35 | 10:00–13:00 | Stop 2 × ATR, target 2 × risk |
| Yesterday's low breaks | Short | Close crosses below yesterday's low, down over 5 sessions, daily ATR over 3% | 10:00–13:00 | Stop and trailing stop 3 × ATR |
| MACD cross on heavy volume | Buy | MACD crosses above its signal, day's volume over 4 × usual, RSI over 70 | 10:00–11:30 | Stop 3 × ATR, target 2 × risk |
| New one-hour low | Short | Close below the low of the last 12 candles, daily ATR over 4%, EMA 20 below EMA 50 | 10:00–13:00 | Stop 2 × ATR, target 2 × risk |

The two VWAP strategies need the stock on the list at that moment; the other four also accept one listed in the last 60 minutes. Everything closes at 15:10. Risk is 1% of capital per trade, and no new trades open once the day's closed loss reaches ₹2,000. The rules were frozen on 24 Dec 2026 at 23:07 IST.

### The test on unseen days

The rules and the way to judge them were written down before the test: a pass needed an average above zero with its whole range above zero, and the goal needed at least +0.80% a day. It failed.

- It lost in all three quarters: −0.61%, −0.11% and −0.56% a day. June (+1.11%) was the only month in profit out of nine.
- It lost ₹80,062 on ₹1,00,000 of capital: ₹34,907 before charges and ₹45,155 in charges. The profit factor was 0.74, and 38% of trades won. With 0.08% slippage a side it was −0.63% a day.
- The entries had no edge. From entry to 15:10, prices moved 0.08% against the trades on average, before any cost.
- All 682 trades were rebuilt from the raw candles by separate code, with no differences.

| Strategy | Trades | Won | % of capital a day |
|---|---|---|---|
| VWAP reclaim after a dip | 174 | 33% | −0.14 |
| Pullback in a fast mover | 227 | 35% | −0.16 |
| VWAP lost in a fast mover | 99 | 42% | −0.08 |
| Yesterday's low breaks | 69 | 41% | −0.05 |
| MACD cross on heavy volume | 59 | 46% | +0.01 |
| New one-hour low | 54 | 44% | −0.01 |

### Why it had looked good

- It was the best of dozens of searches over the same 78 days. Even its fair result (+0.56%) was one of many fair results looked at, and picking the best of those brings luck back in.
- The same search on 43 scrambled copies of the data, where nothing can work, also showed teams making +1.44% a day on average in hindsight. 7 of the 43 matched or beat the real team.
- The warning signs were there: the same search scored −0.50% on 3-minute and −0.24% on 15-minute candles, and the fair result came almost only from autumn (+0.76% a day, against +0.05% in the last month).

## The last search

Run once on 25 Dec 2026 on all 265 days (1 Jan – 23 Dec 2025 and 25 Nov – 24 Dec 2026). The method and the way to read it were written down first, using only made-up data. Each of the 13 months was traded only by what the other 12 months had chosen.

| Method | Average day | Days in profit | Before costs | Costs |
|---|---|---|---|---|
| Teams from 4.8 million rules on 3-, 5- and 15-minute candles | **−0.29%** (−0.57 to −0.00) | 102 of 265 | +0.20% | 0.48% |
| A model that learns from all 719,000 five-minute shortlist moments and trades the best-looking 3 to 4 a day | **−0.16%** (−0.40 to +0.08) | 117 of 265 | +0.14% | 0.30% |

- **Costs are only part of it.** With no brokerage, taxes or slippage at all, the best picks would have made about +0.2% a day with 5x leverage.
- **It is no better than chance.** The same search on four scrambled copies, where nothing can work, averaged −0.29% a day too (−0.55% to −0.05%).
- **A real team would have been found.** With five strategies hidden in scrambled data, worth +0.62%, +1.58% and +1.30% a day in three trials, the search scored +0.66%, +1.80% and +1.87%. Smaller ones can slip through: in rehearsals on 5-minute candles alone it found four of five hidden teams worth +0.43% to +0.88% a day and missed the smallest. So this rules out a team near 1% a day, not a small edge.
- **Hindsight still looks good.** The best team picked on all 265 days shows +0.86% a day. On scrambled copies that number is +0.58% to +0.81%, so it says nothing about new days.
- **What this does not cover:** information that is not in price, volume or the shortlist, holding overnight, and entries with limit orders.

## Everything that was searched

Fair scores are averages per day after costs, always on weeks or periods that the choice had not seen.

| Search | Fair score |
|---|---|
| Single strategies: 25 million combinations of entry, two filters, hours, stop and target, buy and short | −0.21% (five best), −0.30% (best one) |
| Spreading over the best 5 to 5,000 of those | −0.19% to −0.28% |
| Trading whatever worked in the last 3 to 20 days | −0.3% to −0.6% |
| Prediction models on 43 readings of the listed stocks | +0.06% at best |
| Teams from 14 million rules on 3-, 5- and 15-minute candles together | −0.54% |
| Prediction models on every liquid NIFTY 500 stock, 36 versions | −0.77% to +0.15% |
| 2,496 simple rankings, such as shorting the 4 biggest 5-day gainers, 9 versions | −0.97% to +0.82%; the +0.82% version did not survive small changes |
| Teams from the 1.6 million rules the platform can run on 5-minute candles | +0.56%, then **−0.43%** on 187 new days |
| The last search: teams from 4.8 million rules, 265 days | **−0.29%** |
| The last search: learning model, 265 days | **−0.16%** |

- **Company news** (NSE announcements with their release time) made no difference: listed stocks with fresh news did no better after costs than those without.
- **Would the 78-day searches have noticed a real strategy?** Only partly. With five real ones hidden in scrambled data, worth +0.82% and +1.19% a day in two trials, the wide team search scored 0.00% and +0.11% a day, against −0.72% with none hidden. That is why the last search used 265 days.

## The five earlier strategies

| Strategy | 25 Nov – 24 Dec 2026, 22 days, rules chosen here | 1 Oct – 23 Dec 2025, 56 days, unseen |
|---|---|---|
| Quiet base start | +0.87% a day (+0.14 to +1.60), 46 trades | **+0.08%** a day (−0.18 to +0.34), 60 trades |
| EMA 9/20 fresh cross | +0.49% (−0.07 to +1.06), 39 trades | −0.13% (−0.38 to +0.13), 58 trades |
| EMA pullback | +0.97% (+0.18 to +1.77), 57 trades | −0.18% (−0.50 to +0.14), 83 trades |
| MACD second wind | +1.01% (+0.01 to +2.02), 52 trades | −0.27% (−0.48 to −0.06), 58 trades |
| VWAP reclaim | +0.68% (−0.35 to +1.70), 68 trades | −0.41% (−0.80 to −0.02), 103 trades |

The rules were fixed before any 2025 result was seen. Quiet base start ranks first because of the 2025 days. On the month alone, EMA pullback was the steadiest: 17 of 22 days in profit, against 16 for Quiet base start and 12 for MACD second wind.

### Their rules

Shared by all five:

- The stock is on the shortlist when the 5-minute candle closes. EMA pullback and VWAP reclaim also accept a stock listed in the last 60 minutes, if it is up on the day.
- It is up less than 2% today, was up more than 2% over the previous 5 sessions, and its daily ATR is above 3%.
- Entries from 10:00 to 13:00 (from 10:15 for EMA pullback and VWAP reclaim). First signal per stock per day only.
- Risk 1% of capital per trade. Stop 3 × ATR(14), target 3 × the risk, everything closed at 15:10.
- At most 3 positions open and 4 trades a day. No new trades once the day's closed loss reaches ₹2,000.

| Strategy | Entry on the 5-minute close |
|---|---|
| Quiet base start | ADX(14) under 20, close above the high of the last 6 candles, close above VWAP |
| EMA 9/20 fresh cross | EMA 9 crosses above EMA 20, close above VWAP |
| EMA pullback | EMA 9 above EMA 20, last touch of EMA 20 at most 2 candles ago, close crosses back above EMA 9, close above VWAP |
| MACD second wind | MACD crosses above its signal while above zero, close above VWAP, EMA 20 above EMA 50 |
| VWAP reclaim | Close crosses above VWAP, candle volume above the usual for that time of day |

## How the backtest works

- The shortlist is rebuilt at every 5-minute close of every test day with the live scanner's rules. A stock can only be traded while it is on that day's list.
- Orders fill at the open one minute after the candle closes, with 0.04% slippage each side. Stops and targets are followed on 1-minute candles. If both are hit in one minute the stop counts, and a target needs a trade beyond its price.
- Candles are free Upstox 1-minute data, cached in `data/archive-nse/shortlist/`.
- NIFTY 500 members come from the list nearest each day: archived copies of 16 Jun 2025 and 7 Jan 2026 and the 24 Dec 2026 list. For 1 January to 27 March 2025, the changes NSE announced on 21 February and 17 March 2025 were undone. Stocks that joined the index later are therefore not in the 2025 tests.
- **Missing stocks:** some past members are no longer in Upstox's stock list, so they have no candles and were left out: 8 of 500 in autumn 2025 (AKZOINDIA, GSPL, GUJGASLTD, HEG, ICICIPRULI, JBCHEPHARM, LTIM, MAHSCOOTER) and 3 or 4 of about 500 in January – September 2025 (GSPL, JBCHEPHARM, PEL, and RAJESHEXPO until March).
- **Not covered:** the scanner also drops stocks with a wide bid/ask spread, and past order books are not published.
- **Live list against replay:** the live scanner uses Yahoo 5-minute bars. At seven moments on 24 Dec 2026, its rules on Yahoo bars and the replay shared 131 of 140 stocks. Against the list the live scanner itself showed after that day's close, the replay shared 18 of 20 when given the same final NSE prices, and 13 of 20 at 15:30, before the closing auction moved prices.

## Why a good month is not proof

- A first set of five was chosen on the first half of the month (25 Nov – 9 Dec) and then run on the second half (10 – 24 Dec). It averaged −0.24% a day there, and three of the five lost money. The rules above were then chosen using the whole month.
- 377 rule variants were compared across the two periods. How well a variant did in one period said almost nothing about the other (correlation +0.06).
- With rules that have no edge at all, picking the best five from one month would still show about +0.71% a day.
- **Most of the move is over when a stock appears on the list.** From the open to its first listing it had gained about 1.0% on average. From then to 15:10 it gained +0.06% in autumn and +0.05% in the month. A round trip costs about 0.15%.

## Dates already used

- **25 Nov – 24 Dec 2026** was used to choose the rules. All but the last day is inside the locked final-test year in `research/nse_intraday/progress.md`, so those days no longer count as unseen for Stage 6. Candles before that, 1-minute from October and daily from August 2026, only fed indicators.
- **1 Oct – 23 Dec 2025** was the unseen test, and was then used for the 377-variant comparison, so it is no longer unseen either.
- Company announcements were downloaded for one extra day before each period (30 Sep 2025 and 24 Nov 2026) and not used.
- **1 Jan – 30 Sep 2025** was used once to test the frozen team and then in the last search, both with the owner's yes. Candles before that, 1-minute from 27 November and daily from 4 November 2024, only fed indicators.
- **28 Sep – 24 Nov 2026** was used for the tests in `research/nse_shortlist/picks`, at the owner's request.
- **Still unseen:** 28 Dec 2026 onward (the "New days" button in Backtest). Days before 2025 and the rest of the locked year need a yes from the owner first.

Code: `app/nse_shortlist.py` (replay and backtest), `app/nse_presets.py` (the strategies and their results), `tests/test_nse_shortlist.py`. Research scripts, with how to run them again: [research/nse_shortlist](../research/nse_shortlist/README.md).
