import sys; sys.path.insert(0, '.')
import yfinance as yf
from app.quant.nse_intraday import simulate_nse_intraday, _ist
sym = sys.argv[1]
df = yf.Ticker(sym).history(period='60d', interval='5m', auto_adjust=False, actions=False)
bars = []
for t, r in df.iterrows():
    ms = int(t.timestamp() * 1000)
    bars.append(dict(open_time=ms, end_time=ms + 299999, open=round(r.Open, 2), high=round(r.High, 2), low=round(r.Low, 2), close=round(r.Close, 2)))
sig = []; day = None
for b in bars:
    t = _ist(b['open_time'])
    if t.date() != day: day, hi, n = t.date(), b['high'], 0
    n += 1
    if n <= 3: hi = max(hi, b['high']); sig.append({}); continue
    sig.append(dict(long_entry=b['close'] > hi))
r = simulate_nse_intraday(bars, sig, dict(capital='100000', leverage='5', risk_pct='0.5', stop_pct='0.5', target_pct='1', slippage_bps='5', max_trades_per_day=1))
print(sym, len(bars), 'bars'); [print(f'  {k}: {v}') for k, v in r['summary'].items()]
