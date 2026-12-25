"""BUILD half: second batch - daily chart, trend quality, sector. Rank correlation with the move to 15:10 among listed stocks."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, sys
import numpy as np
from scipy.stats import rankdata
from lab import *
sys.path.insert(0, str(REPO))
from app.nse_session import NSEClient, ROOT
f = OUT / 'industry.json'
if not f.exists():
    c = NSEClient()
    with c.session:
        c.session.get(ROOT, timeout=(4, 8)).raise_for_status(); body = c.get('equity-stock-indices', index='NIFTY 500')
    json.dump({r['symbol']: (r.get('meta') or {}).get('industry') for r in body['data']}, open(f, 'w'))
IND = json.load(open(f)); L = Lab(); X = L.X; ind = np.array([IND.get(str(s)) or '?' for s in X.syms])
print('industries known for', (ind != '?').sum(), 'of', len(ind), 'stocks,', len(set(ind)), 'groups')
np.save(OUT / 'industry.npy', ind)
S, K = L.on.shape[:2]; c, atr = L.c, L.atr; one = np.ones(75)
D = {k: np.full((S, K), np.nan) for k in ('hi20', 'hi50', 'r5', 'r20', 'datr', 'nr', 'pday', 'up_days')}
for i, s in enumerate(X.syms):
    z = np.load(OUT / 'raw' / f'{s}.npz'); dd, p = z['dday'], z['dpx']
    for k, day in enumerate(L.dates):
        n = np.searchsorted(dd, day); w = p[max(0, n - 60):n]                       # daily candles before this session only
        if len(w) < 51: continue
        C = w[:, 3]; pc = C[:-1]; tr = np.maximum(w[1:, 1] - w[1:, 2], np.maximum(abs(w[1:, 1] - pc), abs(w[1:, 2] - pc)))
        D['hi20'][i, k], D['hi50'][i, k] = w[-20:, 1].max(), w[-50:, 1].max(); D['r5'][i, k], D['r20'][i, k] = (C[-1] / C[-6] - 1) * 100, (C[-1] / C[-21] - 1) * 100
        D['datr'][i, k] = tr[-14:].mean() / C[-1] * 100; D['nr'][i, k] = (w[-1, 1] - w[-1, 2]) / tr[-10:].mean(); D['pday'][i, k] = (C[-1] / C[-2] - 1) * 100
np.savez(OUT / 'daily_feat.npz', **D)
e = lambda a: a[:, :, None] * one
above = np.cumsum(c > L.vwap, 2) / np.arange(1, 76); step = np.abs(np.diff(c, axis=2, prepend=c[:, :, :1])); eff = np.full(c.shape, np.nan)
for b in range(12, 75): eff[:, :, b] = (c[:, :, b] - c[:, :, b - 12]) / np.maximum(step[:, :, b - 11:b + 1].sum(2), 1e-9)          # last hour: 1 = straight up
v6 = np.full(c.shape, np.nan); cs = np.cumsum(L.slot_ratio, 2)
for b in range(6, 75): v6[:, :, b] = (cs[:, :, b] - cs[:, :, b - 6]) / 6                                                                # last 30 min volume vs usual
peers = np.zeros(c.shape); sect = np.zeros(c.shape)
for g in set(ind):
    q = np.flatnonzero(ind == g)
    if len(q) < 4 or g == '?': peers[q] = np.nan; sect[q] = np.nan; continue
    peers[q] = L.on[q].sum(0)[None] - L.on[q]; mv = L.chg[q]; sect[q] = (mv.sum(0)[None] - mv) / (len(q) - 1)                          # other listed names, and the average move of the rest
F = {'distance to 20-day high % (negative = above it)': (e(D['hi20']) / c - 1) * 100, 'distance to 50-day high %': (e(D['hi50']) / c - 1) * 100, '5-day return before today': e(D['r5']), '20-day return before today': e(D['r20']),
     'yesterday\'s return': e(D['pday']), 'daily ATR % (how much it moves in a day)': e(D['datr']), 'yesterday\'s range vs normal (low = quiet)': e(D['nr']), 'today\'s move in daily ATRs': L.chg / e(D['datr']),
     'share of the day spent above VWAP': above, 'straightness of the last hour': eff, 'volume of the last 30 min vs usual': v6, 'same-sector names on the list': peers, 'average day change of its sector': sect}
def ic(times):
    out = {}
    for nm, a in F.items():
        per = []
        for k in np.flatnonzero(L.half == 0):
            v = []
            for b in times:
                r = (L.m[:, k, 355, 0] / L.m[:, k, 5 * b + 6, 0] - 1) * 100; ok = L.on[:, k, b] & np.isfinite(a[:, k, b])
                if ok.sum() >= 10: v.append(np.corrcoef(rankdata(a[ok, k, b]), rankdata(r[ok]))[0, 1])
            if v: per.append(np.nanmean(v))
        per = np.array(per); out[nm] = f'{per.mean():+.3f} (t {per.mean() / (per.std(ddof=1) / np.sqrt(len(per))):+.1f}, {(per > 0).sum()}/{len(per)} days)'
    return out
a, b = ic([9, 12, 15, 18, 21, 24]), ic([30, 34, 38, 42, 46, 50]); print(f"{'feature':48} {'10:00-11:20':>28} {'11:45-13:30':>28}")
for k in F: print(f'{k:48} {a[k]:>28} {b[k]:>28}')
