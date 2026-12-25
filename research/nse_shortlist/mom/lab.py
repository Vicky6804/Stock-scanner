"""Research bench: 5-minute features, one trade simulator on 1-minute candles, exact Indian costs."""
import numpy as np
from scan import Data, OUT, ema
SLIP = 0.0004            # 0.04% per side on market fills (the user's own research brief)
LAST = 355               # 15:10 IST: everything is closed at this minute's open
NOTIONAL = 150_000.0

def wilder(x, n):
    out = np.full(x.shape, np.nan); cur = x[:, :n].mean(1); out[:, n - 1] = cur
    for i in range(n, x.shape[1]): cur = (cur * (n - 1) + x[:, i]) / n; out[:, i] = cur
    return out

def cost_pct(ret=0.0, notional=NOTIONAL):
    """Zerodha-style intraday charges for a round trip, % of the entry value."""
    b, s = notional, notional * (1 + ret / 100)
    brok = min(20, .0003 * b) + np.minimum(20, .0003 * s); txn = .0000307 * (b + s); sebi = .000001 * (b + s)
    return (brok + .00025 * s + txn + sebi + .00003 * b + .18 * (brok + txn + sebi)) / b * 100

class Lab:
    def __init__(self, cube=OUT / 'cube.npz', scan=OUT / 'scan.npz'):
        X = self.X = Data(cube); z = np.load(scan); self.T = T = z['days']; self.dates = X.days[T]; self.K = len(T)
        for k in ('rank', 'rvol', 'slot_ratio', 'score', 'met', 'found', 'conf', 'gap', 'up', 'above'): setattr(self, k, z[k].transpose(1, 0, 2))   # [S, K, 75]
        S, D = X.S, X.D; f = lambda a: a.reshape(S, -1); g = lambda a: a.reshape(S, D, 75)[:, T]
        o, h, l, c, v = map(f, (X.o, X.h, X.l, X.c, X.v)); pc = np.c_[c[:, :1], c[:, :-1]]
        tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))); atr = wilder(tr, 14)
        self.o, self.h, self.l, self.c, self.v = (g(a) for a in (o, h, l, c, v)); self.atr = g(atr); self.pc = g(pc)
        e = {n: ema(c, n) for n in (9, 12, 20, 26, 50)}; self.e9, self.e20, self.e50 = g(e[9]), g(e[20]), g(e[50])
        line = e[12] - e[26]; sig = np.full(line.shape, np.nan); sig[:, 25:] = ema(line[:, 25:], 9)
        self.macd, self.macds = g(line), g(sig); p = lambda a: g(np.c_[np.full((S, 1), np.nan), a[:, :-1]])
        self.macd_p, self.macds_p, self.e9_p, self.e20_p, self.c_p, self.l_p, self.h_p = p(line), p(sig), p(e[9]), p(e[20]), p(c), p(l), p(h)
        up, dn = h - np.c_[h[:, :1], h[:, :-1]], np.c_[l[:, :1], l[:, :-1]] - l
        a14 = np.maximum(atr, 1e-9); pdi, mdi = 100 * wilder(np.where((up > dn) & (up > 0), up, 0), 14) / a14, 100 * wilder(np.where((dn > up) & (dn > 0), dn, 0), 14) / a14
        dx = np.nan_to_num(100 * abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)); self.adx = g(wilder(dx, 14)); self.pdi, self.mdi = g(pdi), g(mdi)
        ch = np.diff(c, axis=1, prepend=c[:, :1]); gn, ls = wilder(np.maximum(ch, 0), 14), wilder(np.maximum(-ch, 0), 14); self.rsi = g(100 - 100 / (1 + gn / np.maximum(ls, 1e-12)))
        self.vwap, self.chg = X.vwap[:, T], X.chg[:, T]; self.dh = np.maximum.accumulate(self.h, 2); self.dl = np.minimum.accumulate(self.l, 2)
        self.dh_p = np.concatenate([np.full((S, self.K, 1), np.nan), self.dh[:, :, :-1]], 2)                   # day high before this candle
        self.orh, self.orl = self.h[:, :, :3].max(2)[:, :, None], self.l[:, :, :3].min(2)[:, :, None]; self.pdh = X.ph[:, T][:, :, None]; self.prev = X.prev[:, T][:, :, None]
        self.on = self.rank < 99; self.seen = np.maximum.accumulate(self.on, 2)                                 # on the list now / at any time today
        run = np.zeros(self.on.shape, int); top = self.rank < 5; rt = run.copy()
        for b in range(75):
            run[:, :, b] = np.where(self.on[:, :, b], (run[:, :, b - 1] if b else 0) + 1, 0); rt[:, :, b] = np.where(top[:, :, b], (rt[:, :, b - 1] if b else 0) + 1, 0)
        self.run, self.run5 = run, rt
        N = X.N[T]; self.n_c = N[:, 4::5, 3]; self.n_o = N[:, 0, 0]; self.n_prev = X.nprev[T]; self.n_twap = (np.cumsum(N[:, :, 1:4].mean(2), 1) / np.arange(1, 376))[:, 4::5]
        self.m = X.M[:, T]                                                                                         # minutes of the test sessions
        liq = (X.adtv[:, T] >= 30); mo = np.where(liq[:, :, None], self.m[..., 0], np.nan); self.mkt = np.nancumsum(np.diff(np.log(mo), axis=2, prepend=np.log(mo[:, :, :1])), 2)
        self.mkt = np.nanmean(np.where(liq[:, :, None], self.mkt, np.nan), 0) * 100                                # average liquid stock, % path from the open, per minute
        self.half = np.where(self.dates <= 20261209, 0, 1)                                                         # 0 = build, 1 = check

    def roll(self, a, n, fn, skip=1):
        """fn over the n candles before this one, within the same session (nan when fewer)."""
        out = np.full(a.shape, np.nan)
        for b in range(n + skip - 1, 75): out[:, :, b] = fn(a[:, :, b - n - skip + 1:b - skip + 1], 2)
        return out

    def simulate(self, mask, stop, target=None, trail=None, be=None, start=3, end=59, delay=1, once=True, slip=SLIP, side=1, last=LAST, days=None):
        """mask [S, K, 75]: signal at candle close. stop: array [S, K, 75] of ₹ distances from the entry price, or a float (% of price).
        target: R multiple. trail: ₹-distance array or % from the best price so far. be: move the stop to entry after +be R. Entry = open of the minute `delay` after the close."""
        m = mask.copy(); m[:, :, :start] = False; m[:, :, end + 1:] = False
        if days is not None: m[:, ~days] = False
        if once: first = m & (np.cumsum(m, 2) == 1); m = first
        s, k, b = np.nonzero(m); a = 5 * b + 5 + delay; M = self.m
        ent = M[s, k, a, 0] * (1 + side * slip); dist = (np.full(len(s), stop / 100) * ent if np.isscalar(stop) else stop[s, k, b])
        ok = np.isfinite(dist) & (dist > 0); s, k, b, a, ent, dist = (x[ok] for x in (s, k, b, a, ent, dist)); n = len(s)
        W = np.arange(375)[None, :]; inn = (W >= a[:, None]) & (W < last); O, H, L = M[s, k, :, 0], M[s, k, :, 1], M[s, k, :, 2]
        if side < 0: O, H, L = 2 * ent[:, None] - O, 2 * ent[:, None] - L, 2 * ent[:, None] - H                    # mirror shorts into longs
        st = np.repeat((ent - dist)[:, None], 375, 1)
        best = np.maximum.accumulate(np.where(inn, H, -np.inf), 1); prior = np.c_[np.full(n, -np.inf), best[:, :-1]]; prior = np.maximum(prior, ent[:, None])   # best price before this minute
        if trail is not None: td = (prior * trail / 100 if np.isscalar(trail) else trail[s, k, b][:, None]); st = np.maximum(st, prior - td)
        if be is not None: st = np.where(prior >= (ent + be * dist)[:, None], np.maximum(st, ent[:, None]), st)
        hs = inn & (L <= st); ht = inn & (H > (ent + target * dist)[:, None] + .005) if target else np.zeros_like(hs)
        i = np.arange(n); fs = np.where(hs.any(1), hs.argmax(1), 999); ft = np.where(ht.any(1), ht.argmax(1), 999)
        px = O[:, last] * (1 - slip); xm = np.full(n, last); why = np.full(n, 3)
        q = (ft < fs); px = np.where(q, np.maximum(ent + (target or 0) * dist, np.where(q, O[i, np.minimum(ft, 374)], 0)), px); xm = np.where(q, ft, xm); why = np.where(q, 1, why)
        q = (fs <= ft) & (fs < 999); w = np.minimum(fs, 374); px = np.where(q, np.minimum(st[i, w], O[i, w]) * (1 - slip), px); xm = np.where(q, fs, xm); why = np.where(q, 0, why)
        gross = (px / ent - 1) * 100; net = gross - cost_pct(gross); mk = side * (self.mkt[k, xm] - self.mkt[k, a])
        return dict(s=s, k=k, b=b, a=a, x=xm, entry=ent, dist=dist, gross=gross, net=net, mkt=mk, why=why, rank=self.rank[s, k, b], r=net / (dist / ent * 100))

def stats(t, K, name=''):
    n = len(t['net'])
    if n == 0: return f'{name:58} no trades'
    day = np.bincount(t['k'], t['net'], K); cnt = np.bincount(t['k'], minlength=K); act = cnt > 0; dm = day[act] / cnt[act]
    t_ = dm.mean() / (dm.std(ddof=1) / np.sqrt(act.sum())) if act.sum() > 2 else np.nan; w = t['net'] > 0; pf = t['net'][w].sum() / max(-t['net'][~w].sum(), 1e-9)
    return (f"{name:58} n={n:4} days={act.sum():2} win={w.mean() * 100:3.0f}% net/trade={t['net'].mean():+.3f}% (gross {t['gross'].mean():+.3f}, market {t['mkt'].mean():+.3f}) PF={pf:4.2f} t={t_:+.1f} "
            f"exits stop/target/15:10 {(t['why'] == 0).mean() * 100:.0f}/{(t['why'] == 1).mean() * 100:.0f}/{(t['why'] == 3).mean() * 100:.0f}")
