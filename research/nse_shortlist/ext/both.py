"""Both periods side by side. Autumn 2025 has now been used once as a clean test; from here on it is exploration."""
import json, sys
from pathlib import Path
import numpy as np
E = Path(sys.argv[1]); MOM = E.parent / 'mom'; sys.path.insert(0, str(MOM))
from final import *
import lab
XA = Data(E / 'filled.npz'); A = TF(5, X=XA, scan=E / 'scan.npz', daily=E / 'daily_feat.npz'); XB = Data(); B = TF(5, X=XB)
def fwd(L, pick, bars, h):
    out = []; mo = L.m[..., 0]; liq = L.X.adtv[:, L.T] >= 30
    for k in range(L.K):
        ex = []
        for b in bars:
            a = 5 * b + 5; e = 355 if h == 'close' else min(a + h, 355); r = (mo[:, k, e] / mo[:, k, a] - 1) * 100; q = pick(L, k, b) & liq[:, k]
            if q.any(): ex.append(r[q] - r[liq[:, k]].mean())
        if ex: out.append(np.concatenate(ex).mean())
    x = np.array(out); return f'{x.mean():+.3f} (t {x.mean() / (x.std(ddof=1) / np.sqrt(len(x))):+.1f})'
print('BEFORE any costs: move after the scan minus the average liquid stock, % (09:25-14:15)'); print(f"{'':40}{'Autumn 2025: 60 min':>22}{'to 15:10':>18}{'Dec 2026: 60 min':>22}{'to 15:10':>18}")
P = {'on the list': lambda L, k, b: L.rank[:, k, b] < 99, 'top 5': lambda L, k, b: L.rank[:, k, b] < 5, 'RVOL 2.5+': lambda L, k, b: (L.rank[:, k, b] < 99) & (L.rvol[:, k, b] >= 2.5), 'up 2-4% today': lambda L, k, b: (L.rank[:, k, b] < 99) & (L.chg[:, k, b] >= 2), 'up under 2% today': lambda L, k, b: (L.rank[:, k, b] < 99) & (L.chg[:, k, b] < 2),
     '5-day above 3%': lambda L, k, b: (L.rank[:, k, b] < 99) & (L.r5[:, k, 0] > 3), '5-day below 0%': lambda L, k, b: (L.rank[:, k, b] < 99) & (L.r5[:, k, 0] < 0), 'daily ATR 3%+': lambda L, k, b: (L.rank[:, k, b] < 99) & (L.datr[:, k, 0] >= 3), 'NOT on the list, up 0-4%': lambda L, k, b: (L.rank[:, k, b] == 99) & (L.chg[:, k, b] >= 0) & (L.chg[:, k, b] <= 4)}
ev = range(1, 60, 2)
for nm, p in P.items(): print(f'{nm:40}{fwd(A, p, ev, 60):>22}{fwd(A, p, ev, "close"):>18}{fwd(B, p, ev, 60):>22}{fwd(B, p, ev, "close"):>18}')
print('\na round trip costs about 0.15% (charges 0.07% + slippage 0.08%), so an effect must be clearly above +0.15 to pay')
