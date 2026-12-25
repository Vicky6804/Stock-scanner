"""Two member lists for the platform: the archived copy of 16 Jun 2025, and the one in force before 28 Mar 2025 (that copy with NSE's announced changes undone)."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import csv, io, json, re, time
from pathlib import Path
import requests
C = Path(__file__).resolve().parent; cat = json.load(open(REPO / 'data/archive-nse/catalog.json', encoding='utf-8'))['symbols']; by_isin = {v.split('|')[1]: k for k, v in cat.items()}
for k in range(5):
    r = requests.get('https://web.archive.org/web/20250616113621id_/https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv', timeout=60)
    if r.status_code == 200 and 'Symbol' in r.text: break
    time.sleep(5)
(C / 'dl/n500_20250616.csv').write_text(r.text, encoding='utf-8'); rows = [x for x in csv.DictReader(io.StringIO(r.text.lstrip('\ufeff'))) if x.get('Symbol')]; print('16 Jun 2025 copy:', len(rows), 'rows,', rows[0])
isin = {x['Symbol'].strip(): x['ISIN Code'].strip() for x in rows}; june = set(isin)
t = (C / 'dl/prs21022025.txt').read_text(encoding='utf-8'); part = t[t.index('b) Nifty 500'):t.index('c) Nifty 100')]; a, b = part.split('being included:'); sym = lambda x: re.findall(r'^\d+ .*?\s([A-Z0-9&-]+)\s*$', x, re.M); out, inn = sym(a), sym(b.split('The above')[0]); print('announced for 28 Mar 2025:', len(out), 'out,', len(inn), 'in; the ones that came in are on the June copy:', sum(x in june for x in inn), [x for x in inn if x not in june], '; the ones that left are not:', [x for x in out if x in june])
early = (june - set(inn)) | set(out); early.discard('RAYMONDLSL'); print('list before 28 Mar 2025:', len(early))
def now(s):                                             # today's symbol for a stock that was renamed since
    if s in cat: return s
    i = isin.get(s); return by_isin.get(i, s) if i else s
for name, L in (('20250106', early), ('20250616', june)):
    L2 = sorted({now(s) for s in L}); ren = {s: now(s) for s in L if now(s) != s}; miss = [s for s in L2 if s not in cat]; print(f'{name}: {len(L2)} stocks; renamed since: {ren}; no price data today: {miss}'); json.dump(L2, open(C / f'{name}.json', 'w'))
