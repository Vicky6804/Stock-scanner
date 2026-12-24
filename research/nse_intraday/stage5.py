"""Stage 5 tooling: robustness attacks on the walk-forward (joined test quarter) results.

  python stage5.py specs           -> perturbed (+/-20%) specs for the settings the walk-forward chose
  python stage5.py random [RUNS]   -> random-entry runs (same entry times, stops and exits)
  python stage5.py report          -> all attacks + pass marks table
"""
import json, sys
import numpy as np, pandas as pd
from scipy import stats
import engine as E, wf

BASE = pd.read_pickle(E.STORE / 'wf_base_0.0004.pkl')
PERTURB = {   # numeric settings moved by +/-20%; discrete or categorical ones are held
    'S1_ORB': ['k', 'm'], 'S2_VWAP_PB': ['a', 'k', 'm'], 'S3_MTF': ['f', 'a', 'm'], 'S4_SQUEEZE': ['kc', 'vm', 'k'],
    'S5_VWAP_MR': ['a', 'r', 'm'], 'S6_GAP_CONT': ['g', 'rv', 'k'], 'S7_GAP_FADE': ['g', 'rv', 'm'],
    'S8_PDHL': ['vm', 'k', 'm'], 'S9_RS': ['n', 'k', 'm'], 'S10_LATE': ['t', 'm']}

def perturbed(st, P, f):
    Q = dict(P)
    for k in PERTURB[st]:
        if isinstance(Q[k], str): continue
        Q[k] = int(round(Q[k] * f)) if k == 'n' else Q[k] * f
    return Q

def cmd_specs():
    for tag, f in (('pm08', 0.8), ('pm12', 1.2)):
        specs, mapping = [], {}
        for st, r in BASE.items():
            for fold, vid in r['chosen']:
                Q = perturbed(st, r['specs'][vid], f)
                key = json.dumps([st, Q], sort_keys=True)
                if key not in mapping:
                    mapping[key] = len([s for s in specs if s[0] == st]); specs.append([st, Q])
                mapping[f'{st}|{fold}'] = mapping[key]
        json.dump(specs, open(E.STORE / f'specs_{tag}.json', 'w'))
        json.dump(mapping, open(E.STORE / f'map_{tag}.json', 'w'))
        print(tag, len(specs), 'perturbed variants')

def stitched(tag, st, slip=0.0004, vid_for=None):
    """Re-run the walk-forward's per-quarter choice on another candidate set."""
    t, specs = wf.load(tag, st)
    t = wf.cross_filter(st, t, specs, pd.read_pickle(E.STORE / f'dayinfo_{tag}.pkl'), wf.nifty_ret1015())
    parts = []
    fmap = {f['name']: f for f in wf.folds()}
    for fold, vid in BASE[st]['chosen']:
        v = vid if vid_for is None else vid_for(st, fold)
        g = wf.between(t[t.vid == v], *fmap[fold]['test'])
        if len(g): parts.append(E.portfolio(E.price_trades(g.reset_index(drop=True), slip=slip)))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=['day', 'pnl', 'sym'])

# ---------------------------------------------------------------- random entries
def cmd_random(runs=200, seed=7):
    rng = np.random.default_rng(seed)
    dayinfo = pd.read_pickle(E.STORE / 'dayinfo_base.pkl')
    have = {p.stem for p in E.BARS.glob('*.npz')}
    elig = {d: g.sym.values[np.isin(g.sym.values, list(have))] for d, g in dayinfo.groupby('day')}
    req = []
    for st, r in BASE.items():
        te = r['test']
        if len(te) == 0 or te.pnl.sum() <= 0: continue          # already fails; no need to test
        specs = r['specs']
        fold_vid = dict(r['chosen'])
        for run in range(runs):
            for j, row in enumerate(te.itertuples()):
                P = specs[fold_vid[row.fold]]
                pool = elig.get(row.day)
                if pool is None or len(pool) == 0: continue
                req.append((st, run, j, row.day, row.eslot, int(rng.choice([-1, 1])), pool[rng.integers(len(pool))],
                            json.dumps(P)))
    rq = pd.DataFrame(req, columns=['st', 'run', 'j', 'day', 'eslot', 'side', 'sym', 'P'])
    print('random requests', len(rq), flush=True)
    frozen = E.frozen_days(); out = []
    for n, (sym, g) in enumerate(rq.groupby('sym'), 1):
        s = E.Stock(sym, frozen=frozen)
        if not s.ok: continue
        key = s.days[s.di].astype(np.int64) * 100 + s.slot
        k = g.day.values.astype(np.int64) * 100 + g.eslot.values
        p = np.searchsorted(key, k); p = np.clip(p, 0, s.n - 1)
        okk = (key[p] == k) & (p > 0)
        g = g[okk].copy(); g['i'] = p[okk] - 1                          # signal bar = bar before entry
        g = g[s.di[g.i.values] == s.di[g.i.values + 1]]
        for (st, Pj), h in g.groupby(['st', 'P']):
            P = json.loads(Pj)
            u = h[['i', 'side']].drop_duplicates()
            i = u.i.values; side = u.side.values
            m = 1.5 if st == 'S4_SQUEEZE' else P.get('m', 1.5)
            sig = dict(i=i, side=side, sd=m * s.atr[i], xs=0)
            if st == 'S5_VWAP_MR': sig['tgt_px'] = s.vwap[i]
            elif st == 'S7_GAP_FADE': sig['tgt_px'] = s.prev_c[s.di[i]]
            else:
                k_ = 0.0 if P.get('x') == 'cross' else (float(P['x'][0]) if 'x' in P else P.get('k', 0))
                sig['tgt_k'] = np.full(len(i), k_)
                if P.get('x') == 'cross': sig['xs'] = P['f']
            r = E.simulate(s, sig)
            if r is None or len(r['day']) == 0: continue
            # map back to the requests by signal bar and side
            df = pd.DataFrame({k2: v for k2, v in r.items()}); df['sym'] = sym
            hh = h.rename(columns={'i': 'sig_i'})[['st', 'run', 'j', 'sig_i', 'side']]
            out.append(df.merge(hh, on=['sig_i', 'side']))
        if n % 100 == 0: print(n, flush=True)
    res = pd.concat(out, ignore_index=True)
    res.to_pickle(E.STORE / 'random_trades.pkl')
    print('random trades simulated', len(res))

# ---------------------------------------------------------------- report
def deflated_sharpe(daily, sr_all, n_trials):
    r = daily / E.CAPITAL; T = len(r)
    sr = r.mean() / r.std() if r.std() > 0 else 0
    v = np.var(sr_all)                     # variance of per-day Sharpe across all variants tried
    g = 0.5772156649
    sr0 = np.sqrt(v) * ((1 - g) * stats.norm.ppf(1 - 1 / n_trials) + g * stats.norm.ppf(1 - 1 / (n_trials * np.e)))
    sk, ku = stats.skew(r), stats.kurtosis(r, fisher=False)
    z = (sr - sr0) * np.sqrt(T - 1) / np.sqrt(max(1 - sk * sr + (ku - 1) / 4 * sr ** 2, 1e-9))
    return float(stats.norm.cdf(z)), float(sr * np.sqrt(252)), float(sr0 * np.sqrt(252))

def regimes():
    z = np.load(E.BARS / 'NIFTY.npz')
    df = pd.DataFrame(dict(day=z['day'], o=z['o'], h=z['h'], l=z['l'], c=z['c']))
    d = df.groupby('day').agg(o=('o', 'first'), h=('h', 'max'), l=('l', 'min'), c=('c', 'last'))
    rng = (d.h - d.l) / d.o; avg = rng.shift(1).rolling(20).mean()
    body = (d.c - d.o).abs() / (d.h - d.l)
    return pd.Series(np.where(rng > 1.5 * avg, 'volatile', np.where(body > 0.6, 'trending', 'sideways')), index=d.index)

def cmd_report(n_trials):
    tdays = wf.test_days(); reg = regimes()
    rnd = pd.read_pickle(E.STORE / 'random_trades.pkl') if (E.STORE / 'random_trades.pkl').exists() else None
    m08, m12 = (json.load(open(E.STORE / f'map_{t}.json')) for t in ('pm08', 'pm12'))
    # Sharpe of every variant on its own (research period) for the deflated Sharpe
    sr_all = []
    for st in BASE:
        t, specs = wf.load('base', st)
        t = wf.cross_filter(st, t, specs, pd.read_pickle(E.STORE / 'dayinfo_base.pkl'), wf.nifty_ret1015())
        for v, a in wf.accepted(t).items():
            dd = pd.Series(0.0, index=wf.trading_days()).add(a.groupby('day').pnl.sum(), fill_value=0) / E.CAPITAL
            sr_all.append(dd.mean() / dd.std() if dd.std() > 0 else 0)
    rows, detail = [], {}
    for st, r in BASE.items():
        te = r['test']; fr = r['folds']
        m = E.metrics(te, tdays)
        dslip = stitched('base', st, slip=0.0008); m_ds = E.metrics(dslip, tdays)
        dly = stitched('delay1', st); m_dl = E.metrics(dly, tdays)
        p08 = stitched('pm08', st, vid_for=lambda s_, f_: m08[f'{s_}|{f_}']); p12 = stitched('pm12', st, vid_for=lambda s_, f_: m12[f'{s_}|{f_}'])
        daily = pd.Series(0.0, index=pd.Index(tdays)).add(te.groupby('day').pnl.sum() if len(te) else pd.Series(dtype=float), fill_value=0)
        best5 = daily.nlargest(5).index
        no5 = te[~te.day.isin(best5)].pnl.sum() if len(te) else 0
        best_stock = te.groupby('sym').pnl.sum().idxmax() if len(te) else None
        no_stock = te[te.sym != best_stock].pnl.sum() if len(te) else 0
        boot = np.random.default_rng(1).choice(daily.values, (10000, len(daily))).mean(1)
        ci = np.percentile(boot, [2.5, 97.5])
        dsr, sr_ann, sr0 = deflated_sharpe(daily.values, sr_all, n_trials)
        beat = np.nan
        if rnd is not None and len(te) and (rnd.st == st).any():
            rr = rnd[rnd.st == st]
            nets = [E.portfolio(E.price_trades(g.drop(columns=['run']).reset_index(drop=True))).pnl.sum() for _, g in rr.groupby('run')]
            beat = float((te.pnl.sum() > np.array(nets)).mean() * 100)
        split = {}
        if len(te):
            x = te.assign(year=te.day // 10000, reg=te.day.map(reg))
            split = dict(year=x.groupby('year').pnl.sum().round(0).to_dict(), side=x.groupby('side').pnl.sum().round(0).to_dict(),
                         regime=x.groupby('reg').pnl.sum().round(0).to_dict())
        prof_q = (fr.test_net > 0).mean() * 100
        marks = dict(trades=m['trades'] >= 300, pf=(m['pf'] or 0) > 1.3, dd=m['maxdd'] < 0.15, quarters=prof_q >= 60,
                     dslip=m_ds['net'] > 0, best5=no5 > 0, random=(beat >= 95) if np.isfinite(beat) else False)
        rows.append(dict(strategy=st, trades=m['trades'], net=round(m['net']), pf=round(m['pf'], 2) if np.isfinite(m['pf']) else m['pf'],
                         dd=round(m['maxdd'] * 100, 1), q=round(prof_q), net_2xslip=round(m_ds['net']), net_delay=round(m_dl['net']),
                         net_m20=round(p08.pnl.sum()), net_p20=round(p12.pnl.sum()), net_no_best5=round(no5),
                         net_no_best_stock=round(no_stock), rand_beat=beat, dsr=round(dsr, 3), passed=all(marks.values()),
                         failed=','.join(k for k, v in marks.items() if not v)))
        detail[st] = dict(metrics=m, ci_daily=ci.tolist(), sharpe=sr_ann, sr0=sr0, split=split, best_stock=best_stock,
                          delay=m_dl, dslip=m_ds)
    pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
    out = pd.DataFrame(rows); print(out.to_string(index=False))
    pd.to_pickle(dict(table=out, detail=detail), E.STORE / 'stage5.pkl')
    for st, d in detail.items():
        print(st, 'daily mean 95% CI', np.round(d['ci_daily'], 1), 'Sharpe', round(d['sharpe'], 2), 'SR0', round(d['sr0'], 2), d['split'])

if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'specs': cmd_specs()
    elif c == 'random': cmd_random(int(sys.argv[2]) if len(sys.argv) > 2 else 200)
    elif c == 'report': cmd_report(int(sys.argv[2]))
