"""1-minute + daily Upstox candles for every NIFTY 500 stock (1 Oct - 24 Dec 2026), one npz per stock."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
import numpy as np, requests
OUT = Path(sys.argv[1]); RAW = OUT / 'raw'
cat = json.load(open(REPO / 'data/archive-nse/catalog.json', encoding='utf-8'))['symbols']
syms = [q['symbol'] for q in json.load(open(OUT / 'snapshot_24dec.json'))]
items = {**{s: cat[s] for s in syms}, 'NIFTY': 'NSE_INDEX|Nifty 50'}
local = threading.local(); waits = [0]
def get(path):
    if not hasattr(local, 's'): local.s = requests.Session(); local.s.headers['Accept'] = 'application/json'
    for i in range(7):
        try:
            r = local.s.get('https://api.upstox.com/v3/historical-candle/' + path, timeout=30)
            if r.status_code == 200: return r.json()['data']['candles']
            if r.status_code == 429: waits[0] += 1; time.sleep(4 * (i + 1)); continue
        except requests.RequestException: pass
        time.sleep(1.5)
    raise RuntimeError('failed ' + path)
def run(item):
    sym, key = item; f = RAW / f'{sym}.npz'
    if f.exists(): return sym, 0
    k = quote(key, safe='')
    rows = []
    for a, b in (('2026-10-01', '2026-10-31'), ('2026-11-01', '2026-11-30'), ('2026-12-01', '2026-12-23')):
        rows += get(f'{k}/minutes/1/{b}/{a}')
    rows += get(f'intraday/{k}/minutes/1')
    daily = get(f'{k}/days/1/2026-12-23/2026-08-01')
    uniq = {r[0]: r for r in rows}; rows = [uniq[t] for t in sorted(uniq)]
    day = np.array([int(r[0][:10].replace('-', '')) for r in rows], np.int32)
    minute = np.array([int(r[0][11:13]) * 60 + int(r[0][14:16]) - 555 for r in rows], np.int16)
    px = np.array([[float(x) for x in r[1:6]] for r in rows])
    daily = sorted(daily, key=lambda r: r[0])
    np.savez(f, day=day, m=minute, px=px, dday=np.array([int(r[0][:10].replace('-', '')) for r in daily], np.int32),
             dpx=np.array([[float(x) for x in r[1:6]] for r in daily]))
    return sym, len(rows)
t = time.time(); done = 0
with ThreadPoolExecutor(8) as ex:
    for sym, n in ex.map(run, items.items()):
        done += 1
        if done % 100 == 0: print(done, f'{time.time() - t:.0f}s, rate-limit waits {waits[0]}', flush=True)
print('stocks saved', len(list(RAW.glob('*.npz'))), 'of', len(items), f'in {time.time() - t:.0f}s')
