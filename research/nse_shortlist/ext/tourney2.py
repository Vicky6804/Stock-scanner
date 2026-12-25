"""The same 18 triggers x 24 filters on both periods: how many work in both, and what does picking the best on one earn on the other?"""
import itertools, pickle, sys, time
from pathlib import Path
import numpy as np
E = Path(sys.argv[1]); MOM = E.parent / 'mom'; sys.path.insert(0, str(MOM))
import tourney as Q                                    # builds the December 2026 month
from account import *
import lab
XA = Data(E / 'filled.npz'); A = TF(5, X=XA, scan=E / 'scan.npz', daily=E / 'daily_feat.npz')
lab.OUT = E; A0 = lab.Lab(cube=E / 'filled.npz', scan=E / 'scan.npz'); TA = Q.triggers(A, A0); one = np.ones(A.on.shape, bool)
FA = {'week': {'any': one, '5d>0': A.r5 > 0, '5d>3': A.r5 > 3}, 'rvol': {'any': one, 'rvol2.5': A.rvol >= 2.5}, 'stretch': {'any': one, 'day<2%': A.chg < 2}, 'range': {'any': one, 'atr3%': A.datr >= 3}}
def build(L, TR, FS, X):
    out = {}
    for nm, m in TR.items():
        for combo in itertools.product(*[list(v) for v in FS.values()]):
            f = m.copy()
            for g, k in zip(FS, combo): f = f & FS[g][k]
            t = L.trades(f); day, rows = account(t, L.K, syms=X.syms, dates=L.dates) if len(t['net']) else (np.zeros(L.K), [])
            out[(nm, ' + '.join(k for k in combo if k != 'any') or 'no filter')] = dict(day=day / 1000, n=len(rows), sig=len(t['net']), net=t['net'].sum())
    return out
RA, RB = build(A, TA, FA, XA), build(Q.L, Q.TR, Q.FS, Q.X); ks = [k for k in RA if RA[k]['sig'] >= 40 and RB[k]['sig'] >= 15]
a, b = np.array([RA[k]['day'].mean() for k in ks]), np.array([RB[k]['day'].mean() for k in ks]); pa, pb = np.array([RA[k]['net'] / RA[k]['sig'] for k in ks]), np.array([RB[k]['net'] / RB[k]['sig'] for k in ks])
print(f'{len(ks)} variants with enough trades in both periods'); print(f'  average day: autumn 2025 {a.mean():+.2f}%, Dec 2026 month {b.mean():+.2f}%'); print(f'  above zero: autumn {100 * (a > 0).mean():.0f}%, month {100 * (b > 0).mean():.0f}%, both {100 * ((a > 0) & (b > 0)).mean():.0f}%'); print(f'  does doing well in one period predict the other? correlation {np.corrcoef(a, b)[0, 1]:+.2f}')
def pick(R, top=5):
    best = {}
    for k in sorted(ks, key=lambda k: R[k]['day'].mean() / (R[k]['day'].std(ddof=1) / np.sqrt(len(R[k]['day'])) + .05), reverse=True): best.setdefault(k[0], k)
    return list(best.values())[:top]
for nm, R1, R2 in (('chosen on the December month, scored on autumn 2025', RB, RA), ('chosen on autumn 2025, scored on the December month', RA, RB)):
    p = pick(R1); print(f"  best five {nm}: {np.mean([R1[k]['day'].mean() for k in p]):+.2f}% a day where chosen -> {np.mean([R2[k]['day'].mean() for k in p]):+.2f}% where not")
print('\nvariants above zero in BOTH periods, ranked by the worse of the two (net % per trade, account % a day)')
order = sorted(range(len(ks)), key=lambda i: -min(a[i], b[i])); [print(f'  {ks[i][0]:42} {ks[i][1]:30} autumn {pa[i]:+.3f} / {a[i]:+.2f} a day   month {pb[i]:+.3f} / {b[i]:+.2f} a day') for i in order[:14]]
pickle.dump((RA, RB), open(E / 'tourney2.pkl', 'wb'))
