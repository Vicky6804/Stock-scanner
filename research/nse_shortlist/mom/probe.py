from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, sys, time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
import requests
sys.path.insert(0, str(REPO))
OUT = Path(sys.argv[1])
from app import scanner as sc
cfg = sc.nse_momentum_config(); now = datetime.now(sc.IST)
quotes, observed, live = sc._nse_snapshot(cfg, now)
json.dump([dict(q, session_date=str(q['session_date'])) for q in quotes], open(OUT / 'snapshot_24dec.json', 'w'))
print('NSE snapshot:', len(quotes), 'stocks, as of', observed, 'live', live)
cat = json.load(open(REPO / 'data/archive-nse/catalog.json', encoding='utf-8'))['symbols']
miss = [q['symbol'] for q in quotes if q['symbol'] not in cat]
print('catalog keys:', len(cat), '| NIFTY 500 names without a key:', miss)
s = requests.Session(); s.headers['Accept'] = 'application/json'
def get(path):
    t = time.time(); r = s.get('https://api.upstox.com/v3/historical-candle/' + path, timeout=30)
    c = r.json().get('data', {}).get('candles', []) if r.status_code == 200 else []
    return r.status_code, c, time.time() - t
k = quote(cat['BELRISE'], safe='')
for name, p in (('1m history to 24 Dec', f'{k}/minutes/1/2026-12-24/2026-12-01'), ('1m today', f'intraday/{k}/minutes/1'),
                ('daily', f'{k}/days/1/2026-12-24/2026-09-01'), ('NIFTY 1m', quote('NSE_INDEX|Nifty 50', safe='') + '/minutes/1/2026-12-24/2026-12-01')):
    code, c, dt = get(p)
    print(f'{name:22} {code} rows={len(c)} newest={c[0][0] if c else None} oldest={c[-1][0] if c else None} {dt:.1f}s')
code, c, _ = get(quote('NSE_INDEX|Nifty 50', safe='') + '/days/1/2026-12-24/2026-10-01')
print('sessions since 1 Oct:', len(c), [x[0][5:10] for x in c][:45])
