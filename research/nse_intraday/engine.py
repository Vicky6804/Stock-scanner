"""Backtester engine (one identical engine for every strategy).

Bars: clean 5-minute bars from s0_bars.py. A signal is read on a COMPLETED bar i;
the entry is the OPEN of bar i+1 (+delay). Every indicator at bar i uses bars <= i.
15-minute values come only from completed 15-minute bars.
"""
import json
from itertools import product
from pathlib import Path
import numpy as np, pandas as pd
from scipy.signal import lfilter

ROOT = Path(__file__).resolve().parent
STORE = ROOT / 'store'; BARS = STORE / 'bars5'
RESEARCH_END = 20251224          # locked final test starts here (exclusive)
CAPITAL = 100_000.0

# ---------------------------------------------------------------- indicators
def ema(x, n):
    a = 2.0 / (n + 1)
    y = lfilter([a], [1, a - 1], x, zi=[x[0] * (1 - a)])[0]
    return y

def wilder(x, n):
    a = 1.0 / n
    x = np.nan_to_num(x)
    return lfilter([a], [1, a - 1], x, zi=[x[0] * (1 - a)])[0]

def rolling(x, n, fn):
    s = pd.Series(x).rolling(n, min_periods=n)
    return getattr(s, fn)().values

def supertrend_dir(h, l, c, n, f):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    atr = wilder(tr, n)
    mid = (h + l) / 2
    up, dn = mid + f * atr, mid - f * atr
    d = np.ones(len(c)); fu, fd = up.copy(), dn.copy()
    for i in range(1, len(c)):
        fu[i] = up[i] if (up[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fd[i] = dn[i] if (dn[i] > fd[i - 1] or c[i - 1] < fd[i - 1]) else fd[i - 1]
        if d[i - 1] == 1:
            d[i] = -1 if c[i] < fd[i] else 1
        else:
            d[i] = 1 if c[i] > fu[i] else -1
    d[:n] = 0
    return d

# ---------------------------------------------------------------- data
_META = None
def meta():
    global _META
    if _META is None:
        _META = np.load(STORE / 'dailymeta.npy', allow_pickle=True).item()
    return _META

def frozen_days():
    fr = json.load(open(STORE / 'frozen_days.json')) if (STORE / 'frozen_days.json').exists() else {}
    return {int(k) for k, n in fr.items() if n >= 20}

_NIFTY = None
def nifty():
    """NIFTY close and time-weighted average price per (day, slot) key. Index has no volume."""
    global _NIFTY
    if _NIFTY is None:
        z = np.load(BARS / 'NIFTY.npz')
        day, slot, c = z['day'], z['slot'].astype(int), z['c']
        tp = (z['h'] + z['l'] + c) / 3
        key = day.astype(np.int64) * 100 + slot
        starts = np.r_[0, np.flatnonzero(np.diff(day)) + 1]
        cnt = np.arange(len(day)) - np.repeat(starts, np.diff(np.r_[starts, len(day)])) + 1
        cs = np.cumsum(tp); base = np.repeat(np.r_[0, cs[starts[1:] - 1]], np.diff(np.r_[starts, len(day)]))
        twap = (cs - base) / cnt
        _NIFTY = (key, c, twap, z)
    return _NIFTY

class Stock:
    def __init__(self, sym, end=RESEARCH_END, frozen=frozenset()):
        z = np.load(BARS / f'{sym}.npz')
        keep = z['day'] < end
        self.sym = sym
        self.day = z['day'][keep]; self.slot = z['slot'][keep].astype(np.int16)
        self.o, self.h, self.l, self.c, self.v = (z[k][keep].astype(np.float64) for k in 'ohlcv')
        n = self.n = len(self.c)
        if n < 200:
            self.ok = False; return
        self.ok = True
        d = self.day
        self.starts = np.r_[0, np.flatnonzero(np.diff(d)) + 1]
        self.ends = np.r_[self.starts[1:], n]          # exclusive
        lens = self.ends - self.starts
        self.di = np.repeat(np.arange(len(self.starts)), lens)      # day index per bar
        self.days = d[self.starts]
        # daily meta (previous-day values, eligibility decided before the day)
        m = meta()[sym]
        pos = np.searchsorted(m['day'], self.days)
        pos = np.clip(pos, 0, len(m['day']) - 1)
        hit = m['day'][pos] == self.days
        self.elig_day = hit & m['elig'][pos]
        self.prev_c = np.where(hit, m['prev_c'][pos], np.nan)
        self.prev_h = np.where(hit, m['prev_h'][pos], np.nan)
        self.prev_l = np.where(hit, m['prev_l'][pos], np.nan)
        # session end slot per day (75 normally, 72 on frozen late-session days)
        E = np.array([72 if dd in frozen else 75 for dd in self.days])
        self.exit_slot = E - 4          # exit at the open of this slot (20 min before end)
        self.entry_cut = E - 9          # no entry at or after this slot (45 min before end)
        cand = np.where(self.slot >= self.exit_slot[self.di], np.arange(n), n + 1)
        first = np.minimum.reduceat(cand, self.starts)
        self.exit_at_open = first <= n
        self.exit_bar = np.where(self.exit_at_open, first, self.ends - 1).astype(np.int64)
        o, h, l, c, v = self.o, self.h, self.l, self.c, self.v
        # VWAP (resets daily)
        tp = (h + l + c) / 3
        cpv = np.cumsum(tp * v); cv = np.cumsum(v)
        b_pv = np.repeat(np.r_[0, cpv[self.starts[1:] - 1]], lens)
        b_v = np.repeat(np.r_[0, cv[self.starts[1:] - 1]], lens)
        vol_day = cv - b_v
        self.vwap = np.where(vol_day > 0, (cpv - b_pv) / np.maximum(vol_day, 1e-9), tp)
        self.day_open = o[self.starts][self.di]
        # ATR(14), EMA, ADX, RSI, BB, KC, Donchian, volume average
        pc = np.r_[c[0], c[:-1]]
        tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
        self.atr = wilder(tr, 14); self.atr20 = wilder(tr, 20)
        self.atr[:14] = np.nan
        self.e9, self.e20 = ema(c, 9), ema(c, 20)
        up, dn = h - np.r_[h[0], h[:-1]], np.r_[l[0], l[:-1]] - l
        pdm = np.where((up > dn) & (up > 0), up, 0.0); ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
        atr_s = wilder(tr, 14)
        pdi = 100 * wilder(pdm, 14) / np.maximum(atr_s, 1e-9); ndi = 100 * wilder(ndm, 14) / np.maximum(atr_s, 1e-9)
        dx = 100 * abs(pdi - ndi) / np.maximum(pdi + ndi, 1e-9)
        self.adx = wilder(dx, 14); self.adx[:28] = np.nan
        ch = np.diff(c, prepend=c[0])
        g, ls = wilder(np.maximum(ch, 0), 14), wilder(np.maximum(-ch, 0), 14)
        self.rsi = 100 - 100 / (1 + g / np.maximum(ls, 1e-12)); self.rsi[:14] = np.nan
        mid = rolling(c, 20, 'mean'); sd = rolling(c, 20, 'std') * np.sqrt(19 / 20)
        self.bb_u, self.bb_l = mid + 2 * sd, mid - 2 * sd
        self.pctb = (c - self.bb_l) / np.maximum(self.bb_u - self.bb_l, 1e-9)
        self.kc_mid = ema(c, 20)
        self.don_h = np.r_[np.nan, rolling(h, 20, 'max')[:-1]]
        self.don_l = np.r_[np.nan, rolling(l, 20, 'min')[:-1]]
        self.vavg20 = np.r_[np.nan, rolling(v, 20, 'mean')[:-1]]
        # day x slot volume matrix -> time-of-day relative volume (14 prior sessions)
        nd = len(self.days)
        V = np.zeros((nd, 75)); V[self.di, self.slot] = v
        CV = np.cumsum(V, axis=1)
        k = 14
        csum = np.cumsum(np.r_[np.zeros((1, 75)), CV], axis=0)
        vsum = np.cumsum(np.r_[np.zeros((1, 75)), V], axis=0)
        base_cv = np.full((nd, 75), np.nan); base_v = np.full((nd, 75), np.nan)
        if nd > k:
            base_cv[k:] = (csum[k:nd] - csum[0:nd - k]) / k
            base_v[k:] = (vsum[k:nd] - vsum[0:nd - k]) / k
        self.rvol_m = CV / np.where(base_cv > 0, base_cv, np.nan)        # [day, slot] through end of slot
        self.rvol = self.rvol_m[self.di, self.slot]
        self.slotvol_ratio = v / np.where(base_v[self.di, self.slot] > 0, base_v[self.di, self.slot], np.nan)
        # completed 15-minute bars -> supertrend direction, mapped to 5-minute bars
        g15 = self.days[self.di].astype(np.int64) * 100 + self.slot // 3
        st = np.flatnonzero(np.r_[True, g15[1:] != g15[:-1]])
        en = np.r_[st[1:], n] - 1
        self._15 = (np.maximum.reduceat(h, st), np.minimum.reduceat(l, st), c[en], en)
        self._st_cache = {}
        # NIFTY alignment
        key, nc, ntw, _ = nifty()
        my = self.days[self.di].astype(np.int64) * 100 + self.slot
        p = np.clip(np.searchsorted(key, my), 0, len(key) - 1)
        okk = key[p] == my
        self.n_c = np.where(okk, nc[p], np.nan); self.n_tw = np.where(okk, ntw[p], np.nan)

    def st_dir(self, f):
        if f not in self._st_cache:
            h15, l15, c15, en = self._15
            d15 = supertrend_dir(h15, l15, c15, 10, f)
            out = np.full(self.n, np.nan); out[en] = d15
            self._st_cache[f] = pd.Series(out).ffill().values
        return self._st_cache[f]

    def day_slot_index(self, slot):
        """bar index of `slot` for each day (or -1)."""
        idx = np.full(len(self.days), -1)
        m = self.slot == slot
        idx[self.di[m]] = np.flatnonzero(m)
        return idx

# ---------------------------------------------------------------- signals
# A signal list is a dict of arrays: i (signal bar), side (+1/-1), sd (stop distance in Rs,
# computed at the signal bar), tgt_k (R multiple, 0 = none) or tgt_px (absolute), xs (exit-signal
# id or 0). Only the first qualifying signal per stock per day is kept.

def first_per_day(s, mask, side):
    i = np.flatnonzero(mask)
    if len(i) == 0: return i, side[i] if isinstance(side, np.ndarray) else np.zeros(0)
    _, first = np.unique(s.di[i], return_index=True)
    i = i[first]
    return i, (side[i] if isinstance(side, np.ndarray) else np.full(len(i), side))

def base_window(s, start_slot=0, last_slot=None):
    m = s.elig_day[s.di] & (s.slot >= start_slot)
    m &= (s.slot + 1) < s.entry_cut[s.di]                    # entry (next bar) before cutoff
    if last_slot is not None: m &= s.slot <= last_slot
    nxt_same = np.r_[s.di[1:] == s.di[:-1], False]
    return m & nxt_same & np.isfinite(s.atr)

def sig_orb(s, P):
    rs = 1 if P['N'] == 5 else 3                               # range = first rs bars
    w = base_window(s, start_slot=rs, last_slot=26)            # breakouts up to 11:30
    hi = np.full(len(s.days), np.nan); lo = hi.copy()
    for j in range(rs):
        ix = s.day_slot_index(j); okj = ix >= 0
        hj = np.where(okj, s.h[np.maximum(ix, 0)], np.nan); lj = np.where(okj, s.l[np.maximum(ix, 0)], np.nan)
        hi = np.fmax(hi, hj) if j else hj; lo = np.fmin(lo, lj) if j else lj
    H, L = hi[s.di], lo[s.di]
    up = w & (s.c > H) & (s.c > s.vwap); dn = w & (s.c < L) & (s.c < s.vwap)
    side = np.where(up, 1, np.where(dn, -1, 0))
    i, sd = first_per_day(s, up | dn, side)
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_k=np.full(len(i), P['k']), xs=0,
                key=('orb_rv', rs - 1))

def sig_vwap_pb(s, P):
    w = base_window(s, start_slot=6)
    a = s.adx > P['a']
    up = w & a & (s.e9 > s.e20) & (s.l <= s.vwap) & (s.c > s.vwap)
    dn = w & a & (s.e9 < s.e20) & (s.h >= s.vwap) & (s.c < s.vwap)
    i, sd = first_per_day(s, up | dn, np.where(up, 1, -1))
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_k=np.full(len(i), P['k']), xs=0)

def sig_mtf(s, P):
    w = base_window(s, start_slot=3)
    st = s.st_dir(P['f'])
    cu = (s.e9 > s.e20) & (np.r_[False, s.e9[:-1] <= s.e20[:-1]])
    cd = (s.e9 < s.e20) & (np.r_[False, s.e9[:-1] >= s.e20[:-1]])
    a = s.adx > P['a']
    up = w & a & cu & (st == 1); dn = w & a & cd & (st == -1)
    i, sd = first_per_day(s, up | dn, np.where(up, 1, -1))
    k = 0.0 if P['x'] == 'cross' else float(P['x'][0])
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_k=np.full(len(i), k), xs=(P['f'] if P['x'] == 'cross' else 0))

def sig_squeeze(s, P):
    w = base_window(s, start_slot=6)
    kcu = s.kc_mid + P['kc'] * s.atr20; kcl = s.kc_mid - P['kc'] * s.atr20
    sq = (s.bb_u < kcu) & (s.bb_l > kcl)
    recent = pd.Series(sq.astype(float)).shift(1).rolling(6, min_periods=1).max().values > 0   # squeeze in last 6 bars
    vol = s.v > P['vm'] * s.vavg20
    up = w & recent & vol & (s.c > s.don_h); dn = w & recent & vol & (s.c < s.don_l)
    i, sd = first_per_day(s, up | dn, np.where(up, 1, -1))
    return dict(i=i, side=sd, sd=1.5 * s.atr[i], tgt_k=np.full(len(i), P['k']), xs=0)

def sig_vwap_mr(s, P):
    w = base_window(s, start_slot=6)
    a = s.adx < P['a']
    up = w & a & (s.pctb < 0) & (s.rsi < P['r']) & (s.c < s.vwap)
    dn = w & a & (s.pctb > 1) & (s.rsi > 100 - P['r']) & (s.c > s.vwap)
    i, sd = first_per_day(s, up | dn, np.where(up, 1, -1))
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_px=s.vwap[i], xs=0)

def _gap_parts(s):
    i2 = s.day_slot_index(2)                                     # bar 09:25-09:30 (15 min done)
    ok = (i2 >= 0) & s.elig_day & np.isfinite(s.prev_c)
    return i2, ok

def sig_gap_cont(s, P):
    i2, ok = _gap_parts(s)
    i0 = s.day_slot_index(0); i1 = s.day_slot_index(1)
    ok &= (i0 >= 0) & (i1 >= 0)
    j = np.flatnonzero(ok); i = i2[j]
    gap = s.o[s.starts[j]] / s.prev_c[j] - 1
    rv = s.rvol[i]
    o_ = s.o[s.starts[j]]
    lo15 = np.minimum.reduce([s.l[i0[j]], s.l[i1[j]], s.l[i]]); hi15 = np.maximum.reduce([s.h[i0[j]], s.h[i1[j]], s.h[i]])
    up = (gap > P['g'] / 100) & (rv >= P['rv']) & (s.c[i] > o_)
    dn = (gap < -P['g'] / 100) & (rv >= P['rv']) & (s.c[i] < o_)
    nxt = np.r_[s.di[1:] == s.di[:-1], False][i] & np.isfinite(s.atr[i])
    m = (up | dn) & nxt
    i, side = i[m], np.where(up[m], 1, -1)
    if P['stop'] == 'atr':
        sd = 1.5 * s.atr[i]
    else:      # stop at the other side of the first 15 minutes, measured from the signal close
        sd = np.where(side == 1, s.c[i] - lo15[m], hi15[m] - s.c[i])
    keep = sd > 0
    return dict(i=i[keep], side=side[keep], sd=sd[keep], tgt_k=np.full(keep.sum(), P['k']), xs=0,
                stop_px=np.where(side == 1, lo15[m], hi15[m])[keep] if P['stop'] == 'or' else None)

def sig_gap_fade(s, P):
    i2, ok = _gap_parts(s)
    i0 = s.day_slot_index(0); i1 = s.day_slot_index(1)
    ok &= (i0 >= 0) & (i1 >= 0)
    gap = np.full(len(s.days), np.nan); rv = gap.copy(); lo15 = gap.copy(); hi15 = gap.copy()
    j = np.flatnonzero(ok)
    gap[j] = s.o[s.starts[j]] / s.prev_c[j] - 1; rv[j] = s.rvol[i2[j]]
    lo15[j] = np.minimum.reduce([s.l[i0[j]], s.l[i1[j]], s.l[i2[j]]]); hi15[j] = np.maximum.reduce([s.h[i0[j]], s.h[i1[j]], s.h[i2[j]]])
    w = base_window(s, start_slot=3, last_slot=31)               # until 12:00
    G, R = gap[s.di], rv[s.di]
    sh = w & (G > P['g'] / 100) & (R < P['rv']) & (s.c < lo15[s.di])
    lg = w & (G < -P['g'] / 100) & (R < P['rv']) & (s.c > hi15[s.di])
    i, sd = first_per_day(s, sh | lg, np.where(lg, 1, -1))
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_px=s.prev_c[s.di[i]], xs=0)

def sig_pdhl(s, P):
    w = base_window(s, start_slot=0)
    PH, PL = s.prev_h[s.di], s.prev_l[s.di]
    pc = np.r_[np.nan, s.c[:-1]]
    vol = s.slotvol_ratio > P['vm']
    up = w & vol & (s.c > PH) & (pc <= PH); dn = w & vol & (s.c < PL) & (pc >= PL)
    i, sd = first_per_day(s, up | dn, np.where(up, 1, -1))
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_k=np.full(len(i), P['k']), xs=0)

def sig_rs(s, P):
    i11 = s.day_slot_index(11)                                   # 10:10-10:15 bar
    mh = np.full(len(s.days), np.nan); ml = mh.copy()
    okd = i11 >= 0
    for d in np.flatnonzero(okd):
        a, b = s.starts[d], i11[d] + 1
        mh[d] = s.h[a:b].max(); ml[d] = s.l[a:b].min()
    w = base_window(s, start_slot=12, last_slot=44)              # 10:15 to 13:00
    nifty_up = s.n_c > s.n_tw; nifty_dn = s.n_c < s.n_tw
    up = w & nifty_up & (s.c > mh[s.di]); dn = w & nifty_dn & (s.c < ml[s.di])
    i, sd = first_per_day(s, up | dn, np.where(up, 1, -1))
    return dict(i=i, side=sd, sd=P['m'] * s.atr[i], tgt_k=np.full(len(i), P['k']), xs=0, key=('rs', None))

def sig_late(s, P):
    i56 = s.day_slot_index(56)                                   # 13:55-14:00 bar
    d = np.flatnonzero((i56 >= 0) & s.elig_day)
    i = i56[d]
    mv = s.c[i] / s.o[s.starts[d]] - 1
    up = (mv > P['t'] / 100) & (s.c[i] > s.vwap[i]); dn = (mv < -P['t'] / 100) & (s.c[i] < s.vwap[i])
    nxt = np.r_[s.di[1:] == s.di[:-1], False][i] & ((s.slot[i] + 1) < s.entry_cut[d]) & np.isfinite(s.atr[i])
    m = (up | dn) & nxt
    i = i[m]; side = np.where(up[m], 1, -1)
    return dict(i=i, side=side, sd=P['m'] * s.atr[i], tgt_k=np.zeros(len(i)), xs=0)

def grid(**kw):
    keys = list(kw)
    return [dict(zip(keys, vals)) for vals in product(*kw.values())]

STRATEGIES = {
    'S1_ORB':        (sig_orb,     grid(N=[5, 15], k=[1, 2, 3, 0], m=[1.0, 1.5, 2.0])),
    'S2_VWAP_PB':    (sig_vwap_pb, grid(a=[20, 25, 30], k=[1, 1.5, 2, 0], m=[1.0, 1.5])),
    'S3_MTF':        (sig_mtf,     grid(f=[2, 3], a=[20, 25], x=['cross', '2R', '3R'], m=[1.5, 2.0])),
    'S4_SQUEEZE':    (sig_squeeze, grid(kc=[1.5, 2.0], vm=[1.5, 2.0], k=[1.5, 2, 3, 0])),
    'S5_VWAP_MR':    (sig_vwap_mr, grid(a=[15, 20], r=[25, 30], m=[1.0, 1.5, 2.0])),
    'S6_GAP_CONT':   (sig_gap_cont, grid(g=[1, 2], rv=[1.5, 2.5], stop=['atr', 'or'], k=[1, 2, 0])),
    'S7_GAP_FADE':   (sig_gap_fade, grid(g=[1, 2], rv=[1.0, 1.5], m=[1.0, 1.5, 2.0])),
    'S8_PDHL':       (sig_pdhl,    grid(vm=[1.5, 2, 3], k=[1, 2, 3, 0], m=[1.0, 1.5])),
    'S9_RS':         (sig_rs,      grid(n=[3, 5], k=[1, 2, 0], m=[1.0, 1.5, 2.0])),
    'S10_LATE':      (sig_late,    grid(t=[0.5, 1.0, 1.5], m=[1.0, 1.5, 2.0])),
}
# parameters that only act after signal generation (cross-sectional rank) are applied in the portfolio
POST_PARAMS = {'S9_RS': ('n',)}

# ---------------------------------------------------------------- trade simulation
def simulate(s, sig, delay=0):
    """Return per-trade arrays. Entry at the open of bar i+1+delay. Stop and target are
    fixed at entry. Inside a bar: stop is checked before target (stop wins ties);
    a gap through the stop fills at the bar open. Time exit at the open of the exit slot."""
    i = np.asarray(sig['i'], dtype=np.int64)
    if len(i) == 0: return None
    side = np.asarray(sig['side'], dtype=np.float64)
    E = i + 1 + delay
    ok = E < s.n
    E = np.where(ok, E, s.n - 1)
    d = s.di[i]
    ok &= (s.di[E] == d) & (s.slot[E] < s.entry_cut[d])
    # exit bar L: first bar of the day with slot >= exit_slot (exit at its open); else day close
    L = s.exit_bar[d]; at_open = s.exit_at_open[d]
    ok &= E < L
    entry = s.o[E]
    sd = np.asarray(sig['sd'], dtype=np.float64)
    stop = entry - side * sd
    if sig.get('stop_px') is not None:
        stop = np.asarray(sig['stop_px'], dtype=np.float64)
        sd = side * (entry - stop)
        ok &= sd > 0
    if 'tgt_px' in sig:
        tgt = np.asarray(sig['tgt_px'], dtype=np.float64)
        ok &= side * (tgt - entry) > 0
    else:
        k = np.asarray(sig['tgt_k'], dtype=np.float64)
        tgt = np.where(k > 0, entry + side * k * sd, np.nan)
    ok &= np.isfinite(sd) & (sd > 0)
    W = 76
    idx = E[:, None] + np.arange(W)[None, :]
    inwin = idx < L[:, None]
    idc = np.minimum(idx, s.n - 1)
    lo, hi, op = s.l[idc], s.h[idc], s.o[idc]
    lng = side[:, None] > 0
    stop_hit = inwin & np.where(lng, lo <= stop[:, None], hi >= stop[:, None])
    tgt_hit = inwin & np.isfinite(tgt)[:, None] & np.where(lng, hi >= tgt[:, None], lo <= tgt[:, None])
    xs_hit = np.zeros_like(stop_hit)
    if sig.get('xs'):
        st = s.st_dir(sig['xs'])
        bad_l = (s.e9 < s.e20) | (st == -1); bad_s = (s.e9 > s.e20) | (st == 1)
        xs_hit = inwin & np.where(lng, bad_l[idc], bad_s[idc]) & ((idx + 1) <= L[:, None])
    INF = 10 ** 6
    fs = np.where(stop_hit.any(1), stop_hit.argmax(1), INF)
    ft = np.where(tgt_hit.any(1), tgt_hit.argmax(1), INF)
    fx = np.where(xs_hit.any(1), xs_hit.argmax(1), INF)
    exit_px = np.where(at_open, s.o[L], s.c[L]); exit_i = L.copy(); reason = np.full(len(i), 3)   # 3 = time
    # strategy exit at next open
    m = (fx < fs) & (fx < ft)
    j = np.minimum(E + fx + 1, s.n - 1)
    exit_px = np.where(m, s.o[j], exit_px); exit_i = np.where(m, j, exit_i); reason = np.where(m, 2, reason)
    # target (only if strictly before stop)
    m = (ft < fs) & (ft <= fx)
    exit_px = np.where(m, tgt, exit_px); exit_i = np.where(m, E + ft, exit_i); reason = np.where(m, 1, reason)
    # stop (wins ties); gap through the stop fills at the open
    m = (fs <= ft) & (fs <= fx) & (fs < INF)
    jb = np.minimum(E + fs, s.n - 1)
    gap_fill = np.where(side > 0, np.minimum(s.o[jb], stop), np.maximum(s.o[jb], stop))
    exit_px = np.where(m, gap_fill, exit_px); exit_i = np.where(m, jb, exit_i); reason = np.where(m, 0, reason)
    sel = np.flatnonzero(ok)
    return dict(day=s.days[d[sel]].astype(np.int32), eslot=s.slot[E[sel]].astype(np.int16),
                xslot=np.where(exit_i[sel] == L[sel], s.exit_slot[d[sel]], s.slot[exit_i[sel]]).astype(np.int16),
                side=side[sel].astype(np.int8), entry=entry[sel], exit=exit_px[sel], sd=sd[sel],
                rank=np.nan_to_num(s.rvol[i[sel]]).astype(np.float32), reason=reason[sel].astype(np.int8),
                sig_i=i[sel])

# ---------------------------------------------------------------- costs and portfolio
def costs(buy_val, sell_val):
    brok = np.minimum(20.0, 0.0003 * buy_val) + np.minimum(20.0, 0.0003 * sell_val)
    stt = 0.00025 * sell_val
    txn = 0.0000307 * (buy_val + sell_val)
    sebi = 0.000001 * (buy_val + sell_val)
    stamp = 0.00003 * buy_val
    gst = 0.18 * (brok + txn + sebi)
    return brok + stt + txn + sebi + stamp + gst

def price_trades(t, slip=0.0004, risk=0.005 * CAPITAL, cap_pos=0.33 * CAPITAL):
    side = t['side'].astype(float)
    ent = t['entry'] * (1 + side * slip); ex = t['exit'] * (1 - side * slip)
    qty = np.floor(np.minimum(risk / t['sd'], cap_pos / ent))
    buy = np.where(side > 0, ent, ex) * qty; sell = np.where(side > 0, ex, ent) * qty
    gross = (sell - buy)
    fee = costs(buy, sell)
    out = t.copy(); out['qty'] = qty; out['pnl'] = np.where(qty > 0, gross - fee, 0.0); out['fees'] = fee
    return out[qty > 0]

# brief = the staged brief (no leverage). 5x = the /nse shortlist account the owner trades with.
ACCOUNTS = {
    'brief': dict(price=dict(risk=0.005 * CAPITAL, cap_pos=0.33 * CAPITAL), port=dict(max_pos=3, day_stop=-0.015 * CAPITAL)),
    '5x': dict(price=dict(risk=0.01 * CAPITAL, cap_pos=5 / 4 * CAPITAL), port=dict(max_pos=4, day_stop=-0.02 * CAPITAL, max_trades=4)),
}

def portfolio(t, max_pos=3, day_stop=-0.015 * CAPITAL, max_trades=None):
    """Shared-capital day simulation. Candidates at the same time are taken in order of
    relative volume. A new entry is refused if max_pos positions are open, the day's realised
    P&L has reached day_stop, the day's max_trades are used, or the stock was already traded today.
    Exits at an open are released before entries at that open; a stop or target hit inside a
    candle is released from the next candle."""
    if len(t) == 0: return t
    t = t.sort_values(['day', 'eslot', 'rank'], ascending=[True, True, False])
    keep = np.zeros(len(t), bool)
    day = t['day'].values; es = t['eslot'].values; pnl = t['pnl'].values
    xs = t['xslot'].values + (t['reason'].values <= 1)          # first slot whose open can reuse the place
    sym = t['sym'].values
    cur = None; open_ = []; real = 0.0; done = set()
    for r in range(len(t)):
        if day[r] != cur:
            cur = day[r]; open_ = []; real = 0.0; done = set()
        still = []
        for (x, p, sy) in open_:
            if x <= es[r]: real += p
            else: still.append((x, p, sy))
        open_ = still
        if real <= day_stop or len(open_) >= max_pos or sym[r] in done or (max_trades and len(done) >= max_trades):
            continue
        keep[r] = True; open_.append((xs[r], pnl[r], sym[r])); done.add(sym[r])
    return t[keep]

def metrics(tr, days):
    """tr: accepted trades; days: all trading days in the period (for daily return series)."""
    daily = pd.Series(0.0, index=pd.Index(days, name='day'))
    if len(tr):
        daily = daily.add(tr.groupby('day')['pnl'].sum(), fill_value=0.0)
    eq = CAPITAL + daily.cumsum()
    peak = np.maximum.accumulate(np.r_[CAPITAL, eq.values])[1:]
    dd = ((peak - eq.values) / peak).max() if len(eq) else 0.0
    p = tr['pnl'].values if len(tr) else np.zeros(0)
    wins, losses = p[p > 0], p[p <= 0]
    r = daily.values / CAPITAL
    act = daily[daily != 0]
    return dict(trades=len(p), net=float(p.sum()), win_rate=float((p > 0).mean()) if len(p) else np.nan,
                avg_win=float(wins.mean()) if len(wins) else 0.0, avg_loss=float(losses.mean()) if len(losses) else 0.0,
                exp_rs=float(p.mean()) if len(p) else np.nan,
                exp_pct=float((p / (tr['entry'] * tr['qty'])).mean() * 100) if len(p) else np.nan,
                pf=float(wins.sum() / -losses.sum()) if losses.sum() < 0 else (np.inf if len(wins) else np.nan),
                maxdd=float(dd), sharpe=float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else 0.0,
                avg_day=float(act.mean()) if len(act) else 0.0, worst_day=float(daily.min()),
                pct_prof_days=float((act > 0).mean() * 100) if len(act) else np.nan)
