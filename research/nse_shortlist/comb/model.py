"""All readings combined by a model instead of a rule. Trained on the other weeks, then judged on the held-out weeks: does its ranking hold, and what would its best picks have earned?"""
import sys, time, warnings
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from engine import *
warnings.filterwarnings('ignore'); t0 = time.time()
use = clock('09:20', '14:15'); I = np.flatnonzero(use); d = day[I]; FOLD = np.r_[np.arange(56) // 7, 8 + np.arange(22) // 6]; fold = FOLD[d]; NF = fold.max() + 1            # 12 folds of 6-7 neighbouring sessions
base = np.c_[X[I], bar[I]]; med = np.nanmedian(base, 0); lo, hi = np.nanpercentile(base, [1, 99], 0); Q = np.clip(np.where(np.isfinite(base), base, med), lo, hi); mu, sd = Q.mean(0), Q.std(0) + 1e-9; Q = (Q - mu) / sd
flags = np.c_[D['TL'][I], D['TS'][I], D['on'][I]].astype(np.float32); lin = np.c_[Q, Q ** 2 - 1, flags]; tree = np.c_[base, flags].astype(np.float32); w = 1 / np.bincount(d, minlength=DAYS)[d]; w = w / w.mean()
def fit(side, plan):
    t = 'L' if side > 0 else 'S'; e, p = D['ent' + t][I], D['px' + t][I, plan]; y = side * (p / e - 1) * 100 - .067; yc = np.clip(y, -3, 3); out = {}
    for nm in ('straight-line model', 'tree model'):
        P = np.full(len(I), np.nan); cut = {}
        for f_ in range(NF):
            tr, te = fold != f_, fold == f_
            if nm[0] == 's': m = Ridge(alpha=3e4).fit(lin[tr], yc[tr], sample_weight=w[tr]); a, b = m.predict(lin[tr]), m.predict(lin[te])
            else: m = HistGradientBoostingRegressor(max_iter=120, learning_rate=.04, max_leaf_nodes=8, min_samples_leaf=1500, l2_regularization=50, max_features=.3, random_state=1).fit(tree[tr], yc[tr], sample_weight=w[tr]); a, b = m.predict(tree[tr]), m.predict(tree[te])
            P[te] = b
            for q in (90, 97, 99, 99.7): cut.setdefault(q, np.full(len(I), np.nan))[te] = np.percentile(a, q)
        out[nm] = (P, cut, y)
    return out
def judge(P, y):
    """link between predicted and actual result inside each held-out day"""
    r = np.array([np.corrcoef(np.argsort(np.argsort(P[d == k])), np.argsort(np.argsort(y[d == k])))[0, 1] for k in range(DAYS)]); return r
if __name__ == '__main__':
    for side, sn in ((1, 'BUY'), (-1, 'SHORT')):
        for plan, pn in ((1, 'stop 3 ATR, out 15:10'), (16, 'stop 3 ATR, out after 60 min')):
            for nm, (P, cut, y) in fit(side, plan).items():
                r = judge(P, y); s = f'{sn:5} {pn:29} {nm:20} link {r.mean():+.3f} (t {r.mean() / r.std(ddof=1) * np.sqrt(DAYS):+.1f}) | all moments {np.average(y, weights=w):+.2f}% a trade |'
                for q in (90, 97, 99, 99.7):
                    k = P >= cut[q]; m = np.zeros(len(day), bool); m[I[k]] = True; o, n, per = run(m, side, plan); s += f' top {100 - q:.1f}%: {o.mean():+.2f}%/day {n:3} trades {per:+.2f} (aut {o[:56].mean():+.2f}, mon {o[56:].mean():+.2f}) |'
                print(s, flush=True)
    print(f'{time.time() - t0:.0f}s')
