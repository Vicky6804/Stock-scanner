"""Generate candidate trades for every strategy variant, one stock at a time.

usage: python run_pass.py TAG [--delay 1] [--specs specs.json] [--end 20251224]
Writes store/cand_TAG/<strategy>.pkl (all stocks) and store/dayinfo_TAG.pkl.
"""
import argparse, json, time, gc
from pathlib import Path
import numpy as np, pandas as pd
import engine as E

ap = argparse.ArgumentParser()
ap.add_argument('tag'); ap.add_argument('--delay', type=int, default=0)
ap.add_argument('--specs', default=None); ap.add_argument('--end', type=int, default=E.RESEARCH_END)
ap.add_argument('--limit', type=int, default=0)
ap.add_argument('--part', default='0/1')        # i/n: every n-th stock, starting at i, so several can run at once
a = ap.parse_args()

if a.specs:      # explicit list of [strategy, params] (used by the Skeptic's perturbation tests)
    raw = json.load(open(a.specs))
    SPECS = {}
    for st, P in raw:
        SPECS.setdefault(st, []).append(P)
else:
    SPECS = {k: v[1] for k, v in E.STRATEGIES.items()}

uni = sorted(json.load(open(E.STORE / 'universe.json')))
if a.limit: uni = uni[:a.limit]
_i, _n = map(int, a.part.split('/')); uni = uni[_i::_n]
frozen = E.frozen_days()
out_dir = E.STORE / f'cand_{a.tag}'; out_dir.mkdir(exist_ok=True)
parts = {k: [] for k in SPECS}; dayinfo = []
t0 = time.time(); missing = 0
for n, sym in enumerate(uni, 1):
    if not (E.BARS / f'{sym}.npz').exists():
        missing += 1; continue
    s = E.Stock(sym, end=a.end, frozen=frozen)
    if not s.ok: continue
    # per stock-day values used for cross-sectional selection (all known at their time)
    i0, i2, i11 = s.day_slot_index(0), s.day_slot_index(2), s.day_slot_index(11)
    el = s.elig_day
    di = pd.DataFrame(dict(day=s.days, sym=sym, elig=el,
                           rv0=np.where(i0 >= 0, s.rvol_m[np.arange(len(s.days)), 0], np.nan),
                           rv2=np.where(i2 >= 0, s.rvol_m[np.arange(len(s.days)), 2], np.nan),
                           ret1015=np.where(i11 >= 0, s.c[np.maximum(i11, 0)] / s.prev_c - 1, np.nan)))
    dayinfo.append(di[di.elig])
    for st, plist in SPECS.items():
        fn = E.STRATEGIES[st][0]
        post = E.POST_PARAMS.get(st, ())
        cache = {}
        for vid, P in enumerate(plist):
            core = tuple(sorted((k, v) for k, v in P.items() if k not in post))
            if core not in cache:
                cache[core] = E.simulate(s, fn(s, P), delay=a.delay)
            r = cache[core]
            if r is None or len(r['day']) == 0: continue
            df = pd.DataFrame({k: v for k, v in r.items() if k != 'sig_i'})
            for c in ('entry', 'exit', 'sd'): df[c] = df[c].astype(np.float32)
            df['sym'] = sym; df['vid'] = np.int16(vid)
            parts[st].append(df)
    del s; gc.collect()
    if n % 50 == 0 or n == len(uni):
        print(f'{n}/{len(uni)} {time.time()-t0:.0f}s', flush=True)
        for st in parts:
            if parts[st]:
                pd.concat(parts[st], ignore_index=True).to_pickle(out_dir / f'{st}.part{n:04d}.pkl')
            parts[st] = []
        gc.collect()
for st in parts:
    if parts[st]:
        pd.concat(parts[st], ignore_index=True).to_pickle(out_dir / f'{st}.part9999.pkl')
    parts[st] = []
for st in parts:
    files = sorted(out_dir.glob(f'{st}.part*.pkl'))
    df = pd.concat([pd.read_pickle(p) for p in files], ignore_index=True) if files else pd.DataFrame()
    if len(df): df['sym'] = df['sym'].astype('category')
    df.to_pickle(out_dir / f'{st}.pkl')
    for p in files: p.unlink()
    print(st, len(df), 'candidate trades', flush=True)
    del df; gc.collect()
pd.concat(dayinfo, ignore_index=True).to_pickle(E.STORE / f'dayinfo_{a.tag}.pkl')
json.dump({k: v for k, v in SPECS.items()}, open(out_dir / 'specs.json', 'w'))
print('done', f'{time.time()-t0:.0f}s', 'missing bars:', missing)

