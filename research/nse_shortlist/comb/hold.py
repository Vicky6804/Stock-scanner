"""Where do the shortlist's gains happen? Average move of the listed stocks: during the day, overnight, and over the next days, against the average liquid stock."""
import sys
from pathlib import Path
import numpy as np
C = Path(__file__).resolve().parent; MOM, EXT = C.parent / 'mom', C.parent / 'ext'
def load(cube, scan): z = np.load(cube); s = np.load(scan); return z['M'][:-1].astype(np.float32), z['adtv'][:-1], s['days'], s['rank'].transpose(1, 0, 2), z['M'][-1], z['days']
def t(x): x = np.array(x); x = x[np.isfinite(x)]; return f'{x.mean():+.2f}% (t {x.mean() / x.std(ddof=1) * np.sqrt(len(x)):+.1f})'
rows = {}
for name, cube, scan in (('autumn 2025', EXT / 'filled.npz', EXT / 'scan.npz'), ('Dec 2026 month', MOM / 'cube.npz', MOM / 'scan.npz')):
    M, adtv, T, rank, N, days = load(cube, scan); D = M.shape[1]; o = lambda d, m: M[:, d, m, 0]; res = {}
    for lab, pick in (('on the list at 15:05', lambda k: rank[:, k, 69] < 99), ('top 5 at 15:05', lambda k: rank[:, k, 69] < 5), ('on the list at any time that day', lambda k: (rank[:, k] < 99).any(1)), ('listed 2+ hours', lambda k: (rank[:, k] < 99).sum(1) >= 24)):
        g = {q: [[], []] for q in ('same day, 09:20 to 15:10', 'overnight, 15:10 to 09:20', '1 day', '3 days', '5 days', '10 days')}
        for k, d in enumerate(T):
            p = pick(k); liq = adtv[:, d] >= 30; p = p & liq
            if p.sum() < 3: continue
            def add(q, r): g[q][0].append(np.nanmean(r[p]) * 100); g[q][1].append((np.nanmean(r[p]) - np.nanmean(r[liq])) * 100)
            add('same day, 09:20 to 15:10', o(d, 355) / o(d, 6) - 1)
            if d + 1 < D: add('overnight, 15:10 to 09:20', o(d + 1, 6) / o(d, 355) - 1)
            for n, q in ((1, '1 day'), (3, '3 days'), (5, '5 days'), (10, '10 days')):
                if d + n < D: add(q, o(d + n, 355) / o(d, 355) - 1)
        res[lab] = g
    rows[name] = res
for lab in rows['autumn 2025']:
    print(f"\n{lab.upper():36}{'autumn 2025: gain':>22}{'vs other stocks':>20}{'Dec month: gain':>24}{'vs other stocks':>20}")
    for q in rows['autumn 2025'][lab]: a, b = rows['autumn 2025'][lab][q], rows['Dec 2026 month'][lab][q]; print(f'  {q:34}{t(a[0]):>22}{t(a[1]):>20}{t(b[0]):>24}{t(b[1]):>20}')
