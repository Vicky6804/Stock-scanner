"""Both halves side by side: which effects repeat? Pooled over all listed stocks on a 15-minute grid 10:00-13:00, net of costs, stop 3 ATR, target 3R, exit 15:10."""
import json
import numpy as np
from final import *
from filters import extras
import lab
L = TF(5); L0 = lab.Lab(); E = extras(L0); H = [L.half == 0, L.half == 1]; atr = L.atr; hist = (L.macd - L.macds) / atr; mom = E['mom']; r5 = np.broadcast_to(L.r5, L.on.shape); datr = np.broadcast_to(L.datr, L.on.shape); up = np.broadcast_to((L.n_c > L.n_twap)[None], L.on.shape)
grid = np.zeros(75, bool); grid[8:45:3] = True; nch = (L.n_c / L.n_prev[:, None] - 1) * 100; rs = L.chg - nch[None]; above = np.cumsum(L.c > L.vwap, 2) / np.arange(1, 76); ph = L0.pdh
def pts(mask, days):
    """every qualifying point, each session is one observation"""
    m = mask & grid[None, None, :] & days[None, :, None]; s, k, b = np.nonzero(m)
    if len(s) < 30: return None
    net = []; T = {}
    a = L.end[b] + 1; M = L.m; ent = M[s, k, a, 0] * 1.0004; dist = 3 * atr[s, k, b]; W = np.arange(375)[None]; inn = (W >= a[:, None]) & (W < 355); O, Hh, Lw = M[s, k, :, 0], M[s, k, :, 1], M[s, k, :, 2]; st, tg = ent - dist, ent + 3 * dist; i = np.arange(len(s))
    hs, ht = inn & (Lw <= st[:, None]), inn & (Hh > tg[:, None]); fs, ft = np.where(hs.any(1), hs.argmax(1), 999), np.where(ht.any(1), ht.argmax(1), 999); px = O[:, 355] * .9996; q = ft < fs; px = np.where(q, tg, px); q = (fs <= ft) & (fs < 999); px = np.where(q, np.minimum(st, O[i, np.minimum(fs, 374)]) * .9996, px)
    g = (px / ent - 1) * 100; net = g - cost_pct(g); d = np.array([net[k == z].mean() for z in np.unique(k)]); return net.mean(), d.mean(), d.mean() / (d.std(ddof=1) / np.sqrt(len(d))), (d > 0).sum(), len(d), len(s)
on = L.on; mk = [np.mean([(L.mkt[k, 355] - L.mkt[k, L.end[b] + 1]) for k in np.flatnonzero(h) for b in np.flatnonzero(grid)]) for h in H]; print(f'average liquid stock over the same windows: build {mk[0]:+.3f}%, check {mk[1]:+.3f}%')
G = {'any listed stock': on, 'top 5 of the list': L.rank < 5, 'top 10': L.rank < 10, 'RVOL 2.5+': on & (L.rvol >= 2.5), 'RVOL 4+': on & (L.rvol >= 4), 'RVOL 1.5-2.5': on & (L.rvol >= 1.5) & (L.rvol < 2.5), '5-day over 3%': on & (r5 > 3), '5-day 0-3%': on & (r5 > 0) & (r5 <= 3), '5-day under 0%': on & (r5 < 0),
     'MACD above signal': on & (hist > 0), 'MACD below signal': on & (hist <= 0), 'MACD above zero and signal': on & (hist > 0) & (L.macd > 0), 'last 30 min up 0.3%+': on & (mom > .3), 'ADX 25+, +DI > -DI': on & (L.adx >= 25) & (L.pdi > L.mdi), 'ADX under 20': on & (L.adx < 20), 'sector 2+ peers': on & (E['peers'] >= 2), 'sector 0 peers': on & (E['peers'] == 0),
     'daily ATR 3%+': on & (datr >= 3), 'daily ATR under 2.5%': on & (datr < 2.5), 'NIFTY above average': on & up, 'NIFTY below average': on & ~up, 'beats NIFTY by 1.5%+': on & (rs >= 1.5), 'day change under 2%': on & (L.chg < 2), 'day change 2-4%': on & (L.chg >= 2), 'above VWAP all day': on & (above > .95), 'over previous day high': on & (L.c > ph), 'under previous day high': on & (L.c <= ph),
     'volume of candle 1.5x+': on & (L.volx >= 1.5), 'near day high (0.3%)': on & (L.c >= .997 * L0.dh), '1%+ below day high': on & (L.c < .99 * L0.dh), 'large (avg value 200 Cr+)': on & (L.X.adtv[:, L.T][:, :, None] >= 200), 'smaller (30-100 Cr)': on & (L.X.adtv[:, L.T][:, :, None] < 100)}
print(f"{'net % after costs, one observation per session':34} {'BUILD':>32} {'CHECK':>32}   repeats?")
for nm, m in G.items():
    r = [pts(m, h) for h in H]; f = lambda x: 'too few' if x is None else f'{x[1]:+.3f} (t {x[2]:+.1f}, {x[3]}/{x[4]} d, n {x[5]})'
    print(f"{nm:34} {f(r[0]):>32} {f(r[1]):>32}   {'both above 0' if None not in r and r[0][1] > 0 and r[1][1] > 0 else 'both below 0' if None not in r and r[0][1] < 0 and r[1][1] < 0 else ''}")
