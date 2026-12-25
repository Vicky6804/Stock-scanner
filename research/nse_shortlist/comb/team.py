"""One account fed by several strategies: up to 4 trades a day in 4 different stocks. Rules limited to what the platform can run, on 3-, 5- and 15-minute candles."""
import itertools, json, pickle, sys, time
from pathlib import Path
import numpy as np
from numba import njit, prange
from engine import account, money, C, PLANS
DAYS = 78; BLOCK = np.r_[np.arange(56) // 5, 12 + np.arange(22) // 5]; NB = int(BLOCK.max()) + 1; ND = np.bincount(BLOCK).astype(float); PER = np.r_[np.zeros(12, int), np.ones(NB - 12, int)]
WIN = {'09:20-10:00': (5, 45), '10:00-11:30': (45, 135), '11:30-14:15': (135, 300), '10:00-13:00': (45, 225), '09:30-14:15': (15, 300)}; EXITS = [0, 1, 2, 5, 6, 7, 11, 13]
BUY = ['any_up', 'orb', 'day_high', 'pdh', 'high30', 'high60', 'macd_x', 'ema9_20', 'ema20_50', 'pull20', 'pull9', 'vwap_bounce', 'vwap_back', 'rsi50', 'rsi60', 'rsi_dip', 'first', 'adx20', 'band', 'spike']
SELL = ['any_dn', 'orb', 'day_low', 'pdl', 'low30', 'low60', 'macd_x', 'ema9_20', 'ema20_50', 'pull20', 'vwap_rej', 'vwap_lost', 'rsi70', 'rsi50', 'first', 'stretch', 'band', 'spike', 'fail_high']
class World:
    def __init__(s, tf, flip=None):
        z = np.load(C / (f'moments_{tf}.npz' if tf != 5 else 'moments.npz')); s.tf = tf; nm = json.load(open(C / 'names.json')); X = z['X']; f = lambda k: X[:, nm['features'].index(k)]; s.f = f; s.day, s.sym, s.a = (z[k].astype(np.int64) for k in ('day', 'sym', 'a')); s.atr = z['atr']; s.on = z['on']; s.rvol = np.nan_to_num(f('rvol')); s.ns = int(s.sym.max()) + 1
        s.out = {1: [z['entL'].copy(), z['pxL'].copy(), z['xmL'].copy()], -1: [z['entS'].copy(), z['pxS'].copy(), z['xmS'].copy()]}; s.mirror = np.zeros(len(s.day), bool)
        if flip is not None:                                                               # scrambled world: on random days every buy gets the result of the short and the other way round
            q = flip[s.day]; s.mirror = q
        end = s.a - 1; s.win = {k: (end >= u) & (end <= v) for k, (u, v) in WIN.items()}; tl, ts = z['TL'], z['TS']; s.groups = [(1, k, tl[:, nm['long'].index(k)]) for k in BUY] + [(-1, k, ts[:, nm['short'].index(k)]) for k in SELL]
        s.C = {'up <1% today': f('chg') < 1, 'up <2% today': f('chg') < 2, 'up >1% today': f('chg') >= 1, 'up >2% today': f('chg') >= 2, 'opened above yesterday': f('gap') > 0, 'opened below yesterday': f('gap') < 0, '5-day gain >0%': f('r5') > 0, '5-day gain >2%': f('r5') > 2, '5-day gain >5%': f('r5') > 5, '5-day loss': f('r5') < 0,
               'daily range >2.5%': f('datr') >= 2.5, 'daily range >3%': f('datr') >= 3, 'daily range >4%': f('datr') >= 4, 'RVOL >1.5': f('rvol') >= 1.5, 'RVOL >2.5': f('rvol') >= 2.5, 'RVOL >4': f('rvol') >= 4, 'RVOL <1.5': f('rvol') < 1.5, 'candle volume >1x': f('volx') >= 1, 'candle volume >1.5x': f('volx') >= 1.5, 'candle volume >3x': f('volx') >= 3, 'candle volume <1x': f('volx') < 1,
               'ADX <20': f('adx') < 20, 'ADX >25': f('adx') >= 25, 'ADX >35': f('adx') >= 35, 'RSI <45': f('rsi') < 45, 'RSI <55': f('rsi') < 55, 'RSI >60': f('rsi') >= 60, 'RSI >70': f('rsi') >= 70, 'MACD over signal': f('hist') > 0, 'MACD under signal': f('hist') < 0, 'MACD >0': f('macd') > 0, 'MACD <0': f('macd') < 0, 'EMA9 > EMA20': f('e9_20') > 0, 'EMA9 < EMA20': f('e9_20') < 0, 'EMA20 > EMA50': f('e20_50') > 0, 'EMA20 < EMA50': f('e20_50') < 0,
               'above VWAP': f('vs_vwap') > 0, 'below VWAP': f('vs_vwap') < 0, '0.7% over VWAP': f('vs_vwap') > .7, '6-candle move >0.5%': f('m30') > .5, '6-candle move <0%': f('m30') < 0, '12-candle move >1%': f('m60') > 1, '12-candle move <0%': f('m60') < 0, 'NIFTY up today': f('nifty') > 0, 'NIFTY down today': f('nifty') < 0, 'NIFTY up >0.3%': f('nifty') > .3, 'NIFTY down >0.3%': f('nifty') < -.3, 'NIFTY above its average': f('nifty_tw') > 0, 'NIFTY below its average': f('nifty_tw') < 0,
               'top 5 on list': f('rank') < 5, 'top 10 on list': f('rank') < 10, 'listed <30 min': f('runs') < 6, 'listed >1 hour': f('runs') >= 12, 'listed >2 hours': f('runs') >= 24}
        s.cn = list(s.C); s.pairs = [()] + [(i,) for i in range(len(s.cn))] + list(itertools.combinations(range(len(s.cn)), 2)); w = lambda i: np.uint64(1) << np.uint64(i); s.bits = np.zeros(len(s.day), np.uint64); s.fb = np.zeros(len(s.pairs), np.uint64)
        for i, c in enumerate(s.C.values()): s.bits |= np.where(c, w(i), np.uint64(0))
        for r, p in enumerate(s.pairs):
            for i in p: s.fb[r] |= w(i)
        if flip is not None:
            for k in range(3): u, v = s.out[1][k], s.out[-1][k]; u2 = u.copy(); q = s.mirror; u[q] = v[q]; v[q] = u2[q]
    def rows(s, g, mem, w, r):
        side, k, m = s.groups[g]; q = m & s.win[w] & (s.on if mem == 'now' else True) & ((s.bits & s.fb[r]) == s.fb[r]); i = np.flatnonzero(q); _, j = np.unique(s.day[i] * 1000 + s.sym[i], return_index=True); return np.sort(i[j])
    def signals(s, rule, prio=0):
        """one line per signal: day, minute, -RVOL, stock, real side, entry, exit, exit minute, stop distance"""
        g, mem, w, r, p = rule; i = s.rows(g, mem, w, r); side = s.groups[g][0]; e, x, m = s.out[side]; return np.c_[s.day[i], s.a[i], np.full(len(i), prio), -s.rvol[i], s.sym[i], np.where(s.mirror[i], -side, side), e[i], x[i, p], m[i, p], PLANS[p, 0] * s.atr[i]]
@njit(parallel=True, cache=True)
def weekly(rows, bits, fb, day, sym, a, ent, px, xm, atr, stops, plans, side, mirror, block, nb, ns):
    nf, P = len(fb), len(plans); W = np.zeros((nf, P, nb), np.float32); nt = np.zeros((nf, P), np.int32)
    for r in prange(nf):
        last = np.full(ns, -1); sig = np.empty(len(rows), np.int64); n = 0; b = fb[r]
        for i in rows:
            if (bits[i] & b) == b and last[sym[i]] != day[i]: last[sym[i]] = day[i]; sig[n] = i; n += 1
        if n < 30: continue
        for q in range(P):
            p = plans[q]; S = np.empty((n, 10))
            for z in range(n): i = sig[z]; S[z, 0] = day[i]; S[z, 1] = a[i]; S[z, 2] = 0; S[z, 3] = 0; S[z, 4] = sym[i]; S[z, 5] = -side if mirror[i] else side; S[z, 6] = ent[i]; S[z, 7] = px[i, p]; S[z, 8] = xm[i, p]; S[z, 9] = stops[p] * atr[i]
            out = np.zeros(len(block)); nt[r, q] = shared(S, out, 4, 4)
            for d in range(len(block)): W[r, q, block[d]] += out[d]
    return W, nt
@njit(cache=True)
def shared(S, out, max_open, max_trades):
    """signals sorted by day and minute -> % of capital per day. A stock is traded at most once a day, whatever strategy asks for it."""
    cur = -1.; no = 0; taken = 0; real = 0.; n = 0; ox = np.zeros(8); op = np.zeros(8); ov = np.zeros(8); hold = np.zeros(8); cap = 100000.
    for z in range(len(S)):
        d, t, sy = S[z, 0], S[z, 1], S[z, 4]
        if d != cur: cur = d; no = 0; taken = 0; real = 0.
        if taken >= max_trades: continue
        dup = False
        for q in range(taken):
            if hold[q] == sy: dup = True
        if dup or not S[z, 9] > 0: continue
        j = 0
        for q in range(no):
            if ox[q] <= t: real += op[q]
            else: ox[j] = ox[q]; op[j] = op[q]; ov[j] = ov[q]; j += 1
        no = j
        if no >= max_open or real <= -.02 * cap: continue
        used = 0.
        for q in range(no): used += ov[q]
        e, x = S[z, 6], S[z, 7]; k = int(min(.01 * cap / S[z, 9], min(cap * 5 / max_open, cap * 5 - used) / e))
        if k < 1: continue
        p = money(k * e, k * x) if S[z, 5] > 0 else money(k * x, k * e); out[int(d)] += p / cap * 100; hold[taken] = sy; ox[no] = S[z, 8]; op[no] = p; ov[no] = k * e; no += 1; taken += 1; n += 1
    return n
def pool(worlds, keep=6):
    """for every fold (each week left out, last = all weeks): the best rules of each entry, judged on weekly results of the rule and of its 8 exit variants together"""
    best = {}
    for wi, s in enumerate(worlds):
        for g, (side, k, m) in enumerate(s.groups):
            acc = [[] for _ in range(NB + 1)]
            for mem in ('now', 'hour'):
                for w in WIN:
                    rows = np.flatnonzero(m & s.win[w] & (s.on if mem == 'now' else True))
                    if len(rows) < 30: continue
                    e, x, xm = s.out[side]; W, nt = weekly(rows, s.bits, s.fb, s.day, s.sym, s.a, e, x, xm, s.atr, PLANS[:, 0], np.array(EXITS), side, s.mirror, BLOCK, NB, s.ns); ok = nt >= 45                                # at least about 3 trades a week
                    if not ok.any(): continue
                    W = W.astype(float); Q = W.mean(1, keepdims=True) * np.ones((1, len(EXITS), 1))
                    def tt(V, o):
                        u = np.ones(NB, bool); u[o:o + 1] = False if o < NB else u[o:o + 1]; n = u.sum(); r = V[:, :, u] / ND[u]; mu = r.mean(2); return mu / (r.std(2, ddof=1) / np.sqrt(n) + .04), V[:, :, u & (PER == 0)].sum(2) / ND[u & (PER == 0)].sum(), V[:, :, u & (PER == 1)].sum(2) / ND[u & (PER == 1)].sum()
                    for o in range(NB + 1):
                        t1, a1, b1 = tt(W, o); t2, a2, b2 = tt(Q, o); sc = np.where(ok & (a1 > 0) & (b1 > 0) & (a2 > 0) & (b2 > 0), .5 * t1 + .5 * t2, -9); j = np.argsort(-sc, axis=None)[:keep * 3]
                        for q in j:
                            r, p = divmod(int(q), len(EXITS)); v = float(sc[r, p])
                            if v > 0: acc[o].append((v, (g, mem, w, r, EXITS[p])))
            for o in range(NB + 1):
                got, seen = [], set()
                for v, rule in sorted(acc[o], key=lambda z: -z[0]):
                    if rule[3] in seen: continue                                             # same conditions with another clock window or exit: keep one
                    seen.add(rule[3]); got.append((v, wi, rule))
                    if len(got) == keep: break
                best.setdefault(o, []).extend(got)
    return best
def merge(parts): S = np.concatenate(parts); return S[np.lexsort((S[:, 3], S[:, 2], S[:, 1], S[:, 0]))]
def play(parts): out = np.zeros(DAYS); n = shared(merge(parts), out, 4, 4); return out, n
def build(cands, worlds, use, size=8, least=5):
    """add one strategy at a time, always the one that makes the shared account steadiest on the days in `use`"""
    sig = [worlds[wi].signals(rule) for _, wi, rule in cands]; goal = lambda d: d[use].mean() / (d[use].std(ddof=1) / np.sqrt(use.sum()) + .06); team, parts, now = [], [], -9
    while len(team) < size:
        best = max(((goal(play(parts + [sig[j]])[0]), j) for j in range(len(cands)) if j not in team and sum(cands[i][2][0] == cands[j][2][0] and cands[i][1] == cands[j][1] for i in team) < 1), default=(-9, -1))
        if best[0] <= now and len(team) >= least: break
        now = best[0]; team.append(best[1]); parts.append(sig[best[1]])
    return team, parts
def line(d): n = len(d); se = d.std(ddof=1) / np.sqrt(n); return f'{d.mean():+.2f}% a day (roughly {d.mean() - 2 * se:+.2f} to {d.mean() + 2 * se:+.2f}), days in profit {(d > 0).sum()}/{n}, days at +1% or more {(d >= 1).sum()}'
def describe(s, rule): g, mem, w, r, p = rule; side, k, _ = s.groups[g]; st, tg, tr, *_ = PLANS[p]; return f"{'BUY ' if side > 0 else 'SHORT'} {k:11} {s.tf:2}m {'on list now' if mem == 'now' else 'last hour  '} {w}  {' + '.join(s.cn[i] for i in s.pairs[r]):46} stop {st:g} ATR" + (f', target {tg:g}R' if tg else '') + (f', trail {tr:g} ATR' if tr else '')
if __name__ == '__main__':
    t = time.time(); worlds = [World(tf) for tf in (5, 15, 3)]; P = pool(worlds); print(f'{len(worlds[0].pairs) * len(EXITS) * 10 * len(worlds[0].groups) * 3:,} rules looked at; {time.time() - t:.0f}s; rules that pass on all days: {len(P[NB])}'); allv = np.ones(DAYS, bool)
    team, parts = build(P[NB], worlds, allv); d, n = play(parts); print('\nTEAM CHOSEN ON ALL 78 DAYS (hindsight)')
    for j, part in zip(team, parts): v, wi, rule = P[NB][j]; a, k = play([part]); print(f'  {describe(worlds[wi], rule)}  alone: autumn {a[:56].mean():+.2f}, month {a[56:].mean():+.2f}, {k} trades')
    print(f'  together: {line(d)} | autumn {d[:56].mean():+.2f}, month {d[56:].mean():+.2f} | trades a day {n / DAYS:.1f}'); pickle.dump((P, team), open(C / 'team.pkl', 'wb')); h = np.zeros(DAYS); k = 0
    for o in range(NB):
        te = BLOCK == o; tm, pt = build(P[o], worlds, ~te); x, _ = play(pt); h[te] = x[te]
    print(f'\nFAIR SCORE (team built on the other weeks, scored on the week left out): {line(h)} | autumn {h[:56].mean():+.2f}, month {h[56:].mean():+.2f}'); np.save(C / 'fair_team.npy', h); print(f'{time.time() - t:.0f}s')
