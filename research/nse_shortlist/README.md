# NSE momentum-shortlist research

The scripts behind [docs/NSE_SHORTLIST_STRATEGIES.md](../../docs/NSE_SHORTLIST_STRATEGIES.md), run on 24–25 December 2026. The outcome: **no strategy has been shown to make money on new days.** Status and next steps are in [research/nse_intraday/progress.md](../nse_intraday/progress.md).

The platform's own backtest does not need anything in this folder. It lives in `app/nse_shortlist.py` and `app/nse_presets.py`.

| Folder | What it did | Outcome |
|---|---|---|
| `mom/` | One month, 25 Nov – 24 Dec 2026: candles, the shortlist rebuilt every 5 minutes, entry and filter ideas, two frozen sets of five strategies | Good on that month only |
| `ext/` | The second set of five on autumn 2025, which it had never seen, and 377 variants compared across both periods | Failed |
| `comb/` | Wide searches on those 78 days: 25 million single strategies, teams, models, rankings, company news, plus checks on scrambled data | Team of six, +0.56% a day in the fair test |
| `fresh/` | The frozen team, tested once on 187 unseen days, 1 Jan – 30 Sep 2025 | −0.43% a day |
| `y25/` | The last search over all 265 days, with the method fixed first (`final_method.txt`) | −0.29% and −0.16% a day |
| `plat/`, `try/` | The platform's backtest compared with the research engine, and browser checks of the pages | Matched |
| `picks/` | Picking a few stocks from the list at 9:55 or every half hour, with SMA or MACD (26 December 2026) | Near zero before charges, a loss after; see its README |
| `members/` | The NIFTY 500 lists used for each date | |

The `.txt` files are the recorded outputs. The rules and yardsticks written down before each test are in `mom/frozen_v2.json`, `fresh/yardstick.txt`, `fresh/frozen_rules.json` and `y25/final_method.txt`.

## Running it again

Price data is not in git. The scripts download it from Upstox's free public API and write it next to themselves, about 3 GB in all. They need `numpy`, `numba`, `scikit-learn` and `requests`, plus `playwright` for the browser checks. On a new computer, first copy `members/*.json` to `data/archive-nse/shortlist/members/`. Otherwise the platform uses today's index members for 2025 and past results look better than they were.

From the project folder:

```powershell
$r = "research\nse_shortlist"
python $r\mom\fetch.py $r\mom          # one month; the stock list is the saved mom\snapshot_24dec.json
python $r\mom\cube.py;  python $r\mom\scan.py;  python $r\mom\feat2.py
python $r\ext\fetch.py $r\ext          # autumn 2025
python $r\ext\prep.py $r\ext;  python $r\ext\test.py $r\ext
python $r\comb\build.py;  python $r\comb\build_tf.py 15;  python $r\comb\build_tf.py 3
python $r\fresh\load.py $r\fresh\loaded.json                # January to September 2025, into the platform's own cache
python $r\y25\prep25.py q1 2025-01-01 2025-03-31;  python $r\y25\prep25.py q2 2025-04-01 2025-06-30;  python $r\y25\prep25.py q3 2025-07-01 2025-09-30
python $r\y25\moments25.py 5;  python $r\y25\moments25.py 15;  python $r\y25\moments25.py 3
python $r\y25\final.py null:1          # rehearsal on scrambled data; "plant:31:.6" hides five real strategies
python $r\y25\final.py real;  python $r\y25\learn_real.py
```

`mom/scan.py` still names the folder it first ran in. `ext/test.py` checks that the frozen files are unchanged, so it was left exactly as it was.

These scripts only read market data. Nothing here places orders.
