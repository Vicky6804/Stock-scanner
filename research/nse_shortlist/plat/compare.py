import sys, pickle
import numpy as np
P, MOM = sys.argv[1], sys.argv[2]; sys.path.insert(0, MOM)
import v2; from account import account
from datetime import datetime, timezone, timedelta
L = v2.TF(5); out = pickle.load(open(P, 'rb')); z = np.load(P + '.npz'); X = L.X; IST = timezone(timedelta(hours=5, minutes=30))
# lists
ix = {str(s): i for i, s in enumerate(X.syms)}; m = [ix[str(s)] for s in z['syms']]; mine, res = z['rank'], np.where(L.rank[m] < 99, L.rank[m], 99)
a, b = mine < 99, res < 99; print(f"list rows: research {b.sum()}, platform {a.sum()}, same stock and moment {(a & b).sum()} ({(a & b).sum() / b.sum() * 100:.2f}%), same position too {((mine == res) & a & b).sum() / b.sum() * 100:.2f}%")
ne = np.argwhere(a != b); print('days with differences:', {int(L.dates[k]): int((ne[:, 1] == k).sum()) for k in set(ne[:, 1])}); 
names = ['quiet-base', 'ema-pullback', 'macd-second-wind', 'ema-cross', 'vwap-reclaim']; use = np.ones(L.K, bool)
for key, (nm, mask) in zip(names, v2.five_v2(L).items()):
    t = L.trades(mask, days=use); day, rows = account(t, L.K, syms=X.syms, dates=L.dates); R = {(r['day'], r['sym'], r['a']): r for r in rows}; Q = {}
    for x in out[key]['trades']:
        e = datetime.fromtimestamp(x['entry_time'] / 1000, IST); Q[(int(e.strftime('%Y%m%d')), x['symbol'], e.hour * 60 + e.minute - 555)] = x
    both = set(R) & set(Q); d = [Q[k]['net'] - R[k]['pnl'] for k in both]; print(f"{nm:22} research {len(R)} trades Rs {sum(r['pnl'] for r in rows):,.0f} | platform {len(Q)} Rs {sum(x['net'] for x in Q.values()):,.0f} | identical entries {len(both)}, their P&L gap avg Rs {np.mean(d):+.0f}, worst {max(map(abs, d)):.0f}")
    for k in sorted(set(R) ^ set(Q)): print('     only', 'research' if k in R else 'platform', k, round(R[k]['pnl'] if k in R else Q[k]['net']))
