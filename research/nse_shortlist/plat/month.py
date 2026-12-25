from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import sys, time, json, pickle
sys.path.insert(0, str(REPO))
from datetime import date, datetime
from app import nse_shortlist as N, nse_algo as A
from app.nse_presets import PRESETS
t = time.time(); now = datetime.now(N.IST); last = ['']
import threading
def watch():
    while True:
        p = N.progress()
        if p['text'] != last[0]: last[0] = p['text']; print(f"   {time.time() - t:5.0f}s {p['text']} ({p['total']})", flush=True)
        time.sleep(.3)
threading.Thread(target=watch, daemon=True).start()
F, notes = N.prepare(date(2026, 11, 25), date(2026, 12, 24), 5, now); print('prepared', len(F.symbols), 'stocks', len(F.days), 'sessions,', len(F.test), 'test days', f'{time.time() - t:.0f}s'); print(notes)
N.replay(F); print(f'replayed {time.time() - t:.0f}s'); out = {}
for p in PRESETS:
    a = A.Algo(**p['algo']); t1 = time.time(); g = N.find_signals(F, a); tr, sk = N.trade(F, a, g); r = N.summarise(F, a, g, tr, sk); out[p['key']] = r
    o, d = r['overall'], r['daily']; print(f"{a.name:34} signals {len(g):3} trades {o['trades']:3} win {o['win_rate']}% PF {o['profit_factor']} avg day {d['avg']:+.2f}% ({d['low']:+.2f} to {d['high']:+.2f}) total {o['return_pct']:+.1f}% DD {o['max_drawdown_pct']}% green {d['green']}/{d['days']} 1%+ {d['target']}  [{time.time() - t1:.0f}s]", flush=True)
pickle.dump(out, open(sys.argv[1], 'wb'))
import numpy as np; np.savez(sys.argv[1] + '.npz', rank=F.rank[:, F.test], rvol=F.rvol[:, F.test], syms=np.array(F.symbols), days=np.array([N._num(F.days[d]) for d in F.test]))
