"""Same moment, same price snapshot: the scanner's own functions on Yahoo 5-minute bars against the replay on Upstox candles."""
import numpy as np
from datetime import date, datetime, timedelta
from app import nse_shortlist as N, scanner as sc
cfg = N.nse_momentum_config(); day = date(2026, 12, 24)
F, _ = N.prepare(day, day, 5, datetime.now(N.IST)); F = N.replay(F, cfg); d = F.test[-1]; o, h, l, c, v = F.five
times = [14, 20, 26, 32, 44, 56, 68]; pools = {}
for b in times:
    pool = []
    for i, s in enumerate(F.symbols):
        if not (np.isfinite(c[i, d, b]) and np.isfinite(F.prev[i, d])): continue
        change = round((c[i, d, b] / F.prev[i, d] - 1) * 100, 2)
        if cfg.min_price <= c[i, d, b] <= cfg.max_price and F.adtv[i, d] >= cfg.min_avg_value_cr and cfg.min_day_change_pct <= change <= cfg.max_day_change_pct:
            pool.append(dict(symbol=s, i=i, price=float(c[i, d, b]), change_pct=change, vwap=float(F.vwap[i, d, b]), turnover_cr=float(F.value[i, d, b]), day_high=0, day_low=0, session_date=day))
    pools[b] = sorted(pool, key=lambda q: -q['turnover_cr'] / F.adtv[q['i'], d])[:cfg.intraday_candidates]
names = sorted({q['symbol'] for p in pools.values() for q in p}); bars = sc._intraday_bars(names, datetime(2026, 12, 24, 15, 35, tzinfo=N.IST)); print('Yahoo bars for', sum(1 for s in names if bars.get(s)), 'of', len(names), 'stocks')
tot = same = 0
for b in times:
    now = datetime(2026, 12, 24, 9, 15, tzinfo=N.IST) + timedelta(minutes=5 * b + 5); rows = []; dif = []
    for q in pools[b]:
        got = [x for x in bars.get(q['symbol'], []) if x.time < now] if bars.get(q['symbol']) and hasattr(bars[q['symbol']][0], 'time') else bars.get(q['symbol'], [])
        row, _ = sc.evaluate_nse_candidate(q, float(F.adtv[q['i'], d]), got, now, cfg)
        if row: rows.append(row); dif.append((row.get('rvol') or np.nan, F.rvol[q['i'], d, b]))
    want = [r['symbol'] for r in sc.rank_nse(rows, cfg)][:cfg.limit]; rank = F.rank[:, d, b]; mine = [F.symbols[i] for i in np.argsort(rank, kind='stable') if rank[i] < N.OFF]
    k = len(set(want) & set(mine)); tot += len(want); same += k; x = np.array(dif, float); r = x[:, 0] / x[:, 1]
    print(f"{now:%H:%M}  same {k} of {len(want)} | first five on both lists: {len(set(want[:5]) & set(mine[:5]))} | Yahoo RVOL / exchange RVOL: median {np.nanmedian(r):.2f}, middle half {np.nanpercentile(r, 25):.2f}-{np.nanpercentile(r, 75):.2f}")
print(f'overall {same} of {tot} ({same / tot:.0%})')
