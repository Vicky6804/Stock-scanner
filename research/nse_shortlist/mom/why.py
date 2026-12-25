from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, sys
import numpy as np
sys.path.insert(0, str(REPO))
from datetime import date, datetime, timedelta
from app import scanner as sc
from scan import Data, scan_day, OUT
X = Data(); d = X.D - 1; ix = {str(s): i for i, s in enumerate(X.syms)}
snap = {q['symbol']: q for q in json.load(open(OUT / 'snapshot_24dec.json'))}
live = [r['symbol'] for r in json.load(open(OUT / 'live_scan_24dec.json'))['indian_stocks']]
def names(R, b=74): m = R['rank'][:, b]; return [str(X.syms[s]) for s in np.argsort(m) if m[s] < 99]
R0 = scan_day(X, d); a = names(R0)
print('names that differ: price at 15:29 candle vs final NSE price (after the closing auction)')
for s in sorted(set(live) ^ set(a)):
    i = ix[s]; q = snap[s]; print(f"  {s:11} 15:29 {X.c[i, d, 74]:9.2f} ({X.chg[i, d, 74]:+.2f}%)  final {q['price']:9.2f} ({q['change_pct']:+.2f}%)  {'only live' if s in live else 'only replay'}")
mv = np.array([abs(snap[str(s)]['price'] / X.c[i, d, 74] - 1) * 100 for i, s in enumerate(X.syms)])
print(f'closing auction moved the price: median {np.median(mv):.2f}%, more than 0.1% in {(mv > .1).sum()} of {len(mv)} stocks')
# swap in the exchange's final price, change, VWAP and turnover; keep my candles for everything else
Y = Data()
for i, s in enumerate(Y.syms):
    q = snap[str(s)]; keep = Y.c[i, d, 74]
    Y.chg[i, d, 74] = q['change_pct']; Y.vwap[i, d, 74] = q['vwap']; Y.value[i, d, 74] = q['turnover_cr'] * 1e7
px_final = np.array([snap[str(s)]['price'] for s in Y.syms])
import scan as mod
src = mod.scan_day
def patched(Z, dd):
    c = Z.c; Z.c = c.copy(); r = None
    # price used for tests = final price, candles unchanged: evaluate by overriding px through a tiny copy of the closing column
    Z._px = px_final; return src(Z, dd)
import inspect
code = inspect.getsource(mod.scan_day).replace("c, h, v, px = X.c[:, d], X.h[:, d], X.v[:, d], X.c[:, d]", "c, h, v = X.c[:, d], X.h[:, d], X.v[:, d]; px = X.c[:, d].copy(); px[:, 74] = PXF")
ns = dict(mod.__dict__, PXF=px_final); exec(code, ns)
R1 = ns['scan_day'](Y, d); b = names(R1)
print(f"with the final NSE price: {len(set(b) & set(live))} of 20 match | only live {sorted(set(live) - set(b))} | only replay {sorted(set(b) - set(live))}")
# average daily value, Yahoo (scanner) vs Upstox (replay), all stocks
ad = sc._average_daily_value([str(s) for s in X.syms], date(2026, 12, 24), 20)
pair = [(s, ad[s], float(X.adtv[i, d])) for s, i in ix.items() if s in ad]
r = np.array([b_ / a_ for _, a_, b_ in pair]); flip = [(s, round(a_, 1), round(b_, 1)) for s, a_, b_ in pair if (a_ >= 30) != (b_ >= 30)]
print(f'average daily value replay/scanner: median {np.median(r):.3f}, within 5% for {(abs(r - 1) < .05).mean() * 100:.0f}% of stocks; pass/fail of the 30 Cr rule differs for {len(flip)}: {flip[:8]}')
print('largest differences:', sorted([(s, round(a_), round(b_)) for s, a_, b_ in pair if abs(b_ / a_ - 1) > .25], key=lambda x: -abs(x[2] - x[1]))[:8])
