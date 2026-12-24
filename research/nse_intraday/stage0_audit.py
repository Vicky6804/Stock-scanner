"""Stage 0 data audit: Upstox 1-minute NSE candles, Jan 2022 to latest.

Counts bars and checks integrity only. No returns are computed, so the locked
final-test window is not looked at for performance.
"""
import json, sys, time, collections
from datetime import date
from pathlib import Path
from urllib.parse import quote
import numpy as np, pandas as pd, requests

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
cat = json.load(open('data/archive-nse/catalog.json', encoding='utf-8'))['symbols']
SAMPLE = ['RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'BAJFINANCE',
          'ADANIENT', 'IRFC', 'DIXON', 'YESBANK', 'TMPV', 'TATAMOTORS']
keys = {'NIFTY': 'NSE_INDEX|Nifty 50'}
for s in SAMPLE:
    if s in cat: keys[s] = cat[s]
    else: print('not in catalog:', s)

sess = requests.Session(); sess.headers['Accept'] = 'application/json'
months = pd.period_range('2022-01', '2026-12', freq='M')

def fetch(key):
    rows = []
    for m in months:
        a, b = m.start_time.date(), min(m.end_time.date(), date(2026, 12, 23))
        url = f'https://api.upstox.com/v3/historical-candle/{quote(key, safe="")}/minutes/1/{b}/{a}'
        for attempt in range(3):
            r = sess.get(url, timeout=30)
            if r.status_code == 200: break
            time.sleep(2)
        if r.status_code != 200:
            print('  fail', key, m, r.status_code, r.text[:120]); continue
        rows += r.json()['data']['candles']
    df = pd.DataFrame(rows, columns=['ts', 'o', 'h', 'l', 'c', 'v', 'oi'])
    df['ts'] = pd.to_datetime(df['ts'])
    return df

report = {}
frames = {}
for sym, key in keys.items():
    p = OUT / f'{sym}.pkl.gz'
    if p.exists(): frames[sym] = pd.read_pickle(p); continue
    t = time.time(); df = fetch(key); frames[sym] = df
    df.to_pickle(p)
    print(f'{sym}: {len(df)} rows in {time.time()-t:.0f}s')

cal = sorted(set(frames['NIFTY']['ts'].dt.date))
for sym, df in frames.items():
    d = df['ts'].dt.date
    days = sorted(set(d))
    per_day = df.groupby(d).size()
    tod = df['ts'].dt.strftime('%H:%M')
    reg = df[(tod >= '09:15') & (tod <= '15:29')]
    bad = ((df.h < df[['o', 'c']].max(axis=1)) | (df.l > df[['o', 'c']].min(axis=1)) |
           (df[['o', 'h', 'l', 'c']] <= 0).any(axis=1)).sum()
    dcl = reg.groupby(reg['ts'].dt.date)['c'].last(); dop = reg.groupby(reg['ts'].dt.date)['o'].first()
    gap = (dop / dcl.shift(1) - 1).abs()
    jump = (df['c'].pct_change().abs())[d.eq(d.shift(1))]
    post = df[tod > '15:29']
    report[sym] = dict(
        first=str(days[0]) if days else None, last=str(days[-1]) if days else None, days=len(days),
        missing_vs_nifty=len([x for x in cal if x not in set(days) and (not days or days[0] <= x <= days[-1])]),
        duplicates=int(df.duplicated('ts').sum()), bad_ohlc=int(bad),
        zero_volume_pct=round(float((reg.v == 0).mean() * 100), 2) if sym != 'NIFTY' else 'index (no volume)',
        bars_per_day={int(k): int(n) for k, n in collections.Counter(per_day.values).most_common(4)},
        first_bar=tod.groupby(d).min().mode().iat[0], last_regular_bar=reg['ts'].dt.strftime('%H:%M').groupby(reg['ts'].dt.date).max().mode().iat[0],
        overnight_gaps_over_15pct=[str(x) for x in gap[gap > .15].index],
        intraday_1m_jumps_over_8pct=int((jump > .08).sum()),
        post_1529_bars=dict(first_day=str(post['ts'].dt.date.min()) if len(post) else None,
                            days=int(post['ts'].dt.date.nunique()), share_of_volume_pct=round(float(post.v.sum() / max(df.v.sum(), 1) * 100), 3)),
    )
odd = [str(x) for x, n in frames['NIFTY'].groupby(frames['NIFTY']['ts'].dt.date).size().items() if n not in (375, 385)]
report['_calendar'] = dict(trading_days=len(cal), first=str(cal[0]), last=str(cal[-1]), non_standard_days=odd,
                           weekend_days=[str(x) for x in cal if x.weekday() >= 5])
json.dump(report, open(OUT / 'stage0_report.json', 'w'), indent=1, default=str)
print(json.dumps(report, indent=1, default=str))

