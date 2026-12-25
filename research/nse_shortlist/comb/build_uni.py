"""Every moment a stock was on (or had just been on) its day's shortlist, with indicator readings known at that candle close,
and how a buy or a short from there would have ended under 20 exit plans. Two periods already used: autumn 2025 and the December 2026 month."""
import json, sys, time
from pathlib import Path
import numpy as np
from numba import njit, prange
C = Path(__file__).resolve().parent; MOM, EXT = C.parent / 'mom', C.parent / 'ext'; sys.path.insert(0, str(MOM))
import lab
from final import TF
from scan import Data
from lab import wilder
SLIP, LAST = .0004, 355; TFM = int(sys.argv[1]) if len(sys.argv) > 1 else 5; NBAR = 375 // TFM; HR, OR = 60 // TFM, 15 // TFM
#        stop ATR, target R, trail ATR, longest hold (min), stop to entry after +R
PLANS = np.array([(3, 3, 0, 0, 0), (3, 0, 0, 0, 0), (3, 2, 0, 0, 0), (3, 1.5, 0, 0, 0), (3, 1, 0, 0, 0), (2, 0, 0, 0, 0), (2, 2, 0, 0, 0), (2, 3, 0, 0, 0), (2, 1, 0, 0, 0), (1.5, 2, 0, 0, 0),
                  (1.5, 0, 0, 0, 0), (4, 0, 0, 0, 0), (4, 2, 0, 0, 0), (3, 0, 3, 0, 0), (2, 0, 2, 0, 0), (3, 0, 0, 30, 0), (3, 0, 0, 60, 0), (3, 0, 0, 120, 0), (3, 0, 0, 0, 1), (6, 0, 0, 0, 0)], float)

@njit(parallel=True, cache=True)
def outcomes(O, H, Lo, s, k, a, atr, plans, side):
    """exit price and exit minute per moment and plan. Market fills pay slippage, a target must be traded through, a stop wins a tie, gaps fill at the open."""
    n, P = len(s), len(plans); px = np.empty((n, P), np.float32); xm = np.empty((n, P), np.int16); ent = np.empty(n)
    for i in prange(n):
        o, h, l = O[s[i], k[i]], H[s[i], k[i]], Lo[s[i], k[i]]; e = o[a[i]] * (1 + side * SLIP); ent[i] = e
        for p in range(P):
            d = plans[p, 0] * atr[i]; st = e - side * d; tg = e + side * plans[p, 1] * d if plans[p, 1] > 0 else side * 1e18; end = min(LAST, a[i] + int(plans[p, 3])) if plans[p, 3] > 0 else LAST; best = e; x = -1.; m = end
            for t in range(a[i], end):
                if side * (best - e) >= plans[p, 4] * d > 0: st = max(st, e) if side > 0 else min(st, e)
                if plans[p, 2] > 0: st = max(st, best - plans[p, 2] * atr[i]) if side > 0 else min(st, best + plans[p, 2] * atr[i])
                if side > 0:
                    if l[t] <= st: x = min(st, o[t]) * (1 - SLIP); m = t; break
                    if h[t] > tg + .005: x = max(tg, o[t]); m = t; break
                    best = max(best, h[t])
                else:
                    if h[t] >= st: x = max(st, o[t]) * (1 + SLIP); m = t; break
                    if l[t] < tg - .005: x = min(tg, o[t]); m = t; break
                    best = min(best, l[t])
            if x < 0: x = o[end] * (1 - side * SLIP)
            px[i, p] = x; xm[i, p] = m
    return ent, px, xm

def period(name, cube, scan, daily, raw, offset):
    X = Data(cube); L = TF(TFM, X=X, scan=scan, daily=daily); S, K = L.on.shape[:2]; c, o, h, l, atr, vw = L.c, L.o, L.h, L.l, L.atr, L.vwap; J = np.ones(NBAR); T = L.T
    Z = np.full((S, K, 1), np.nan); prv = lambda a, n=1: np.concatenate([np.repeat(Z, n, 2), a[:, :, :-n]], 2); roll = L.roll; cross = lambda a, b: (a > b) & (prv(a) <= prv(b)); below = lambda a, b: (a < b) & (prv(a) >= prv(b))
    near = np.nan_to_num(roll(L.on.astype(float), HR, np.max, skip=0)) > 0; near[:, :, :HR - 1] = np.maximum.accumulate(L.on[:, :, :HR - 1], 2); runs = np.cumsum(L.on, 2)
    flat = X.M.reshape(S, X.D, NBAR, TFM, 5)[..., -1, 3].reshape(S, -1); ch = np.diff(flat, axis=1, prepend=flat[:, :1]); rs = wilder(np.maximum(ch, 0), 14) / np.maximum(wilder(np.maximum(-ch, 0), 14), 1e-12); rsi = (100 - 100 / (1 + rs)).reshape(S, X.D, NBAR)[:, T]
    cs, c2 = np.cumsum(np.c_[np.zeros((S, 1)), flat], 1), np.cumsum(np.c_[np.zeros((S, 1)), flat ** 2], 1); sma = np.full(flat.shape, np.nan); sd = sma.copy(); sma[:, 19:] = (cs[:, 20:] - cs[:, :-20]) / 20; sd[:, 19:] = np.sqrt(np.maximum((c2[:, 20:] - c2[:, :-20]) / 20 - sma[:, 19:] ** 2, 0)); sma, sd = (q.reshape(S, X.D, NBAR)[:, T] for q in (sma, sd))
    D = {q: np.full((S, K), np.nan) for q in ('r1', 'r5', 'r20', 'datr', 'nr', 'hi20', 'intra', 'night')}
    for i, sy in enumerate(X.syms):                                                                                             # daily chart up to yesterday
        z = np.load(raw / f'{sy}.npz'); dd, p = z['dday'], z['dpx']
        for j, day in enumerate(L.dates):
            w = p[max(0, np.searchsorted(dd, day) - 60):np.searchsorted(dd, day)]
            if len(w) < 30: continue
            C_ = w[:, 3]; tr = np.maximum(w[1:, 1] - w[1:, 2], np.maximum(abs(w[1:, 1] - C_[:-1]), abs(w[1:, 2] - C_[:-1]))); D['r1'][i, j], D['r5'][i, j], D['r20'][i, j] = ((C_[-1] / C_[-1 - n] - 1) * 100 for n in (1, 5, 20)); D['datr'][i, j] = tr[-14:].mean() / C_[-1] * 100
            D['nr'][i, j] = (w[-1, 1] - w[-1, 2]) / tr[-10:].mean(); D['hi20'][i, j] = w[-20:, 1].max(); D['intra'][i, j] = (C_[-20:] / w[-20:, 0] - 1).mean() * 100; D['night'][i, j] = (w[-20:, 0] / C_[-21:-1] - 1).mean() * 100
    e = lambda a: a[:, :, None] * J; liq = X.adtv[:, T] >= 30; hh6, ll6, hh12, ll12 = roll(h, 6, np.max), roll(l, 6, np.min), roll(h, 12, np.max), roll(l, 12, np.min); dh, dl = np.maximum.accumulate(h, 2), np.minimum.accumulate(l, 2); dhp, dlp = prv(dh), prv(dl)
    orh, orl = h[:, :, :OR].max(2)[:, :, None] * J, l[:, :, :OR].min(2)[:, :, None] * J; orh[:, :, :OR] = np.nan; orl[:, :, :OR] = np.nan; pdh, pdl = e(X.ph[:, T]), e(X.pl[:, T]); nch = (L.n_c / L.n_prev[:, None] - 1) * 100; ntw = (L.n_c / L.n_twap - 1) * 100; n30 = np.full(L.n_c.shape, np.nan); n30[:, 6:] = (L.n_c[:, 6:] / L.n_c[:, :-6] - 1) * 100
    lq = np.where(liq[:, :, None], 1., np.nan); breadth = np.nanmean(lq * (L.chg > 0), 0) * 100; bvw = np.nanmean(lq * (c > vw), 0) * 100; every = lambda a: np.broadcast_to(a[None], (S, K, NBAR)); ind = np.array([json.load(open(MOM / 'industry.json')).get(str(q)) or '?' for q in X.syms]) if False else None
    IND = json.load(open(MOM / 'industry.json')); ind = np.array([IND.get(str(q)) or '?' for q in X.syms]); peers = np.zeros(L.on.shape)
    for g in set(ind) - {'?'}: q = np.flatnonzero(ind == g); peers[q] = L.on[q].sum(0)[None] - L.on[q]
    step = np.abs(np.diff(c, axis=2, prepend=c[:, :, :1])); eff = np.full(c.shape, np.nan); hist = (L.macd - L.macds) / atr
    for b in range(12, NBAR): eff[:, :, b] = (c[:, :, b] - c[:, :, b - 12]) / np.maximum(step[:, :, b - 11:b + 1].sum(2), 1e-9)
    F = dict(chg=L.chg, gap=e((o[:, :, 0] / X.prev[:, T] - 1) * 100), r1=e(D['r1']), r5=e(D['r5']), r20=e(D['r20']), datr=e(D['datr']), nr=e(D['nr']), to_hi20=(c / e(D['hi20']) - 1) * 100, intra=e(D['intra']), night=e(D['night']), rvol=L.rvol, volx=L.volx, adx=L.adx, di=L.pdi - L.mdi, rsi=rsi,
             hist=hist, macd=L.macd / atr, e9_20=(L.e9 - L.e20) / atr, e20_50=(L.e20 - L.e50) / atr, vs_e20=(c - L.e20) / atr, vs_vwap=(c / vw - 1) * 100, vwap_atr=(c - vw) / atr, off_high=(dh - c) / atr, off_low=(c - dl) / atr, spot=(c - dl) / np.maximum(dh - dl, 1e-9), m30=(c / prv(c, 6) - 1) * 100, m60=(c / prv(c, 12) - 1) * 100, eff=eff,
             width=(hh6 - ll6) / atr, boll=(c - sma) / np.maximum(sd, 1e-9), body=(c - o) / np.maximum(h - l, 1e-9), atr_pct=atr / c * 100, move_atr=L.chg / e(D['datr']), nifty=every(nch), nifty_tw=every(ntw), nifty30=every(n30), breadth=every(breadth), bvwap=every(bvw), rs=L.chg - nch[None], peers=peers, rank=L.rank, runs=runs * (TFM / 5), adtv=np.log10(np.maximum(X.adtv[:, T], .1))[:, :, None] * J)
    chg3, chg1 = (c / prv(c, 3) - 1) * 100, (c / prv(c, 1) - 1) * 100; sec = np.full(c.shape, np.nan); sec_d = sec.copy(); sec30 = sec.copy(); m6 = F['m30']
    for g in set(ind) - {'?'}:
        q = np.flatnonzero(ind == g)
        if len(q) < 4: continue
        for src, dst in ((chg3, sec), (L.chg, sec_d), (m6, sec30)): z_ = np.nan_to_num(src[q]); dst[q] = (z_.sum(0)[None] - z_) / (len(q) - 1)
    n5 = np.full(L.n_c.shape, np.nan); n5[:, 1:] = (L.n_c[:, 1:] / L.n_c[:, :-1] - 1) * 100; first15 = np.where(np.arange(NBAR) >= OR, (c[:, :, OR - 1] / o[:, :, 0] - 1)[:, :, None] * 100, np.nan)
    F.update(last5=chg1, last15=chg3, sector15=sec, sector_day=sec_d, sector30=sec30, vs_sector=L.chg - sec_d, lag15=sec - chg3, nifty5=every(n5), first15=first15, open_move=(c / o[:, :, :1] - 1) * 100, on=L.on.astype(float)); F['runs'] = F['runs']
    dip = lambda a, n: np.nan_to_num(roll(a.astype(float), n, np.max, skip=0)) > 0; r_, up = rsi, L.e9 > L.e20; red = c < o; sq = sd / atr
    TL = dict(any_up=c > o, orb=cross(c, orh), day_high=c > dhp, pdh=cross(c, pdh), high30=c > hh6, high60=c > hh12, base30=(c > hh6) & (hh6 - ll6 <= 3 * atr), macd_x=cross(L.macd, L.macds), ema9_20=cross(L.e9, L.e20), ema20_50=cross(L.e20, L.e50), pull20=up & dip(l <= L.e20, 3) & (c > L.e9) & (prv(c) <= prv(L.e9)), pull9=up & (l <= L.e9) & (c > L.e9) & (c > o),
              vwap_bounce=(l <= vw) & (c > vw) & (c > o) & (prv(c) > prv(vw)), vwap_back=cross(c, vw), rsi50=(r_ > 50) & (prv(r_) <= 50), rsi60=(r_ > 60) & (prv(r_) <= 60), rsi_dip=(prv(r_) < 40) & (r_ > prv(r_)) & (c > o), first=L.on & (runs == 1), adx20=(L.adx > 20) & (prv(L.adx) <= 20) & (L.pdi > L.mdi), band=(c > sma + 2 * sd) & (prv(c) <= prv(sma + 2 * sd)),
              squeeze=(c > sma + 2 * sd) & (prv(sq) < 1), red3=red & prv(red.astype(float)).astype(bool) & prv(red.astype(float), 2).astype(bool), spike=(L.volx >= 3) & (c > o), inside=(prv(h) < prv(h, 2)) & (prv(l) > prv(l, 2)) & (c > prv(h)), engulf=(prv(c) < prv(o)) & (c > prv(o)) & (o <= prv(c)))
    TS = dict(any_dn=c < o, orb=below(c, orl), day_low=c < dlp, pdl=below(c, pdl), low30=c < ll6, low60=c < ll12, base30=(c < ll6) & (hh6 - ll6 <= 3 * atr), macd_x=below(L.macd, L.macds), ema9_20=below(L.e9, L.e20), ema20_50=below(L.e20, L.e50), pull20=~up & dip(h >= L.e20, 3) & (c < L.e9) & (prv(c) >= prv(L.e9)), vwap_rej=(h >= vw) & (c < vw) & (c < o) & (prv(c) < prv(vw)), vwap_lost=below(c, vw),
              rsi70=(prv(r_) >= 70) & (r_ < 70), rsi50=(r_ < 50) & (prv(r_) >= 50), first=L.on & (runs == 1) & (c < o), stretch=(c / vw - 1 > .01) & (c < o), band=(prv(c) > prv(sma + 2 * sd)) & (c < sma + 2 * sd), green3=~red & prv((~red).astype(float)).astype(bool) & prv((~red).astype(float), 2).astype(bool), spike=(L.volx >= 3) & (c < o), fail_high=(h > dhp) & (c < dhp) & (c < o), engulf=(prv(c) > prv(o)) & (c < prv(o)) & (o >= prv(c)))
    grid = np.isin(L.end, [5, 15, 30, 45, 60, 75, 90, 105, 120, 150, 180, 210, 240, 270, 300]); px_ok = (c >= 50) & (c <= 10000); ok = (X.adtv[:, T] >= 30)[:, :, None] & px_ok & np.isfinite(atr) & (atr > 0) & grid; s, k, b = np.nonzero(ok); a = L.end[b] + 1; print(f'{name}: {K} days, {len(s):,} moments')
    M = L.m.astype(np.float32); O_, H_, L_ = (np.ascontiguousarray(M[..., q]) for q in range(3)); out = dict(day=k + offset, sym=np.searchsorted(SY, X.syms[s]), bar=b, a=a, atr=atr[s, k, b], on=L.on[s, k, b], date=L.dates[k])
    e0 = O_[s, k, a]
    for h_ in (30, 60, 120, 999): out[f'r{h_}'] = ((O_[s, k, np.minimum(a + h_, LAST)] / e0 - 1) * 100).astype(np.float32)
    for tag, side in (('L', 1), ('S', -1)): out['ent' + tag], out['px' + tag], out['xm' + tag] = outcomes(O_, H_, L_, s, k, a, atr[s, k, b], PLANS[[1, 11, 19]], side)
    out['X'] = np.stack([np.asarray(v)[s, k, b] for v in F.values()], 1).astype(np.float32); return out, list(F), list(TL), list(TS)

if __name__ == '__main__':
    t = time.time(); SY = np.unique(np.r_[np.load(MOM / 'cube.npz')['syms'], np.load(EXT / 'filled.npz')['syms']]); A, fn, tl, ts = period('autumn 2025', EXT / 'filled.npz', EXT / 'scan.npz', EXT / 'daily_feat.npz', EXT / 'raw', 0); print(f'{time.time() - t:.0f}s')
    B, *_ = period('December month', MOM / 'cube.npz', MOM / 'scan.npz', MOM / 'daily_feat.npz', MOM / 'raw', 56); R = {k: np.concatenate([A[k], B[k]]) for k in A}
    ix = {q: i for i, q in enumerate(fn)}; order = np.lexsort((-np.nan_to_num(R['X'][:, ix['rvol']]), R['a'], R['day'])); np.savez(C / 'universe.npz', **{k: v[order] for k, v in R.items()}); json.dump(dict(features=fn, long=tl, short=ts, syms=[str(q) for q in SY]), open(C / 'names_uni.json', 'w')); print(f'{len(order):,} moments, {len(fn)} readings, {len(tl)} buy and {len(ts)} short entries, saved in {time.time() - t:.0f}s')
