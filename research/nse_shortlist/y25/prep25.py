"""January-September 2025 in the layout the search uses, one quarter at a time. The shortlist comes from the platform's own replay. No strategy is run here."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import sys, time
from datetime import date, datetime
from pathlib import Path
import numpy as np
sys.path.insert(0, str(REPO)); C = Path(__file__).resolve().parent
from app import nse_shortlist as X
q, a, b = sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3]); t = time.time(); now = datetime.now(X.IST)
F, notes = X.prepare(a, b, 5, now); X.replay(F); D = len(F.days); S = len(F.symbols); T = np.array(F.test); num = np.array([X._num(d) for d in F.days], np.int32)
M = np.full((S + 1, D, 375, 5), np.nan, np.float32); last = np.full(S, np.nan)
for d, day in enumerate(F.days):
    m = X.load_session(day, F.symbols); X.fill(m, last); c = m[:, -1, 3]; last = np.where(np.isfinite(c), c, last); M[:-1, d] = m
r = M[:-1, :, :, :4] / M[:-1, :, :1, :1]; M[-1, :, :, :4] = np.nanmean(r, 0) * 1000; M[-1, :, :, 4] = 1                                      # stands in for the index: the average stock, per minute
keys = X.archive_nse.instrument_keys(now); daily = X.daily_candles(F.symbols, F.days[T[0]], F.days[T[-1] - 1], keys); prev, adtv, ph, pl = (np.full((S + 1, D), np.nan) for _ in range(4)); out = C / q; (out / 'raw').mkdir(parents=True, exist_ok=True)
for i, s in enumerate(F.symbols):
    dd, dp = daily[s]; np.savez(out / 'raw' / f'{s}.npz', dday=dd, dpx=dp)
    for j, d in enumerate(num):
        k = int(np.searchsorted(dd, d))
        if k < 1: continue
        prev[i, j], ph[i, j], pl[i, j] = dp[k - 1, 3], dp[k - 1, 1], dp[k - 1, 2]; w = dp[max(0, k - 20):k]
        if len(w) >= 10: adtv[i, j] = (w[:, 3] * w[:, 4]).mean() / 1e7
prev[-1] = 1000; adtv[:-1][~F.member] = np.nan
np.savez(out / 'filled.npz', syms=np.array(F.symbols), days=num, M=M, prev=prev, adtv=adtv, ph=ph, pl=pl); tr = lambda A: np.ascontiguousarray(A[:, T].transpose(1, 0, 2))
np.savez(out / 'scan.npz', days=T, rank=tr(F.rank), rvol=tr(F.rvol)); np.savez(out / 'daily_feat.npz', r5=F.w5[:, T], datr=F.datr[:, T])
print(q, S, 'stocks,', D, 'sessions of which', len(T), 'to trade; listed stocks per scan', round(float((F.rank[:, T] < 99).sum(0)[:, 6:].mean()), 1), f'| prices agree with the platform: {np.nanmax(abs(prev[:-1][:, T] / F.prev[:, T] - 1)):.1e}, {np.nanmax(abs(np.where(F.member[:, T], adtv[:-1][:, T] / F.adtv[:, T] - 1, 0))):.1e} | {time.time() - t:.0f}s', flush=True)
