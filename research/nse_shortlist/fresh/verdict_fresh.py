"""Reads the three quarter reports and applies the yardstick written before the test."""
import json, sys
from pathlib import Path
import numpy as np
C = Path(__file__).resolve().parent
def load(tag): return [json.load(open(C / f'fresh_{q}_{tag}.json')) for q in ('q1', 'q2', 'q3')]
def stat(x): x = np.array(x, float); return x.mean(), 2 * x.std(ddof=1) / len(x) ** .5
def line(x): m, w = stat(x); return f'{m:+.2f}% a day ({m - w:+.2f} to {m + w:+.2f}), {sum(np.array(x) > 0)} of {len(x)} days in profit, {sum(np.array(x) >= 1)} at +1% or more'
R = load('04'); days = [d for r in R for d in r['days']]; T = [t for r in R for t in r['trades']]; pct = [d['net'] / 1000 for d in days]; m, w = stat(pct)
print('sessions', len(days), days[0]['date'], 'to', days[-1]['date'], '| trades', len(T), f'= {len(T) / len(days):.1f} a day in', f"{np.mean([len({t['symbol'] for t in r['trades'] if t['entry_time'] // 86400000 == e}) for r in R for e in {t['entry_time'] // 86400000 for t in r['trades']}]):.1f} different stocks on days with trades; {sum(d['trades'] == 0 for d in days)} days without a trade")
print('ALL      ', line(pct)); v = 'goal shown' if m >= .8 and m - w > 0 else 'smaller edge' if m - w > 0 else 'not proven' if m > 0 else 'failed'; print('YARDSTICK:', v.upper())
for q, r in zip(('Jan-Mar', 'Apr-Jun', 'Jul-Sep'), R): print(q, ' ', line([d['net'] / 1000 for d in r['days']]))
by = {}
for d in days: by.setdefault(d['date'][:7], []).append(d['net'] / 1000)
print('by month:', {k: round(float(np.mean(v)), 2) for k, v in by.items()})
net = np.array([t['net'] for t in T]); print(f'win rate {np.mean(net > 0) * 100:.0f}%, profit factor {net[net > 0].sum() / -net[net < 0].sum():.2f}, average trade {net.mean():+.0f} rupees, total {net.sum():+.0f}, before charges {sum(t["gross"] for t in T):+.0f}, charges {sum(t["charges"] for t in T):.0f}')
eq = np.cumsum(pct); print(f'worst fall from a peak {(np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]).max():.1f}% of starting capital')
print('each strategy (% of capital a day):')
for n in dict.fromkeys(t['strategy'] for t in T):
    z = [t for t in T if t['strategy'] == n]; x = np.zeros(len(days)); at = {d['date']: i for i, d in enumerate(days)}
    for t in z: x[at[str(np.datetime64(int(t['entry_time'] + 19800000), 'ms'))[:10]]] += t['net'] / 1000
    a, b = stat(x); print(f'  {n:34} {z[0]["side"]:5} {len(z):4} trades, {np.mean([t["net"] > 0 for t in z]) * 100:3.0f}% won, {a:+.3f} ({a - b:+.2f} to {a + b:+.2f})')
for s in ('long', 'short'): print(' ', s, f"{sum(t['net'] for t in T if t['side'] == s) / 1000 / len(days):+.3f}% a day, {sum(t['side'] == s for t in T)} trades")
why = {}
for t in T: why.setdefault(t['reason'], []).append(t['net'])
print('exits:', {k: (len(v), round(float(np.mean(v)))) for k, v in why.items()})
R8 = load('08'); print('0.08% slippage', line([d['net'] / 1000 for r in R8 for d in r['days']])); print('average shortlist size', round(float(np.mean([d['size'] for d in days])), 1))
