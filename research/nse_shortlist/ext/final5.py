"""Best five over both periods (78 sessions), plus what the same choosing method earns on sessions it did not see, plus what pure luck would show."""
import pickle, sys
from pathlib import Path
import numpy as np
E = Path(sys.argv[1]); RA, RB = pickle.load(open(E / 'tourney2.pkl', 'rb')); ks = [k for k in RA if RA[k]['sig'] >= 40 and RB[k]['sig'] >= 15]
D = {k: np.r_[RA[k]['day'], RB[k]['day']] for k in ks}; N = len(D[ks[0]]); nA = len(RA[ks[0]]['day'])
sc = lambda d: d.mean() / (d.std(ddof=1) / np.sqrt(len(d)) + .05)
def pick(DD, use, top=5):
    best = {}
    for k in sorted(DD, key=lambda k: -sc(DD[k][use])): best.setdefault(k[0], k)
    return list(best.values())[:top]
allv = np.ones(N, bool); P = pick(D, allv, 10); print(f'{N} sessions. Ten best triggers with their best filter (hindsight):')
for k in P: d = D[k]; print(f"  {k[0]:42} {k[1]:30} avg day {d.mean():+.2f}% (t {d.mean() / d.std(ddof=1) * np.sqrt(N):+.1f})  autumn {d[:nA].mean():+.2f}  month {d[nA:].mean():+.2f}  trades {RA[k]['n'] + RB[k]['n']}  net/trade {(RA[k]['net'] + RB[k]['net']) / (RA[k]['sig'] + RB[k]['sig']):+.3f}%")
hs = np.mean([D[k].mean() for k in P[:5]]); blocks = [np.arange(i, min(i + 5, N)) for i in range(0, N, 5)]
def honest(DD):
    out = np.zeros(N)
    for b in blocks:
        tr = allv.copy(); tr[b] = False; out[b] = np.mean([DD[k][b] for k in pick(DD, tr)], 0)
    return out
h = honest(D); se = h.std(ddof=1) / np.sqrt(N); print(f'\nbest five with hindsight: {hs:+.2f}% a day'); print(f'same method scored only on weeks it did not see: {h.mean():+.2f}% a day (roughly {h.mean() - 2 * se:+.2f} to {h.mean() + 2 * se:+.2f})')
rng = np.random.default_rng(4); lucky = []                                      # no-edge world: remove each variant's average, keep its ups and downs and the links between variants
Z = {k: D[k] - D[k].mean() for k in ks}
for _ in range(400): i = rng.integers(0, N, N); Q = {k: Z[k][i] for k in ks}; lucky.append(np.mean([Q[k].mean() for k in pick(Q, allv)]))
print(f'if NO variant had any edge, picking the best five would still show {np.mean(lucky):+.2f}% a day on average, and up to {np.percentile(lucky, 95):+.2f}% one time in twenty')
m = []; ZB = {k: RB[k]['day'] - RB[k]['day'].mean() for k in ks}; u = np.ones(22, bool)
for _ in range(400): i = rng.integers(0, 22, 22); Q = {k: ZB[k][i] for k in ks}; m.append(np.mean([Q[k].mean() for k in pick(Q, u)]))
print(f'the same for a ONE-MONTH backtest: luck alone shows {np.mean(m):+.2f}% a day on average, up to {np.percentile(m, 95):+.2f}% one time in twenty')
