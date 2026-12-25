"""Builds minute and 5-minute cubes [stock, session, slot] from the raw npz files."""
import json, sys, time
from pathlib import Path
import numpy as np
OUT = Path(__file__).resolve().parent; RAW = OUT / 'raw'

def build():
    syms = sorted(p.stem for p in RAW.glob('*.npz') if p.stem != 'NIFTY')
    nz = np.load(RAW / 'NIFTY.npz')
    reg = (nz['m'] >= 0) & (nz['m'] < 375)
    days = np.array([d for d in np.unique(nz['day'][reg]) if (nz['day'][reg] == d).sum() >= 300], np.int32)   # full sessions only (drops Muhurat)
    D = len(days); S = len(syms); pos = {d: i for i, d in enumerate(days)}
    M = np.full((S + 1, D, 375, 5), np.nan, np.float64)
    for si, sym in enumerate(syms + ['NIFTY']):
        z = np.load(RAW / f'{sym}.npz')
        ok = (z['m'] >= 0) & (z['m'] < 375) & np.isin(z['day'], days)
        di = np.array([pos[d] for d in z['day'][ok]], int)
        px = z['px'][ok].copy()
        px[:, 1] = px[:, [0, 1, 3]].max(1); px[:, 2] = px[:, [0, 2, 3]].min(1)      # high/low must contain open and close
        M[si, di, z['m'][ok]] = px
    prev = np.full((S + 1, D), np.nan); adtv = np.full((S + 1, D), np.nan)
    ph = prev.copy(); pl = prev.copy()
    for si, sym in enumerate(syms + ['NIFTY']):
        z = np.load(RAW / f'{sym}.npz'); dd, dp = z['dday'], z['dpx']
        for i, d in enumerate(days):
            k = np.searchsorted(dd, d)                                            # daily candles strictly before this session
            if k < 1: continue
            prev[si, i], ph[si, i], pl[si, i] = dp[k - 1, 3], dp[k - 1, 1], dp[k - 1, 2]
            w = dp[max(0, k - 20):k]
            if len(w) >= 10: adtv[si, i] = (w[:, 3] * w[:, 4]).mean() / 1e7         # same formula as the scanner: close x volume, INR crore
    np.savez(OUT / 'cube.npz', syms=np.array(syms), days=days, M=M.astype(np.float32), prev=prev, adtv=adtv, ph=ph, pl=pl)
    return syms, days, M, prev, adtv

if __name__ == '__main__':
    t = time.time(); syms, days, M, prev, adtv = build()
    print(len(syms), 'stocks;', len(days), 'full sessions', days[0], '->', days[-1], f'{time.time() - t:.0f}s')
    o = M[:-1, :, :, 0]; have = np.isfinite(o)
    print('missing minutes % (listed stocks):', round(100 * (1 - have[have.any((1, 2))].mean()), 3))
    first = np.array([np.flatnonzero(h.any(1))[0] if h.any() else -1 for h in have])
    print('stocks that listed after the first session:', [(syms[i], int(days[f])) for i, f in enumerate(first) if f != 0])
    v = M[:-1, :, :, 4]
    late = np.nansum(v[:, :, 360:374], axis=2); tot = np.nansum(v, axis=2)
    frozen = ((late == 0) & (tot > 0)).sum(0)
    print('stocks with no trades 15:15-15:28, by day:', {int(d): int(n) for d, n in zip(days, frozen) if n > 5})
    jump = np.abs(M[:-1, :, 0, 0] / prev[:-1] - 1)
    print('overnight gaps over 15% (possible corporate actions):', [(syms[a], int(days[b]), round(float(jump[a, b]) * 100, 1)) for a, b in zip(*np.where(jump > .15))])
