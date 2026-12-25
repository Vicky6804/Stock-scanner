"""One shared Rs 1,00,000 account, exactly as in the platform: first signal per stock per day, 3 open, 4 trades a day, 1% risk, 5x, day stop 2%."""
import json, os
from pathlib import Path
import numpy as np
from numba import njit, prange
C = Path(__file__).resolve().parent; TFM = int(os.environ.get('TFM', 5)); Z = np.load(C / (f'moments_{TFM}.npz' if TFM != 5 else 'moments.npz')); NAMES = json.load(open(C / 'names.json')); FN = {k: i for i, k in enumerate(NAMES['features'])}
import re, ast
PLANS = np.array(eval(re.search(r'PLANS = np\.array\((\[.*?\]), float\)', open(C / 'build.py').read(), re.S).group(1)), float)
D = {k: Z[k] for k in Z.files}; X = D['X']; DAYS = 78; day, sym, minute, bar, atr = (D[k].astype(np.int64) if k != 'atr' else D[k] for k in ('day', 'sym', 'a', 'bar', 'atr')); f = lambda n: X[:, FN[n]]
START = np.searchsorted(day, np.arange(DAYS + 1)); NS = int(sym.max()) + 1

@njit(cache=True)
def money(buy, sell):
    br = min(20., .0003 * buy) + min(20., .0003 * sell); tx = .0000307 * (buy + sell); se = .000001 * (buy + sell)
    return sell - buy - (br + .00025 * sell + tx + se + .00003 * buy + .18 * (br + tx + se))

@njit(cache=True)
def account(rows, day, sym, a, ent, px, xm, dist, side, out, last, mark, max_open=3, max_trades=4, risk=1., stop_day=2., lev=5.):
    """rows: moments in time order that fire. out: % of capital per day. Returns trades and the sum of per-trade net % of traded value."""
    cur = -1; n = 0; tot = 0.; ox = np.zeros(16, np.int64); op = np.zeros(16); ov = np.zeros(16); no = 0; taken = 0; real = 0.; cap = 100000.
    for i in rows:
        d = day[i]
        if d != cur: cur = d; no = 0; taken = 0; real = 0.
        if last[sym[i]] == mark * 1000 + d: continue
        last[sym[i]] = mark * 1000 + d
        if not dist[i] > 0: continue
        j = 0
        for q in range(no):
            if ox[q] <= a[i]: real += op[q]
            else: ox[j] = ox[q]; op[j] = op[q]; ov[j] = ov[q]; j += 1
        no = j
        if taken >= max_trades or no >= max_open or real <= -stop_day / 100 * cap: continue
        used = 0.
        for q in range(no): used += ov[q]
        q_ = int(min(cap * risk / 100 / dist[i], min(cap * lev / max_open, cap * lev - used) / ent[i]))
        if q_ < 1: continue
        p = money(q_ * ent[i], q_ * float(px[i])) if side > 0 else money(q_ * float(px[i]), q_ * ent[i])
        out[d] += p / cap * 100; ox[no] = xm[i]; op[no] = p; ov[no] = q_ * ent[i]; no += 1; taken += 1; n += 1; tot += p / (q_ * ent[i]) * 100
    return n, tot
def run(mask, side=1, plan=0, **kw):
    t = 'L' if side > 0 else 'S'; out = np.zeros(DAYS); n, tot = account(np.flatnonzero(mask), day, sym, minute, D['ent' + t], D['px' + t][:, plan], D['xm' + t][:, plan], PLANS[plan, 0] * atr, side, out, np.full(NS, -1), 1, **kw); return out, n, tot / max(n, 1)
def clock(first, last): return (minute - 1 >= int(first[:2]) * 60 + int(first[3:]) - 555) & (minute - 1 <= int(last[:2]) * 60 + int(last[3:]) - 555)      # by the candle's closing time
TL = {k: D['TL'][:, i] for i, k in enumerate(NAMES['long'])}; TS = {k: D['TS'][:, i] for i, k in enumerate(NAMES['short'])}
if __name__ == '__main__':
    F = (f('r5') > 2) & (f('chg') >= 0) & (f('chg') < 2) & (f('datr') >= 3) & clock('10:00', '13:00'); on = D['on']; hour = clock('10:15', '13:00')
    five = {'Quiet base start': on & (f('adx') < 20) & TL['high30'] & (f('vs_vwap') > 0), 'EMA 9/20 fresh cross': on & TL['ema9_20'] & (f('vs_vwap') > 0), 'EMA pullback': hour & TL['pull20'] & (f('vs_vwap') > 0), 'MACD second wind': on & TL['macd_x'] & (f('macd') > 0) & (f('vs_vwap') > 0) & (f('e20_50') > 0), 'VWAP reclaim': hour & TL['vwap_back'] & (f('volx') >= 1)}
    print(f"{'':22}{'Dec month: day, trades':>26}{'autumn 2025: day, trades':>28}")
    for k, m in five.items():
        r = [run(m & F & (day >= 56 if p else day < 56)) for p in (1, 0)]; print(f'{k:22}{r[0][0][56:].mean():+16.2f}% {r[0][1]:6}{r[1][0][:56].mean():+20.2f}% {r[1][1]:6}')
