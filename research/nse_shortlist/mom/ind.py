import csv, io, json
import requests
from scan import OUT
for u in ('https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv', 'https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv'):
    try:
        r = requests.get(u, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'text/csv,*/*'}, timeout=20)
        rows = list(csv.DictReader(io.StringIO(r.text.lstrip('\ufeff'))))
        m = {x['Symbol'].strip(): x['Industry'].strip() for x in rows if x.get('Symbol') and x.get('Industry')}
        print(u, r.status_code, len(m), 'stocks', len(set(m.values())), 'industries')
        if len(m) > 400: json.dump(m, open(OUT / 'industry.json', 'w')); break
    except Exception as e: print(u, type(e).__name__, str(e)[:100])
