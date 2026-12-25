"""The five strategies on any candle size (3, 5 or 15 minutes). Indicator lengths are in candles, clock windows are in IST time."""
import json
import numpy as np
from scan import Data, OUT, ema
import lab
from lab import wilder, cost_pct, stats, LAST, SLIP

class TF(lab.Lab):
    def __init__(self, tf=5, cube=OUT / 'cube.npz', scan=OUT / 'scan.npz', daily=OUT / 'daily_feat.npz', X=None):
        X = self.X = X or Data(cube); z = np.load(scan); self.T = T = z['days']; self.dates = X.days[T]; self.K = len(T); self.tf = tf; J = self.J = 375 // tf; S, D = X.S, X.D
        M = X.M.reshape(S, D, J, tf, 5); o, h, l, c, v = M[..., 0, 0], M[..., 1].max(3), M[..., 2].min(3), M[..., -1, 3], M[..., 4].sum(3)
        f = lambda a: a.reshape(S, -1); g = lambda a: a.reshape(S, D, J)[:, T]; p = lambda a: g(np.c_[np.full((S, 1), np.nan), a[:, :-1]])
        slot = np.stack([np.median(v[:, max(0, d - 20):d], 1) for d in T], 1); self.volx = v[:, T] / np.where(slot > 0, slot, np.nan)      # this candle's volume vs the usual for this time of day
        o, h, l, c, v = map(f, (o, h, l, c, v)); pc = np.c_[c[:, :1], c[:, :-1]]; tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))); atr = wilder(tr, 14)
        self.o, self.h, self.l, self.c, self.atr, self.c_p = g(o), g(h), g(l), g(c), g(atr), p(c)
        e = {n: ema(c, n) for n in (9, 12, 20, 26, 50)}; self.e9, self.e20, self.e50, self.e9_p = g(e[9]), g(e[20]), g(e[50]), p(e[9])
        line = e[12] - e[26]; sig = np.full(line.shape, np.nan); sig[:, 25:] = ema(line[:, 25:], 9); self.macd, self.macds, self.macd_p, self.macds_p = g(line), g(sig), p(line), p(sig)
        up, dn = h - np.c_[h[:, :1], h[:, :-1]], np.c_[l[:, :1], l[:, :-1]] - l; a14 = np.maximum(atr, 1e-9)
        pdi, mdi = (100 * wilder(np.where((a > b) & (a > 0), a, 0), 14) / a14 for a, b in ((up, dn), (dn, up))); dx = np.nan_to_num(100 * abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)); self.adx, self.pdi, self.mdi = g(wilder(dx, 14)), g(pdi), g(mdi)
        tp = X.M[:, T][..., 1:4].mean(3); vol = X.M[:, T][..., 4]; self.vwap = (np.cumsum(tp * vol, 2) / np.maximum(np.cumsum(vol, 2), 1))[:, :, tf - 1::tf]
        self.dh_p = np.concatenate([np.full((S, self.K, 1), np.nan), np.maximum.accumulate(self.h, 2)[:, :, :-1]], 2); self.chg = (self.c / X.prev[:, T][:, :, None] - 1) * 100
        end = tf * (np.arange(J) + 1); self.end = end; self.scan_ix = b = end // 5 - 1; ok = b >= 0                                            # latest finished scan at each candle close
        for k in ('rank', 'rvol'): a = z[k].transpose(1, 0, 2); q = a[:, :, np.maximum(b, 0)].astype(float); q[:, :, ~ok] = 99 if k == 'rank' else np.nan; setattr(self, k, q)
        self.on = self.rank < 99; N = X.N[T]; self.n_c = N[:, tf - 1::tf, 3]; self.n_prev = X.nprev[T]; self.n_twap = (np.cumsum(N[:, :, 1:4].mean(2), 1) / np.arange(1, 376))[:, tf - 1::tf]
        self.m = X.M[:, T]; liq = X.adtv[:, T] >= 30; mo = np.where(liq[:, :, None], self.m[..., 0], np.nan); mk = np.nancumsum(np.diff(np.log(mo), axis=2, prepend=np.log(mo[:, :, :1])), 2)
        self.mkt = np.nanmean(np.where(liq[:, :, None], mk, np.nan), 0) * 100; self.half = np.where(self.dates <= 20261209, 0, 1); d = np.load(daily); self.r5 = d['r5'][:, :, None]; self.datr = d['datr'][:, :, None]

    def roll(self, a, n, fn, skip=1):
        out = np.full(a.shape, np.nan)
        for b in range(n + skip - 1, a.shape[2]): out[:, :, b] = fn(a[:, :, b - n - skip + 1:b - skip + 1], 2)
        return out

    def trades(self, mask, stop_atr=3., target=3., first='10:00', last='13:00', delay=1, slip=SLIP, days=None, exit_at=LAST):
        clock = lambda t: int(t[:2]) * 60 + int(t[3:]) - 555
        m = mask & (self.end >= clock(first)) & (self.end <= clock(last))
        if days is not None: m = m & days[None, :, None]
        m = m & (np.cumsum(m, 2) == 1); s, k, b = np.nonzero(m); a = self.end[b] + delay; M = self.m; ent = M[s, k, a, 0] * (1 + slip); dist = stop_atr * self.atr[s, k, b]
        n = len(s); W = np.arange(375)[None]; inn = (W >= a[:, None]) & (W < exit_at); O, H, Lw = M[s, k, :, 0], M[s, k, :, 1], M[s, k, :, 2]; st = ent - dist; tg = ent + (target or 1e9) * dist; i = np.arange(n)
        hs, ht = inn & (Lw <= st[:, None]), inn & (H > tg[:, None] + .005); fs, ft = np.where(hs.any(1), hs.argmax(1), 999), np.where(ht.any(1), ht.argmax(1), 999)
        px, xm, why = O[:, exit_at] * (1 - slip), np.full(n, exit_at), np.full(n, 3); q = ft < fs; w = np.minimum(ft, 374); px = np.where(q, np.maximum(tg, O[i, w]), px); xm = np.where(q, ft, xm); why = np.where(q, 1, why)
        q = (fs <= ft) & (fs < 999); w = np.minimum(fs, 374); px = np.where(q, np.minimum(st, O[i, w]) * (1 - slip), px); xm = np.where(q, fs, xm); why = np.where(q, 0, why)
        gross = (px / ent - 1) * 100 if n else np.zeros(0); return dict(s=s, k=k, b=b, a=a, x=xm, entry=ent, exit=px, dist=dist, gross=gross, net=gross - cost_pct(gross), mkt=self.mkt[k, xm] - self.mkt[k, a], why=why, rank=self.rank[s, k, b], rvol=self.rvol[s, k, b])

def five(L, week=3.):
    c, h, l, atr, on = L.c, L.h, L.l, L.atr, L.on; hh, ll = L.roll(h, 6, np.max), L.roll(l, 6, np.min); strong = L.r5 > week; hour = 60 // L.tf
    recent = lambda a, n: np.nan_to_num(L.roll(a.astype(float), n, np.max, skip=0)) > 0; nch = (L.n_c / L.n_prev[:, None] - 1) * 100; n_up = (L.n_c > L.n_twap)[None]
    return {'Tight-base breakout': strong & on & (c > L.dh_p) & (hh - ll <= 3.5 * atr) & (L.volx >= 1.5),
            'EMA pullback': strong & recent(on, max(hour, 1)) & (L.e9 > L.e20) & (c > L.vwap) & recent(l <= L.e20, 3) & (c > L.e9) & (L.c_p <= L.e9_p),
            'MACD second wind': strong & on & (L.macd > L.macds) & (L.macd_p <= L.macds_p) & (L.macd > 0) & (c > L.vwap) & (L.e20 > L.e50),
            'Relative strength': strong & on & (L.chg - nch[None] >= 1.5) & (c > hh) & n_up,
            'ADX trend': strong & on & (L.adx >= 25) & (L.pdi > L.mdi) & (c > hh) & (c > L.vwap)}
