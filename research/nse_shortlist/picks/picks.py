"""Picks stocks from the saved shortlists by fixed rules, trades them and reports the result after charges.

python picks.py 2026-09-28 2026-11-11 --times 10:00,10:30,11:00,11:30,12:00,12:30 --entry macd --target 0.7
python picks.py 2026-11-12 2026-12-24 --times 09:55 --per-time 4 --target 0.6 --stop 0.3 --trail 0.3 --arm 0.45 --trades 1

Run lists.py for the same days and times first. --tester repeats the test in the platform's own strategy tester and --csv saves its trades.
"""
import argparse, csv, pickle, sys, warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import numpy as np
warnings.simplefilter('ignore')
sys.path.insert(0, str(Path(__file__).resolve().parent)); from lists import ROOT, STORE, minute
import app.nse_algo as A
MONEY, FIRST, LAST, SQUARE_OFF = 50000, minute('10:00'), minute('15:00'), minute('15:15')
CHARGES = A.ChargesConfig(enabled=True, statutory=True); COST = sum(A._charges(s, 100, 500, 'intraday', CHARGES)['total'] for s in ('buy', 'sell'))      # one round trip of 50,000
clock = lambda m: f'{(555 + m) // 60:02d}:{(555 + m) % 60:02d}'


def passed(q):
    """How many of the six picking rules a stock meets. Fixed before any result was seen."""
    return sum([100 <= q['px'] <= 3000, 1 <= q['change_pct'] <= 4, q['tod_rvol'] >= 2, 0 <= q['vwap_d'] <= 1, q['below_high'] <= .75, q['turnover'] >= 20])


def choose(day, times, count):
    """[(minute, stock)]: most rules passed, then highest relative volume. A stock is picked once a day."""
    used, out = set(), []
    for m in times:
        for q in sorted((q for q in day['lists'][m] if q['symbol'] not in used), key=lambda q: (-passed(q), -q['tod_rvol'], q['symbol']))[:count]:
            used.add(q['symbol']); out.append((m, q))
    return out


def crosses(closes, entry):
    if entry == 'macd':
        line, signal, _ = A.macd(list(map(float, closes)), 12, 26, 9); x = np.array([np.nan if a is None or b is None else a - b for a, b in zip(line, signal)]); least = 0
    else:
        s = np.cumsum(np.r_[0, closes]); mean = lambda n: np.r_[np.full(n - 1, np.nan), (s[n:] - s[:-n]) / n]; x = mean(5) - mean(10); least = 1e-9
    return (x > least) & np.r_[False, x[:-1] <= least]


def trade(raw, start, a):
    """[(rupees, minute in, minute out, why)] for one stock and day. The signal is a closed candle, the entry is the next open; a stop counts before a target."""
    raw = raw.astype(float); before = raw[0][np.isfinite(raw[0][:, 3]), 3]; at = np.where(np.isfinite(raw[1][:, 3]))[0]; b = raw[1][at]; k = len(before)
    sig = None if a.entry == 'now' else crosses(np.r_[before, b[:, 3]], a.entry); pos, out = None, []
    for i in range(len(b)):
        o, h, l = b[i, :3]; j = k + i - 1
        if pos and at[i] >= SQUARE_OFF: out.append((pos[1] * (o - pos[0]), pos[2], at[i], '15:15')); pos = None
        if not pos and (not a.trades or len(out) < a.trades) and max(start, FIRST) <= at[i] <= LAST and (sig is None or j >= 0 and sig[j]): pos = [o, int(MONEY // o), at[i], o]
        if not pos: continue
        entry, qty, _, best = pos
        stop = max(entry * (1 - a.stop / 100) if a.stop else 0, best * (1 - a.trail / 100) if a.trail and best >= entry * (1 + a.arm / 100) - 1e-9 else 0); target = entry * (1 + a.target / 100) if a.target else np.inf
        if l <= stop: out.append((qty * (min(o, stop) - entry), pos[2], at[i], 'stop')); pos = None
        elif h >= target: out.append((qty * (max(o, target) - entry), pos[2], at[i], 'target')); pos = None
        else: pos[3] = max(best, h)
    if pos: out.append((pos[1] * (b[-1, 3] - pos[0]), pos[2], at[-1], 'close'))
    return out


def summary(name, days):
    """days = [[(rupees before charges, charges)]]"""
    all_ = [x for d in days for x in d]; w, l = [g for g, _ in all_ if g > 0], [g for g, _ in all_ if g <= 0]; net = [sum(g - c for g, c in d) for d in days]
    print(f'{name}: {len(all_)} trades, {len(w)} won, {len(l)} lost ({len(w) / len(all_):.0%}); average win {np.mean(w):.0f}, loss {np.mean(l):.0f}; before charges {sum(g for g, _ in all_):.0f}, '
          f'after {sum(net):.0f}; days in profit {sum(x > 0 for x in net)} of {len(days)}, worst {min(net):.0f}'); return sum(net)


def in_tester(day, m, q, a):
    level = lambda v: A.Level(enabled=bool(v), unit='percent', value=v or 1); tiny = A.Level(enabled=True, unit='points', value=.0001)
    plan = A.StrategyConfig(template='macd_cross', exit_on_opposite=False) if a.entry == 'macd' else A.StrategyConfig(template='ma_cross', ma_type='sma', fast=5, slow=10, exit_on_opposite=False)
    algo = A.Algo(name='Picks', strategy=plan, symbols=[q['symbol']], timeframe='1m', direction='long', capital=MONEY, leverage=1, time_filter=True, time_from=clock(max(m, FIRST)), time_to='15:00',
                  take_profit=level(a.target), stop_loss=level(a.stop), trailing_stop=level(a.trail), trail_arm=level(a.arm), max_trades_day=a.trades or None, entry_slippage=tiny, exit_slippage=tiny, charges=CHARGES)
    return A.backtest(A.BacktestRun(algo=algo, start=day, end=day, save=False))['trades']


def main():
    p = argparse.ArgumentParser(); p.add_argument('start', type=date.fromisoformat); p.add_argument('end', type=date.fromisoformat); p.add_argument('--times', default='09:55'); p.add_argument('--per-time', type=int, default=1)
    p.add_argument('--entry', choices=['sma', 'macd', 'now'], default='sma')
    for k, v in dict(target=.7, stop=0, trail=0, arm=0).items(): p.add_argument('--' + k, type=float, default=v)
    p.add_argument('--trades', type=int, default=1, help='trades per stock per day, 0 = no limit'); p.add_argument('--tester', action='store_true'); p.add_argument('--csv'); a = p.parse_args()
    times = list(map(minute, a.times.split(','))); H = {date.fromisoformat(f.stem): pickle.loads(f.read_bytes()) for f in sorted(STORE.glob('*.pkl')) if a.start <= date.fromisoformat(f.stem) <= a.end}
    H = {d: x for d, x in H.items() if all(m in x['lists'] for m in times)}; P = {d: choose(x, times, a.per_time) for d, x in H.items()}
    print(f"{len(H)} days, {min(H)} to {max(H)}; {sum(passed(q) == 6 for v in P.values() for _, q in v)} of {sum(map(len, P.values()))} picks pass all six rules")
    result = {(d, m, q['symbol']): [(t[0], COST) for t in trade(H[d]['bars'][q['symbol']], m, a)] for d in H for m in times for q in H[d]['lists'][m]}
    net = summary('Replay', [[t for m, q in P[d] for t in result[d, m, q['symbol']]] for d in H])
    rng = np.random.default_rng(1); pools = [[sum(g - c for g, c in result[d, m, q['symbol']]) for q in H[d]['lists'][m]] for d in H for m in times]
    luck = np.array([sum(rng.choice(x, min(a.per_time, len(x)), replace=False).sum() for x in pools) for _ in range(1000)]); print(f'Random picks from the same lists: {luck.mean():.0f} on average; these picks beat {(luck < net).mean():.0%} of them')
    if not (a.tester or a.csv): return
    jobs = [(d, m, q) for d in H for m, q in P[d]]
    with ThreadPoolExecutor(6) as pool: found = list(pool.map(lambda j: in_tester(*j, a), jobs))
    summary('Strategy tester', [[(t['net'] + t['charges'], t['charges']) for j, r in zip(jobs, found) if j[0] == d for t in r] for d in H])
    if a.csv:
        with open(a.csv, 'w', newline='', encoding='utf-8-sig') as f:
            out = csv.writer(f); out.writerow(['Date', 'Picked at', 'Symbol', 'Rules passed (of 6)', 'Bought at', 'Sold at', 'Buy price', 'Sell price', 'Why it closed', 'P&L before charges', 'P&L after charges'])
            for (d, m, q), r in zip(jobs, found):
                for t in r: out.writerow([d, clock(m), q['symbol'], passed(q), f"{A._ist(t['entry_time']):%H:%M}", f"{A._ist(t['exit_time']):%H:%M}", t['entry'], t['exit'], t['reason'], round(t['net'] + t['charges'], 2), round(t['net'], 2)])


if __name__ == '__main__': main()
