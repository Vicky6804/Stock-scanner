"""Every entry x on-list-now or within the hour x time of day x every pair of conditions x exit plan, long and short.
Fair score: for each week, the five best entries are chosen on all OTHER weeks and only then scored on that week."""
import itertools, pickle, sys, time
import numpy as np
from engine import *
CONDS = {'today<1%': f('chg') < 1, 'today<2%': f('chg') < 2, 'today>1%': f('chg') >= 1, 'today>2%': f('chg') >= 2, 'gap<0.5%': f('gap') < .5, 'gap>0.5%': f('gap') >= .5, 'gap down': f('gap') < 0, 'yesterday up': f('r1') > 0, 'yesterday down': f('r1') < 0, 'yesterday>2%': f('r1') > 2,
 '5d>0': f('r5') > 0, '5d>2': f('r5') > 2, '5d>5': f('r5') > 5, '5d<0': f('r5') < 0, '5d<-2': f('r5') < -2, '20d>0': f('r20') > 0, '20d>10': f('r20') > 10, '20d<0': f('r20') < 0, 'ATR<2.5%': f('datr') < 2.5, 'ATR>2.5%': f('datr') >= 2.5, 'ATR>3%': f('datr') >= 3, 'ATR>4%': f('datr') >= 4,
 'quiet yesterday': f('nr') < .7, 'wide yesterday': f('nr') > 1.2, 'above 20d high': f('to_hi20') > 0, 'near 20d high': f('to_hi20') > -3, 'far from 20d high': f('to_hi20') < -5, 'usually rises in the day': f('intra') > 0, 'usually falls in the day': f('intra') < 0, 'usually gaps up': f('night') > .1, 'usually gaps down': f('night') < 0,
 'RVOL>1.5': f('rvol') >= 1.5, 'RVOL>2.5': f('rvol') >= 2.5, 'RVOL>4': f('rvol') >= 4, 'RVOL<1.5': f('rvol') < 1.5, 'candle vol>1x': f('volx') >= 1, 'candle vol>1.5x': f('volx') >= 1.5, 'candle vol>3x': f('volx') >= 3, 'candle vol<1x': f('volx') < 1, 'ADX<20': f('adx') < 20, 'ADX>25': f('adx') >= 25, 'ADX>35': f('adx') >= 35,
 'RSI<45': f('rsi') < 45, 'RSI<55': f('rsi') < 55, 'RSI>60': f('rsi') >= 60, 'RSI>70': f('rsi') >= 70, 'MACD rising': f('hist') > 0, 'MACD falling': f('hist') < 0, 'MACD>0': f('macd') > 0, 'MACD<0': f('macd') < 0, 'EMA9>20': f('e9_20') > 0, 'EMA9<20': f('e9_20') < 0, 'EMA20>50': f('e20_50') > 0, 'EMA20<50': f('e20_50') < 0,
 'above VWAP': f('vs_vwap') > 0, 'below VWAP': f('vs_vwap') < 0, 'within 0.3% of VWAP': abs(f('vs_vwap')) < .3, '0.7% over VWAP': f('vs_vwap') > .7, 'near day high': f('spot') > .8, 'lower half of day': f('spot') < .5, '30m>0.5%': f('m30') > .5, '30m<0': f('m30') < 0, '60m>1%': f('m60') > 1, '60m<0': f('m60') < 0, 'straight hour': f('eff') > .3, 'choppy hour': abs(f('eff')) < .15,
 'tight 30m': f('width') < 2.5, 'wide 30m': f('width') > 5, 'NIFTY up': f('nifty') > 0, 'NIFTY down': f('nifty') < 0, 'NIFTY>0.3%': f('nifty') > .3, 'NIFTY<-0.3%': f('nifty') < -.3, 'NIFTY above avg': f('nifty_tw') > 0, 'NIFTY below avg': f('nifty_tw') < 0, 'NIFTY 30m up': f('nifty30') > 0, 'NIFTY 30m down': f('nifty30') < 0, 'most stocks up': f('breadth') > 60, 'most stocks down': f('breadth') < 40,
 'beats NIFTY by 1%': f('rs') > 1, 'beats NIFTY by 2%': f('rs') > 2, 'sector 2+ listed': f('peers') >= 2, 'alone in sector': f('peers') == 0, 'top 5': f('rank') < 5, 'top 10': f('rank') < 10, 'new on list': f('runs') < 6, 'an hour on list': f('runs') >= 12, '2 hours on list': f('runs') >= 24, 'large turnover': f('adtv') > 2, 'small turnover': f('adtv') < 2, 'big candles': f('atr_pct') > .45, 'small candles': f('atr_pct') < .3}
CN = list(CONDS); BITS = np.zeros((len(day), 2), np.uint64)
for i, c in enumerate(CONDS.values()): BITS[:, i // 64] |= np.where(c, np.uint64(1) << np.uint64(i % 64), np.uint64(0))
PAIRS = [()] + [(i,) for i in range(len(CN))] + list(itertools.combinations(range(len(CN)), 2)); FB = np.zeros((len(PAIRS), 2), np.uint64)
for r, p in enumerate(PAIRS):
    for i in p: FB[r, i // 64] |= np.uint64(1) << np.uint64(i % 64)
WIN = {'09:20-10:00': ('09:20', '10:00'), '10:00-11:30': ('10:00', '11:30'), '11:30-14:15': ('11:30', '14:15'), '10:00-13:00': ('10:00', '13:00'), '09:30-14:15': ('09:30', '14:15')}
BLOCK = np.r_[np.arange(56) // 5, 12 + np.arange(22) // 5]; NB = int(BLOCK.max()) + 1; IN_B = np.arange(DAYS) >= 56
GROUPS = [('buy', k, m) for k, m in TL.items()] + [('short', k, m) for k, m in TS.items()]

@njit(parallel=True, cache=True)
def sweep(rows, bits, fb, day, sym, a, ent, px, xm, atr, stops, side, block, nb, ns):
    """for each condition pair and exit: score on all days except each block (last column: all days), mean per day in both periods, trades"""
    nf, P = len(fb), len(stops); nd = len(block); score = np.full((nf, P, nb + 1), np.float32(-9)); ma = np.zeros((nf, P), np.float32); mb = ma.copy(); nt = np.zeros((nf, P), np.int32)
    for r in prange(nf):
        last = np.full(ns, -1); sig = np.empty(len(rows), np.int64); n = 0; b0, b1 = fb[r, 0], fb[r, 1]
        for i in rows:
            if (bits[i, 0] & b0) == b0 and (bits[i, 1] & b1) == b1 and last[sym[i]] != day[i]: last[sym[i]] = day[i]; sig[n] = i; n += 1
        if n < 40: continue
        lk = np.full(ns, -1); dist = np.empty(len(px))
        for p in range(P):
            out = np.zeros(nd); 
            for q in range(n): dist[sig[q]] = stops[p] * atr[sig[q]]
            t, _ = account(sig[:n], day, sym, a, ent, px[:, p], xm[:, p], dist, side, out, lk, p + 1); nt[r, p] = t; ma[r, p] = out[:56].mean(); mb[r, p] = out[56:].mean()
            s1 = np.zeros(nb); s2 = np.zeros(nb); c = np.zeros(nb); act = np.zeros(nb)
            for d in range(nd): g = block[d]; s1[g] += out[d]; s2[g] += out[d] ** 2; c[g] += 1; act[g] += out[d] != 0
            S1, S2, N, A = s1.sum(), s2.sum(), c.sum(), act.sum()
            for g in range(nb + 1):
                if g < nb: u, w, m, v = S1 - s1[g], S2 - s2[g], N - c[g], A - act[g]
                else: u, w, m, v = S1, S2, N, A
                if v >= .4 * m: mu = u / m; score[r, p, g] = mu / (np.sqrt(max(w / m - mu * mu, 0) / (m - 1)) + .05)
    return score, ma, mb, nt

def search(px=None, quiet=False):
    best = [{} for _ in range(NB + 1)]; pop = []; stops = PLANS[:, 0]
    for g, (side, nm, m) in enumerate(GROUPS):
        t = 'L' if side == 'buy' else 'S'; sd = 1 if side == 'buy' else -1; PX = (px or D)['px' + t]; XM = (px or D)['xm' + t]; EN = (px or D)['ent' + t]
        for mem in ('now', 'hour'):
            for w, (u, v) in WIN.items():
                rows = np.flatnonzero(m & clock(u, v) & (D['on'] if mem == 'now' else True))
                if len(rows) < 40: continue
                sc, ma, mb, nt = sweep(rows, BITS, FB, day, sym, minute, EN, PX, XM, atr, stops, sd, BLOCK, NB, NS); ok = sc[:, :, -1] > -9; pop.append(np.c_[ma[ok], mb[ok], nt[ok]].astype(np.float32))
                for o in range(NB + 1):
                    j = int(sc[:, :, o].argmax()); r, p = divmod(j, len(PLANS)); s = float(sc[r, p, o])
                    if s > best[o].get((side, nm), (-9,))[0]: best[o][(side, nm)] = (s, mem, w, r, p)
    return best, np.concatenate(pop)
def series(key, val, src=None):
    side, nm = key; s, mem, w, r, p = val; t = 'L' if side == 'buy' else 'S'; m = dict(((a, b), c) for a, b, c in GROUPS)[key] & clock(*WIN[w]) & (D['on'] if mem == 'now' else True)
    for i in PAIRS[r]: m = m & CONDS[CN[i]]
    Q = src or D; out = np.zeros(DAYS); n, tot = account(np.flatnonzero(m), day, sym, minute, Q['ent' + t], Q['px' + t][:, p], Q['xm' + t][:, p], PLANS[p, 0] * atr, 1 if side == 'buy' else -1, out, np.full(NS, -1), 1); return out, n, tot / max(n, 1)
def plan_text(p): s, t, tr, h, be = PLANS[p]; return f'stop {s:g} ATR' + (f', target {t:g}R' if t else '') + (f', trail {tr:g} ATR' if tr else '') + (f', out after {h:g} min' if h else '') + (', break-even at 1R' if be else '')
def fair(best, src=None, top=5):
    d = np.zeros((DAYS, top))
    for o in range(NB):
        q = np.flatnonzero(BLOCK == o)
        for j, (k, v) in enumerate(sorted(best[o].items(), key=lambda z: -z[1][0])[:top]): d[q, j] = series(k, v, src)[0][q]
    return d
def line(d): n = len(d); se = d.std(ddof=1) / np.sqrt(n); return f'{d.mean():+.2f}% a day (roughly {d.mean() - 2 * se:+.2f} to {d.mean() + 2 * se:+.2f}), days in profit {(d > 0).sum()}/{n}'
if __name__ == '__main__':
    t = time.time(); best, pop = search(); print(f'{len(pop):,} combinations with enough trades, {time.time() - t:.0f}s'); a, b = pop[:, 0], pop[:, 1]
    print(f'average combination: autumn {a.mean():+.2f}% a day, month {b.mean():+.2f}% | above zero: autumn {(a > 0).mean():.0%}, month {(b > 0).mean():.0%}, both {((a > 0) & (b > 0)).mean():.1%} | link between the periods: correlation {np.corrcoef(a, b)[0, 1]:+.2f}')
    print('\nBEST PER ENTRY WITH HINDSIGHT (all 78 days)')
    for k, v in sorted(best[NB].items(), key=lambda z: -z[1][0])[:14]:
        d, n, per = series(k, v); print(f"  {k[0]:5} {k[1]:11} {'on list' if v[1] == 'now' else 'last hour':9} {v[2]} {' + '.join(CN[i] for i in PAIRS[v[3]]):44} {plan_text(v[4]):36} day {d.mean():+.2f} (autumn {d[:56].mean():+.2f}, month {d[56:].mean():+.2f}) trades {n} net/trade {per:+.2f}%")
    h = np.mean([series(k, v)[0] for k, v in sorted(best[NB].items(), key=lambda z: -z[1][0])[:5]], 0); print(f'\nfive best with hindsight: {line(h)}')
    d = fair(best); print(f'FAIR SCORE (chosen on the other weeks): {line(d.mean(1))} | autumn {d[:56].mean():+.2f}, month {d[56:].mean():+.2f} | the single best each time: {line(d[:, 0])}')
    pickle.dump(best, open(C / 'best.pkl', 'wb')); print(f'{time.time() - t:.0f}s')
