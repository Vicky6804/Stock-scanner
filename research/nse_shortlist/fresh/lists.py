"""Archived copies of the NIFTY 500 list for January to September 2025 (the index changes at the end of March and September)."""
import csv, io, json, time
from pathlib import Path
import requests
C = Path(__file__).resolve().parent; out = {}
urls = ('https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv', 'https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv', 'https://niftyindices.com/IndexConstituent/ind_nifty500list.csv', 'https://archives.nseindia.com/content/indices/ind_nifty500list.csv', 'https://www1.nseindia.com/content/indices/ind_nifty500list.csv')
stamps = []
for u in urls:
    for k in range(3):
        try: cdx = requests.get('https://web.archive.org/cdx/search/cdx', params=dict(url=u, **{'from': '20240915', 'to': '20251031'}, output='json', filter='statuscode:200', limit=60), timeout=45).json(); break
        except Exception as e: cdx = []; time.sleep(4)
    stamps += [(r[1], u, r[5]) for r in cdx[1:]]
for st, u, dig in sorted(stamps): print(st, u.split('/')[2], dig[:8])
json.dump(sorted(stamps), open(C / 'stamps.json', 'w'))
