"""Autumn 2025 dataset: same cube, same scanner replay, same daily features. No strategy is run here."""
import json, sys, time
from pathlib import Path
import numpy as np
E = Path(sys.argv[1]); sys.path.insert(0, str(E.parent / 'mom'))
import cube, scan
cube.OUT, cube.RAW = E, E / 'raw'
t = time.time(); syms, days, M, prev, adtv = cube.build(); print(len(syms), 'stocks;', len(days), 'full sessions', days[0], '->', days[-1])
o = M[:-1, :, :, 0]; have = np.isfinite(o); print('missing minutes %:', round(100 * (1 - have[have.any((1, 2))].mean()), 3))
bad = np.array([not have[i].all() for i in range(len(syms))]); print('stocks without a full history here (new listings, halts):', int(bad.sum()), [syms[i] for i in np.flatnonzero(bad)][:12])
gap = np.abs(M[:-1, :, 0, 0] / prev[:-1] - 1); print('overnight gaps over 15%:', [(syms[a], int(days[b]), round(float(gap[a, b]) * 100)) for a, b in zip(*np.where(gap > .15))])
