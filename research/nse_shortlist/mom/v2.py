"""FROZEN v2: five entries, one shared 'early mover' filter, one set of exits. 5-minute candles."""
import numpy as np
from account import *
WEEK, TODAY, MOVE = 2.0, 2.0, 3.0           # 5-day return above 2%, up less than 2% today, average daily range (ATR 14) at least 3%
def five_v2(L):
    c, o, h, l, on, vw = L.c, L.o, L.h, L.l, L.on, L.vwap; Z = np.full(c.shape[:2] + (1,), np.nan); prv = lambda a: np.concatenate([Z, a[:, :, :-1]], 2)
    cross = lambda a, b: (a > b) & (prv(a) <= prv(b)); recent = lambda a, n: np.nan_to_num(L.roll(a.astype(float), n, np.max, skip=0)) > 0; hour = recent(on, 12); hh = L.roll(h, 6, np.max); up = L.e9 > L.e20
    F = (L.r5 > WEEK) & (L.chg >= 0) & (L.chg < TODAY) & (L.datr >= MOVE)
    return {'Quiet base start': F & on & (L.adx < 20) & (c > hh) & (c > vw),
            'EMA pullback': F & hour & up & (c > vw) & recent(l <= L.e20, 3) & (c > L.e9) & (L.c_p <= L.e9_p),
            'MACD second wind': F & on & cross(L.macd, L.macds) & (L.macd > 0) & (c > vw) & (L.e20 > L.e50),
            'EMA 9/20 fresh cross': F & on & cross(L.e9, L.e20) & (c > vw),
            'VWAP reclaim': F & hour & cross(c, vw) & (L.volx >= 1)}
def combine(T):
    """One account running all five: every signal in time order, one trade per stock per day."""
    keys = [k for k in next(iter(T.values()))]; n = {k: np.concatenate([t[k] for t in T.values()]) for k in keys}; src = np.concatenate([[i] * len(t['net']) for i, t in enumerate(T.values())]).astype(int); return dict(n, src=src)
def report(L, use, syms, title):
    print(title); T = {n: L.trades(m, days=use) for n, m in five_v2(L).items()}
    for n, t in T.items(): print(stats(t, L.K, n))
    A = combine(T); print(stats(A, L.K, 'all signals together')); print()
    for n, t in list(T.items()) + [('ALL FIVE, one account', A)]: show(n, *account(t, L.K, syms=syms, dates=L.dates), use)
    return T
if __name__ == '__main__':
    L = TF(5); report(L, L.half >= 0, L.X.syms, 'ONE MONTH, 25 Nov - 24 Dec 2026 (22 sessions). These days were used to choose the rules.')
