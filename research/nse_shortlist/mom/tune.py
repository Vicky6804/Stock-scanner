"""BUILD half: the five surviving ideas. Is the 5-day cutoff smooth? Do second filters, stops or time windows add anything?"""
import numpy as np
from lab import *
from ideas import ideas
from filters import extras
L = Lab(); E = extras(L); I = list(ideas(L).values()); FIVE = {'base': I[1], 'pullback': I[2], 'macd': I[3], 'rel.str': I[6], 'adx': I[9]}; B = L.half == 0; r5 = E['r5']; strong = r5 > 3
def line(name, f, stop=3., **kw):
    T = {k: L.simulate(m & f, stop=stop * L.atr, days=B, **kw) for k, m in FIVE.items()}; net = np.concatenate([t['net'] for t in T.values()]); day = np.concatenate([t['k'] for t in T.values()]); mk = np.concatenate([t['mkt'] for t in T.values()])
    if len(net) < 10: return print(f'{name:34} too few trades')
    d = np.array([net[day == q].mean() for q in np.unique(day)])
    print(f'{name:34} pooled {net.mean():+.3f}% (after market {np.mean(net - mk):+.3f}) t {d.mean() / (d.std(ddof=1) / np.sqrt(len(d))):+.1f} {(d > 0).sum()}/{len(d)} days | ' + '  '.join(f"{k} {t['net'].mean() if len(t['net']) else np.nan:+.2f} ({len(t['net'])})" for k, t in T.items()))
allm = np.ones(L.on.shape, bool)
print('5-day return bands'); [line(f'  {a} to {b}%', (r5 > a) & (r5 <= b)) for a, b in ((-99, -3), (-3, 0), (0, 3), (3, 6), (6, 10), (10, 99))]
print('cutoff'); [line(f'  5-day over {a}%', r5 > a) for a in (1, 2, 3, 4, 5, 6)]
print('strong week (over 3%) plus one more filter')
for k, f in {'nothing else': allm, 'RVOL 2+': L.rvol >= 2, 'RVOL 2.5+': L.rvol >= 2.5, 'same sector 1+': E['peers'] >= 1, 'same sector 2+': E['peers'] >= 2, 'daily ATR 3%+': E['datr'] >= 3, 'top 10': L.rank < 10, 'NIFTY above average': np.broadcast_to((L.n_c > L.n_twap)[None], L.on.shape),
             'above previous day high': L.c > L.pdh, 'day change under 3%': L.chg < 3}.items(): line('  ' + k, strong & f)
print('stop size (hold to 15:10)'); [line(f'  {q} x ATR', strong, stop=q) for q in (1.5, 2., 2.5, 3., 4., 5.)]
print('targets with 3 ATR stop'); [line(f'  target {t}R', strong, target=t) for t in (1., 1.5, 2., 3.)]
print('latest entry'); [line(f'  until {9 + (15 + 5 * b + 5) // 60}:{(15 + 5 * b + 5) % 60:02}', strong, end=b) for b in (20, 32, 44, 59)]
print('earliest entry'); [line(f'  from {9 + (15 + 5 * b + 5) // 60}:{(15 + 5 * b + 5) % 60:02}', strong, start=b) for b in (9, 14, 20, 32)]
print('order delay after the signal'); [line(f'  {q} min', strong, delay=q) for q in (0, 1, 3, 5, 10)]
