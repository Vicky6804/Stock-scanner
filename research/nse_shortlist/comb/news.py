"""Company announcements with their release time, only for the days already used, only for stocks in the replay."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import json, sys, time
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(REPO))
from app.nse_session import NSEClient, ROOT
C = Path(__file__).resolve().parent; syms = set(json.load(open(C / 'names.json'))['syms']); out = []; bad = []; t = time.time(); f = C / 'news.json'
days = [date(2025, 9, 30) + timedelta(i) for i in range(85)] + [date(2026, 11, 24) + timedelta(i) for i in range(31)]
c = NSEClient()
with c.session:
    c.session.get(ROOT, timeout=(4, 10)).raise_for_status()
    for n, d in enumerate(days):
        for k in range(3):
            try:
                r = c.session.get(ROOT + '/api/corporate-announcements', params=dict(index='equities', from_date=f'{d:%d-%m-%Y}', to_date=f'{d:%d-%m-%Y}'), timeout=(5, 40)); r.raise_for_status(); rows = r.json(); rows = rows if isinstance(rows, list) else rows.get('data', []); break
            except Exception as e:
                time.sleep(3 + 4 * k); rows = None
                try: c.session.get(ROOT, timeout=(4, 10))
                except Exception: pass
        if rows is None: bad.append(str(d)); continue
        out += [dict(s=x['symbol'], t=x.get('exchdisstime') or x.get('an_dt'), d=x.get('desc'), x=(x.get('attchmntText') or '')[:300]) for x in rows if x.get('symbol') in syms]
        if n % 30 == 29: print(f'{n + 1} of {len(days)} days, {len(out):,} announcements, {time.time() - t:.0f}s', flush=True)
        time.sleep(.35)
json.dump(out, open(f, 'w')); print(f'{len(out):,} announcements for {len({x["s"] for x in out})} stocks, failed days: {bad}, {time.time() - t:.0f}s')
