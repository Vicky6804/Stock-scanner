from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import sys
sys.path.insert(0, str(REPO))
from datetime import date, datetime
import numpy as np
from app import nse_shortlist as N, nse_algo as A
from app.nse_presets import PRESETS
now = datetime.now(N.IST); F, _ = N.prepare(date(2025, 10, 1), date(2025, 10, 31), 5, now); N.replay(F)
i = F.symbols.index('MRPL'); d = F.days.index(date(2025, 10, 24)); bars, at = N.candles_for(F, i, max(0, d - 12), d, {d: np.full((len(F.symbols), 75), np.nan)})
s = A.Algo(**PRESETS[0]['algo']).strategy; k = at[d, 21]
for c in s.long_entry: x, y = A.series(bars, c.left, '5m')[k], A.series(bars, c.right, '5m')[k]; print(f'{A.label(c.left):28} {c.op} {A.label(c.right):24} {x!r:24} {y!r:24}', (x > y) if c.op == '>' else (x < y))
print('listed', F.rank[i, d, 18:24], 'prev', F.prev[i, d], 'close', bars[k]['c'])
