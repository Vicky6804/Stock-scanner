"""Before any price is loaded: which list each date gets, what changed by August, and whose ISIN changed since (splits)."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import csv, io, json, time
from datetime import date, timedelta
from pathlib import Path
import requests
C = Path(__file__).resolve().parent; cat = json.load(open(REPO / 'data/archive-nse/catalog.json', encoding='utf-8'))['symbols']
early, june = (json.load(open(C / f'{n}.json')) for n in ('20250106', '20250616')); saved = [date(2025, 1, 6), date(2025, 6, 16), date(2026, 1, 7), date(2026, 12, 24)]
pick = lambda d: min(saved, key=lambda x: abs((x - d).days)); d = date(2025, 1, 1); last = None
while d <= date(2025, 12, 23):
    if pick(d) != last: last = pick(d); print('from', d, 'the list used is', last)
    d += timedelta(1)
aug = C / 'dl/n500_20250815.csv'
for k in range(5):
    if aug.exists(): break
    r = requests.get('https://web.archive.org/web/20250815235304id_/https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv', timeout=60)
    if r.status_code == 200 and 'Symbol' in r.text: aug.write_text(r.text, encoding='utf-8')
    else: time.sleep(5)
rd = lambda f: {x['Symbol'].strip(): x['ISIN Code'].strip() for x in csv.DictReader(io.StringIO((C / 'dl' / f).read_text(encoding='utf-8').lstrip('\ufeff'))) if x.get('Symbol')}
a, j = rd('n500_20250815.csv'), rd('n500_20250616.csv'); print('June to August copy: left', sorted(set(j) - set(a)), '| joined', sorted(set(a) - set(j)))
ch = {s: (j[s], cat[s].split('|')[1]) for s in j if s in cat and cat[s].split('|')[1] != j[s]}; print(len(ch), 'stocks have a different ISIN today than in June 2025:', ch)
json.dump(ch, open(C / 'isin_changed.json', 'w'))
