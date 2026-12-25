"""How much of a listed stock's day happens before it first appears on the list, and how much after?"""
from hold import load, MOM, EXT, t
import numpy as np
for name, cube, scan in (('autumn 2025', EXT / 'filled.npz', EXT / 'scan.npz'), ('Dec 2026 month', MOM / 'cube.npz', MOM / 'scan.npz')):
    M, adtv, T, rank, N, days = load(cube, scan); print(name)
    for lab, u, v in (('first listed 09:30-10:30', 2, 14), ('first listed 10:30-12:00', 15, 32), ('first listed 12:00-14:00', 33, 56), ('any time 09:30-14:00', 2, 56)):
        A, B, H = [], [], []
        for k, d in enumerate(T):
            on = rank[:, k] < 99; first = np.where(on.any(1), on.argmax(1), 999); q = np.flatnonzero((first >= u) & (first <= v)); 
            if len(q) < 2: continue
            m = 5 * first[q] + 6; o = M[q, d, :, 0]; e = o[np.arange(len(q)), m]; A.append(np.mean(e / o[:, 1] - 1) * 100); B.append(np.mean(o[:, 355] / e - 1) * 100); H.append(np.mean(o[np.arange(len(q)), np.minimum(m + 60, 355)] / e - 1) * 100)
        print(f'  {lab:26} open to listing {t(A):>18} | next hour {t(H):>18} | listing to 15:10 {t(B):>18}')
