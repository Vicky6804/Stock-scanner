"""BUILD half: does each filter improve MOST of the ten entry ideas? (net % per trade after all costs, stop 3 ATR, exit 15:10)"""
import json
import numpy as np
from lab import *
from ideas import ideas
def extras(L):
    ind = np.array([json.load(open(OUT / 'industry.json')).get(str(s)) or '?' for s in L.X.syms]); z = np.load(OUT / 'daily_feat.npz'); one = np.ones(75)
    peers = np.zeros(L.on.shape)
    for g in set(ind): q = np.flatnonzero(ind == g); peers[q] = L.on[q].sum(0)[None] - L.on[q]
    return dict(r5=z['r5'][:, :, None] * one, datr=z['datr'][:, :, None] * one, nr=z['nr'][:, :, None] * one, r20=z['r20'][:, :, None] * one, hi20=z['hi20'][:, :, None] * one, peers=peers, ind=ind, hist=L.macd - L.macds,
                mom=(L.c / L.roll(L.c, 6, lambda a, ax: a[:, :, 0], skip=0) - 1) * 100)
if __name__ == '__main__':
    L = Lab(); E = extras(L); I = ideas(L); B = L.half == 0
    FL = {'no filter': np.ones(L.on.shape, bool), '5-day > 0%': E['r5'] > 0, '5-day > 3%': E['r5'] > 3, '5-day < 0%': E['r5'] < 0, 'RVOL 2.5+': L.rvol >= 2.5, 'sector 2+': E['peers'] >= 2, 'daily ATR 3%+': E['datr'] >= 3, 'top 10': L.rank < 10}
    print(f"{'net % per trade (number of trades)':36}" + ''.join(f'{k:>17}' for k in FL)); better = {k: 0 for k in FL}; allr = {k: [] for k in FL}
    for nm, m in I.items():
        row = []
        for k, f in FL.items():
            t = L.simulate(m & f, stop=3 * L.atr, days=B); v = t['net'].mean() if len(t['net']) else np.nan; row.append((v, len(t['net']))); allr[k].append(t)
        base = row[0][0]
        for k, (v, n) in zip(FL, row): better[k] += v > base
        print(f'{nm[:35]:36}' + ''.join(f'{v:+9.3f} ({n:4})' + ' ' for v, n in row))
    print(f"{'ideas improved (of 10)':36}" + ''.join(f'{better[k]:>17}' for k in FL))
    print(f"{'all ideas pooled':36}" + ''.join(f"{np.concatenate([t['net'] for t in allr[k]]).mean():+9.3f} ({sum(len(t['net']) for t in allr[k]):4}) " for k in FL))
    out = []
    for k in FL:
        net = np.concatenate([t['net'] for t in allr[k]]); day = np.concatenate([t['k'] for t in allr[k]]); d = np.array([net[day == q].mean() for q in np.unique(day)]); out.append(f"{'t ' + format(d.mean() / (d.std(ddof=1) / np.sqrt(len(d))), '+.1f') + f', {(d > 0).sum()}/{len(d)} days':>17}")
    print(f"{'':36}" + ''.join(out))
