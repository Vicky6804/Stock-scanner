"""Is the January-September 2025 data sound? Looks only at candles and lists, never at a trade."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, sys
from datetime import date, datetime
import numpy as np
sys.path.insert(0, str(REPO))
from app import nse_shortlist as X, archive_nse
L = json.load(open(sys.argv[1])); syms = L['symbols']; test = [date.fromisoformat(d) for d in L['test']]; ch = [date.fromisoformat(d) for d in L['chosen']]
now = datetime.now(X.IST); mem = X.membership(test, now); keys = archive_nse.instrument_keys(now); daily = X.daily_candles(syms, test[0], test[-2], keys)
st = {d: X._stored(d) for d in ch}; print('sessions without normal trading (left out):', [str(d) for d in ch if not st[d]])
days = [d for d in test if st[d]]; print(len(days), 'sessions to trade')
O = np.full((len(syms), len(days), 4), np.nan); tr = np.zeros((len(syms), len(days)), int)
for k, d in enumerate(days):
    M = X.load_session(d, syms); ok = np.isfinite(M[..., 3]); tr[:, k] = ok.sum(1); has = ok.any(1); M = np.where(np.isfinite(M), M, np.nan)
    with np.errstate(all='ignore'): O[has, k] = np.stack([M[has][np.arange(has.sum()), ok[has].argmax(1), 0], np.nanmax(M[has, :, 1], 1), np.nanmin(M[has, :, 2], 1), M[has][np.arange(has.sum()), 374 - ok[has][:, ::-1].argmax(1), 3]], 1)
inm = np.array([[s in mem[d][0] for d in days] for s in syms]); print('members per day with minute candles:', int((inm & (tr > 0)).sum(0).min()), 'to', int((inm & (tr > 0)).sum(0).max()), 'of', int(inm.sum(0).min()), 'to', int(inm.sum(0).max()))
gone = [(s, int((inm[i] & (tr[i] == 0)).sum())) for i, s in enumerate(syms) if (inm[i] & (tr[i] == 0)).any()]; print(len(gone), 'member stocks miss candles on some days:', sorted(gone, key=lambda x: -x[1])[:25])
D = np.full((len(syms), len(days), 4), np.nan); num = [X._num(d) for d in days]; P = np.full((len(syms), len(days)), np.nan)
for i, s in enumerate(syms):
    dd, px = daily.get(s, (np.zeros(0, int), np.zeros((0, 5)))); at = {int(x): k for k, x in enumerate(dd)}
    for k, n in enumerate(num):
        if n in at: D[i, k] = px[at[n], :4]
        j = int(np.searchsorted(dd, n)); P[i, k] = px[j - 1, 3] if j else np.nan
with np.errstate(all='ignore'):
    r = O[..., 3] / D[..., 3]; bad = np.argwhere(abs(r - 1) > .03); print('minute close vs official daily close: median', round(float(np.nanmedian(r)), 5), '| more than 3% apart on', len(bad), 'stock-days'); by = {}
    for i, k in bad: by.setdefault(syms[i], []).append((str(days[k]), round(float(r[i, k]), 3)))
    print('  stocks:', {s: (len(v), v[0], v[-1]) for s, v in list(by.items())[:20]})
    g = O[..., 0] / P - 1; big = np.argwhere(inm & (abs(g) > .12)); print('opening gaps over 12% against the previous daily close:', [(syms[i], str(days[k]), f'{g[i, k] * 100:+.0f}%') for i, k in big][:40])
nod = inm & (tr > 0) & ~np.isfinite(D[..., 3]); print('member stock-days with minutes but no daily candle:', int(nod.sum()), [syms[i] for i in np.flatnonzero(nod.any(1))][:15])
