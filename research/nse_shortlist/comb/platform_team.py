"""The frozen team through the platform's own backtest, on the days already used, next to the fast engine used for the search."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, pickle, sys, time, warnings
from datetime import date, datetime
from pathlib import Path
warnings.filterwarnings('ignore'); sys.path.insert(0, str(REPO)); C = Path(__file__).resolve().parent; sys.path.insert(0, str(C))
import numpy as np
from app import nse_algo as A, nse_presets as P, nse_shortlist as N
rows = [dict(A.Algo(**p['algo']).model_dump(), id=p['key']) for p in P.TEAM['members']]; squad = A.Algo(**{**P.TEAM['algo'], 'strategy': dict(P.TEAM['algo']['strategy'], members=[r['id'] for r in rows])}); members = A.team_of(squad, rows); out = {}
from team5 import *
s = Mine(); parts = [s.signals(r) for r in pickle.load(open(C / 'frozen_team.pkl', 'rb'))]; fast, n = play(parts)
for name, a, b, sl in (('autumn', date(2025, 10, 1), date(2025, 12, 23), slice(0, 56)), ('month', date(2026, 11, 25), date(2026, 12, 24), slice(56, 78))):
    t = time.time(); r = N.backtest(squad, a, b, team=members); out[name] = r; d = np.array([x['pct'] for x in r['days']]); o = r['overall']; f = fast[sl]; per = [len({t_['symbol'] for t_ in r['trades'] if datetime.fromtimestamp(t_['entry_time'] / 1000, N.IST).date().isoformat() == x['date']}) for x in r['days']]
    print(f"{name}: platform {r['daily']} | {o['trades']} trades, {o['trades'] / len(d):.1f} a day in {np.mean(per):.1f} stocks, total {o['return_pct']:+.1f}%, PF {o['profit_factor']}, drawdown {o['max_drawdown_pct']}% | fast engine {f.mean():+.2f}% a day, day-by-day correlation {np.corrcoef(d, f)[0, 1]:.3f}, biggest day gap {abs(d - f).max():.2f} | {time.time() - t:.0f}s")
    for q in r['strategies']: print('    ', q)
json.dump(out, open(C / 'platform_team.json', 'w'))
