"""BUILD half: pooled effects over every listed stock (not per idea): entry time, fresh momentum, volume, market state. Net of all costs, stop 3 ATR, exit 15:10."""
import numpy as np
from lab import *
L = Lab(); B = np.flatnonzero(L.half == 0); atr = L.atr
hist = (L.macd - L.macds) / atr; mom = (L.c / L.roll(L.c, 6, lambda a, ax: a[:, :, 0], skip=0) - 1) * 100; up = np.broadcast_to((L.n_c > L.n_twap)[None], L.on.shape)
def every(mask, bars):
    """All qualifying (stock, time) points on a 15-minute grid; each day is one observation."""
    m = np.zeros(L.on.shape, bool); m[:, :, bars] = mask[:, :, bars]; t = L.simulate(m, stop=3 * atr, once=False, start=0, end=62, days=L.half == 0)
    n = len(t['net']); d = np.array([t['net'][t['k'] == k].mean() for k in B if (t['k'] == k).any()]); a = np.array([(t['net'] - t['mkt'])[t['k'] == k].mean() for k in B if (t['k'] == k).any()])
    f = lambda x: f'{x.mean():+.3f}% (t {x.mean() / (x.std(ddof=1) / np.sqrt(len(x))):+.1f}, {(x > 0).sum()}/{len(x)} days)'
    return f'n={n:5}  net {f(d)}   vs market {f(a)}'
W = {'09:30-10:15': range(3, 12, 3), '10:15-11:15': range(12, 24, 3), '11:15-12:15': range(24, 36, 3), '12:15-13:15': range(36, 48, 3), '13:15-14:15': range(48, 60, 3)}
print('entry time, any listed stock'); [print(f'  {w}: {every(L.on, list(b))}') for w, b in W.items()]
print('entry time, listed + MACD above signal + last 30 min up'); fresh = L.on & (hist > 0) & (mom > 0); [print(f'  {w}: {every(fresh, list(b))}') for w, b in W.items()]
mid = list(range(21, 51, 3)); print('\nentries 11:00-13:30 only')
for nm, m in {'any listed': L.on, 'top 10': L.rank < 10, 'top 5': L.rank < 5, 'MACD above signal': L.on & (hist > 0), 'MACD below signal': L.on & (hist <= 0), 'MACD gap over 0.10 ATR': L.on & (hist > .10), 'last 30 min up over 0.3%': L.on & (mom > .3),
              'RVOL 1.5-2.5': L.on & (L.rvol >= 1.5) & (L.rvol < 2.5), 'RVOL 2.5+': L.on & (L.rvol >= 2.5), 'RVOL under 1.5': L.on & (L.rvol < 1.5), 'NIFTY above its average': L.on & up, 'NIFTY below its average': L.on & ~up,
              'day change under 2%': L.on & (L.chg < 2), 'day change 2-4%': L.on & (L.chg >= 2), 'above previous day high': L.on & (L.c > L.pdh), 'below previous day high': L.on & (L.c <= L.pdh),
              'fresh momentum + RVOL 1.5+': fresh & (L.rvol >= 1.5), 'fresh momentum + RVOL 2.5+': fresh & (L.rvol >= 2.5), 'fresh + RVOL 1.5+ + top 10': fresh & (L.rvol >= 1.5) & (L.rank < 10)}.items(): print(f'  {nm:28} {every(m, mid)}')
