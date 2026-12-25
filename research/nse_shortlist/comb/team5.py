"""The team search with only what the platform can run today: 5-minute candles, its own indicators, two filters at most."""
import sys, time, pickle, itertools
import numpy as np
import team
from team import *
team.BUY = ['orb', 'pdh', 'high30', 'high60', 'macd_x', 'ema9_20', 'ema20_50', 'pull20', 'pull9', 'vwap_back', 'rsi50', 'rsi60', 'adx20', 'band', 'spike']
team.SELL = ['orb', 'pdl', 'low30', 'low60', 'macd_x', 'ema9_20', 'ema20_50', 'vwap_lost', 'rsi70', 'rsi50', 'band', 'spike']
DROP = ('over VWAP', 'candle move', 'NIFTY', 'on list', 'listed')
class Mine(World):
    def __init__(s, flip=None):
        super().__init__(5, flip); s.C = {k: v for k, v in s.C.items() if not any(d in k for d in DROP)}; s.cn = list(s.C); s.pairs = [()] + [(i,) for i in range(len(s.cn))] + list(itertools.combinations(range(len(s.cn)), 2)); w = lambda i: np.uint64(1) << np.uint64(i); s.bits = np.zeros(len(s.day), np.uint64); s.fb = np.zeros(len(s.pairs), np.uint64)
        for i, c in enumerate(s.C.values()): s.bits |= np.where(c, w(i), np.uint64(0))
        for r, p in enumerate(s.pairs):
            for i in p: s.fb[r] |= w(i)
def run(flip=None, least=5, size=6):
    W = [Mine(flip)]; P = pool(W); tm, parts = build(P[NB], W, np.ones(DAYS, bool), size, least); d, n = play(parts); h = np.zeros(DAYS)
    for o in range(NB): te = BLOCK == o; _, pt = build(P[o], W, ~te, size, least); x, _ = play(pt); h[te] = x[te]
    return W, P, tm, parts, d, n, h
if __name__ == '__main__':
    t = time.time(); W, P, tm, parts, d, n, h = run(); s = W[0]; print(f'{len(s.pairs) * len(EXITS) * 10 * len(s.groups):,} rules, {len(s.cn)} filters, {len(s.groups)} entries; {len(P[NB])} pass')
    for j, part in zip(tm, parts): a, k = play([part]); print(f'  {describe(s, P[NB][j][2])}  alone: autumn {a[:56].mean():+.2f}, month {a[56:].mean():+.2f}, {k} trades')
    print(f'  together {line(d)} | autumn {d[:56].mean():+.2f}, month {d[56:].mean():+.2f} | trades a day {n / DAYS:.1f}\n  FAIR SCORE {line(h)} | autumn {h[:56].mean():+.2f}, month {h[56:].mean():+.2f} | {time.time() - t:.0f}s', flush=True); pickle.dump([P[NB][j][2] for j in tm], open(C / 'team5.pkl', 'wb'))
    for seed in (1, 2, 3):
        *_, d, n, h = run(np.random.default_rng(seed).random(DAYS) < .5); print(f'  scrambled {seed}: best team shows {line(d)}, {n / DAYS:.1f} trades a day; its fair score {h.mean():+.2f}', flush=True)
    print(f'{time.time() - t:.0f}s')
