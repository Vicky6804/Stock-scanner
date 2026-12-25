"""Walk-forward (Stage 4) and shared helpers for Stages 3 and 5.

Folds: tune on 12 months, test on the next 3, roll 3 months. Test quarters 2023Q1..2025Q4.
Selection: train net P&L after costs, smoothed over the variant and its grid neighbours
(stable region, not the single best point); variants with < 30 train trades are not eligible.
"""
import json
import numpy as np, pandas as pd
import engine as E

def trading_days(start=20220103, end=E.RESEARCH_END):
    z = np.load(E.BARS / 'NIFTY.npz')
    d = np.unique(z['day'])
    return d[(d >= start) & (d < end)]

def nifty_ret1015():
    z = np.load(E.BARS / 'NIFTY.npz')
    df = pd.DataFrame(dict(day=z['day'], slot=z['slot'], c=z['c']))
    last = df.groupby('day').c.last().shift(1)
    c11 = df[df.slot == 11].set_index('day').c
    return (c11 / last - 1).rename('nret')

def folds():
    out = []
    for q in pd.period_range('2023Q1', '2025Q4', freq='Q'):
        ts, te = q.start_time, q.end_time
        tr0 = (ts - pd.DateOffset(months=12))
        f = lambda x: int(x.strftime('%Y%m%d'))
        out.append(dict(name=str(q), train=(f(tr0), f(ts)), test=(f(ts), min(f(te + pd.Timedelta(days=1)), E.RESEARCH_END))))
    return out

def load(tag, st):
    t = pd.read_pickle(E.STORE / f'cand_{tag}' / f'{st}.pkl')
    specs = json.load(open(E.STORE / f'cand_{tag}' / 'specs.json'))[st]
    return t, specs

def cross_filter(st, t, specs, dayinfo, nret=None):
    """Cross-sectional rules applied per variant, using only same-time information."""
    if st == 'S1_ORB':
        keep = []
        for N, col in ((5, 'rv0'), (15, 'rv2')):
            d = dayinfo[dayinfo[col] >= 1.5].sort_values(['day', col], ascending=[True, False])
            top = d.groupby('day').head(10)[['day', 'sym']].assign(N=N)
            vids = [v for v, P in enumerate(specs) if P['N'] == N]
            keep.append(t[t.vid.isin(vids)].merge(top[['day', 'sym']], on=['day', 'sym']))
        return pd.concat(keep, ignore_index=True)
    if st == 'S9_RS':
        d = dayinfo.merge(nret, left_on='day', right_index=True)
        d['rs'] = d.ret1015 - d.nret
        out = []
        for v, P in enumerate(specs):
            n = P['n']
            strong = d[d.rs > 0].sort_values(['day', 'rs'], ascending=[True, False]).groupby('day').head(n)[['day', 'sym']]
            weak = d[d.rs < 0].sort_values(['day', 'rs']).groupby('day').head(n)[['day', 'sym']]
            tv = t[t.vid == v]
            out.append(pd.concat([tv[tv.side > 0].merge(strong, on=['day', 'sym']), tv[tv.side < 0].merge(weak, on=['day', 'sym'])]))
        return pd.concat(out, ignore_index=True)
    return t

def accepted(t, slip=0.0004, account='brief'):
    """Price every candidate, then run the shared-capital portfolio per variant (days are independent)."""
    res, a = {}, E.ACCOUNTS[account]
    for v, g in t.groupby('vid'):
        res[v] = E.portfolio(E.price_trades(g.reset_index(drop=True), slip=slip, **a['price']), **a['port'])
    return res

def neighbours(specs):
    keys = list(specs[0])
    levels = {k: list(dict.fromkeys(json.dumps(P[k]) for P in specs)) for k in keys}   # grid order as listed
    pos = [{k: levels[k].index(json.dumps(P[k])) for k in keys} for P in specs]
    nb = []
    for a in range(len(specs)):
        nb.append([b for b in range(len(specs)) if sum(abs(pos[a][k] - pos[b][k]) for k in keys) <= 1])
    return nb

def between(df, a, b):
    return df[(df.day >= a) & (df.day < b)]

def walk_forward(acc, specs, min_trades=30):
    nb = neighbours(specs)
    chosen, test_parts, fold_rows = [], [], []
    for f in folds():
        a, b = f['train']
        score = {}
        for v in range(len(specs)):
            tr = between(acc.get(v, pd.DataFrame(columns=['day', 'pnl'])), a, b)
            score[v] = tr.pnl.sum() if len(tr) >= min_trades else np.nan
        sm = {v: np.nanmean([score[u] for u in nb[v]]) if np.isfinite(score[v]) else -np.inf for v in score}
        best = max(sm, key=lambda v: (sm[v], score[v] if np.isfinite(score[v]) else -np.inf))
        if not np.isfinite(sm[best]):
            fold_rows.append(dict(fold=f['name'], vid=None, test_net=0.0, test_trades=0)); continue
        te = between(acc.get(best, pd.DataFrame(columns=['day', 'pnl'])), *f['test']).copy()
        te['fold'] = f['name']
        test_parts.append(te); chosen.append((f['name'], best))
        fold_rows.append(dict(fold=f['name'], vid=best, params=specs[best], train_net=score[best],
                              test_net=float(te.pnl.sum()), test_trades=len(te)))
    test = pd.concat(test_parts, ignore_index=True) if test_parts else pd.DataFrame()
    return test, pd.DataFrame(fold_rows), chosen

def test_days():
    f = folds()
    return trading_days(f[0]['test'][0], f[-1]['test'][1])
