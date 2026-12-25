"""Do combinations that did well in one period do well in the other? And does spreading over many good combinations help? All 25 million, nothing picked by hand."""
import time
import numpy as np
from search import *

@njit(parallel=True, cache=True)
def sweep2(rows, bits, fb, day, sym, a, ent, px, xm, atr, stops, side, block, nb, ns):
    nf, P = len(fb), len(stops); nd = len(block); score = np.full((nf, P, nb), np.float32(-9)); s0 = np.zeros((nf, P, nb), np.float32); ma = np.zeros((nf, P), np.float32); mb = ma.copy(); nt = np.zeros((nf, P), np.int32)
    for r in prange(nf):
        last = np.full(ns, -1); sig = np.empty(len(rows), np.int64); n = 0; b0, b1 = fb[r, 0], fb[r, 1]
        for i in rows:
            if (bits[i, 0] & b0) == b0 and (bits[i, 1] & b1) == b1 and last[sym[i]] != day[i]: last[sym[i]] = day[i]; sig[n] = i; n += 1
        if n < 40: continue
        lk = np.full(ns, -1); dist = np.empty(len(px))
        for p in range(P):
            out = np.zeros(nd)
            for q in range(n): dist[sig[q]] = stops[p] * atr[sig[q]]
            t, _ = account(sig[:n], day, sym, a, ent, px[:, p], xm[:, p], dist, side, out, lk, p + 1); nt[r, p] = t; ma[r, p] = out[:56].mean(); mb[r, p] = out[56:].mean()
            s1 = np.zeros(nb); s2 = np.zeros(nb); c = np.zeros(nb); act = np.zeros(nb)
            for d in range(nd): g = block[d]; s1[g] += out[d]; s2[g] += out[d] ** 2; c[g] += 1; act[g] += out[d] != 0
            S1, S2, N, A = s1.sum(), s2.sum(), c.sum(), act.sum(); s0[r, p] = s1.astype(np.float32)
            for g in range(nb):
                u, w, m, v = S1 - s1[g], S2 - s2[g], N - c[g], A - act[g]
                if v >= .4 * m: mu = u / m; score[r, p, g] = mu / (np.sqrt(max(w / m - mu * mu, 0) / (m - 1)) + .05)
    return score, s0, ma, mb, nt
if __name__ == '__main__':
    t0 = time.time(); KEEP = 5000; top = [[] for _ in range(NB)]; edges = np.array([-9, -.7, -.3, 0, .3, .5, .7, 1.3, 99.]); names = ['below -0.7', '-0.7 to -0.3', '-0.3 to 0', '0 to +0.3', '+0.3 to +0.5', '+0.5 to +0.7', '+0.7 to +1.3', 'above +1.3']; acc = np.zeros((2, 8, 3))
    for side, nm, m in GROUPS:
        t = 'L' if side == 'buy' else 'S'; sd = 1 if side == 'buy' else -1
        for mem in ('now', 'hour'):
            for w, (u, v) in WIN.items():
                rows = np.flatnonzero(m & clock(u, v) & (D['on'] if mem == 'now' else True))
                if len(rows) < 40: continue
                sc, s0, ma, mb, nt = sweep2(rows, BITS, FB, day, sym, minute, D['ent' + t], D['px' + t], D['xm' + t], atr, PLANS[:, 0], sd, BLOCK, NB, NS); ok = nt >= 40; a, b = ma[ok], mb[ok]
                for q, (x, y) in enumerate(((b, a), (a, b))): z = np.digitize(x, edges) - 1; acc[q, :, 0] += np.bincount(z, minlength=8)[:8]; acc[q, :, 1] += np.bincount(z, y, 8)[:8]; acc[q, :, 2] += np.bincount(z, y > 0, 8)[:8]
                for o in range(NB):
                    c = sc[:, :, o].ravel(); j = np.argpartition(-c, KEEP)[:KEEP]; j = j[c[j] > -9]; top[o].append(np.c_[c[j], s0[:, :, o].ravel()[j]])
    for q, (x, y) in enumerate((('Dec 2026 month', 'autumn 2025'), ('autumn 2025', 'Dec 2026 month'))):
        print(f'\ncombinations grouped by what they made in the {x}, and what the SAME ones made in {y}')
        for i, n in enumerate(names):
            if acc[q, i, 0]: print(f'  {n:14} % a day: {int(acc[q, i, 0]):>11,} combinations  ->  {acc[q, i, 1] / acc[q, i, 0]:+.2f}% a day, {acc[q, i, 2] / acc[q, i, 0]:.0%} above zero')
    nd = np.bincount(BLOCK); print('\nspreading over many: the best N combinations chosen on the other weeks, average result on the week left out')
    for K in (5, 50, 500, 5000):
        x = np.array([(lambda z: z[np.argsort(-z[:, 0])[:K], 1].mean())(np.concatenate(top[o])) for o in range(NB)]); m = x / nd; se = np.sqrt(np.average((m - np.average(m, weights=nd)) ** 2, weights=nd) / (NB - 1)); mu = x.sum() / DAYS; print(f'  best {K:5}: {mu:+.2f}% a day (roughly {mu - 2 * se:+.2f} to {mu + 2 * se:+.2f}), autumn {x[:12].sum() / 56:+.2f}, month {x[12:].sum() / 22:+.2f}')
    print(f'{time.time() - t0:.0f}s')
