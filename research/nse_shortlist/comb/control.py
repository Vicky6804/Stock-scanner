"""Would this search find real strategies if they existed? Five random rules get a true edge added to their results; the search is not told which."""
import sys, time
import numpy as np
from team import *
def nested(worlds):
    P = pool(worlds); h = np.zeros(DAYS)
    for o in range(NB):
        te = BLOCK == o; _, pt = build(P[o], worlds, ~te); x, _ = play(pt); h[te] = x[te]
    return h, P
mode, seed = sys.argv[1], int(sys.argv[2]); t = time.time(); rng = np.random.default_rng(seed); flip = rng.random(DAYS) < .5; worlds = [World(tf, flip) for tf in (5, 15, 3)]; s = worlds[0]
if mode == 'plant':
    add = float(sys.argv[3]); hidden = []
    while len(hidden) < 5:
        g, r = int(rng.integers(len(s.groups))), int(rng.integers(len(s.pairs))); rule = (g, 'hour', '09:30-14:15', r, 1); k = len(s.rows(*rule[:4]))
        if 60 <= k <= 160 and len(s.pairs[r]) == 2 and g not in [h[0] for h in hidden]: hidden.append(rule)
    for g, mem, w, r, p in hidden:                                                     # edge goes to the exit price of the trades of that rule, whatever exit plan is used
        side, k, m = s.groups[g]; q = m & s.win[w] & ((s.bits & s.fb[r]) == s.fb[r]); e, x, xm = s.out[side]; real = np.where(s.mirror[q], -side, side); x[q] *= (1 + real[:, None] * add / 100)
    parts = [s.signals(rule) for rule in hidden]; d, n = play(parts); print(f'scrambled data + five hidden strategies with +{add}% a trade added, seed {seed}\n  trading exactly those five: {line(d)}, {n / DAYS:.1f} trades a day')
h, P = nested(worlds); print(f"{'' if mode == 'plant' else f'scrambled data, nothing to find, seed {seed}' + chr(10)}  fair score of the search: {line(h)} | {time.time() - t:.0f}s", flush=True)
