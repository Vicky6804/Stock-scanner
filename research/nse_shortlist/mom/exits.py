"""BUILD half: which exits suit listed stocks? Entries are plain: top-10 of the list, at four fixed times, no cleverness."""
import numpy as np
from lab import *
L = Lab(); B = L.half == 0
m = np.zeros(L.on.shape, bool)
for b in (14, 26, 38, 50): m[:, :, b] = L.rank[:, :, b] < 10                                    # 10:30, 11:30, 12:30, 13:30
print('typical 5-min ATR of listed stocks: %.2f%% of price; cost of a round trip at Rs 1.5 lakh: %.3f%% charges + 0.08%% slippage' % (np.nanmedian((L.atr / L.c)[m] * 100), cost_pct()))
run = lambda name, **kw: print(stats(L.simulate(m, once=False, days=B, **kw), L.K, name))
run('no stop, hold to 15:10', stop=50.)
for sp in (.4, .6, .8, 1., 1.5, 2.): run(f'stop {sp}%, hold to 15:10', stop=sp)
for q in (1.5, 2., 3., 4., 6.): run(f'stop {q} x ATR, hold to 15:10', stop=q * L.atr)
for sp, tg in ((.6, 1.5), (.6, 2.), (1., 1.), (1., 1.5), (1., 2.), (1.5, 1.)): run(f'stop {sp}%, target {sp * tg:.1f}%', stop=sp, target=tg)
for sp, tr in ((1., .6), (1., 1.), (1.5, 1.), (1.5, 1.5)): run(f'stop {sp}%, trailing {tr}%', stop=sp, trail=tr)
run('stop 1%, to break-even after +1%', stop=1., be=1.)
