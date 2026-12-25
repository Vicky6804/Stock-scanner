"""Same platform-only search on 3- and 15-minute candles."""
import sys, time, numpy as np, team, team5
from team5 import *
tf = int(sys.argv[1]); t = time.time()
class Other(Mine):
    def __init__(s, flip=None):
        old = World.__init__; World.__init__ = lambda q, _tf, fl=None: old(q, tf, fl)
        try: super().__init__(flip)
        finally: World.__init__ = old
team5.Mine = Other; W, P, tm, parts, d, n, h = team5.run(); print(f'{tf}-minute: best team {line(d)}, {n / DAYS:.1f} trades a day\n   FAIR {line(h)} | autumn {h[:56].mean():+.2f}, month {h[56:].mean():+.2f}')
for j in tm: print('     ', describe(W[0], P[NB][j][2]))
for seed in (1, 2): *_, d, n, h = team5.run(np.random.default_rng(seed).random(DAYS) < .5); print(f'   scrambled {seed}: best {d.mean():+.2f}, fair {h.mean():+.2f}')
print(f'{time.time() - t:.0f}s')
