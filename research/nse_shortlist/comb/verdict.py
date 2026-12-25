import numpy as np, pickle
from team5 import *
N = np.loadtxt(C / 'null5.txt', usecols=(0, 1, 2, 3, 4)); hs = np.r_[N[:, 1], 1.57, 1.44, 1.57]; f = np.r_[N[:, 2], -.95, -.49, -.52]; z = (.565 - f.mean()) / f.std(ddof=1)
print(f'{len(f)} scrambled worlds. Best team with hindsight: average {hs.mean():+.2f}, highest {hs.max():+.2f}; at least as good as the real +1.59: {(hs >= 1.59).sum()}')
print(f'fair score: average {f.mean():+.2f}, spread {f.std(ddof=1):.2f}, highest {np.sort(f)[-4:]}; at least +0.56: {(f >= .565).sum()}; real one is {z:.1f} spreads above the average')
W, P, tm, parts, d, n, h = run(); cnt = 0; days = np.zeros(DAYS)
for o in range(NB):
    te = BLOCK == o; _, pt = build(P[o], W, ~te, 6, 5); A_ = merge(pt); A_ = A_[te[A_[:, 0].astype(int)]]; o_ = np.zeros(DAYS); cnt += shared(A_, o_, 4, 4); days += o_
print(f'fair test: {cnt} trades, {cnt / DAYS:.1f} a day, {line(days)}; total {days.sum():+.1f}%; same as before: {np.allclose(days, h)}; autumn {days[:56].mean():+.2f}, month {days[56:].mean():+.2f}'); cum = np.cumsum(days); print('worst fall', round((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max(), 1))
