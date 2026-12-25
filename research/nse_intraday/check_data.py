"""Are the 5-minute candles complete and right? Uses only days before the locked year."""
import json
from pathlib import Path
import numpy as np, pandas as pd
import engine as E
meta = E.meta(); uni = sorted(json.load(open(E.STORE / 'universe.json'))); z = np.load(E.BARS / 'NIFTY.npz'); nd = np.unique(z['day']); nd = nd[nd < E.RESEARCH_END]; per = {}; need = got = full = 0; miss = []; diff = []
daily = pd.read_pickle(E.STORE / 'daily.pkl')[['sym', 'day', 'h', 'l', 'c', 'v']]; daily = daily[daily.sym.isin(uni)]; daily['d'] = daily.day.dt.strftime('%Y%m%d').astype(int); daily = {s: g for s, g in daily.groupby('sym')}
for s in uni:
    z = np.load(E.BARS / f'{s}.npz'); k = z['day'] < E.RESEARCH_END; day, h, l, c, v = z['day'][k], z['h'][k], z['l'][k], z['c'][k], z['v'][k]; u, st, n = np.unique(day, return_index=True, return_counts=True); m = meta[s]; el = m['day'][m['elig'] & (m['day'] >= 20220103) & (m['day'] < E.RESEARCH_END)]; el = el[np.isin(el, nd)]
    need += len(el); hit = np.isin(el, u); got += hit.sum(); full += (n[np.searchsorted(u, el[hit])] >= 74).sum(); miss += [(s, int(d)) for d in el[~hit]]
    if len(u): 
        g = pd.DataFrame(dict(d=u, H=np.maximum.reduceat(h, st), L=np.minimum.reduceat(l, st), V=np.add.reduceat(v, st))).merge(daily[s], on='d'); g = g[g.d.isin(el)]; diff.append(pd.DataFrame(dict(h=g.H / g.h - 1, l=g.L / g.l - 1, v=g.V / g.v.replace(0, np.nan) - 1)))
print(len(uni), 'stocks |', len(nd), 'NIFTY sessions from', nd[0], 'to', nd[-1]); print(f'eligible stock-days {need:,}, with candles {got:,} ({got / need:.2%}), of those complete {full / got:.2%}'); from collections import Counter; print('days with most gaps:', Counter(d for _, d in miss).most_common(6), '| stocks:', Counter(s for s, _ in miss).most_common(5))
D = pd.concat(diff); print('against the daily candles:', {k: f'within 0.1% on {100 * (D[k].abs() < .001).mean():.1f}%' for k in 'hl'}, f'| volume within 2% on {100 * (D.v.abs() < .02).mean():.1f}%, median gap {D.v.median():+.3%}')
C = Path(__file__).resolve().parents[2] / 'data/archive-nse/shortlist/minutes'; bad = tot = 0
for d in (20250110, 20250514, 20250909, 20251212):
    w = np.load(C / f'{d}.npz'); 
    for i, s in enumerate(w['syms']):
        if s not in uni: continue
        b = np.load(E.BARS / f'{s}.npz'); q = b['day'] == d
        if q.sum() != 75: continue
        M = w['M'][i].reshape(75, 5, 5); cl = M[:, :, 3]; last = np.array([r[np.isfinite(r)][-1] if np.isfinite(r).any() else np.nan for r in cl]); tot += 75; bad += int((np.abs(last / b['c'][q] - 1) > 2e-4).sum())
print(f'against the separately downloaded 1-minute candles: {tot:,} candle closes compared, {bad} differ')
