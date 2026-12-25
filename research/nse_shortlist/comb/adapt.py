"""'Trade what has been working': every evening rank all rules by their last N days on the shortlist, trade the best ones the next day. Uses only the past, so every day is a fair test."""
import sys, time
import numpy as np
from search import *
SOLO = [r for r, p in enumerate(PAIRS) if len(p) <= 1]; PK = [0, 1, 5, 6, 11, 13, 16]              # no filter or one filter; seven exits

@njit(parallel=True, cache=True)
def daily(rows, bits, fb, day, sym, a, ent, px, xm, atr, stops, plans, side, nd, ns):
    nf, P = len(fb), len(plans); R = np.zeros((nf, P, nd), np.float32); nt = np.zeros((nf, P), np.int32)
    for r in prange(nf):
        last = np.full(ns, -1); sig = np.empty(len(rows), np.int64); n = 0; b0, b1 = fb[r, 0], fb[r, 1]
        for i in rows:
            if (bits[i, 0] & b0) == b0 and (bits[i, 1] & b1) == b1 and last[sym[i]] != day[i]: last[sym[i]] = day[i]; sig[n] = i; n += 1
        lk = np.full(ns, -1); dist = np.empty(len(px))
        for q in range(P):
            p = plans[q]; out = np.zeros(nd)
            for z in range(n): dist[sig[z]] = stops[p] * atr[sig[z]]
            nt[r, q], _ = account(sig[:n], day, sym, a, ent, px[:, p], xm[:, p], dist, side, out, lk, q + 1); R[r, q] = out
    return R, nt
def table():
    R, key = [], []
    for g, (side, nm, m) in enumerate(GROUPS):
        t = 'L' if side == 'buy' else 'S'
        for mem in ('now', 'hour'):
            for w, (u, v) in WIN.items():
                rows = np.flatnonzero(m & clock(u, v) & (D['on'] if mem == 'now' else True))
                if len(rows) < 40: continue
                r, n = daily(rows, BITS, FB[SOLO], day, sym, minute, D['ent' + t], D['px' + t], D['xm' + t], atr, PLANS[:, 0], np.array(PK), 1 if side == 'buy' else -1, DAYS, NS); ok = n >= 30; i, j = np.nonzero(ok); R.append(r[ok]); key += [(g, mem, w, SOLO[x], PK[y]) for x, y in zip(i, j)]
    return np.concatenate(R), key
if __name__ == '__main__':
    t = time.time(); R, key = table(); print(f'{len(R):,} rules on {TFM}-minute candles, average {R.mean():+.2f}% a day, {time.time() - t:.0f}s'); G = np.array([k[0] for k in key]); cs = np.cumsum(np.c_[np.zeros(len(R)), R], 1); c2 = np.cumsum(np.c_[np.zeros(len(R)), R.astype(float) ** 2], 1)
    print(f"{'look back':>10} {'rules used':>11}   next day, average % a day (autumn / month)")
    for N in (3, 5, 10, 15, 20):
        for K in (5, 30, 300):
            out = np.full(DAYS, np.nan)
            for s0, s1 in ((0, 56), (56, 78)):
                for d in range(s0 + N, s1):
                    mu = (cs[:, d] - cs[:, d - N]) / N; sd = np.sqrt(np.maximum((c2[:, d] - c2[:, d - N]) / N - mu ** 2, 0)); sc = mu / (sd / np.sqrt(N) + .1); o = np.argsort(-sc)[:4000]
                    if K <= 30: seen = {}; o = [i for i in o if seen.setdefault(G[i], 0) < max(1, K // 15) and not seen.update({G[i]: seen[G[i]] + 1})][:K]                                       # spread over different entries
                    else: o = o[:K]
                    out[d] = R[o, d].mean()
            x = out[np.isfinite(out)]; print(f'{N:7} days {K:11}   {x.mean():+.2f}  (t {x.mean() / x.std(ddof=1) * np.sqrt(len(x)):+.1f})   {np.nanmean(out[:56]):+.2f} / {np.nanmean(out[56:]):+.2f}   days in profit {(x > 0).sum()}/{len(x)}')
    m = R.mean(0); print(f'\ndoes one day\'s average result of all rules tell you about the next? correlation {np.corrcoef(np.r_[m[:55], m[56:77]], np.r_[m[1:56], m[57:78]])[0, 1]:+.2f}'); print(f'{time.time() - t:.0f}s')
