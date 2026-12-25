"""NIFTY 500 members as they were in autumn 2025 (web archive), so today's winners are not smuggled into the past."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import csv, io, json, sys
from pathlib import Path
import requests
OUT = Path(sys.argv[1]); cat = json.load(open(REPO / 'data/archive-nse/catalog.json', encoding='utf-8'))['symbols']
now = set(json.load(open(OUT.parent / 'mom' / 'industry.json')))
for u in ('https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv', 'https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv', 'https://niftyindices.com/IndexConstituent/ind_nifty500list.csv', 'https://archives.nseindia.com/content/indices/ind_nifty500list.csv'):
    try:
        cdx = requests.get('https://web.archive.org/cdx/search/cdx', params=dict(url=u, **{'from': '20250901', 'to': '20260228'}, output='json', filter='statuscode:200', limit=20), timeout=40).json()
    except Exception as e: print(u, 'index failed', type(e).__name__); continue
    stamps = [r[1] for r in cdx[1:]]; print(u.split('/')[2], 'copies:', stamps)
    for st in stamps:
        try: txt = requests.get(f'https://web.archive.org/web/{st}id_/{u}', timeout=40).text.lstrip('\ufeff')
        except Exception as e: print(' ', st, type(e).__name__); continue
        rows = [r for r in csv.DictReader(io.StringIO(txt)) if r.get('Symbol')]
        if len(rows) > 450:
            old = {r['Symbol'].strip() for r in rows}; have = sorted(s for s in old if s in cat); json.dump(dict(stamp=st, source=u, symbols=have, missing=sorted(old - set(cat)), all=len(old)), open(OUT / 'members.json', 'w'))
            print(f'  using the copy of {st[:8]}: {len(old)} members, {len(have)} still have price data, missing {sorted(old - set(cat))}'); print(f'  {len(old - now)} of them are no longer in the index today; {len(now - old)} of today\'s members were not in it then'); sys.exit()
print('no archived list found')
