"""Where does the positive fair score come from, and does it survive other settings?"""
import time, collections
import numpy as np
import team5
from team5 import *
t = time.time(); W, P, tm, parts, d, n, h = run(); s = W[0]; weeks = [h[BLOCK == b].sum() for b in range(NB)]; print('fair score by week, %:', ' '.join(f'{x:+.1f}' for x in weeks)); print(f'without its best week {np.delete(h, np.flatnonzero(BLOCK == int(np.argmax(weeks)))).mean():+.2f}% a day, without its best two {h[~np.isin(BLOCK, np.argsort(weeks)[-2:])].mean():+.2f}')
used = collections.Counter(); own = collections.defaultdict(float)
for o in range(NB):
    te = BLOCK == o; T_, pt = build(P[o], W, ~te, 6, 5); S_ = merge(pt); names = [P[o][j][2] for j in T_]
    for r in names: used[describe(s, r)] += 1
    for k in range(len(pt)): x, _ = play([p for i, p in enumerate(pt) if i != k]); full, _ = play(pt); own[describe(s, names[k])] += (full[te] - x[te]).sum()
print('\nrules used (weeks chosen out of 17) and how much the fair score loses without them, % a day')
for r, c in used.most_common(14): print(f'  {c:2}  {own[r] / DAYS:+.2f}  {r}')
print('\npicked in one period, traded in the other'); per = np.r_[np.zeros(56, bool), np.ones(22, bool)]
import team
def cross(train):
    """rules and team chosen only on the training days"""
    keep = [b for b in range(NB) if train[BLOCK == b].all()]; best = []
    for g, (side, k, m) in enumerate(s.groups):
        got = []
        for mem in ('now', 'hour'):
            for w in WIN:
                rows = np.flatnonzero(m & s.win[w] & (s.on if mem == 'now' else True))
                if len(rows) < 30: continue
                e, x, xm = s.out[side]; V, nt = weekly(rows, s.bits, s.fb, s.day, s.sym, s.a, e, x, xm, s.atr, PLANS[:, 0], np.array(EXITS), side, s.mirror, BLOCK, NB, s.ns); V = V[:, :, keep].astype(float) / ND[keep]; Q = V.mean(1, keepdims=True) * np.ones((1, len(EXITS), 1)); tt = lambda U: U.mean(2) / (U.std(2, ddof=1) / np.sqrt(len(keep)) + .04); sc = np.where((nt >= 45) & (V.mean(2) > 0) & (Q.mean(2) > 0), .5 * tt(V) + .5 * tt(Q), -9)
                for q in np.argsort(-sc, axis=None)[:18]:
                    r, p = divmod(int(q), len(EXITS))
                    if sc[r, p] > 0: got.append((float(sc[r, p]), 0, (g, mem, w, r, EXITS[p])))
        seen = set()
        for v in sorted(got, key=lambda z: -z[0]):
            if v[2][3] not in seen and len(seen) < 6: seen.add(v[2][3]); best.append(v)
    tm, pt = build(best, W, train, 6, 5); x, n = play(pt); return tm, pt, x, best
for lab, tr in (('autumn', ~per), ('month', per)):
    tm_, pt, x, best = cross(tr); print(f'  chosen on the {lab}: there {x[tr].mean():+.2f}% a day, on the other period {line(x[~tr])}')
    for j in tm_: print('      ', describe(s, best[j][2]))
print('\nsame search with other settings, fair score % a day (scrambled worlds: see null5)')
base = dict(EXITS=team5.EXITS)
for size, least in ((3, 3), (4, 4), (5, 5), (6, 5), (8, 5), (10, 8)):
    f = np.zeros(DAYS)
    for o in range(NB): te = BLOCK == o; _, pt = build(P[o], W, ~te, size, least); x, _ = play(pt); f[te] = x[te]
    print(f'  {size:2} strategies: {line(f)}')
print(f'{time.time() - t:.0f}s')
