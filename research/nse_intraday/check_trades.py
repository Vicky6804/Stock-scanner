"""Skeptic's check, run before any result is looked at.
1. Random candidate trades of 2025 are rebuilt with separate code from separately downloaded 1-minute candles (the dashboard's cache).
2. Look-ahead test: the engine is run again with every candle after the signal removed. The same signal must appear.
usage: python check_trades.py [trades per strategy] [look-ahead trades per strategy]"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
import engine as E

N1 = int(sys.argv[1]) if len(sys.argv) > 1 else 12; N2 = int(sys.argv[2]) if len(sys.argv) > 2 else 20
CACHE = Path(__file__).resolve().parents[2] / 'data/archive-nse/shortlist/minutes'; rng = np.random.default_rng(11)
daily = pd.read_pickle(E.STORE / 'daily.pkl'); daily['d'] = daily.day.dt.strftime('%Y%m%d').astype(int); daily = {s: g.set_index('d') for s, g in daily[daily.d >= 20241001].groupby('sym')}
files = {int(f.stem): f for f in CACHE.glob('2024*.npz')} | {int(f.stem): f for f in CACHE.glob('2025*.npz')}; names = {d: {s: i for i, s in enumerate(np.load(f)['syms'])} for d, f in files.items()}

def bars(sym, day, back=45):
    """5-minute bars of one stock up to `day`, from 1-minute candles."""
    out = []
    for d in [x for x in sorted(files) if x <= day][-back:]:
        if sym not in names[d]: continue
        with np.load(files[d], mmap_mode=None) as z: M = z['M'][names[d][sym]].astype(float)
        for s in range(75):
            m = M[5 * s:5 * s + 5]; m = m[np.isfinite(m[:, 3])]
            if len(m): out.append((d, s, m[0, 0], m[:, 1].max(), m[:, 2].min(), m[-1, 3], m[:, 4].sum()))
    return pd.DataFrame(out, columns=['day', 'slot', 'o', 'h', 'l', 'c', 'v'])

def readings(b):
    w = lambda x, n: x.ewm(alpha=1 / n, adjust=False).mean(); pc = b.c.shift(1).fillna(b.c.iloc[0]); tr = pd.concat([b.h - b.l, (b.h - pc).abs(), (b.l - pc).abs()], axis=1).max(axis=1)
    b['atr'], b['atr20'] = w(tr, 14), w(tr, 20); b['e9'], b['e20'] = b.c.ewm(span=9, adjust=False).mean(), b.c.ewm(span=20, adjust=False).mean()
    up, dn = b.h.diff().fillna(0), -b.l.diff().fillna(0); p, n = up.where((up > dn) & (up > 0), 0.), dn.where((dn > up) & (dn > 0), 0.); dp, dm = 100 * w(p, 14) / b.atr, 100 * w(n, 14) / b.atr; b['adx'] = w((100 * (dp - dm).abs() / (dp + dm)).fillna(0), 14)
    ch = b.c.diff().fillna(0); b['rsi'] = 100 - 100 / (1 + w(ch.clip(lower=0), 14) / w((-ch).clip(lower=0), 14)); mid, sd = b.c.rolling(20).mean(), b.c.rolling(20).std(ddof=0); b['bu'], b['bl'] = mid + 2 * sd, mid - 2 * sd
    tp = (b.h + b.l + b.c) / 3; g = b.groupby('day'); b['vwap'] = (tp * b.v).groupby(b.day).cumsum() / g.v.cumsum(); b['cum'] = g.v.cumsum(); b['dh'], b['dl'] = b.h.shift(1).rolling(20).max(), b.l.shift(1).rolling(20).min(); b['va'] = b.v.shift(1).rolling(20).mean()
    piv = lambda col, fill: b.pivot(index='day', columns='slot', values=col).pipe(lambda x: x.ffill(axis=1) if fill else x.fillna(0)); C, V = piv('cum', True), piv('v', False); k = pd.MultiIndex.from_arrays([b.day, b.slot])
    b['rvol'] = (C / C.shift(1).rolling(14).mean()).stack().reindex(k).values; b['sv'] = (V / V.shift(1).rolling(14).mean()).stack().reindex(k).values; return b

def trend15(b, f):
    """Supertrend(10, f) direction of the last finished 15-minute candle, per 5-minute bar."""
    q = b.assign(q=b.slot // 3).groupby(['day', 'q'], sort=False).agg(h=('h', 'max'), l=('l', 'min'), c=('c', 'last'), last=('slot', 'max')).reset_index(); pc = q.c.shift(1).fillna(q.c.iloc[0]); a = pd.concat([q.h - q.l, (q.h - pc).abs(), (q.l - pc).abs()], axis=1).max(axis=1).ewm(alpha=.1, adjust=False).mean()
    m = (q.h + q.l) / 2; hi, lo, d = m.iloc[0] + f * a.iloc[0], m.iloc[0] - f * a.iloc[0], 1; res = []
    for i in range(len(q)):
        if i:
            u, w = m[i] + f * a[i], m[i] - f * a[i]; hi = u if u < hi or q.c[i - 1] > hi else hi; lo = w if w > lo or q.c[i - 1] < lo else lo
            d = (-1 if q.c[i] < lo else 1) if d == 1 else (1 if q.c[i] > hi else -1)
        res.append(d)
    return b.merge(q.assign(t=res, slot=q['last'])[['day', 'slot', 't']], how='left', on=['day', 'slot']).t.ffill().values

z = np.load(E.BARS / 'NIFTY.npz'); nif = pd.DataFrame({k: z[k] for k in ('day', 'slot', 'h', 'l', 'c')}); nif['tw'] = ((nif.h + nif.l + nif.c) / 3).groupby(nif.day).transform(lambda x: x.expanding().mean()); nif = nif.set_index(['day', 'slot'])

def signal(st, P, b, sym, day):
    """First signal of the day from the written rules: (slot, side, stop distance or stop price, target as ('r', k) or ('px', price), exit on cross)."""
    x = b[b.day == day].set_index('slot'); D = daily[sym]; pday = D.index[D.index < day][-1]; pc, ph, pl = D.c[pday], D.h[pday], D.l[pday]; s = st.split('_')[0]; first = lambda a, z_: [i for i in x.index if a <= i <= z_ and i < 65 and np.isfinite(x.atr[i])]
    if s == 'S1':
        n = P['N'] // 5; hi, lo = x.h[:n - 1].max() if n > 1 else x.h[0], x.l[:n - 1].min() if n > 1 else x.l[0]; hi, lo = x.loc[x.index < n, 'h'].max(), x.loc[x.index < n, 'l'].min()
        for i in first(n, 26):
            if x.c[i] > hi and x.c[i] > x.vwap[i]: return i, 1, P['m'] * x.atr[i], ('r', P['k']), 0
            if x.c[i] < lo and x.c[i] < x.vwap[i]: return i, -1, P['m'] * x.atr[i], ('r', P['k']), 0
    if s == 'S2':
        for i in first(6, 74):
            if x.adx[i] > P['a']:
                if x.e9[i] > x.e20[i] and x.l[i] <= x.vwap[i] < x.c[i]: return i, 1, P['m'] * x.atr[i], ('r', P['k']), 0
                if x.e9[i] < x.e20[i] and x.h[i] >= x.vwap[i] > x.c[i]: return i, -1, P['m'] * x.atr[i], ('r', P['k']), 0
    if s == 'S3':
        prev = (b.e9 - b.e20).shift(1); xx = b.assign(gap=b.e9 - b.e20, prev=prev, t=trend15(b, P['f'])); xx = xx[xx.day == day].set_index('slot'); k = 0 if P['x'] == 'cross' else float(P['x'][0])
        for i in first(3, 74):
            if x.adx[i] > P['a']:
                if xx.gap[i] > 0 >= xx.prev[i] and xx.t[i] == 1: return i, 1, P['m'] * x.atr[i], ('r', k), P['f'] if k == 0 else 0
                if xx.gap[i] < 0 <= xx.prev[i] and xx.t[i] == -1: return i, -1, P['m'] * x.atr[i], ('r', k), P['f'] if k == 0 else 0
    if s == 'S4':
        sq = ((b.bu < b.e20 + P['kc'] * b.atr20) & (b.bl > b.e20 - P['kc'] * b.atr20)).astype(float); rec = sq.shift(1).rolling(6, min_periods=1).max(); r = rec[b.day == day]; r.index = x.index
        for i in first(6, 74):
            if r[i] > 0 and x.v[i] > P['vm'] * x.va[i]:
                if x.c[i] > x.dh[i]: return i, 1, 1.5 * x.atr[i], ('r', P['k']), 0
                if x.c[i] < x.dl[i]: return i, -1, 1.5 * x.atr[i], ('r', P['k']), 0
    if s == 'S5':
        for i in first(6, 74):
            if x.adx[i] < P['a']:
                if x.c[i] < x.bl[i] and x.rsi[i] < P['r'] and x.c[i] < x.vwap[i]: return i, 1, P['m'] * x.atr[i], ('px', x.vwap[i]), 0
                if x.c[i] > x.bu[i] and x.rsi[i] > 100 - P['r'] and x.c[i] > x.vwap[i]: return i, -1, P['m'] * x.atr[i], ('px', x.vwap[i]), 0
    if s in ('S6', 'S7'):
        gap = x.o[0] / pc - 1; lo, hi, rv = x.l[[0, 1, 2]].min(), x.h[[0, 1, 2]].max(), x.rvol[2]; g = P['g'] / 100
        if s == 'S6':
            side = 1 if gap > g and rv >= P['rv'] and x.c[2] > x.o[0] else -1 if gap < -g and rv >= P['rv'] and x.c[2] < x.o[0] else 0
            if side: return 2, side, (1.5 * x.atr[2] if P['stop'] == 'atr' else ('px', lo if side == 1 else hi)), ('r', P['k']), 0
        else:
            for i in first(3, 31):
                if gap > g and rv < P['rv'] and x.c[i] < lo: return i, -1, P['m'] * x.atr[i], ('px', pc), 0
                if gap < -g and rv < P['rv'] and x.c[i] > hi: return i, 1, P['m'] * x.atr[i], ('px', pc), 0
    if s == 'S8':
        prev = b.c.shift(1)[b.day == day]; prev.index = x.index
        for i in first(0, 74):
            if x.sv[i] > P['vm']:
                if x.c[i] > ph >= prev[i]: return i, 1, P['m'] * x.atr[i], ('r', P['k']), 0
                if x.c[i] < pl <= prev[i]: return i, -1, P['m'] * x.atr[i], ('r', P['k']), 0
    if s == 'S9':
        hi, lo = x.loc[x.index <= 11, 'h'].max(), x.loc[x.index <= 11, 'l'].min()
        for i in first(12, 44):
            n = nif.loc[(day, i)]
            if x.c[i] > hi and n.c > n.tw: return i, 1, P['m'] * x.atr[i], ('r', P['k']), 0
            if x.c[i] < lo and n.c < n.tw: return i, -1, P['m'] * x.atr[i], ('r', P['k']), 0
    if s == 'S10' and 56 in x.index:
        mv = x.c[56] / x.o[0] - 1; t = P['t'] / 100
        if mv > t and x.c[56] > x.vwap[56]: return 56, 1, P['m'] * x.atr[56], ('r', 0), 0
        if mv < -t and x.c[56] < x.vwap[56]: return 56, -1, P['m'] * x.atr[56], ('r', 0), 0

def trade(b, day, sig):
    """Entry at the next candle's open, then candle by candle: stop first, then target, cross exit at the next open, all out at the 15:10 open."""
    i, side, sd, tgt, cross = sig; x = b[b.day == day].set_index('slot'); later = [k for k in x.index if k > i]; e = later[0]; px = x.o[e]; stop = sd[1] if isinstance(sd, tuple) else px - side * sd; sd = side * (px - stop); T = tgt[1] if tgt[0] == 'px' else px + side * tgt[1] * sd if tgt[1] else None
    t = trend15(b, cross)[b.day == day] if cross else None; t = dict(zip(x.index, t)) if cross else None
    for k in [k for k in later if k < 71]:
        if side * (x.l[k] if side == 1 else x.h[k]) <= side * stop: return e, px, sd, k, (min if side == 1 else max)(x.o[k], stop), 'stop'
        if T is not None and side * (x.h[k] if side == 1 else x.l[k]) >= side * T: return e, px, sd, k, T, 'target'
        if cross and ((x.e9[k] < x.e20[k] or t[k] == -1) if side == 1 else (x.e9[k] > x.e20[k] or t[k] == 1)):
            n = [j for j in x.index if j > k][0]; return e, px, sd, n, x.o[n], 'cross'
    n = [j for j in x.index if j >= 71][0]; return e, px, sd, n, x.o[n], 'time'

why = {0: 'stop', 1: 'target', 2: 'cross', 3: 'time'}; total = good = 0; frozen = E.frozen_days(); keep = dict(np.load(E.BARS / 'NIFTY.npz')); la = lb = 0; tmp = E.STORE / 'cut'; (tmp / 'bars5').mkdir(parents=True, exist_ok=True); real = E.BARS
for st in E.STRATEGIES:
    t = pd.read_pickle(E.STORE / 'cand_base' / f'{st}.pkl'); specs = json.load(open(E.STORE / 'cand_base/specs.json'))[st]; t['sym'] = t.sym.astype(str); x = t[(t.day >= 20250401) & (t.day < 20251224)]; x = x[x.sym.isin(set(names[20250401]) & set(names[20251001]))]; ok = n = 0; bad = []
    for r in x.sample(min(N1, len(x)), random_state=5).itertuples():
        b = readings(bars(r.sym, r.day)); g = signal(st, specs[r.vid], b, r.sym, r.day); n += 1
        if g is None: bad.append((r.sym, r.day, r.vid, 'my rules see no signal')); continue
        e, px, sd, k, ex, wh = trade(b, r.day, g); same = g[1] == r.side and e == r.eslot and k == r.xslot and abs(px / r.entry - 1) < 2e-4 and abs(ex / r.exit - 1) < 4e-4 and abs(sd / r.sd - 1) < .03 and wh == why[r.reason]
        ok += same; bad += [] if same else [(r.sym, r.day, r.vid, f'mine: side {g[1]} in {e} at {px:.2f} stop {sd:.3f} out {k} at {ex:.2f} {wh} | engine: side {r.side} in {r.eslot} at {r.entry:.2f} stop {r.sd:.3f} out {r.xslot} at {r.exit:.2f} {why[r.reason]}')]
    c = m2 = 0
    for r in t.sample(min(N2, len(t)), random_state=9).itertuples():                                   # look-ahead: nothing after the signal candle exists
        z = dict(np.load(real / f'{r.sym}.npz')); m = np.flatnonzero((z['day'] == r.day) & (z['slot'] < r.eslot)); i = m[-1]
        if i < 250: continue                                                                             # too little history left for the engine to start
        m2 += 1; cut = {k: v[:i + 2].copy() for k, v in z.items() if k in ('day', 'slot', 'o', 'h', 'l', 'c', 'v')}
        for q in 'hlc': cut[q][-1] = cut['o'][-1]
        cut['v'][-1] = 0; np.savez(tmp / 'bars5' / f'{r.sym}.npz', **cut); np.savez(tmp / 'bars5/NIFTY.npz', **{k: v[(keep['day'] < r.day) | ((keep['day'] == r.day) & (keep['slot'] < r.eslot))] for k, v in keep.items() if k in ('day', 'slot', 'o', 'h', 'l', 'c', 'v')})
        E.BARS = tmp / 'bars5'; E._NIFTY = None; s = E.Stock(r.sym, frozen=frozen); g = E.STRATEGIES[st][0](s, specs[r.vid]); E.BARS = real; E._NIFTY = None; j = np.flatnonzero(np.asarray(g['i']) == i); c += len(j) == 1 and g['side'][j[0]] == r.side
    total += n; good += ok; la += c; lb += m2; print(f'{st:12} rebuilt from 1-minute candles: {ok}/{n} the same | signal unchanged without later candles: {c}/{m2}', flush=True); [print('    ', *q) for q in bad[:4]]
import shutil; shutil.rmtree(tmp); print(f'ALL: {good}/{total} rebuilt, {la}/{lb} without look-ahead')
