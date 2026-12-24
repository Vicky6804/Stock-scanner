"""Stage 3 (full research period, every variant, in-sample diagnostics) and
Stage 4 (walk-forward, judged only on joined test quarters)."""
import json, sys, datetime
import numpy as np, pandas as pd
import engine as E, wf

TAG = sys.argv[1] if len(sys.argv) > 1 else 'base'
SLIP = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0004
dayinfo = pd.read_pickle(E.STORE / f'dayinfo_{TAG}.pkl')
nret = wf.nifty_ret1015()
all_days = wf.trading_days(); tdays = wf.test_days()
s3, s4, folds_all, out = [], [], [], {}
log = open(E.STORE / 'log.md', 'a', encoding='utf-8')
log.write(f'\n## {datetime.datetime.now():%Y-%m-%d %H:%M} stage34 tag={TAG} slip={SLIP}\n')
for st in E.STRATEGIES:
    t, specs = wf.load(TAG, st)
    t = wf.cross_filter(st, t, specs, dayinfo, nret)
    acc = wf.accepted(t, slip=SLIP)
    # Stage 3: every variant on the whole research period (in-sample, diagnostic only)
    rows = []
    for v in range(len(specs)):
        m = E.metrics(acc.get(v, t.iloc[:0].assign(pnl=[], qty=[])), all_days)
        rows.append(dict(vid=v, **m))
        log.write(f'- {st} v{v} {json.dumps(specs[v])}: trades {m["trades"]}, net {m["net"]:.0f}, PF {m["pf"]:.2f}, DD {m["maxdd"]*100:.1f}%\n')
    r = pd.DataFrame(rows)
    s3.append(dict(strategy=st, variants=len(specs), prof_variants=int((r.net > 0).sum()),
                   median_pf=r.pf.median(), best_pf=r.pf.max(), median_trades=int(r.trades.median()),
                   best_net=r.net.max(), worst_net=r.net.min()))
    # Stage 4: walk-forward
    test, fr, chosen = wf.walk_forward(acc, specs)
    m = E.metrics(test, tdays)
    fr['strategy'] = st; folds_all.append(fr)
    prof_q = (fr.test_net > 0).mean() * 100
    s4.append(dict(strategy=st, trades=m['trades'], net=m['net'], pf=m['pf'], win_rate=m['win_rate'] * 100 if m['trades'] else np.nan,
                   exp_rs=m['exp_rs'], maxdd_pct=m['maxdd'] * 100, sharpe=m['sharpe'], prof_quarters_pct=prof_q,
                   distinct_settings=len({v for _, v in chosen})))
    log.write(f'- WF {st}: {json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items()})}; profitable quarters {prof_q:.0f}%\n')
    out[st] = dict(test=test, folds=fr, chosen=chosen, specs=specs)
pd.to_pickle(out, E.STORE / f'wf_{TAG}_{SLIP}.pkl')
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
print('STAGE 3 (research period 2022-01-03..2025-12-23, all variants, in-sample)')
print(pd.DataFrame(s3).round(2).to_string(index=False))
print('\nSTAGE 4 (walk-forward, joined test quarters 2023Q1..2025Q4)')
print(pd.DataFrame(s4).round(2).to_string(index=False))
f = pd.concat(folds_all)
f.to_pickle(E.STORE / f'folds_{TAG}_{SLIP}.pkl')
log.close()
