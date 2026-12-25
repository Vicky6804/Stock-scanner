"""Independent look at the losing test: every trade is rebuilt from the raw minute candles without the platform's trading code."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
import numpy as np
C = Path(__file__).resolve().parent; M = (REPO / 'data/archive-nse/shortlist/minutes'); IST = timezone(timedelta(hours=5.5)); cache = {}
def bars(d, s):
    if d not in cache:
        z = np.load(M / f'{d:%Y%m%d}.npz'); cache[d] = {str(x): i for i, x in enumerate(z['syms'])}, z['M']
    ix, A = cache[d]; return A[ix[s]]
R = [json.load(open(C / f'fresh_{q}_04.json')) for q in ('q1', 'q2', 'q3')]; T = [t for r in R for t in r['trades']]; bad = {k: 0 for k in ('entry price', 'exit price', 'net sum', 'day sum', 'list', 'twice a day', 'over 4 a day')}; worst = 0
fee = lambda q, a, b: None
for t in T:
    a, b = (datetime.fromtimestamp(t[k] / 1000, IST) for k in ('entry_time', 'exit_time')); d = a.date(); X = bars(d, t['symbol']); i, j = (x.hour * 60 + x.minute - 555 for x in (a, b)); s = 1 if t['side'] == 'long' else -1
    op = X[i, 0] if np.isfinite(X[i, 0]) else X[:i][np.isfinite(X[:i, 3])][-1, 3]; want = op * (1 + s * .0004); bad['entry price'] += abs(t['entry'] / want - 1) > .0006
    lo, hi = X[j, 2], X[j, 1]; ok = not np.isfinite(lo) or lo * .9992 <= t['exit'] <= hi * 1.0008; bad['exit price'] += not ok
    gross = s * t['qty'] * (t['exit'] - t['entry']); bad['net sum'] += abs(gross - t['charges'] - t['net']) > .02
for r in R:
    for D in r['days']:
        z = [t for t in r['trades'] if str(datetime.fromtimestamp(t['entry_time'] / 1000, IST).date()) == D['date']]; bad['day sum'] += abs(sum(t['net'] for t in z) - D['net']) > .05; bad['twice a day'] += len({t['symbol'] for t in z}) != len(z); bad['over 4 a day'] += len(z) > 4
        names = {n[0] for n in D['names']}; bad['list'] += sum(t['symbol'] not in names for t in z)
print(len(T), 'trades rebuilt; problems:', bad)
# what each entry was worth on its own, with no stop, target or cost: price move from entry to 15:10 in the trade's direction
mv = []
for t in T:
    a = datetime.fromtimestamp(t['entry_time'] / 1000, IST); X = bars(a.date(), t['symbol']); i = a.hour * 60 + a.minute - 555; c = X[:, 3]; f = lambda k: c[:k + 1][np.isfinite(c[:k + 1])][-1]; e = f(i) if not np.isfinite(X[i, 0]) else X[i, 0]; s = 1 if t['side'] == 'long' else -1
    mv.append((t['strategy'], *[s * (f(min(i + k, 355)) / e - 1) * 100 for k in (30, 60, 120)], s * (f(355) / e - 1) * 100))
print('average move in the trade direction after entry, before costs (a round trip costs about 0.15%):'); V = np.array([m[1:] for m in mv])
print(f"  {'all':34} 30 min {V[:, 0].mean():+.3f}%, 1 h {V[:, 1].mean():+.3f}%, 2 h {V[:, 2].mean():+.3f}%, to 15:10 {V[:, 3].mean():+.3f}% (±{2 * V[:, 3].std() / len(V) ** .5:.2f})")
for n in dict.fromkeys(m[0] for m in mv):
    W = np.array([m[1:] for m in mv if m[0] == n]); print(f'  {n:34} 30 min {W[:, 0].mean():+.3f}%, 1 h {W[:, 1].mean():+.3f}%, 2 h {W[:, 2].mean():+.3f}%, to 15:10 {W[:, 3].mean():+.3f}% (±{2 * W[:, 3].std() / len(W) ** .5:.2f}), {len(W)} trades')
