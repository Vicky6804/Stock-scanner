"""Stage 1a (Stock Selector): daily candles for every catalog equity, then the
set of stocks that ever pass price > Rs 100 and 20-day median traded value
> Rs 50 crore. Only past information is used for each day's decision."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
import numpy as np, pandas as pd, requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'store'; OUT.mkdir(exist_ok=True)
cat = json.load(open(sys.argv[1], encoding='utf-8'))['symbols']

def daily(item):
    sym, key = item
    s = requests.Session(); s.headers['Accept'] = 'application/json'
    url = f'https://api.upstox.com/v3/historical-candle/{quote(key, safe="")}/days/1/2026-12-23/2021-11-01'
    for _ in range(4):
        try:
            r = s.get(url, timeout=30)
            if r.status_code == 200:
                return sym, key, r.json()['data']['candles']
        except requests.RequestException:
            pass
        time.sleep(2)
    return sym, key, None

t = time.time()
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(daily, cat.items()))
print(f'daily fetched {len(res)} in {time.time()-t:.0f}s, failed {sum(r[2] is None for r in res)}')
rows = []
for sym, key, c in res:
    for ts, o, h, l, cl, v, *_ in c or []:
        rows.append((sym, ts[:10], o, h, l, cl, v))
d = pd.DataFrame(rows, columns=['sym', 'day', 'o', 'h', 'l', 'c', 'v'])
d['day'] = pd.to_datetime(d['day']); d = d.sort_values(['sym', 'day'])
d['tv_cr'] = d.v * (d.h + d.l + d.c) / 3 / 1e7
g = d.groupby('sym')
# decision for day D uses only days before D
d['med20_prev'] = g['tv_cr'].transform(lambda s: s.shift(1).rolling(20, min_periods=20).median())
d['prev_c'] = g['c'].shift(1)
d['eligible'] = (d.prev_c > 100) & (d.med20_prev > 50)
d.to_pickle(OUT / 'daily.pkl')
el = d[d.eligible & (d.day >= '2022-01-03')]
union = sorted(el.sym.unique())
json.dump({s: cat[s] for s in union}, open(OUT / 'universe.json', 'w'), indent=0)
res_ = el[el.day < '2025-12-24']
per_day = res_.groupby('day').size()
print('union of eligible symbols:', len(union))
print('eligible per research day: min/median/max', per_day.min(), int(per_day.median()), per_day.max())
print(per_day.groupby(per_day.index.year).median().to_string())
