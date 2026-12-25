"""Rule search with whole months left out. Several ways to score and combine rules can be compared, on scrambled worlds only."""
import sys, time, pickle, itertools
from last import *
SCORES = ('steady', 'plain'); TEAMS = ('greedy', 'top'); MQ = np.zeros((5, NF)); 
for f in range(NF): MQ[QUART[FOLD == f][0], f] = 1
WM = np.zeros((NW, NF)); WM[np.arange(NW), WF] = 1; NWF = WM.sum(0); DM = np.bincount(FOLD, minlength=NF).astype(float)
def pools(worlds, keep=6, scores=SCORES):
    """best[score][fold] = candidate rules chosen without that month (last fold = nothing left out)"""
    acc = {}
    for wi, s in enumerate(worlds):
        for g, (side, k, m) in enumerate(s.groups):
            for mem in ('now', 'hour'):
                for w in WIN:
                    rows = np.flatnonzero(m & s.win[w] & (s.on if mem == 'now' else True))
                    if len(rows) < MIN: continue
                    e, x, xm = s.out[side]; W, nt = weekly(rows, s.bits, s.fb, s.day, s.sym, s.a, e, x, xm, s.atr, PLANS[:, 0], np.array(EXITS), side, s.mirror, WEEK, NW, s.ns); q = np.flatnonzero((nt >= MIN).any(1))
                    if not len(q): continue
                    ok = nt[q] >= MIN; R = W[q].astype(float); V = [R, R.mean(1, keepdims=True)]; stat = []
                    for Z in V: r = Z / WD; stat.append((r @ WM, (r ** 2) @ WM, Z @ WM))
                    for f in range(NF + 1):
                        u = np.ones(NF); u[f:f + 1] = 0 if f < NF else 1; n = NWF @ u; T, G, P5 = [], [], []
                        for A, B, D in stat:
                            mu = A @ u / n; sd = np.sqrt(np.maximum(B @ u / n - mu ** 2, 0) * n / (n - 1)); T.append(mu / (sd / np.sqrt(n) + .03)); G.append(mu > 0); P5.append(((D * u) @ MQ.T > 0).sum(2))
                        base = .5 * T[0] + .5 * T[1]; good = ok & G[0] & G[1]
                        for nm in scores:
                            sc = np.where(good & ((P5[0] >= 4) & (P5[1] >= 4) if nm == 'steady' else True), base, -9)
                            for j in np.argsort(-sc, axis=None)[:keep * 3]:
                                r, p = divmod(int(j), len(EXITS)); v = float(sc[r, p])
                                if v > 0: acc.setdefault((nm, f, wi, g), []).append((v, (g, mem, w, int(q[r]), EXITS[p])))
    best = {nm: {f: [] for f in range(NF + 1)} for nm in scores}
    for (nm, f, wi, g), L in acc.items():
        seen, n = set(), 0
        for v, rule in sorted(L, key=lambda z: -z[0]):
            if rule[3] in seen: continue
            seen.add(rule[3]); best[nm][f].append((v, wi, rule)); n += 1
            if n == keep: break
    return best
def build(cands, worlds, use, how='greedy', size=6, least=5):
    if how == 'top':
        parts, team, seen = [], [], set()
        for j in sorted(range(len(cands)), key=lambda j: -cands[j][0]):
            v, wi, rule = cands[j]
            if rule[0] in seen: continue
            seen.add(rule[0]); team.append(j); parts.append(worlds[wi].signals(rule))
            if len(team) == size: break
        return team, parts
    sig = [worlds[wi].signals(rule) for _, wi, rule in cands]; goal = lambda d: d[use].mean() / (d[use].std(ddof=1) / np.sqrt(use.sum()) + .05); team, parts, now = [], [], -9
    while len(team) < size:
        best = max(((goal(play(parts + [sig[j]])[0]), j) for j in range(len(cands)) if j not in team and not any(cands[i][2][0] == cands[j][2][0] and cands[i][1] == cands[j][1] for i in team)), default=(-9, -1))
        if best[1] < 0 or best[0] <= now and len(team) >= least: break
        now = best[0]; team.append(best[1]); parts.append(sig[best[1]])
    return team, parts
def fair(best, worlds, how):
    h = np.zeros(DAYS); n = 0
    for f in range(NF):
        te = FOLD == f; _, pt = build(best[f], worlds, ~te, how)
        if pt: x, k = play([p[te[p[:, 0].astype(int)]] for p in pt]); h[te] = x[te]; n += k
    return h, n
def plant(worlds, seed, add, tf=0):
    """five hidden strategies: every trade of these rules ends `add` % better, whatever exit is used"""
    rng = np.random.default_rng(seed); s = worlds[tf]; hidden = []
    while len(hidden) < 5:
        g, r = int(rng.integers(len(s.groups))), int(rng.integers(len(s.pairs))); rule = (g, 'hour', '09:30-14:15', r, 1)
        if len(s.pairs[r]) != 2 or g in [h[0] for h in hidden]: continue
        if 200 <= len(s.rows(*rule[:4])) <= 540: hidden.append(rule)
    for g, mem, w, r, p in hidden: side, k, m = s.groups[g]; q = m & s.win[w] & ((s.bits & s.fb[r]) == s.fb[r]); e, x, xm = s.out[side]; real = np.where(s.mirror[q], -side, side); x[q] *= (1 + real[:, None] * add / 100)
    return hidden, play([s.signals(rule) for rule in hidden])
if __name__ == '__main__':
    for job in sys.argv[1:]:
        kind, seed = job.split(':')[0], int(job.split(':')[1]); t = time.time(); flip = np.random.default_rng(seed).random(DAYS) < .5; worlds = [World(5, flip)]; txt = ''
        if kind == 'plant': _, (d, n) = plant(worlds, seed + 100, float(job.split(':')[2])); txt = f' | the hidden five alone {line(d)}, {n / DAYS:.1f} trades a day'
        B = pools(worlds); a = time.time() - t; out = []
        for nm in SCORES:
            for how in TEAMS: h, n = fair(B[nm], worlds, how); out.append(f'{nm}+{how} {h.mean():+.2f} ({n / DAYS:.1f})')
        tm, pt = build(B['steady'][NF], worlds, np.ones(DAYS, bool)); hind = play(pt)[0] if pt else np.zeros(DAYS); print(f'{job:14} FAIR: ' + ', '.join(out) + f' | hindsight {hind.mean():+.2f}{txt} | {a:.0f}s + {time.time() - t - a:.0f}s', flush=True)
