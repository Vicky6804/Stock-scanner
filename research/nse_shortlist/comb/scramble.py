"""The same team search in a world where nothing can work: on randomly chosen days every buy gets the short's result and every short the buy's."""
import sys, time
import numpy as np
from team import *
t = time.time(); rng = np.random.default_rng(int(sys.argv[1])); flip = rng.random(DAYS) < .5; worlds = [World(tf, flip) for tf in (5, 15, 3)]; P = pool(worlds); team, parts = build(P[NB], worlds, np.ones(DAYS, bool)); d, n = play(parts)
print(f'scrambled world {sys.argv[1]}: rules that pass {len(P[NB])}; best team of {len(team)} shows {line(d)} | autumn {d[:56].mean():+.2f}, month {d[56:].mean():+.2f} | trades a day {n / DAYS:.1f} | {time.time() - t:.0f}s')
