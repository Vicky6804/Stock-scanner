"""500 made-up stocks over 24 + 130 sessions, the longest test the form allows: time and peak memory of the replay and one strategy."""
import time, numpy as np, psutil, os, threading
from datetime import date, timedelta
from app import nse_algo as A, nse_shortlist as N
from app.nse_presets import PRESETS
me = psutil.Process(os.getpid()); peak = [0]; stop = []
def watch():
    while not stop: peak[0] = max(peak[0], me.memory_info().rss); time.sleep(.05)
threading.Thread(target=watch, daemon=True).start(); base = me.memory_info().rss
days = []; d = date(2024, 1, 1)
while len(days) < 154:
    if d.weekday() < 5: days.append(d)
    d += timedelta(days=1)
n = 500; names = [f'S{i:03d}' for i in range(n)]; rng = np.random.default_rng(1); start = rng.uniform(80, 3000, n); closes = start[:, None] * np.exp(np.cumsum(rng.normal(0, .02, (n, len(days))), axis=1)); where = {x: k for k, x in enumerate(days)}
def session(day):
    k = where[day]; r = np.random.default_rng(k); a = closes[:, k - 1] if k else start; w = np.cumsum(r.normal(0, .0007, (n, 375)), axis=1); w += (np.log(closes[:, k] / a) - w[:, -1])[:, None] * np.linspace(0, 1, 375); c = a[:, None] * np.exp(w)
    o = np.c_[a, c[:, :-1]]; return np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * .9997, c, np.round(r.lognormal(0, .8, (n, 375)) * 4e6 / a[:, None])], axis=2)
num = np.array([N._num(x) for x in days], np.int64); daily = {s: (num, np.c_[closes[i], closes[i] * 1.02, closes[i] * .98, closes[i], np.full(len(days), 2e9 / closes[i])]) for i, s in enumerate(names)}
t = time.time(); F = N.build(names, days, days[24:], 5, session, daily); t1 = time.time(); F = N.replay(F); t2 = time.time()
algo = A.Algo(**PRESETS[0]['algo']); sig = N.find_signals(F, algo); trades, skipped = N.trade(F, algo, sig); r = N.summarise(F, algo, sig, trades, skipped); stop.append(1)
import json
print(f'build {t1 - t:.0f}s, replay {t2 - t1:.0f}s, strategy {time.time() - t2:.0f}s | days {r["daily"]["days"]}, trades {len(trades)} | peak memory above start {(peak[0] - base) / 1e6:,.0f} MB | saved report {len(json.dumps(r)) / 1e6:.2f} MB')
