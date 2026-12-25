"""Loads January to September 2025 through the platform's own download code (kept in its cache), plus the sessions before that only warm up indicators."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import sys, time, json, threading
from datetime import date, datetime, timedelta
sys.path.insert(0, str(REPO))
from app import nse_shortlist as X, archive_nse
now = datetime.now(X.IST); a, b = date(2025, 1, 1), date(2025, 9, 30); t0 = time.time()
cal = X.trading_days(a - timedelta(days=50), b, now); test = [d for d in cal if d >= a]; chosen = [d for d in cal if d < a][-24:] + test
print(len(test), 'sessions from', test[0], 'to', test[-1], '| warm-up from', chosen[0], flush=True)
keys = archive_nse.instrument_keys(now); L = X.membership(test, now); names = sorted(set().union(*(m for m, _ in L.values()))); syms = [s for s in names if s in keys]; print(len(names), 'index stocks over the period,', len(syms), 'with a price source; without:', [s for s in names if s not in keys], flush=True)
stop = False
def tell():
    last = ''
    while not stop:
        p = X.progress(); s = f"{p['text']} {p['done']}/{p['total']}"
        if s != last: print(f'{time.time() - t0:5.0f}s {s}', flush=True); last = s
        time.sleep(20)
threading.Thread(target=tell, daemon=True).start()
months = sorted({(d.year, d.month) for d in chosen}); lost = {}
for m in months:
    for k in range(4):
        try: bad = X.ensure_minutes(syms, [d for d in chosen if (d.year, d.month) == m], keys, now); break
        except Exception as e: print(m, 'try', k + 1, type(e).__name__, getattr(e, 'detail', e), flush=True); time.sleep(60)
    else: print(m, 'GAVE UP', flush=True); continue
    if bad: lost[str(m)] = sorted(bad)
    print(f'{time.time() - t0:5.0f}s finished {m[0]}-{m[1]:02d}, failed: {sorted(bad)}', flush=True)
daily = X.daily_candles(syms, test[0] - timedelta(days=60), cal[-2], keys); stop = True; print('daily candles for', len(daily), 'stocks; failed minutes:', lost, f'| {time.time() - t0:.0f}s', flush=True)
json.dump(dict(symbols=syms, lost=lost, test=[str(d) for d in test], chosen=[str(d) for d in chosen]), open(X.STORE.parent.parent.parent / 'x' if False else sys.argv[1], 'w')); print('DONE', flush=True)
