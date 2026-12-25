"""Second method: learn from every shortlist moment what a buy or a short earned, then trade only the best-looking 3 to 4 a day. Whole months left out."""
import sys, time
from last import *
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from engine import money
from numba import njit
NAMES = json.load(open(C / 'names.json')); FN = NAMES['features']; SKIP = {'nifty', 'nifty_tw', 'nifty30', 'rs'}                    # the index is not on disk for 2025
class Moments:
    def __init__(s, flip=None, step=1):
        z = np.load(C / 'all_5.npz'); s.day, s.sym, s.a = (z[k].astype(np.int64) for k in ('day', 'sym', 'a')); end = s.a - 1; I = np.flatnonzero((end >= 15) & (end <= 300)); s.I = I; s.day, s.sym, s.a = s.day[I], s.sym[I], s.a[I]; s.atr = z['atr'][I]
        X = z['X'][I]; keep = [i for i, f in enumerate(FN) if f not in SKIP]; X = np.c_[X[:, keep], z['bar'][I]]; flags = np.c_[z['TL'][I], z['TS'][I], z['on'][I]].astype(np.float32); s.tree = np.c_[X, flags].astype(np.float32)
        med = np.nanmedian(X, 0); lo, hi = np.nanpercentile(X, [1, 99], 0); Q = np.clip(np.where(np.isfinite(X), X, med), lo, hi); Q = (Q - Q.mean(0)) / (Q.std(0) + 1e-9); s.lin = np.c_[Q, Q ** 2 - 1, flags].astype(np.float32)
        s.out = {1: [z['entL'][I].copy(), z['pxL'][I].copy(), z['xmL'][I].copy()], -1: [z['entS'][I].copy(), z['pxS'][I].copy(), z['xmS'][I].copy()]}; s.mirror = np.zeros(len(I), bool)
        if flip is not None:
            q = s.mirror = flip[s.day]
            for k in range(3): u, v = s.out[1][k], s.out[-1][k]; u2 = u.copy(); u[q] = v[q]; v[q] = u2[q]
@njit(cache=True)
def worth(e, x, real, dist):
    """what one trade did to the account, % of capital, with the platform's position size and charges"""
    o = np.zeros(len(e))
    for i in range(len(e)):
        if not dist[i] > 0: continue
        k = int(min(1000. / dist[i], 125000. / e[i])); o[i] = (money(k * e[i], k * x[i]) if real[i] > 0 else money(k * x[i], k * e[i])) / 1000 if k > 0 else 0.
    return o
def guess(m, plan, tr, te_list, y, w):
    """average of a straight-line model and a tree model, trained on tr"""
    A = Ridge(alpha=1e5).fit(m.lin[tr], y[tr], sample_weight=w[tr]); B = HistGradientBoostingRegressor(max_iter=100, learning_rate=.07, max_leaf_nodes=8, min_samples_leaf=2000, l2_regularization=100, max_features=.3, random_state=1).fit(m.tree[tr], y[tr], sample_weight=w[tr])
    return [.5 * A.predict(m.lin[te]) + .5 * B.predict(m.tree[te]) for te in te_list]
def picks(m, idx, P, cut, plan):
    """signals for the shared account: every moment whose better side is expected to earn more than `cut`; best-looking first"""
    side = np.where(P[1] >= P[-1], 1, -1); best = np.maximum(P[1], P[-1]); q = np.flatnonzero(best > cut); i = idx[q]; sd = side[q]; e = np.where(sd > 0, m.out[1][0][i], m.out[-1][0][i]); x = np.where(sd > 0, m.out[1][1][i, plan], m.out[-1][1][i, plan]); xm = np.where(sd > 0, m.out[1][2][i, plan], m.out[-1][2][i, plan])
    S = np.c_[m.day[i], m.a[i], np.zeros(len(i)), -best[q], m.sym[i], np.where(m.mirror[i], -sd, sd), e, x, xm, PLANS[plan, 0] * m.atr[i]]; return S[np.lexsort((S[:, 3], S[:, 1], S[:, 0]))]
def account(S, days): out = np.zeros(DAYS); n = shared(S, out, 4, 4) if len(S) else 0; return out, n
def fair_model(m, plan=1, want=3.5, verbose=False):
    w = 1 / np.bincount(m.day, minlength=DAYS)[m.day]; w = w / w.mean(); Y = {sd: np.clip(worth(m.out[sd][0], m.out[sd][1][:, plan].astype(float), np.where(m.mirror, -sd, sd).astype(np.int64), PLANS[plan, 0] * m.atr), -1.5, 3) for sd in (1, -1)}; f = FOLD[m.day]; h = np.zeros(DAYS); n = 0; link = []
    half = (m.a // 5 + m.sym + m.day) % 2 == 0                                              # neighbouring candles are nearly copies: learn from every other one
    for o in range(NF):
        tr, te = np.flatnonzero(f != o), np.flatnonzero(f == o); P = {}; inner = {}
        for sd in (1, -1): P[sd], inner[sd] = guess(m, plan, tr[half[tr]], [te, tr], Y[sd], w)
        best = np.maximum(inner[1], inner[-1]); nd = len(np.unique(m.day[tr])); lo, hi = 90., 99.99                                          # the bar is set on the other months so that about `want` trades a day pass it
        for _ in range(12):
            mid = (lo + hi) / 2; cut = np.percentile(best, mid); k = account(picks(m, tr, inner, cut, plan), None)[1] / nd; lo, hi = (mid, hi) if k > want else (lo, mid)
        x, k = account(picks(m, te, P, cut, plan), None); d = FOLD == o; h[d] = x[d]; n += k; link.append(np.corrcoef(np.r_[P[1], P[-1]], np.r_[Y[1][te], Y[-1][te]])[0, 1])
        if verbose: print(f'   {FOLDS[o]}: {x[d].mean():+.2f}, link {link[-1]:+.3f}, {k / d.sum():.1f} trades a day', flush=True)
    return h, n, np.array(link)
def plant_model(m, seed, add):
    """hidden effect: moments with two random readings both high (or low) end `add` % better on one side"""
    rng = np.random.default_rng(seed); q = np.zeros(len(m.day), bool); done = 0; real = {sd: np.where(m.mirror, -sd, sd) for sd in (1, -1)}; tot = 0
    while done < 5:
        a, b = rng.choice(38, 2, replace=False); A, B = (np.argsort(np.argsort(m.tree[:, c])) / len(m.day) for c in (a, b)); k = (A > .9 if rng.random() < .5 else A < .1) & (B > .8 if rng.random() < .5 else B < .2); sd = 1 if rng.random() < .5 else -1
        if not .004 < k.mean() < .03: continue
        m.out[sd][1][k] *= (1 + real[sd][k][:, None] * add / 100); tot += k.mean(); done += 1
    return tot
if __name__ == '__main__':
    for job in sys.argv[1:]:
        kind, seed = job.split(':')[0], int(job.split(':')[1]); t = time.time(); m = Moments(np.random.default_rng(seed).random(DAYS) < .5); txt = ''
        if kind == 'plant': tot = plant_model(m, seed + 100, float(job.split(':')[2])); txt = f' | effect of {job.split(":")[2]}% on {tot * 100:.1f}% of moments'
        h, n, link = fair_model(m, verbose='v' in job.split(':')); print(f'{job:14} model FAIR {line(h)}, {n / DAYS:.1f} trades a day, link {link.mean():+.3f} (t {link.mean() / link.std(ddof=1) * NF ** .5:+.1f}){txt} | {time.time() - t:.0f}s', flush=True)
