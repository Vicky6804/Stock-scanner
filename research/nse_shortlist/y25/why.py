"""Explains the one real run: the same picks, split into what the market gave and what costs took. Nothing is chosen here."""
import inspect
import learn
from learn import *
from method import *
def ledger(S):
    """the trades the shared account takes (same rules as team.shared), with market move, slippage and charges in % of capital"""
    rows = []; cur = -1
    for z in S:
        d, t, sy = z[0], z[1], z[4]
        if d != cur: cur, op, seen, real = d, [], set(), 0.
        if len(seen) >= 4 or sy in seen or not z[9] > 0: continue
        real += sum(p for m, p, v in op if m <= t); op = [o for o in op if o[0] > t]
        if len(op) >= 4 or real <= -2000: continue
        e, x, s = z[6], z[7], z[5]; k = int(min(1000 / z[9], min(125000, 500000 - sum(v for *_, v in op)) / e))
        if k < 1: continue
        net = money(k * e, k * x) if s > 0 else money(k * x, k * e); move = s * k * (x - e); slip = k * (e + x) * .0004; op.append((z[8], net, k * e)); seen.add(sy); rows.append((d, s, (move + slip) / 1000, slip / 1000, (move - net) / 1000, net / 1000, net > 0))
    return np.array(rows)
def show(nm, L): print(f'{nm}: {len(L) / DAYS:.1f} trades a day, {L[:, 6].mean() * 100:.0f}% won | market gave {L[:, 2].sum() / DAYS:+.2f}% a day, slippage took {L[:, 3].sum() / DAYS:.2f}%, charges took {L[:, 4].sum() / DAYS:.2f}% -> {L[:, 5].sum() / DAYS:+.2f}% a day | buys {L[L[:, 1] > 0, 5].sum() / DAYS:+.2f}, shorts {L[L[:, 1] < 0, 5].sum() / DAYS:+.2f}', flush=True)
B, tm = pickle.load(open(C / 'real_rules.pkl', 'rb')); worlds = [World(tf) for tf in (5, 15, 3)]; parts = []
for f in range(NF): te = FOLD == f; _, pt = build(B[f], worlds, ~te); parts.append(merge([p[te[p[:, 0].astype(int)]] for p in pt]))
L1 = ledger(np.concatenate(parts)); show('rules', L1); np.save(C / 'ledger_rules.npy', L1); del worlds
src = inspect.getsource(learn.fair_model).replace("x, k = account(picks(m, te, P, cut, plan), None); d =", "SS.append(picks(m, te, P, cut, plan)); x, k = account(SS[-1], None); d ="); assert 'SS.append' in src; SS = []; ns = {**vars(learn), 'SS': SS}; exec(src, ns); h, n, link = ns['fair_model'](Moments(None)); L2 = ledger(np.concatenate(SS)); show('model', L2); np.save(C / 'ledger_model.npy', L2); print('same as the real run:', round(float(h.mean()), 3), round(float(np.load(C / 'real_model.npy').mean()), 3))
