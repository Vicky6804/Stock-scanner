import sys, pickle, json
import numpy as np
from pathlib import Path
P, S = sys.argv[1], Path(sys.argv[2]); E = S / 'ext'; sys.path.insert(0, str(S / 'mom'))
import v2; from scan import Data; from account import account
from datetime import datetime, timezone, timedelta
X = Data(E / 'filled.npz'); L = v2.TF(5, X=X, scan=E / 'scan.npz', daily=E / 'daily_feat.npz'); out = pickle.load(open(P, 'rb')); z = np.load(P + '.npz'); IST = timezone(timedelta(hours=5, minutes=30))
ix = {str(s): i for i, s in enumerate(X.syms)}; m = [ix[str(s)] for s in z['syms']]; a, b = z['rank'] < 99, L.rank[m] < 99
print(f"list rows: research {b.sum()}, platform {a.sum()}, same stock and moment {(a & b).sum() / b.sum() * 100:.2f}%")
names = ['quiet-base', 'ema-pullback', 'macd-second-wind', 'ema-cross', 'vwap-reclaim']; use = np.ones(L.K, bool)
for key, (nm, mask) in zip(names, v2.five_v2(L).items()):
    t = L.trades(mask, days=use); day, rows = account(t, L.K, syms=X.syms, dates=L.dates); R = {(r['day'], r['sym'], r['a']): r for r in rows}; Q = {}
    for x in out[key]['trades']:
        e = datetime.fromtimestamp(x['entry_time'] / 1000, IST); Q[(int(e.strftime('%Y%m%d')), x['symbol'], e.hour * 60 + e.minute - 555)] = x
    both = set(R) & set(Q); print(f"{nm:22} research {len(R)} trades Rs {sum(r['pnl'] for r in rows):,.0f} | platform {len(Q)} Rs {sum(x['net'] for x in Q.values()):,.0f} | identical entries {len(both)}")
    for k in sorted(set(R) ^ set(Q)): i = ix[k[1]]; print('     only', 'research' if k in R else 'platform', k, round(R[k]['pnl'] if k in R else Q[k]['net']), '| research 5-day', L.r5[i, list(L.dates).index(k[0]), 0], 'ATR', L.datr[i, list(L.dates).index(k[0]), 0])
