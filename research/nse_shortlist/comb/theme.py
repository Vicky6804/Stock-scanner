"""Is fading the list in the first 45 minutes a real family, or one lucky rule? Every short entry, no picking, both periods."""
import numpy as np
from engine import *
on = D['on']; aut = day < 56; W = {'09:20-10:00': clock('09:20', '10:00'), '10:00-11:30': clock('10:00', '11:30'), '11:30-14:15': clock('11:30', '14:15')}
def cell(m, side, plan): o, n, per = run(m, side, plan); return o, n, per
print('Average net result per trade, first signal per stock per day, all signals taken (no slot limit), stop 2 ATR, out 15:10. "t" uses one value per day.')
def allsig(m, side, plan):
    i = np.flatnonzero(m); key = day[i] * 1000 + sym[i]; i = i[np.unique(key, return_index=True)[1]]; t = 'L' if side > 0 else 'S'; r = side * (D['px' + t][i, plan] / D['ent' + t][i] - 1) * 100 - .067
    q = np.array([r[day[i] == k].mean() for k in np.unique(day[i])]); dd = np.unique(day[i]); f_ = lambda s: f'{q[s].mean():+.3f} (t {q[s].mean() / q[s].std(ddof=1) * np.sqrt(s.sum()):+.1f})' if s.sum() > 3 else '   -   '; return f'{len(i):5} trades  autumn {f_(dd < 56)}  month {f_(dd >= 56)}'
for side, T, sn in ((-1, TS, 'SHORT'), (1, TL, 'BUY')):
    for w, wm in W.items():
        tot = [allsig(m & on & wm, side, 5) for m in T.values()]; pooled = np.logical_or.reduce(list(T.values())); print(f'{sn:5} {w} all entries pooled: {allsig(pooled & on & wm, side, 5)}')
print('\nSHORT 09:20-10:00, by how much the stock normally moves (daily ATR) and by exit'); red = TS['any_dn'] & on & W['09:20-10:00']
for lab_, c in (('ATR < 2.5%', f('datr') < 2.5), ('ATR 2.5-3.5%', (f('datr') >= 2.5) & (f('datr') < 3.5)), ('ATR 3.5-4.5%', (f('datr') >= 3.5) & (f('datr') < 4.5)), ('ATR 4.5%+', f('datr') >= 4.5)):
    for p, pn in ((5, 'stop 2 ATR, 15:10'), (1, 'stop 3 ATR, 15:10'), (16, 'stop 3 ATR, 60 min')): print(f'  {lab_:13} {pn:20} {allsig(red & c, -1, p)}')
print('\nSHORT 09:20-10:00, ATR 3.5%+, each entry on its own (stop 2 ATR, 15:10)')
for k, m in TS.items(): print(f"  {k:11} {allsig(m & on & W['09:20-10:00'] & (f('datr') >= 3.5), -1, 5)}")
print('\nin the account (3 open, 4 a day): SHORT any red candle 09:20-10:00')
for lab_, c in (('no filter', on), ('ATR 3%+', f('datr') >= 3), ('ATR 3.5%+', f('datr') >= 3.5), ('ATR 4%+', f('datr') >= 4), ('ATR 4.5%+', f('datr') >= 4.5), ('ATR 4%+ & ADX 25+', (f('datr') >= 4) & (f('adx') >= 25)), ('ATR 4%+ & ADX<25', (f('datr') >= 4) & (f('adx') < 25))):
    for p in (5, 1): o, n, per = run(red & c, -1, p); print(f"  {lab_:20} {'stop 2 ATR' if p == 5 else 'stop 3 ATR'}  autumn {o[:56].mean():+.2f}  month {o[56:].mean():+.2f}  all {o.mean():+.2f}% a day (t {o.mean() / o.std(ddof=1) * np.sqrt(78):+.1f})  trades {n} at {per:+.2f}%  green {(o > 0).sum()}/78")
