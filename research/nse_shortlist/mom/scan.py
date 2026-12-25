"""Point-in-time replay of app/scanner.py's NSE momentum shortlist at the close of every 5-minute bar."""
from pathlib import Path
import numpy as np
OUT = Path(__file__).resolve().parent
LIMIT, CANDIDATES = 20, 120

def five(M):
    """[S, D, 375, 5] minutes -> 5-minute o, h, l, c, v arrays [S, D, 75]."""
    S, D = M.shape[:2]; B = M.reshape(S, D, 75, 5, 5)
    return B[:, :, :, 0, 0], B[..., 1].max(3), B[..., 2].min(3), B[:, :, :, 4, 3], B[..., 4].sum(3)

def ema(x, n):
    """Same recursion as app.indicators.ema along the last axis (seeded with the first n-bar average)."""
    out = np.full(x.shape, np.nan); a = 2 / (n + 1); cur = x[:, :n].mean(1); out[:, n - 1] = cur
    for i in range(n, x.shape[1]): cur = cur + a * (x[:, i] - cur); out[:, i] = cur
    return out

class Data:
    def __init__(self, path=OUT / 'cube.npz'):
        z = np.load(path); self.syms = z['syms']; self.days = z['days']; M = z['M'].astype(np.float64)
        self.N = M[-1]; self.M = M[:-1]; self.prev, self.adtv, self.ph, self.pl = (z[k][:-1] for k in ('prev', 'adtv', 'ph', 'pl')); self.nprev = z['prev'][-1]
        self.o, self.h, self.l, self.c, self.v = five(self.M)
        S, D = self.c.shape[:2]; self.S, self.D = S, D
        tp = self.M[..., 1:4].mean(3); cv = np.cumsum(self.M[..., 4], 2); val = np.cumsum(tp * self.M[..., 4], 2)
        self.cumv = cv[:, :, 4::5]; self.value = val[:, :, 4::5]                     # shares and rupees traded so far
        self.vwap = self.value / np.maximum(self.cumv, 1)
        flat = self.c.reshape(S, -1); self.e9, self.e20 = (ema(flat, n).reshape(S, D, 75) for n in (9, 20))
        self.chg = np.round((self.c / self.prev[:, :, None] - 1) * 100, 2)

def scan_day(X, d):
    """Returns dict of [S, 75] arrays for session d: rank (0 = top, 99 = not on the list) and the scanner's own fields."""
    lo = max(0, d - 20); cum = np.cumsum(X.v, 2)
    base = np.median(cum[:, lo:d], 1); slot = np.median(X.v[:, lo:d], 1)
    c, h, v, px = X.c[:, d], X.h[:, d], X.v[:, d], X.c[:, d]
    rvol = np.round(cum[:, d] / np.where(base > 0, base, np.nan), 2)
    ratio = np.round(v / np.where(slot > 0, slot, np.nan), 2)
    S = X.S; orh = h[:, :3].max(1)
    found = np.zeros((S, 75), bool); conf = found.copy(); level = np.full((S, 75), np.nan)
    for b in range(75):
        for i in range(b, max(-1, b - 3), -1):
            L = []
            if b >= 2 and i >= 3: L.append((c[:, i - 1] <= orh, orh))
            p0 = max(0, i - 6)
            if i - p0 >= 3: L.append((np.ones(S, bool), h[:, p0:i].max(1)))
            hit = np.zeros(S, bool); lv = np.full(S, -np.inf)
            for ok, lev in L:
                k = ok & (c[:, i] > lev) & (px[:, b] > lev); hit |= k; lv = np.where(k, np.maximum(lv, lev), lv)
            cf = hit & (np.nan_to_num(ratio[:, i]) >= 1.5)
            new = cf & ~conf[:, b]; level[new, b] = lv[new]
            weak = hit & ~found[:, b] & ~conf[:, b] & ~cf; level[weak, b] = lv[weak]
            found[:, b] |= hit; conf[:, b] |= cf
    vwap = X.vwap[:, d]; gap = (px / vwap - 1) * 100; up = X.e9[:, d] > X.e20[:, d]; above = px > vwap
    A = X.adtv[:, d][:, None]; chg = X.chg[:, d]
    liq = 20 * np.clip(np.log10(np.maximum(A, 1e-9) / 30), 0, 1)
    score = np.round(liq + 30 * np.clip((np.nan_to_num(rvol) - 1) / 2, 0, 1) + 15 * above + 15 * up + np.where(conf, 20, np.where(found, 8, 0)), 1)
    met = (rvol >= 1.5).astype(int) + above + up + conf
    base_ok = (px >= 50) & (px <= 10000) & (A >= 30) & (chg >= 0) & (chg <= 4)
    pace = X.value[:, d] / 1e7 / A
    rank = np.full((S, 75), 99, np.int16)
    for b in range(75):
        cand = np.flatnonzero(base_ok[:, b]); cand = cand[np.argsort(-pace[cand, b], kind='stable')][:CANDIDATES]
        ok = cand[(gap[cand, b] <= 1.5) & (met[cand, b] >= 2) & np.isfinite(rvol[cand, b])]
        order = sorted(ok, key=lambda s: (rvol[s, b] < 1.5, -score[s, b], -X.adtv[s, d], X.syms[s]))[:LIMIT]
        rank[order, b] = np.arange(len(order))
    return dict(rank=rank, rvol=rvol, slot_ratio=ratio, score=score, met=met, found=found, conf=conf, level=level, gap=gap, up=up, above=above)

if __name__ == '__main__':
    import json, sys, time, random
    from datetime import datetime, timedelta
    sys.path.insert(0, 'D:/Ross cameron')
    from app import scanner as sc
    t = time.time(); X = Data(); print(f'loaded {X.S} stocks x {X.D} sessions in {time.time() - t:.0f}s')
    test = [i for i, d in enumerate(X.days) if d >= 20261125]
    t = time.time(); R = {d: scan_day(X, d) for d in test}; print(f'replayed {len(test)} sessions x 75 scans in {time.time() - t:.1f}s')
    keys = list(R[test[0]]); np.savez(OUT / 'scan.npz', days=np.array(test), **{k: np.stack([R[d][k] for d in test]) for k in keys})
    # ---- 1. logic: the app's own functions on the same numbers, at random moments
    cfg = sc.NseMomentumConfig(); rng = random.Random(5); bad = 0; n = 0
    def bars(s, d, b):
        out = []
        for i in range(max(0, d - 26), d + 1):
            day = datetime.strptime(str(X.days[i]), '%Y%m%d').replace(tzinfo=sc.IST, hour=9, minute=15)
            for k in range(75 if i < d else b + 1):
                out.append(sc.Bar(day + timedelta(minutes=5 * k), *(float(a[s, i, k]) for a in (X.o, X.h, X.l, X.c, X.v))))
        return out
    t = time.time()
    for _ in range(12):
        d = rng.choice(test); b = rng.randrange(1, 74); day = datetime.strptime(str(X.days[d]), '%Y%m%d').replace(tzinfo=sc.IST, hour=9, minute=15); now = day + timedelta(minutes=5 * b + 5)
        px = X.c[:, d, b]; q = {}
        for s in range(X.S):
            if cfg.min_price <= px[s] <= cfg.max_price and X.adtv[s, d] >= 30 and 0 <= X.chg[s, d, b] <= 4:
                q[s] = dict(symbol=str(X.syms[s]), price=float(px[s]), change_pct=float(X.chg[s, d, b]), vwap=float(X.vwap[s, d, b]), turnover_cr=X.value[s, d, b] / 1e7,
                            volume=0, day_high=0, day_low=0, session_date=day.date())
        pick = sorted(q, key=lambda s: -q[s]['turnover_cr'] / X.adtv[s, d])[:cfg.intraday_candidates]
        rows = [r for r in (sc.evaluate_nse_candidate(q[s], float(X.adtv[s, d]), bars(s, d, b), now, cfg)[0] for s in pick) if r]
        real = [r['symbol'] for r in sc.rank_nse(rows, cfg)][:cfg.limit]
        mine = R[d]['rank'][:, b]; me = [str(X.syms[s]) for s in np.argsort(mine) if mine[s] < 99]
        n += len(real); bad += sum(a != z for a, z in zip(real, me)) + abs(len(real) - len(me))
    print(f'1. LOGIC: 12 random moments, {n} rows from the real scanner functions, {bad} differences ({time.time() - t:.0f}s)')
    # ---- 2. data: the list the dashboard shows tonight for the 24 Dec close
    live = json.load(open(OUT / 'live_scan_24dec.json'))['indian_stocks']; d = test[-1]; b = 74
    mine = R[d]['rank'][:, b]; me = [str(X.syms[s]) for s in np.argsort(mine) if mine[s] < 99]; real = [r['symbol'] for r in live]
    print(f'2. DATA: 24 Dec close: {len(set(me) & set(real))} of {len(real)} names match | only live: {sorted(set(real) - set(me))} | only replay: {sorted(set(me) - set(real))}')
    ix = {str(s): i for i, s in enumerate(X.syms)}
    dr = [(r['symbol'], r['tod_rvol'], float(R[d]['rvol'][ix[r['symbol']], b]), r['vwap'], round(float(X.vwap[ix[r['symbol']], d, b]), 2), r['avg_value_cr'], round(float(X.adtv[ix[r['symbol']], d]), 1)) for r in live]
    for x in dr[:8]: print('   %-11s RVOL live %5.2f replay %5.2f | VWAP live %8.2f replay %8.2f | avg value live %7.1f replay %7.1f' % x)
    print('   RVOL median abs gap %.2f, VWAP median abs gap %.3f%%' % (np.median([abs(x[1] - x[2]) for x in dr]), np.median([abs(x[3] / x[4] - 1) * 100 for x in dr])))
