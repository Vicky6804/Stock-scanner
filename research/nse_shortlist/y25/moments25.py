"""Every shortlist moment of all 265 days with its readings, entry signals and exit results, in one file per candle size. Order of days: Jan-Sep 2025 (0-186), Oct-Dec 2025 (187-242), Nov-Dec 2026 (243-264)."""
import json, sys, time
from pathlib import Path
import numpy as np
tf = int(sys.argv[1]); C = Path(__file__).resolve().parent; COMB = C.parent / 'comb'; sys.path.insert(0, str(COMB)); t = time.time()
import build_tf as B
nm = json.load(open(COMB / 'names.json')); old_syms = np.array(nm['syms']); new = [np.load(C / q / 'filled.npz')['syms'] for q in ('q1', 'q2', 'q3')]; SY = np.unique(np.concatenate([old_syms.astype('U30'), *new])); B.SY = SY; parts = []; off = 0
for q in ('q1', 'q2', 'q3'):
    out, fn, tl, ts = B.period(q, C / q / 'filled.npz', C / q / 'scan.npz', C / q / 'daily_feat.npz', C / q / 'raw', off); off += len(np.load(C / q / 'scan.npz')['days']); parts.append(out); print(f'  {time.time() - t:.0f}s', flush=True)
assert off == 187 and fn == nm['features'] and tl == nm['long'] and ts == nm['short']
z = np.load(COMB / (f'moments_{tf}.npz' if tf != 5 else 'moments.npz')); old = {k: z[k] for k in z.files}; old['day'] = old['day'] + 187; old['sym'] = np.searchsorted(SY, old_syms.astype('U30'))[old['sym']]; parts.append(old)
R = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}; ix = fn.index('rvol'); order = np.lexsort((-np.nan_to_num(R['X'][:, ix]), R['a'], R['day'])); np.savez(C / f'all_{tf}.npz', **{k: v[order] for k, v in R.items()})
json.dump(dict(features=fn, long=tl, short=ts, syms=[str(s) for s in SY]), open(C / 'names.json', 'w')); print(f'{tf}-minute: {len(order):,} moments on {R["day"].max() + 1} days, {len(SY)} stocks, {time.time() - t:.0f}s', flush=True)
