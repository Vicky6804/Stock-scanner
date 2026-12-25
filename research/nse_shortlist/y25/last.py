"""The last search: 265 days, whole months left out for the fair score. Entries, conditions and exits are only those the platform can run."""
import itertools, json, pickle, sys, time
from pathlib import Path
import numpy as np
C = Path(__file__).resolve().parent; sys.path.insert(0, str(C.parent / 'comb'))
import team as T0
from team import weekly, shared, WIN, EXITS
from engine import PLANS
_d = np.load(C / 'all_15.npz'); DATES = np.zeros(265, int); DATES[_d['day']] = _d['date']; assert (np.diff(DATES) > 0).all(); DAYS = 265
MONTH = np.array([{202611: 202612}.get(x // 100, x // 100) for x in DATES]); FOLDS = np.unique(MONTH); FOLD = np.searchsorted(FOLDS, MONTH); NF = len(FOLDS)          # 13 months, each left out once
QUART = np.where(DATES < 20260101, (DATES // 100 % 100 - 1) // 3, 4)                                                                                            # Q1..Q4 2025, Dec 2026
_w = np.zeros(DAYS, int); k = -1
for f in range(NF):
    i = np.flatnonzero(FOLD == f)
    for part in np.array_split(i, max(1, round(len(i) / 5))): k += 1; _w[part] = k
WEEK = _w; NW = k + 1; WD = np.bincount(WEEK).astype(float); WF = np.array([FOLD[WEEK == w][0] for w in range(NW)]); WQ = np.array([QUART[WEEK == w][0] for w in range(NW)])                # weeks never cross a month
BUY = ['orb', 'pdh', 'high30', 'high60', 'macd_x', 'ema9_20', 'ema20_50', 'pull20', 'pull9', 'vwap_back', 'rsi50', 'rsi60', 'adx20', 'band', 'spike']; SELL = ['orb', 'pdl', 'low30', 'low60', 'macd_x', 'ema9_20', 'ema20_50', 'vwap_lost', 'rsi70', 'rsi50', 'band', 'spike']
DROP = ('over VWAP', 'candle move', 'NIFTY', 'on list', 'listed'); MIN = 150                                                                                      # at least about 3 trades a week
class World(T0.World):
    def __init__(s, tf, flip=None):
        real, j = np.load, json.load; T0.BUY, T0.SELL = BUY, SELL; np.load = lambda p, *a, **k: real(C / f'all_{tf}.npz' if 'moments' in str(p) else p, *a, **k); names = T0.C; T0.C = C
        try: super().__init__(tf, flip)
        finally: np.load = real; T0.C = names
        s.C = {k: v for k, v in s.C.items() if not any(d in k for d in DROP)}; s.cn = list(s.C); s.pairs = [()] + [(i,) for i in range(len(s.cn))] + list(itertools.combinations(range(len(s.cn)), 2)); w = lambda i: np.uint64(1) << np.uint64(i); s.bits = np.zeros(len(s.day), np.uint64); s.fb = np.zeros(len(s.pairs), np.uint64)
        for i, c in enumerate(s.C.values()): s.bits |= np.where(c, w(i), np.uint64(0))
        for r, p in enumerate(s.pairs):
            for i in p: s.fb[r] |= w(i)
def merge(parts): S = np.concatenate(parts); return S[np.lexsort((S[:, 3], S[:, 2], S[:, 1], S[:, 0]))]
def play(parts, n_open=4, n_day=4): out = np.zeros(DAYS); n = shared(merge(parts), out, n_open, n_day); return out, n
def line(d): se = d.std(ddof=1) / np.sqrt(len(d)); return f'{d.mean():+.2f}% a day ({d.mean() - 2 * se:+.2f} to {d.mean() + 2 * se:+.2f}), {(d > 0).sum()}/{len(d)} days in profit'
def quarters(d): return ' '.join(f'{n} {d[QUART == q].mean():+.2f}' for q, n in enumerate(('Q1', 'Q2', 'Q3', 'Q4', 'Dec26')))
if __name__ == '__main__':
    t = time.time(); s = World(5); s2 = World(5); parts = []; frozen = pickle.load(open(C.parent / 'comb/frozen_team.pkl', 'rb')); parts = [s.signals(r) for r in frozen]; d, n = play(parts); print(f'{len(s.day):,} moments, {len(s.cn)} conditions, {len(s.groups)} entries, folds {list(FOLDS)}, {NW} weeks, loaded in {time.time() - t:.0f}s')
    P = [json.load(open(C.parent / 'fresh' / f'fresh_{q}_04.json')) for q in ('q1', 'q2', 'q3')]; plat = np.array([x['net'] / 1000 for r in P for x in r['days']]); f = d[:187]; print(f'frozen team, Jan-Sep 2025: fast engine {f.mean():+.3f}% a day, platform {plat.mean():+.3f}% a day, day-by-day correlation {np.corrcoef(f, plat)[0, 1]:.4f}, days that differ by over 0.05%: {(abs(f - plat) > .05).sum()}'); print('autumn', round(d[187:243].mean(), 3), 'month', round(d[243:].mean(), 3), '| trades', n)
