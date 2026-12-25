"""Base rates on the BUILD half only: what happens after a stock is on the shortlist (no strategy, no costs)."""
import numpy as np
from scan import Data, OUT
X = Data(); z = np.load(OUT / 'scan.npz'); T = z['days']; build = [k for k, d in enumerate(T) if X.days[d] <= 20261209]
print('build sessions:', [int(X.days[T[k]]) for k in build])
MO = X.M[:, :, :, 0]                                              # minute opens
def fwd(d, b, h):                                                  # from the open of the minute after bar b closes, to h minutes later (or 15:10)
    a = 5 * b + 5; e = 355 if h == 'close' else min(a + h, 355)
    return (MO[:, d, e] / MO[:, d, a] - 1) * 100
liquid = lambda d: (X.adtv[:, d] >= 30) & (X.c[:, d, 0] >= 50) & (X.c[:, d, 0] <= 10000)
def show(name, pick, bars, horizons=(5, 15, 30, 60, 'close')):
    out = []
    for h in horizons:
        day = []
        for k in build:
            d = T[k]; L = liquid(d); ex = []; raw = []
            for b in bars:
                r = fwd(d, b, h); m = pick(k, d, b) & L
                if m.any(): ex.append(r[m] - r[L].mean()); raw.append(r[m])
            if ex: day.append((np.concatenate(ex).mean(), np.concatenate(raw).mean(), len(np.concatenate(ex))))
        day = np.array(day); n = int(day[:, 2].sum()); se = day[:, 0].std(ddof=1) / np.sqrt(len(day))
        out.append(f'{day[:, 1].mean():+.3f} (vs market {day[:, 0].mean():+.3f}, t {day[:, 0].mean() / se:+.1f})')
    print(f'{name:44} n={n:5} ' + ' | '.join(f'{h}: {o}' for h, o in zip(horizons, out)))
rank = z['rank']; every = range(1, 60)
listed = lambda k, d, b: rank[k][:, b] < 99
first = np.full((len(T), X.S), 99)
for k in range(len(T)):
    for b in range(74, 0, -1): first[k][rank[k][:, b] < 99] = b
print('\naverage % move after the scan, all listed stocks (raw, then minus the average liquid stock)')
show('on the list (every scan 09:25-14:15)', listed, every)
show('top 5 of the list', lambda k, d, b: rank[k][:, b] < 5, every)
show('first time on the list today', lambda k, d, b: first[k] == b, every)
show('  first seen before 10:15', lambda k, d, b: first[k] == b, range(1, 12))
show('  first seen 10:15-12:30', lambda k, d, b: first[k] == b, range(12, 39))
show('  first seen 12:30-14:15', lambda k, d, b: first[k] == b, range(39, 60))
show('listed with confirmed breakout', lambda k, d, b: listed(k, d, b) & z['conf'][k][:, b], every)
show('listed, RVOL >= 3', lambda k, d, b: listed(k, d, b) & (z['rvol'][k][:, b] >= 3), every)
show('listed, up 2-4% on the day', lambda k, d, b: listed(k, d, b) & (X.chg[:, d, b] >= 2), every)
show('was listed today, now below VWAP', lambda k, d, b: (first[k] < b) & (X.c[:, d, b] < X.vwap[:, d, b]) & (rank[k][:, b] == 99), every)
print('\nmarket (average liquid stock) open-to-15:10 by build day:', [f'{int(X.days[T[k]]) % 10000}: {np.nanmean(((MO[:, T[k], 355] / MO[:, T[k], 5] - 1) * 100)[liquid(T[k])]):+.2f}' for k in build])
print('names on the list per scan:', np.mean([(rank[k][:, b] < 99).sum() for k in build for b in every]).round(1), '| different names per day:', [int((first[k] < 60).sum()) for k in build])
stay = np.mean([((first[k + 1] < 75) & (first[k] < 75)).sum() / max((first[k] < 75).sum(), 1) for k in build[:-1]]); print(f'share of a day\'s names that appear again next day: {stay * 100:.0f}%')
