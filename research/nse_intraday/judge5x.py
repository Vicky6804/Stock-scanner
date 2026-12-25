"""Fair result of the 10 strategies and of a team of them, as fixed in plan_5x.md.
usage: python judge5x.py [TAG] [SLIPPAGE]
Settings are chosen on the 12 months before each quarter and judged on that quarter only (2023 Q1 - 2025 Q4)."""
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import engine as E, wf

TAG = sys.argv[1] if len(sys.argv) > 1 else 'base'; SLIP = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0004

def per_day(tr, days, col='pnl'):
    s = pd.Series(0.0, index=pd.Index(days))
    return (s.add(tr.groupby('day')[col].sum(), fill_value=0.0) if len(tr) else s) / E.CAPITAL * 100

def stats(tr, days, z=1.96):
    p = per_day(tr, days); se = p.std(ddof=1) / np.sqrt(len(p)); eq = p.cumsum(); m = E.metrics(tr, days)
    raw = float((tr.side * (tr.exit - tr.entry) * tr.qty).sum()) / E.CAPITAL * 100 / len(p) if len(tr) else 0.0
    return dict(avg=p.mean(), low=p.mean() - z * se, high=p.mean() + z * se, before_costs=raw, trades=len(tr), a_day=len(tr) / len(p), pf=m['pf'], win=m['win_rate'] * 100 if len(tr) else np.nan,
                green=100 * (p > 0).mean(), fall=float((np.maximum.accumulate(np.r_[0, eq.values])[1:] - eq.values).max()), sd=p.std(ddof=1))

def one(st):
    t, specs = wf.load(TAG, st); t = wf.cross_filter(st, t, specs, pd.read_pickle(E.STORE / f'dayinfo_{TAG}.pkl'), wf.nifty_ret1015()); t['sym'] = t.sym.astype(str); days = wf.test_days(); a, b = int(days[0]), int(days[-1]) + 1; out = {}
    for account in E.ACCOUNTS:
        acc = wf.accepted(t, SLIP, account); test, fr, chosen = wf.walk_forward(acc, specs); rows = []
        for v in range(len(specs)):
            x = acc.get(v); x = wf.between(x, a, b) if x is not None else t.iloc[:0].assign(pnl=[], qty=[])
            rows.append(dict(strategy=st, vid=v, params=str(specs[v]), account=account, avg=per_day(x, days).mean(), trades=len(x)))
        picks = {f: v for f, v in chosen}; cand = []
        for f in wf.folds():
            if f['name'] in picks: cand.append(wf.between(t[t.vid == picks[f['name']]], *f['test']).assign(fold=f['name'], strategy=st))
        out[account] = dict(test=test.assign(strategy=st) if len(test) else test, folds=fr.assign(strategy=st), variants=pd.DataFrame(rows), cand=pd.concat(cand, ignore_index=True) if cand else pd.DataFrame())
    return st, out

def team(res, account, top=5):
    """Each quarter: the strategies that made money in the year before it, at most `top`, in one shared account."""
    a = E.ACCOUNTS[account]; parts, who = [], {}
    folds = pd.concat([r[account]['folds'] for r in res.values()], ignore_index=True)
    for f in wf.folds():
        x = folds[(folds.fold == f['name']) & folds.vid.notna()]; x = x[x.train_net > 0].sort_values('train_net', ascending=False).head(top); who[f['name']] = [s.split('_')[0] for s in x.strategy]
        c = [res[s][account]['cand'] for s in x.strategy]; c = [k[k.fold == f['name']] for k in c if len(k)]
        if c: parts.append(E.portfolio(E.price_trades(pd.concat(c, ignore_index=True), slip=SLIP, **a['price']), **a['port']))
    return (pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=['day', 'pnl'])), who

if __name__ == '__main__':
    with ProcessPoolExecutor(5) as ex: res = dict(ex.map(one, E.STRATEGIES))
    days = wf.test_days(); print(f'{TAG}, slippage {SLIP:.2%} a side, {len(days)} trading days, {days[0]} to {days[-1]}. All numbers are % of capital per trading day.'); keep = {}
    for account in E.ACCOUNTS:
        rows = []
        for st, r in res.items():
            te = r[account]['test']; fr = r[account]['folds']; s = stats(te, days, z=2.81); best = r[account]['variants'].sort_values('avg').iloc[-1]
            rows.append(dict(strategy=st, **s, quarters=f"{int((fr.test_net > 0).sum())}/12", hindsight_best=best.avg))
        T, who = team(res, account); s = stats(T, days); q = [per_day(wf.between(T, *f['test']), days[(days >= f['test'][0]) & (days < f['test'][1])]).mean() for f in wf.folds()]
        rows.append(dict(strategy='TEAM', **s, quarters=f'{sum(x > 0 for x in q)}/12', hindsight_best=np.nan)); tab = pd.DataFrame(rows); keep[account] = dict(table=tab, team=T, who=who, quarters=q)
        print(f'\n=== account {account} (range is 99.5% for single strategies, 95% for the team)'); print(tab.round(3).to_string(index=False)); print('team members by quarter:', who); print('team by quarter:', [round(x, 2) for x in q])
    pd.concat([r[a]['variants'] for r in res.values() for a in E.ACCOUNTS]).to_csv(E.STORE / f'variants_{TAG}_{SLIP}.csv', index=False)
    pd.to_pickle(dict(res=res, keep=keep), E.STORE / f'judge_{TAG}_{SLIP}.pkl')
