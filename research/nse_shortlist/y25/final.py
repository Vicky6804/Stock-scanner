"""The last search on the real days: two methods fixed in final_method.txt, one fair score each. 'null:N' or 'plant:N:edge' runs the same thing on made-up worlds."""
import sys, time, pickle
from method import *
def rules(worlds, label):
    t = time.time(); B = pools(worlds, scores=('steady',))['steady']; h, n = fair(B, worlds, 'greedy'); tm, pt = build(B[NF], worlds, np.ones(DAYS, bool)); d, k = play(pt) if pt else (np.zeros(DAYS), 0); print(f'{label} RULES fair {line(h)}, {n / DAYS:.1f} trades a day | {quarters(h)} | hindsight {line(d)} | {time.time() - t:.0f}s', flush=True); return h, n, B, tm, d
if __name__ == '__main__':
    for job in sys.argv[1:]:
        p = job.split(':'); real = p[0] == 'real'; flip = None if real else np.random.default_rng(int(p[1])).random(DAYS) < .5; worlds = [World(tf, flip) for tf in (5, 15, 3)]
        if p[0] == 'plant': _, (d, n) = plant(worlds, int(p[1]) + 100, float(p[2]), tf=int(p[1]) % 3); print(f'{job}: the hidden five on {(5, 15, 3)[int(p[1]) % 3]}-minute candles alone: {line(d)}, {n / DAYS:.1f} trades a day', flush=True)
        h, n, B, tm, d = rules(worlds, job)
        if real:
            np.save(C / 'real_rules.npy', h); pickle.dump((B, tm), open(C / 'real_rules.pkl', 'wb')); z = h.std(ddof=1) / DAYS ** .5; print(f'  bar for two looks: average minus 2.3 standard errors = {h.mean() - 2.3 * z:+.2f}'); print('  by month:', {int(FOLDS[f]): round(float(h[FOLD == f].mean()), 2) for f in range(NF)}); print(f'  {sum(len(w.pairs) * len(EXITS) * len(WIN) * 2 * len(w.groups) for w in worlds):,} rules looked at; the team picked on all days (hindsight only):')
            for j in tm: v, wi, rule = B[NF][j]; a, k = play([worlds[wi].signals(rule)]); print(f'    {T0.describe(worlds[wi], rule)} alone {a.mean():+.2f}, {k} trades | {quarters(a)}')
