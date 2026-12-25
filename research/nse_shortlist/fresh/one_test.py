"""The one test: the frozen team on one quarter of January-September 2025, through the platform's own backtest. Usage: one_test.py start end slippage out.json"""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import hashlib, json, sys, time
from datetime import date, datetime
from pathlib import Path
sys.path.insert(0, str(REPO)); C = Path(__file__).resolve().parent
from app import nse_algo as A, nse_shortlist as X
saved = json.load(open(REPO / 'data/nse_studio.json', encoding='utf-8'))['algos']; raw = next(a for a in saved if a.get('strategy', {}).get('template') == 'team' and a['name'] == 'Shortlist team: 6 strategies, one account')
algo = A.Algo(**{k: v for k, v in raw.items() if k in A.Algo.model_fields}); team = A.team_of(algo, saved); slip = float(sys.argv[3])
if slip != .04:
    for lv in (algo.entry_slippage, algo.exit_slippage): lv.value = slip
t = time.time(); r = X.backtest(algo, date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2]), team=team); r['settings'] = algo.model_dump(); json.dump(r, open(sys.argv[4], 'w'), default=str); print(sys.argv[1], sys.argv[2], slip, 'finished,', len(r['days']), 'sessions,', f'{time.time() - t:.0f}s', r['notes'], flush=True)
