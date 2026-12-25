"""Previous-day values and eligibility per stock and day (store/dailymeta.npy). Run after s1_daily.py."""
import json
from pathlib import Path
import numpy as np, pandas as pd
S = Path(__file__).resolve().parent / 'store'
d = pd.read_pickle(S / 'daily.pkl'); uni = json.load(open(S / 'universe.json'))
d = d[d.sym.isin(uni)].copy(); g = d.groupby('sym')
d['prev_h'] = g.h.shift(1); d['prev_l'] = g.l.shift(1); d['dint'] = d.day.dt.strftime('%Y%m%d').astype(int)
out = {s: dict(day=x.dint.values.astype(np.int32), elig=x.eligible.values, prev_c=x.prev_c.values,
               prev_h=x.prev_h.values, prev_l=x.prev_l.values, med20=x.med20_prev.values) for s, x in d.groupby('sym')}
np.save(S / 'dailymeta.npy', out, allow_pickle=True); print(len(out), 'stocks')
