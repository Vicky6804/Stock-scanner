"""One shared intraday account that takes a strategy's signals in time order."""
import numpy as np
from final import *
RULES = dict(capital=100_000, leverage=5, max_open=3, max_trades=4, risk_pct=1.0, day_stop_pct=2.0)
def money(entry, exit_, qty):
    b, s = entry * qty, exit_ * qty; br = min(20, .0003 * b) + min(20, .0003 * s); tx = .0000307 * (b + s); se = .000001 * (b + s)
    fee = br + .00025 * s + tx + se + .00003 * b + .18 * (br + tx + se); return s - b - fee, fee
def account(t, K, R=RULES, syms=None, dates=None):
    order = np.lexsort((-np.nan_to_num(t['rvol']), t['a'], t['k'])); day = np.zeros(K); rows = []; cur = None
    for i in order:
        k = t['k'][i]
        if k != cur: cur, open_, taken, real, held = k, [], 0, 0.0, set()
        done = [x for x in open_ if x[0] <= t['a'][i]]; real += sum(x[1] for x in done); open_ = [x for x in open_ if x[0] > t['a'][i]]
        if taken >= R['max_trades'] or len(open_) >= R['max_open'] or t['s'][i] in held or real <= -R['day_stop_pct'] / 100 * R['capital']: continue
        used = sum(x[2] for x in open_); room = min(R['capital'] * R['leverage'] / R['max_open'], R['capital'] * R['leverage'] - used)
        q = int(min(R['capital'] * R['risk_pct'] / 100 / t['dist'][i], room / t['entry'][i]))
        if q < 1: continue
        pnl, fee = money(t['entry'][i], t['exit'][i], q); day[k] += pnl; taken += 1; held.add(t['s'][i]); open_.append((t['x'][i], pnl, q * t['entry'][i]))
        rows.append(dict(day=int(dates[k]) if dates is not None else k, sym=str(syms[t['s'][i]]) if syms is not None else t['s'][i], a=int(t['a'][i]), x=int(t['x'][i]), entry=t['entry'][i], exit=t['exit'][i], qty=q, value=q * t['entry'][i], pnl=pnl, fee=fee, why=int(t['why'][i]), k=int(k)))
    return day, rows
def show(name, day, rows, use, R=RULES):
    d = day[use] / R['capital'] * 100; eq = np.cumsum(d); dd = (np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]).max(); p = np.array([r['pnl'] for r in rows if use[r['k']]]); w = p > 0
    rng = np.random.default_rng(3); bs = rng.choice(d, (20000, len(d))).mean(1)
    print(f"{name:22} trades {len(p):3} ({len(p) / use.sum():.1f}/day) win {w.mean() * 100:3.0f}% PF {p[w].sum() / max(-p[~w].sum(), 1):4.2f} | avg day {d.mean():+.2f}% (95% range {np.percentile(bs, 2.5):+.2f} to {np.percentile(bs, 97.5):+.2f}) total {d.sum():+6.1f}% | green days {(d > 0).sum()}/{len(d)} worst {d.min():+.1f}% best {d.max():+.1f}% drawdown {dd:.1f}% | charges Rs {sum(r['fee'] for r in rows if use[r['k']]):,.0f}")
if __name__ == '__main__':
    L = TF(5); B = L.half == 0; F = five(L); T = {n: L.trades(m, days=B) for n, m in F.items()}
    print('BUILD half account test (Rs 1,00,000, 5x MIS, max 4 trades/day, 3 open, risk 1% per trade)')
    for n, t in T.items(): show(n, *account(t, L.K, syms=L.X.syms, dates=L.dates), B)
    print('\nDo the triggers beat random timing? Same stocks (on the list, strong week), random entry 10:00-13:00, same exits, 300 repeats')
    ok = L.on & (L.r5 > 3) & (L.end >= 45) & (L.end <= 225) & B[None, :, None]; s, k, b = np.nonzero(ok); rng = np.random.default_rng(2); r = []
    for _ in range(300):
        m = np.zeros(L.on.shape, bool); i = rng.choice(len(s), 420, replace=False); m[s[i], k[i], b[i]] = True; r.append(L.trades(m, days=B)['net'].mean())
    allnet = np.concatenate([t['net'] for t in T.values()]); print(f'  random timing {np.mean(r):+.3f}% per trade (95% of repeats {np.percentile(r, 2.5):+.3f} to {np.percentile(r, 97.5):+.3f}); the five triggers {allnet.mean():+.3f}%, better than {np.mean(np.array(r) < allnet.mean()) * 100:.0f}% of repeats')
