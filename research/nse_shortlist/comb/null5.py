"""How often does the same search get a fair score this good in a scrambled world, where nothing can work?"""
import sys, time
import numpy as np
from team5 import *
a, b = int(sys.argv[1]), int(sys.argv[2]); t = time.time()
for seed in range(a, b):
    *_, d, n, h = run(np.random.default_rng(seed).random(DAYS) < .5); print(seed, round(d.mean(), 3), round(h.mean(), 3), round(h[:56].mean(), 3), round(h[56:].mean(), 3), f'{time.time() - t:.0f}s', flush=True)
