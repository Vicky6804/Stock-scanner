"""BUILD half: which features of a listed stock line up with its move to 15:10, relative to the market? Rank correlation per session, averaged."""
import numpy as np
from scipy.stats import rankdata
from lab import *
L = Lab(); B = np.flatnonzero(L.half == 0); M0 = L.m[..., 0]
c, atr = L.c, L.atr; day_o = L.o[:, :, :1]; adtv = L.X.adtv[:, L.T][:, :, None] * np.ones(75)
rng6 = (L.roll(L.h, 6, np.max) - L.roll(L.l, 6, np.min)) / atr
F = {'list rank (lower = better)': L.rank.astype(float), 'scanner score': L.score, 'relative volume (RVOL)': L.rvol, 'volume of this candle vs usual': L.slot_ratio,
     'day change %': L.chg, 'opening gap %': (day_o / L.prev - 1) * 100 * np.ones(75), 'move since open %': (c / day_o - 1) * 100, 'distance above VWAP %': L.gap,
     'distance below day high %': (L.dh / c - 1) * 100, 'position in day range': (c - L.dl) / np.maximum(L.dh - L.dl, 1e-9), 'ATR % (how jumpy)': atr / c * 100,
     'average daily value (size)': adtv, 'ADX': L.adx, 'RSI': L.rsi, 'EMA9 minus EMA20 (in ATR)': (L.e9 - L.e20) / atr, 'EMA20 minus EMA50 (in ATR)': (L.e20 - L.e50) / atr,
     'MACD minus signal (in ATR)': (L.macd - L.macds) / atr, 'last 30 min move %': (c / L.roll(c, 6, lambda a, ax: a[:, :, 0], skip=0) - 1) * 100, '30-min range (in ATR, low = tight)': rng6,
     'minutes on the list in a row': L.run.astype(float), 'above previous day high %': (c / L.pdh - 1) * 100}
def ic(times, need=None):
    rows = []
    for nm, f in F.items():
        per = []
        for k in B:
            v = []
            for b in times:
                a = 5 * b + 6; r = (M0[:, k, 355] / M0[:, k, a] - 1) * 100; ok = L.on[:, k, b] & np.isfinite(f[:, k, b])
                if ok.sum() >= 12: v.append(np.corrcoef(rankdata(f[ok, k, b]), rankdata(r[ok]))[0, 1])
            if v: per.append(np.nanmean(v))
        per = np.array(per); rows.append((nm, per.mean(), per.mean() / (per.std(ddof=1) / np.sqrt(len(per))), (per > 0).sum(), len(per)))
    return rows
early, late = ic([9, 12, 15, 18, 21, 24]), ic([30, 34, 38, 42, 46, 50])
print(f"{'feature':38} {'10:00-11:20':>26} {'11:45-13:30':>26}")
for a, b in sorted(zip(early, late), key=lambda x: -abs(x[0][1] + x[1][1])): print(f'{a[0]:38} {a[1]:+.3f} (t {a[2]:+.1f}, {a[3]}/{a[4]} days)   {b[1]:+.3f} (t {b[2]:+.1f}, {b[3]}/{b[4]} days)')
print('\n0.05 is small, 0.10 is useful; |t| under 2 is not distinguishable from luck. 21 features x 2 windows = 42 looks, so about 2 will pass |t| 2 by chance.')
# market direction: does NIFTY above its own average at entry time help longs?
mk = L.mkt; up = L.n_c > L.n_twap
for nm, q in (('NIFTY above its average price so far today', up), ('NIFTY below it', ~up)):
    v = [(mk[k, 355] - mk[k, 5 * b + 6]) for k in B for b in range(9, 57) if q[k, b]]; print(f'{nm}: average liquid stock then moves {np.mean(v):+.3f}% to 15:10 ({len(v)} five-minute points)')
