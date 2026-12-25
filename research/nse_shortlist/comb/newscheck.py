"""Shortlisted stocks with and without fresh company news (released after the last close and before the entry): average net result of a buy and of a short."""
import collections, json
from datetime import datetime
import numpy as np
from team import *
W = World(5); nm = json.load(open(C / 'names.json')); z = np.load(C / 'moments.npz'); dates = np.zeros(DAYS, int); dates[z['day']] = z['date']; sx = {s: i for i, s in enumerate(nm['syms'])}; N = json.load(open(C / 'news.json')); print(collections.Counter(x['d'] for x in N).most_common(45))
KIND = {'results': ('Financial Result', 'Outcome of Board Meeting', 'Integrated Filing- Financial'), 'orders': ('Bagging', 'Awarding of order'), 'press release': ('Press Release',), 'deal': ('Acquisition', 'Amalgamation', 'Scheme of', 'Agreement', 'Joint venture', 'Tie', 'Restructuring', 'Sale or', 'Memorandum'), 'business update': ('Monthly Business', 'Product launch', 'Commencement', 'Expansion', 'Capacity', 'Adoption', 'Approval', 'Granting'), 'investor meet': ('Analysts/Inst',), 'general': ('General Updates', 'Updates'), 'rating': ('Credit Rating',), 'trouble': ('Pendency', 'Action(s)', 'Fraud', 'Resignation', 'Disclosure of material')}
last = {d: None for d in range(DAYS)}; day0 = [datetime.strptime(str(x), '%Y%m%d') for x in dates]; ev = collections.defaultdict(list)
for x in N:
    try: t = datetime.strptime(x['t'], '%d-%b-%Y %H:%M:%S')
    except Exception: continue
    k = next((q for q, v in KIND.items() if any((x['d'] or '').startswith(p) for p in v)), None)
    if not k: continue
    for lo, hi in ((0, 56), (56, 78)):
        for d in range(lo, hi):
            a = day0[d - 1].replace(hour=15, minute=30) if d > lo else day0[d].replace(hour=0); b = day0[d].replace(hour=15, minute=30)
            if a < t <= b: ev[d, sx[x['s']]].append((max(0, (t - day0[d]).total_seconds() / 60 - 555), k)); break
print(f'{len(ev):,} stock-days with news of these kinds')
fresh = {k: np.full(len(W.day), 9999.) for k in KIND}                       # minutes since the newest item of that kind, at the candle close
for i in range(len(W.day)):
    for m, k in ev.get((W.day[i], W.sym[i]), ()):
        age = W.a[i] - 1 - m
        if age >= 0: fresh[k][i] = min(fresh[k][i], age)
np.savez(C / 'fresh.npz', **{k.replace(' ', '_'): v for k, v in fresh.items()}); major = np.minimum.reduce([fresh[k] for k in ('results', 'orders', 'press release', 'deal', 'business update')]); anyn = np.minimum.reduce(list(fresh.values()))
def show(m, side, p=1):
    i = np.flatnonzero(m); i = i[np.unique(W.day[i] * 1000 + W.sym[i], return_index=True)[1]]; e, x, _ = W.out[side]; r = side * (x[i, p] / e[i] - 1) * 100 - .067; o = []
    for lo, hi in ((0, 56), (56, 78)):
        q = (W.day[i] >= lo) & (W.day[i] < hi); dm = np.array([r[q & (W.day[i] == d)].mean() for d in np.unique(W.day[i][q])]); o.append(f'{r[q].mean():+.2f}% ({q.sum():4}, t {dm.mean() / dm.std(ddof=1) * np.sqrt(len(dm)):+.1f})' if q.sum() > 8 and len(dm) > 4 else f'  few ({q.sum()})   ')
    return f'{o[0]:26} {o[1]:26}'
base = W.on & (W.a > 15); print(f"\nnet result per trade, first moment on the list after 09:30, stop 3 ATR, out 15:10\n{'':34}{'BUY autumn':27}{'BUY month':28}{'SHORT autumn':27}SHORT month")
for lab, m in [('no news at all', anyn > 9000), ('any news', anyn < 9000), ('major news', major < 9000), ('major news, last 60 min', major <= 60), ('major news, before the open', (major < 9000) & (major >= W.a - 1))] + [(k, v < 9000) for k, v in fresh.items()]: print(f'{lab:32}  {show(base & m, 1)}  {show(base & m, -1)}')
g = lambda k: W.f(k); print('\nbuys with major news, by what else is true')
for lab, m in (('RVOL >2.5', g('rvol') > 2.5), ('RVOL >4', g('rvol') > 4), ('daily range >3%', g('datr') > 3), ('up >1% today', g('chg') > 1), ('up >2% today', g('chg') > 2), ('above VWAP', g('vs_vwap') > 0), ('5-day gain >0', g('r5') > 0), ('top 5 on list', g('rank') < 5)): print(f'{lab:32}  {show(base & (major < 9000) & m, 1)}  | no news: {show(base & (anyn > 9000) & m, 1)}')
