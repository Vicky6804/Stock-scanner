"""The fair test again under harsher, real-life conditions. The picks stay as they were; only fills and leverage change."""
import json, pickle
import numpy as np
from numba import njit
from team5 import *
names = json.load(open(C / 'names.json'))['syms']; mis = {x['tradingsymbol']: x['mis_multiplier'] for x in json.load(open(C.parent / 'mis/equity.json'))}; lev = np.array([mis.get(n, 0.) for n in names])
@njit(cache=True)
def play2(S, out, lev, extra, max_open=4, max_trades=4):
    """as team.shared, plus: extra = more slippage per side (fraction); lev = the stock's own intraday leverage (0 = not allowed), each slot has a quarter of the cash"""
    cur = -1.; no = 0; taken = 0; real = 0.; n = 0; ox = np.zeros(8); op = np.zeros(8); hold = np.zeros(8); cap = 100000.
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
            else: ox[j] = ox[q]; op[j] = op[q]; j += 1
        no = j
        if no >= max_open or real <= -.02 * cap: continue
        s = S[z, 5]; e, x = S[z, 6] * (1 + s * extra), S[z, 7] * (1 - s * extra); k = int(min(.01 * cap / S[z, 9], cap / max_open * lev[int(sy)] / e))
        if k < 1: continue
        p = money(k * e, k * x) if s > 0 else money(k * x, k * e); out[int(d)] += p / cap * 100; hold[taken] = sy; ox[no] = S[z, 8]; op[no] = p; no += 1; taken += 1; n += 1
    return n
W, P, tm, parts, d, n, h = run(); five = np.full(len(names), 5.); folds = []
for o in range(NB):
    te = BLOCK == o; _, pt = build(P[o], W, ~te, 6, 5); A_ = merge(pt); folds.append(A_[te[A_[:, 0].astype(int)]])
def fair(lv, ex): out = np.zeros(DAYS); n = sum(play2(f, out, lv, ex) for f in folds); return out, n
def show(lab, r): d, n = r; print(f'{lab:66} {line(d)} | autumn {d[:56].mean():+.2f}, month {d[56:].mean():+.2f} | {n / DAYS:.1f} trades a day')
print('FAIR TEST'); show('as reported', fair(five, 0.)); print('  matches the earlier result:', np.allclose(fair(five, 0.)[0], h, atol=.02))
for ex in (.0002, .0004, .0006): show(f'slippage {.04 + ex * 100:.2f}% a side instead of 0.04%', fair(five, ex))
show("only today's Zerodha intraday stocks, each at its own leverage", fair(lev, 0.)); show('both: Zerodha leverage and 0.08% slippage', fair(lev, .0004)); three = np.minimum(five, 3.); show('leverage 3x instead of 5x', fair(three, 0.))
used = np.unique(np.concatenate([f[:, 4] for f in folds]).astype(int)); off = [names[i] for i in used if lev[i] < 5]; print(f'\n{len(used)} stocks gave signals in the fair test; {len(off)} are not on the 5x list today: {off[:20]}')
print('\nTHE FROZEN TEAM (hindsight)'); S_ = merge(parts)
def team_(lv, ex): out = np.zeros(DAYS); n = play2(S_, out, lv, ex); return out, n
show('as reported', team_(five, 0.)); show('Zerodha leverage and 0.08% slippage', team_(lev, .0004))
allon = np.array([names[i] for i in np.unique(W[0].sym)]); print(f'\nall stocks that were ever on the shortlist: {len(allon)}; not on the 5x list today: {sum(mis.get(x, 0) < 5 for x in allon)}: {[x for x in allon if mis.get(x, 0) < 5][:20]}')
