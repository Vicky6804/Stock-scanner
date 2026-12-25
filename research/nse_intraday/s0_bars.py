"""Data Engineer: 1-minute Upstox candles -> clean 5-minute bars per stock.

Cleaning rules (from the Stage 0 audit):
- sort ascending (API returns newest first); drop duplicate timestamps
- keep 09:15-15:29 only (drops the 15:30-15:39 auction bars and stray 09:07 index bars)
- repair high/low so they contain open and close
- drop sessions with < 300 one-minute bars (Muhurat, mock sessions)
- on days where 15:15-15:28 are all zero-volume and flat (Aug-Dec 2026), the session
  is treated as ending at 15:15 and those bars are dropped
Stored per stock: day (yyyymmdd), slot (0..74, 5-minute index from 09:15), o h l c v.
"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
import numpy as np, pandas as pd, requests

ROOT = Path(__file__).resolve().parent
STORE = ROOT / 'store'; BARS = STORE / 'bars5'; BARS.mkdir(parents=True, exist_ok=True)
END = pd.Timestamp('2026-12-23')

def months_needed(daily, sym):
    days = daily.loc[(daily.sym == sym) & daily.eligible & (daily.day >= '2022-01-03'), 'day']
    m = set(days.dt.to_period('M'))
    m |= {p - 1 for p in m}
    return sorted(p for p in m if p >= pd.Period('2022-01', 'M'))

def fetch_month(sess, key, p):
    a = p.start_time.date(); b = min(p.end_time.normalize(), END).date()
    url = f'https://api.upstox.com/v3/historical-candle/{quote(key, safe="")}/minutes/1/{b}/{a}'
    for i in range(9):          # the provider sometimes refuses for a minute or two
        try:
            r = sess.get(url, timeout=30)
            if r.status_code == 200:
                return r.json()['data']['candles']
            if r.status_code == 429: time.sleep(5 * (i + 1)); continue
        except requests.RequestException:
            pass
        time.sleep(2 + 5 * i)
    raise RuntimeError(f'fetch failed {key} {p}')

def clean_5m(rows):
    df = pd.DataFrame(rows, columns=['ts', 'o', 'h', 'l', 'c', 'v', 'oi']).drop(columns='oi')
    df['ts'] = pd.to_datetime(df.ts)
    df = df.drop_duplicates('ts').sort_values('ts')
    mins = df.ts.dt.hour * 60 + df.ts.dt.minute - (9 * 60 + 15)
    df = df[(mins >= 0) & (mins < 375)].copy(); df['m'] = mins[df.index]
    df['h'] = df[['o', 'h', 'c']].max(axis=1); df['l'] = df[['o', 'l', 'c']].min(axis=1)
    df['day'] = df.ts.dt.strftime('%Y%m%d').astype(int)
    n = df.groupby('day').size()
    df = df[df.day.isin(n[n >= 300].index)]
    late = df[(df.m >= 360) & (df.m < 374)]
    frozen = late.groupby('day').agg(v=('v', 'sum'), hi=('h', 'max'), lo=('l', 'min'), n=('v', 'size'))
    frozen = frozen[(frozen.v == 0) & (frozen.hi == frozen.lo) & (frozen.n >= 12)].index
    df = df[~(df.day.isin(frozen) & (df.m >= 360))]
    df['slot'] = df.m // 5
    g = df.groupby(['day', 'slot'], sort=True)
    b = g.agg(o=('o', 'first'), h=('h', 'max'), l=('l', 'min'), c=('c', 'last'), v=('v', 'sum')).reset_index()
    return b, sorted(int(x) for x in frozen)

def run(item):
    sym, key = item
    out = BARS / f'{sym}.npz'
    if out.exists(): return sym, 'cached', [int(x) for x in np.load(out)['frozen']]          # carry on from an earlier download
    sess = requests.Session(); sess.headers['Accept'] = 'application/json'
    rows = []
    for p in MONTHS[sym]:
        rows += fetch_month(sess, key, p)
    if not rows: return sym, 'empty', []
    b, frozen = clean_5m(rows)
    np.savez(out, day=b.day.values.astype(np.int32), slot=b.slot.values.astype(np.int8),
             o=b.o.values, h=b.h.values, l=b.l.values, c=b.c.values, v=b.v.values.astype(np.float64), frozen=np.array(frozen, np.int64))
    return sym, len(b), frozen

if __name__ == '__main__':
    daily = pd.read_pickle(STORE / 'daily.pkl')
    uni = json.load(open(STORE / 'universe.json'))
    uni['NIFTY'] = 'NSE_INDEX|Nifty 50'
    MONTHS = {s: months_needed(daily, s) for s in uni if s != 'NIFTY'}
    MONTHS['NIFTY'] = list(pd.period_range('2022-01', '2026-12', freq='M'))
    print('requests needed:', sum(len(v) for v in MONTHS.values()), flush=True)
    t = time.time(); frozen_all = {}; done = 0
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as ex:
        for sym, n, fr in ex.map(run, uni.items()):
            done += 1; frozen_all[sym] = fr
            if done % 25 == 0: print(f'{done}/{len(uni)} {time.time()-t:.0f}s', flush=True)
    fr = {}
    for s, days in frozen_all.items():
        for d in days: fr[d] = fr.get(d, 0) + 1
    json.dump(fr, open(STORE / 'frozen_days.json', 'w'))
    print('done', len(uni), f'{time.time()-t:.0f}s')
