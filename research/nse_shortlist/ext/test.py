"""One-time test of the FROZEN v2 rules on 1 Oct - 23 Dec 2025."""
import hashlib, json, sys
from pathlib import Path
import numpy as np
E = Path(sys.argv[1]); MOM = E.parent / 'mom'; sys.path.insert(0, str(MOM))
fz = json.load(open(MOM / 'frozen_v2.json')); now = {f: hashlib.sha256(open(MOM / f, 'rb').read()).hexdigest()[:16] for f in fz['code']}; assert now == fz['code'], 'code changed since the freeze'
print('code identical to the freeze of', fz['frozen_at'])
import scan
from scan import Data, scan_day
z = dict(np.load(E / 'cube.npz')); M = z['M']; S, D = M.shape[:2]; F = M.reshape(S, D * 375, 5); n = 0                                     # missing minutes = no trades: last price, zero volume
for i in range(S):
    miss = ~np.isfinite(F[i, :, 3])
    if miss.any():
        n += miss.sum(); idx = np.where(miss, 0, np.arange(D * 375)); np.maximum.accumulate(idx, out=idx); c = F[i, idx, 3]; c = np.where(np.isfinite(c), c, F[i, ~miss, 0][0]); F[i, miss, :4] = c[miss, None]; F[i, miss, 4] = 0
z['M'] = F.reshape(M.shape); np.savez(E / 'filled.npz', **z); X = Data(E / 'filled.npz'); test = [i for i, d in enumerate(X.days) if d >= 20251001]
R = {d: scan_day(X, d) for d in test}; np.savez(E / 'scan.npz', days=np.array(test), **{k: np.stack([R[d][k] for d in test]) for k in R[test[0]]}); K = len(test)
DF = {k: np.full((X.S, K), np.nan) for k in ('r5', 'datr')}                                                                                   # same formulas as feat2.py
for i, s in enumerate(X.syms):
    q = np.load(E / 'raw' / f'{s}.npz'); dd, p = q['dday'], q['dpx']
    for k, d in enumerate(test):
        m = np.searchsorted(dd, X.days[d]); w = p[max(0, m - 60):m]
        if len(w) < 51: continue
        C = w[:, 3]; pc = C[:-1]; tr = np.maximum(w[1:, 1] - w[1:, 2], np.maximum(abs(w[1:, 1] - pc), abs(w[1:, 2] - pc))); DF['r5'][i, k] = (C[-1] / C[-6] - 1) * 100; DF['datr'][i, k] = tr[-14:].mean() / C[-1] * 100
np.savez(E / 'daily_feat.npz', **DF)
import v2
L = v2.TF(5, X=X, scan=E / 'scan.npz', daily=E / 'daily_feat.npz'); print('names on the list per scan 10:00-13:00: %.1f' % np.mean((L.rank[:, :, 8:45] < 99).sum(0)))
T = v2.report(L, np.ones(K, bool), X.syms, f'\nUNSEEN TEST, {X.days[test[0]]} - {X.days[test[-1]]} ({K} sessions)')
import pickle; pickle.dump(dict(T=T, dates=L.dates), open(E / 'result.pkl', 'wb'))
