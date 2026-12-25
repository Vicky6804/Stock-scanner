"""Early-morning model on every liquid stock. Chosen on other weeks, traded on the week left out: 2 buys + 2 shorts a day, one account, all costs."""
import json, sys, time, warnings
from pathlib import Path
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
warnings.filterwarnings('ignore'); C = Path(__file__).resolve().parent; sys.path.insert(0, str(C)); from engine import money
t0 = time.time(); z = np.load(C / 'universe.npz'); nm = json.load(open(C / 'names_uni.json')); FN = nm['features']; X = z['X']; day = z['day'].astype(int); end = z['a'].astype(int) - 1; sym = z['sym'].astype(int); BLOCK = np.r_[np.arange(56) // 5, 12 + np.arange(22) // 5]; f = lambda k: X[:, FN.index(k)]
def ranks(I):
    """each reading as the stock's place among all stocks at that moment, -1 to 1"""
    out = np.zeros((len(I), X.shape[1]), np.float32); c = day[I] * 1000 + end[I]
    for u in np.unique(c):
        q = np.flatnonzero(c == u); x = X[I[q]]; o = np.argsort(np.argsort(np.where(np.isfinite(x), x, np.nanmedian(x, 0)), 0), 0); out[q] = 2 * o / max(len(q) - 1, 1) - 1
    return out
def predict(I, y, kind, split='weeks'):
    Q = ranks(I); d = day[I]; P = np.full(len(I), np.nan); folds = [(BLOCK[d] == b) for b in range(BLOCK.max() + 1)] if split == 'weeks' else [d < 56, d >= 56]
    for te in folds:
        tr = ~te
        if kind == 'line': m = Ridge(alpha=3000).fit(Q[tr], y[tr])
        else: m = HistGradientBoostingRegressor(max_iter=80, learning_rate=.05, max_leaf_nodes=6, min_samples_leaf=400, l2_regularization=30, max_features=.3, random_state=1).fit(Q[tr], y[tr])
        P[te] = m.predict(Q[te])
    return P
def link(P, y, d, e): c = d * 1000 + e; r = {}; [r.setdefault(u // 1000, []).append(np.corrcoef(np.argsort(np.argsort(P[c == u])), np.argsort(np.argsort(y[c == u])))[0, 1]) for u in np.unique(c)]; v = np.array([np.mean(r[k]) for k in sorted(r)]); return v
def book(I, P, plan, nl=2, ns=2, slip=.0004, risk=1., mask=None, pool=None):
    """best nl buys and ns shorts at the first moment of the day in I; equal risk, 5x split over the positions"""
    out = np.zeros(78); per = []; n = nl + ns; d = day[I]
    for k in range(78):
        q = np.flatnonzero((d == k) & (mask if mask is not None else True))
        if len(q) < 20: continue
        o = q[np.argsort(P[q])]
        for side, sel in ((1, o[::-1][:nl]), (-1, o[:ns])):
            t = 'L' if side > 0 else 'S'
            for i in I[sel]:
                e = z_ent[t][i] / (1 + side * .0004) * (1 + side * slip); x = z_px[t][i, plan]; x = x / (1 - side * .0004) * (1 - side * slip); dist = PL[plan] * atr[i]; K = int(min(risk / 100 * 1e5 / dist, 5e5 / n / e))
                if K < 1: continue
                p = money(K * e, K * x) if side > 0 else money(K * x, K * e); out[k] += p / 1000; per.append((side, p / (K * e) * 100, side * (x / e - 1) * 100, k))
    return out, np.array(per)
z_ent = {t: z['ent' + t] for t in 'LS'}; z_px = {t: z['px' + t] for t in 'LS'}; atr = z['atr']; PL = [3, 4, 6]
def line(d): se = d.std(ddof=1) / np.sqrt(len(d)); return f'{d.mean():+.2f}%/day ({d.mean() - 2 * se:+.2f} to {d.mean() + 2 * se:+.2f}) autumn {d[:56].mean():+.2f} month {d[56:].mean():+.2f} green {(d > 0).sum()}/{len(d)}'
if __name__ == '__main__':
    for tm in (5, 15, 30, 45, 60, 90, 120, 180, 240):
        I = np.flatnonzero(end == tm); d = day[I]
        for hz in ('r999',):
            y = z[hz][I].astype(float); mk = np.bincount(d, y, 78) / np.maximum(np.bincount(d, minlength=78), 1); yy = np.clip(y - mk[d], -4, 4)
            for kind in ('line', 'tree'):
                for split in ('weeks', 'periods'):
                    P = predict(I, yy, kind, split); v = link(P, y, d, end[I]); b, per = book(I, P, 2); lo, sh = per[per[:, 0] > 0], per[per[:, 0] < 0]
                    print(f"{9 + (tm + 15) // 60:02d}:{(tm + 15) % 60:02d} {kind:4} learned on other {split:8} link {v.mean():+.3f} (t {v.mean() / v.std(ddof=1) * np.sqrt(len(v)):+.1f}) | 2+2: {line(b)} | move before costs: buys {lo[:, 2].mean() + .08:+.2f}% shorts {sh[:, 2].mean() + .08:+.2f}%", flush=True)
    print(f'{time.time() - t0:.0f}s')
