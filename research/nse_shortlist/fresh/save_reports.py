import json, sys, time, requests
B = 'http://127.0.0.1:8010/api/nse'; team = next(a for a in requests.get(B + '/algos', timeout=60).json() if a['strategy']['template'] == 'team'); print(team['name'], '|', team['tested']['verdict'])
for name, a, b in (('Team on unseen days: Jan-Jun 2025', '2025-01-01', '2025-06-30'), ('Team on unseen days: Jul-Sep 2025', '2025-07-01', '2025-09-30')):
    t = time.time(); r = requests.post(B + '/backtests', json=dict(algo_id=team['id'], start=a, end=b, name=name, note='Tested once with the rules frozen on 24 Dec 2026', save=True), timeout=560); j = r.json()
    print(r.status_code, name, j.get('daily') or j, len(j.get('trades', [])), 'trades', f"{j['overall']['total_pnl']:+.0f} rupees" if 'overall' in j else '', f'{time.time() - t:.0f}s', flush=True)
