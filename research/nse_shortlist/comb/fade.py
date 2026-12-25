"""The one lead with support in both periods: first-hour fade of volatile / stretched stocks. Small family of simple rankings, 4 trades a day, raw moves, costs shown separately."""
import json, sys, time
from pathlib import Path
import numpy as np
C = Path(__file__).resolve().parent; t0 = time.time(); z = np.load(C / 'universe.npz'); FN = json.load(open(C / 'names_uni.json'))['features']; X = z['X']; day = z['day'].astype(int); end = z['a'].astype(int) - 1; f = lambda k: X[:, FN.index(k)]; on = f('on') > 0; BLOCK = np.r_[np.arange(56) // 5, 12 + np.arange(22) // 5]; COST = .147
for name, p in (('autumn cube', C.parent / 'ext/filled.npz'), ('month cube', C.parent / 'mom/cube.npz')): d = np.load(p)['days']; print(name, 'first and last day:', d[0], d[-1], len(d))
READ = ['datr', 'atr_pct', 'chg', 'gap', 'vs_vwap', 'vs_e20', 'rsi', 'to_hi20', 'boll', 'open_move', 'rvol', 'r5', 'r20', 'lag15', 'vs_sector', 'night']; HZ = {'30 min': 'r30', '60 min': 'r60', '2 hours': 'r120', 'to 15:10': 'r999'}
def book(tm, read, big, hz, uni, n=4):
    """raw % move of the n most extreme stocks each day (positive = price rose)"""
    q = (end == tm) & np.isfinite(f(read)) & (on if uni == 'list' else True); i = np.flatnonzero(q); v = f(read)[i] * (1 if big else -1); o = np.lexsort((-v, day[i])); i = i[o]; d = day[i]; st = np.searchsorted(d, np.arange(79)); r = z[HZ[hz]][i]; return np.array([r[st[k]:min(st[k] + n, st[k + 1])].mean() if st[k + 1] - st[k] >= n else np.nan for k in range(78)])
rows = []
for uni in ('all liquid', 'list'):
    for tm in (5, 15, 30, 45, 60):
        for read in READ:
            for big in (1, 0):
                for hz in HZ:
                    m = book(tm, read, big, hz, uni)
                    if np.isfinite(m).sum() < 60: continue
                    for side in (1, -1): rows.append(((uni, tm, read, big, hz, side), side * m - COST))
V = np.array([np.nan_to_num(r[1]) for r in rows]); ok = np.array([np.isfinite(r[1]) for r in rows]); print(f'{len(rows):,} simple rankings; average net per trade {V.mean():+.3f}% (gross {V.mean() + COST:+.3f}%); above zero in autumn {(V[:, :56].mean(1) > 0).mean():.0%}, in the month {(V[:, 56:].mean(1) > 0).mean():.0%}, in both {((V[:, :56].mean(1) > 0) & (V[:, 56:].mean(1) > 0)).mean():.0%}')
ts = lambda a: a.mean(-1) / a.std(-1, ddof=1) * np.sqrt(a.shape[-1]); a, b = V[:, :56], V[:, 56:]; both = np.where((a.mean(1) > 0) & (b.mean(1) > 0), np.minimum(ts(a), ts(b)), -9); lab = lambda k: f"{'BUY ' if k[5] > 0 else 'SHORT'} the 4 {'highest' if k[3] else 'lowest '} {k[2]:9} at {9 + (k[1] + 15) // 60:02d}:{(k[1] + 15) % 60:02d}, hold {k[4]:8} ({k[0]})"
print('\nbest in both periods, net % per trade (t)')
for i in np.argsort(-both)[:14]: print(f'  {lab(rows[i][0]):76} autumn {a[i].mean():+.2f} ({ts(a[i]):+.1f})  month {b[i].mean():+.2f} ({ts(b[i]):+.1f})')
print('\nfair score: ranking picked on the other weeks, scored on the week left out (4 trades a day at 1.25x capital each)')
for uni in ('all liquid', 'list', 'both'):
    sel = np.array([uni == 'both' or r[0][0] == uni for r in rows]); W = V[sel]
    for top in (1, 5, 25):
        h = np.zeros(78)
        for o in range(BLOCK.max() + 1): te = BLOCK == o; s = ts(W[:, ~te]); h[te] = W[np.argsort(-s)[:top]][:, te].mean(0)
        g = h * 5; se = g.std(ddof=1) / np.sqrt(78); x = np.zeros(78)
        for tr, te in ((slice(0, 56), slice(56, 78)), (slice(56, 78), slice(0, 56))): x[te] = W[np.argsort(-ts(W[:, tr]))[:top]][:, te].mean(0)
        print(f'  {uni:10} best {top:2}: per trade {h.mean():+.2f}%, account {g.mean():+.2f}% a day ({g.mean() - 2 * se:+.2f} to {g.mean() + 2 * se:+.2f}) | picked in one period, traded in the other: {x[56:].mean():+.2f}% in the month, {x[:56].mean():+.2f}% in autumn')
print(f'{time.time() - t0:.0f}s')
