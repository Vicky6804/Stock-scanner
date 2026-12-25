"""For every reading: on each day, does its ranking of stocks line up with what they did next (compared with each other)? Average link over days, both periods."""
import json, time
import numpy as np
from numba import njit, prange
from pathlib import Path
C = Path(__file__).resolve().parent; t0 = time.time(); z = np.load(C / 'universe.npz'); nm = json.load(open(C / 'names_uni.json'))['features']; X = z['X']; day = z['day'].astype(int); end = z['a'].astype(int) - 1; T = np.unique(end); cell = day * len(T) + np.searchsorted(T, end); order = np.argsort(cell, kind='stable'); X = X[order]; cell = cell[order]; st = np.searchsorted(cell, np.arange(78 * len(T) + 1)); R = {h: z[f'r{h}'][order] for h in (30, 60, 999)}
@njit(cache=True)
def rk(a): o = np.argsort(a); r = np.empty(len(a)); r[o] = np.arange(len(a)); return r
@njit(parallel=True, cache=True)
def ics(X, y, st):
    nc, F = len(st) - 1, X.shape[1]; out = np.full((nc, F), np.nan)
    for c in prange(nc):
        a, b = st[c], st[c + 1]
        if b - a < 50: continue
        yy = y[a:b]
        for f in range(F):
            x = X[a:b, f]; ok = np.isfinite(x)
            if ok.sum() < 50: continue
            u, v = x[ok].astype(np.float64), rk(yy[ok].astype(np.float64)); s = np.sort(u)
            if s[0] == s[-1]: continue
            lo, hi = np.searchsorted(s, u), np.searchsorted(s, u, side='right'); r = (lo + hi) / 2.; r = r - r.mean(); v = v - v.mean(); out[c, f] = (r * v).sum() / np.sqrt((r * r).sum() * (v * v).sum())
    return out
groups = {'09:20-09:30': (5, 15), '09:45-10:15': (30, 60), '10:30-11:15': (75, 120), '11:45-14:15': (150, 300)}; res = []
for h, y in R.items():
    I = ics(X, y, st).reshape(78, len(T), -1)
    for g, (u, v) in groups.items():
        d = np.nanmean(I[:, (T >= u) & (T <= v)], 1)
        for f in range(len(nm)):
            q = d[:, f]; a, b = q[:56], q[56:]; a, b = a[np.isfinite(a)], b[np.isfinite(b)]
            if len(a) > 20 and len(b) > 10: ts = lambda w: w.mean() / w.std(ddof=1) * np.sqrt(len(w)); res.append((nm[f], h, g, a.mean(), ts(a), b.mean(), ts(b), ts(np.r_[a, b])))
ta, tb = np.array([r[4] for r in res]), np.array([r[6] for r in res]); print(f'{len(res)} tests; |t|>3 in autumn: {(abs(ta) > 3).sum()}, of which same sign in the month: {((abs(ta) > 3) & (ta * tb > 0)).sum()} and |t|>2 there: {((abs(ta) > 3) & (ta * tb > 0) & (abs(tb) > 2)).sum()} | agreement of the two periods: correlation {np.corrcoef(ta, tb)[0, 1]:+.2f}')
print(f"{'reading':14}{'horizon':>10} {'time':12} {'autumn link (t)':>18} {'month link (t)':>18}")
for r in sorted(res, key=lambda r: -min(abs(r[4]), abs(r[6])) if r[4] * r[6] > 0 else 0)[:32]: print(f"{r[0]:14}{'to 15:10' if r[1] == 999 else str(r[1]) + ' min':>10} {r[2]:12} {r[3]:+11.3f} ({r[4]:+.1f}) {r[5]:+11.3f} ({r[6]:+.1f})")
print(f'{time.time() - t0:.0f}s')
