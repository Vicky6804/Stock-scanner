"""Neighbours of the rules the fair test kept picking: a real effect should not vanish when one detail changes."""
import numpy as np
from team5 import *
s = Mine(); pid = {p: r for r, p in enumerate(s.pairs)}; gid = {(sd, k): g for g, (sd, k, _) in enumerate(s.groups)}
def st(rule):
    S_ = s.signals(rule); 
    if len(S_) < 12: return None
    side = s.groups[rule[0]][0]; r = S_[:, 5] * (S_[:, 7] / S_[:, 6] - 1) * 100 - .067; d = S_[:, 0]; a, b = r[d < 56], r[d >= 56]; return a.mean() if len(a) else np.nan, b.mean() if len(b) else np.nan, len(a), len(b), r.mean(), r.mean() / r.std(ddof=1) * np.sqrt(len(r))
def show(name, side, trig, mem, w, conds, p):
    fr = lambda c: pid[tuple(sorted(s.cn.index(x) for x in c))]; g = gid[side, trig]; print(f'\n{name}: net % per trade, before position size'); F = lambda lab, rule: print(f'  {lab:46}' + ('too few trades' if (v := st(rule)) is None else f'autumn {v[0]:+.2f} ({v[2]:4})  month {v[1]:+.2f} ({v[3]:4})  all {v[4]:+.2f} (t {v[5]:+.1f})'))
    F('the rule', (g, mem, w, fr(conds), p)); F('no filters', (g, mem, w, 0, p))
    for c in conds: F(f'only {c}', (g, mem, w, fr([c]), p))
    for w2 in WIN: 
        if w2 != w: F(f'clock {w2}', (g, mem, w2, fr(conds), p))
    F('listed in the last hour' if mem == 'now' else 'on the list right now', (g, 'hour' if mem == 'now' else 'now', w, fr(conds), p))
    for q in EXITS:
        if q != p: st_, tg, tr, *_ = PLANS[q]; F(f'stop {st_:g} ATR' + (f', target {tg:g}R' if tg else '') + (f', trail {tr:g}' if tr else ''), (g, mem, w, fr(conds), q))
    ts = [r for c in s.cn if c not in conds for r in [st((g, mem, w, fr([conds[0], c]), p))] if r] + [r for c in s.cn if c not in conds and len(conds) > 1 for r in [st((g, mem, w, fr([conds[1], c]), p))] if r]; ts = np.array([x[:2] for x in ts if x[2] + x[3] >= 40]); print(f'  one filter swapped for any other ({len(ts)} versions): average autumn {np.nanmean(ts[:, 0]):+.2f}, month {np.nanmean(ts[:, 1]):+.2f}; above zero in both {np.mean((ts > 0).all(1)):.0%}')
show('BUY VWAP reclaim in a dip', 1, 'vwap_back', 'now', '10:00-13:00', ['MACD <0', 'EMA9 < EMA20'], 1)
show('SHORT VWAP lost, volatile stock', -1, 'vwap_lost', 'now', '10:00-13:00', ['daily range >4%', 'ADX >35'], 6)
show('BUY pullback, volatile stock up <1%', 1, 'pull20', 'hour', '10:00-11:30', ['up <1% today', 'daily range >4%'], 13)
show('BUY 30-minute high, up >2% but EMA20 < EMA50', 1, 'high30', 'hour', '09:30-14:15', ['up >2% today', 'EMA20 < EMA50'], 6)
show('BUY MACD cross, RVOL >4, RSI >70', 1, 'macd_x', 'hour', '10:00-11:30', ['RVOL >4', 'RSI >70'], 6)
