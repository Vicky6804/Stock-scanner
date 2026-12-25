"""Fixes what will be tested and how it is judged, before any January-September 2025 price is loaded."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import hashlib, json, sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(REPO)); C = Path(__file__).resolve().parent
from app import nse_presets as P
data = json.load(open(REPO / 'data/nse_studio.json', encoding='utf-8')); algos = data['algos']; algos = list(algos.values()) if isinstance(algos, dict) else algos
team = next(a for a in algos if a.get('strategy', {}).get('template') == 'team'); ids = team['strategy']['members']; mem = [next(a for a in algos if a['id'] == i) for i in ids]
skip = {'created', 'updated', 'created_at', 'updated_at', 'last_run', 'id', 'last', 'backtest', 'tested', 'result'}
clean = lambda a: {k: v for k, v in sorted(a.items()) if k not in skip}
rules = json.dumps([clean(team) | {'strategy': {**team['strategy'], 'members': [m['name'] for m in mem]}}] + [clean(m) for m in mem], sort_keys=True, ensure_ascii=False); h = hashlib.sha256(rules.encode()).hexdigest()[:16]
(C / 'frozen_rules.json').write_text(rules, encoding='utf-8')
text = f"""Written {datetime.now():%d %b %Y %H:%M:%S} IST, before any price from January to September 2025 was loaded.
Tested: the saved team "{team['name']}" with its members {[m['name'] for m in mem]}; rules hash {h}.
How: the platform's own shortlist backtest on 5-minute candles, every NSE session from 1 Jan to 30 Sep 2025, charges on, 0.04% slippage a side. One run, no changes to the rules afterwards.
Judged on: the average day in % of capital, with two standard errors either side.
  goal shown      = average at least +0.80% a day and the low end above 0
  smaller edge    = low end above 0 but average under +0.80%
  not proven      = average above 0 but the range includes 0
  failed          = average 0 or below
Also shown, not used to choose anything: each quarter, each of the six strategies, the same trades at 0.08% slippage.
"""
f = C / 'yardstick.txt'
if f.exists(): print('ALREADY FROZEN:\n' + f.read_text(encoding='utf-8')); assert h in f.read_text(encoding='utf-8'), 'the rules changed'
else: f.write_text(text, encoding='utf-8'); print(text)
print('team settings:', {k: team.get(k) for k in ('timeframe', 'capital', 'leverage', 'risk_pct', 'max_open', 'max_trades_day', 'max_loss_day', 'squareoff', 'charges', 'entry_slippage', 'exit_slippage', 'source')})
