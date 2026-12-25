"""Tournament on the one month: 18 triggers x 24 filter sets, picks always scored on sessions they were not chosen from."""
import itertools, pickle, sys, time
import numpy as np
from account import *
import lab
from filters import extras
X = Data(); L = TF(5, X=X); L0 = lab.Lab(); K = L.K
def triggers(L, L0):
    c, o, h, l, atr, on, vw = L.c, L.o, L.h, L.l, L.atr, L.on, L.vwap; hh, ll = L.roll(h, 6, np.max), L.roll(l, 6, np.min); up = L.e9 > L.e20; Z = np.full(c.shape[:2] + (1,), np.nan)
    prv = lambda a: np.concatenate([Z, a[:, :, :-1]], 2); recent = lambda a, n: np.nan_to_num(L.roll(a.astype(float), n, np.max, skip=0)) > 0; hour = recent(on, 12)
    cross = lambda a, b: (a > b) & (prv(a) <= prv(b)); nch = (L.n_c / L.n_prev[:, None] - 1) * 100; n_up = np.broadcast_to((L.n_c > L.n_twap)[None], on.shape); orh = L0.orh * np.ones(75); pdh = L0.pdh * np.ones(75); rsi = L0.rsi; rp = prv(rsi)
    mid = L0.X.c[:, L0.T]; w = np.stack([L0.roll(c, 20, np.std, skip=0)], 0)[0] / c; first = on & (np.cumsum(on, 2) == 1); sm50 = L.e50
    return {'ORB 15-min break': on & cross(c, orh) & (L.volx >= 1.5), 'Tight-base day-high break': on & (c > L.dh_p) & (hh - ll <= 3.5 * atr) & (L.volx >= 1.5), 'Previous-day-high break': on & cross(c, pdh) & (L.volx >= 1.5),
      'Relative strength 30-min high': on & (L.chg - nch[None] >= 1.5) & (c > hh) & n_up, 'ADX trend 30-min high': on & (L.adx >= 25) & (L.pdi > L.mdi) & (c > hh) & (c > vw), 'MACD turn above zero': on & cross(L.macd, L.macds) & (L.macd > 0) & (c > vw) & (L.e20 > L.e50),
      'MACD turn below zero': on & cross(L.macd, L.macds) & (L.macd <= 0) & (c > vw), 'EMA 9/20 cross up': on & cross(L.e9, L.e20) & (c > vw), 'EMA 20/50 cross up': on & cross(L.e20, L.e50) & (c > vw), 'EMA20 pullback': hour & up & (c > vw) & recent(l <= L.e20, 3) & (c > L.e9) & (L.c_p <= L.e9_p),
      'VWAP bounce': hour & up & (l <= vw) & (c > vw) & (c > o), 'VWAP reclaim': hour & cross(c, vw) & (L.volx >= 1), 'RSI dip and turn': hour & (rp < 45) & (rsi > rp) & (c > o) & (L.e20 > L.e50), 'Below yesterday\'s high, turning up': on & (c < pdh) & (c > .99 * pdh) & (c > hh),
      'Quiet base starts moving (ADX under 20)': on & (L.adx < 20) & (c > hh) & (c > vw), 'Listed while NIFTY is weak': on & ~n_up & (c > vw) & up & (c > o), 'First time listed': first & (c > vw) & up, 'Dip inside an up-day (3 red candles)': hour & (c > vw) & (c < o) & (prv(c) < prv(o)) & (prv(prv(c)) < prv(prv(o)))}
TR = triggers(L, L0); r5, da = L.r5, L.datr; one = np.ones(L.on.shape, bool)
FS = {'week': {'any': one, '5d>0': r5 > 0, '5d>3': r5 > 3}, 'rvol': {'any': one, 'rvol2.5': L.rvol >= 2.5}, 'stretch': {'any': one, 'day<2%': L.chg < 2}, 'range': {'any': one, 'atr3%': da >= 3}}
def build(tr):
    out = {}
    for nm, m in tr.items():
        for combo in itertools.product(*[list(v) for v in FS.values()]):
            f = m.copy()
            for g, k in zip(FS, combo): f &= FS[g][k]
            t = L.trades(f); 
            if len(t['net']) < 25: continue
            day, rows = account(t, K, syms=X.syms, dates=L.dates); out[(nm, ' + '.join(k for k in combo if k != 'any') or 'no filter')] = dict(day=day / 1000, n=len(rows), net=np.bincount(t['k'], t['net'], K), cnt=np.bincount(t['k'], minlength=K), sig=len(t['net']))
    return out
def pick(R, use, top=5):
    """best filter per trigger, then the five best triggers, ranked by average day / its noise on the sessions in `use`"""
    sc = {k: v['day'][use].mean() / (v['day'][use].std(ddof=1) / np.sqrt(use.sum()) + .05) for k, v in R.items() if (v['day'][use] != 0).sum() >= .4 * use.sum()}; best = {}
    for k in sorted(sc, key=sc.get, reverse=True): best.setdefault(k[0], k)
    return list(best.values())[:top]
def held_out(R, blocks):
    d = np.zeros((K, 5))
    for b in blocks:
        tr = np.ones(K, bool); tr[b] = False
        for j, k in enumerate(pick(R, tr)): d[b, j] = R[k]['day'][b]
    return d
if __name__ == '__main__':
    t0 = time.time(); R = build(TR); pickle.dump(R, open(OUT / 'tourney.pkl', 'wb')); allv = np.array([v['day'].mean() for v in R.values()]); print(f'{len(R)} variants from {len(TR)} triggers in {time.time() - t0:.0f}s; average variant {allv.mean():+.2f}% a day, {(allv > 0).mean() * 100:.0f}% of variants above zero, best {allv.max():+.2f}%')
    full = pick(R, np.ones(K, bool)); print('\nBEST FIVE by the one-month backtest (chosen WITH hindsight)')
    for k in full: d = R[k]['day']; print(f"  {k[0]:40} {k[1]:32} avg day {d.mean():+.2f}%  build {d[L.half == 0].mean():+.2f}  second half {d[L.half == 1].mean():+.2f}  green {int((d > 0).sum())}/{K}  trades {R[k]['n']}")
    hs = np.mean([R[k]['day'] for k in full], 0); print(f'  average of the five, with hindsight: {hs.mean():+.2f}% a day')
    for nm, bl in (('chosen on 20 sessions, scored on the other 2 (11 rounds)', [np.arange(i, i + 2) for i in range(0, K, 2)]), ('chosen on one half, scored on the other', [np.arange(11), np.arange(11, 22)])):
        d = held_out(R, bl).mean(1); se = d.std(ddof=1) / np.sqrt(K); print(f'HONEST SCORE, {nm}: {d.mean():+.2f}% a day (roughly {d.mean() - 2 * se:+.2f} to {d.mean() + 2 * se:+.2f}), green {int((d > 0).sum())}/{K}')
