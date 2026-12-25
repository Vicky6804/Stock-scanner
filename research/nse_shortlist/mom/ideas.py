"""Entry ideas, each a boolean [stock, day, 5-min candle] known at the candle's close."""
import numpy as np
from lab import *
def ideas(L):
    c, o, h, l, atr = L.c, L.o, L.h, L.l, L.atr; on, vw = L.on, L.vwap; vol = L.slot_ratio
    cross = lambda lvl: (c > lvl) & (L.c_p <= lvl)
    nch = (L.n_c / L.n_prev[:, None] - 1) * 100; n_up = (L.n_c > L.n_twap)[None]
    hh6, ll6 = L.roll(h, 6, np.max), L.roll(l, 6, np.min); up = L.e9 > L.e20
    recent = lambda a, n: np.nan_to_num(L.roll(a.astype(float), n, np.max, skip=0)) > 0
    B = np.arange(75)[None, None, :]
    return {
     '1 ORB: close over 15-min range high, vol 1.5x (to 11:00)': on & cross(L.orh) & (vol >= 1.5) & (B >= 3) & (B <= 20),
     '2 Day-high break from a tight 30-min base, vol 1.5x': on & (c > L.dh_p) & (hh6 - ll6 <= 3.5 * atr) & (vol >= 1.5) & (B >= 9),
     '3 EMA pullback: touched EMA20, closed back over EMA9': recent(on, 12) & up & (c > vw) & recent(l <= L.e20, 3) & (c > L.e9) & (L.c_p <= L.e9_p) & (B >= 6),
     '4 MACD turns up above zero, over VWAP, EMA20>EMA50': on & (L.macd > L.macds) & (L.macd_p <= L.macds_p) & (L.macd > 0) & (c > vw) & (L.e20 > L.e50) & (B >= 6),
     '5 Afternoon leader: top 5, near day high, up 1.5%+ (13:00-14:00)': (L.rank < 5) & (c >= .997 * L.dh) & (L.chg >= 1.5) & (B >= 44) & (B <= 56),
     '6 Persistent leader: top 5 for 30 min': (L.run5 >= 6) & (B >= 9),
     '7 Relative strength: beats NIFTY by 1.5%, 30-min high, NIFTY up': on & (L.chg - nch[None] >= 1.5) & (c > hh6) & n_up & (B >= 9),
     '8 Previous-day-high break, vol 1.5x': on & cross(L.pdh) & (vol >= 1.5) & (B >= 3),
     '9 VWAP bounce: dipped to VWAP, closed above, trend up': recent(on, 12) & up & (l <= vw) & (c > vw) & (c > o) & (B >= 6),
     '10 Trend strength: ADX over 25 and rising, +DI > -DI, 30-min high': on & (L.adx >= 25) & (L.pdi > L.mdi) & (c > hh6) & (c > vw) & (B >= 9),
    }
if __name__ == '__main__':
    L = Lab(); B = L.half == 0
    for nm, m in ideas(L).items(): print(stats(L.simulate(m, stop=3 * L.atr, days=B), L.K, nm))
    print('\nplain benchmark: a random listed stock at a random time (200 repeats, same exits)')
    rng = np.random.default_rng(1); res = []
    s, k, b = np.nonzero(L.on & B[None, :, None]); q = (b >= 3) & (b <= 56); s, k, b = s[q], k[q], b[q]
    for _ in range(200):
        i = rng.choice(len(s), 150, replace=False); m = np.zeros(L.on.shape, bool); m[s[i], k[i], b[i]] = True; res.append(L.simulate(m, stop=3 * L.atr, once=False)['net'].mean())
    print(f'   average {np.mean(res):+.3f}% per trade; 95% of random sets of 150 trades fall between {np.percentile(res, 2.5):+.3f}% and {np.percentile(res, 97.5):+.3f}%')
