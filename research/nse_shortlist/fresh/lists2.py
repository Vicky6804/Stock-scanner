import requests, time
from pathlib import Path
C = Path(__file__).resolve().parent
def cdx(u, a, b, **kw):
    for k in range(4):
        try:
            r = requests.get('https://web.archive.org/cdx/search/cdx', params={'url': u, 'from': a, 'to': b, 'output': 'json', 'limit': 80, **kw}, timeout=60)
            if r.status_code == 200: return (r.json() or [])[1:] if r.text.strip() else []
            err = r.status_code
        except Exception as e: err = type(e).__name__
        time.sleep(5)
    return f'failed ({err})'
for u in ('nsearchives.nseindia.com/content/indices/ind_nifty500list.csv', 'archives.nseindia.com/content/indices/ind_nifty500list.csv', 'www1.nseindia.com/content/indices/ind_nifty500list.csv', 'www.nseindia.com/content/indices/ind_nifty500list.csv', 'niftyindices.com/IndexConstituent/ind_nifty500list.csv'):
    r = cdx(u, '20240901', '20250415'); print(u, '->', r if isinstance(r, str) else [(x[1], x[4]) for x in r]); time.sleep(1)
for u in ('nsearchives.nseindia.com/content/press/ind_prs2102', 'niftyindices.com/Press_Release/ind_prs2102', 'nsearchives.nseindia.com/content/indices/ind_prs2102', 'niftyindices.com/Press_Release/ind_prs'):
    r = cdx(u, '20250201', '20250501', matchType='prefix'); print(u + '*', '->', r if isinstance(r, str) else [(x[1], x[2].split('/')[-1], x[4]) for x in r][:20]); time.sleep(1)
for u in ('https://www.niftyindices.com/Press_Release/ind_prs21022025.pdf', 'https://niftyindices.com/Press_Release/ind_prs21022025.pdf', 'https://nsearchives.nseindia.com/content/press/ind_prs21022025.pdf', 'https://nsearchives.nseindia.com/content/indices/ind_prs21022025.pdf'):
    try: r = requests.get(u, timeout=30, headers={'User-Agent': 'Mozilla/5.0'}); print(u, r.status_code, r.headers.get('content-type'), len(r.content), r.content[:5]); (C / 'prs.pdf').write_bytes(r.content) if r.content[:4] == b'%PDF' else None
    except Exception as e: print(u, type(e).__name__)
