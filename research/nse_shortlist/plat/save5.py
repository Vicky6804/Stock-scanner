"""Runs the one-month test of the five shortlist strategies through the dashboard's own API and saves the reports."""
import json, time, urllib.request
U = 'http://127.0.0.1:8010/api/nse'
def call(path, body=None, method=None):
    r = urllib.request.Request(U + path, data=json.dumps(body).encode() if body is not None else None, headers={'Content-Type': 'application/json'}, method=method or ('POST' if body is not None else 'GET'))
    return json.load(urllib.request.urlopen(r, timeout=600))
algos = [a for a in call('/algos') if a.get('tested')]; print(len(algos), 'strategies with their tested settings')
fields = None
for a in reversed(algos):                       # the best one is saved last, so it is on top of the history
    body = {k: v for k, v in a.items() if k not in ('tested', 'updated')}; t = time.time()
    r = call('/backtests', dict(algo=body, start='2026-11-25', end='2026-12-24', save=True, name=a['name'], note='One month, each day on its own momentum shortlist'))
    o, d, m = r['overall'], r['daily'], a['tested']['month']
    print(f"{a['name']:34s} {r['timeframe']} days {d['days']} trades {o['trades']:3d} net {o['total_pnl']:10,.2f} avg/day {d['avg']:+.2f}% ({d['low']:+.2f} to {d['high']:+.2f}) green {d['green']} >=1%: {d['target']} PF {o['profit_factor']} DD {o['max_drawdown_pct'] if 'max_drawdown_pct' in o else o.get('max_drawdown')} | card says {m} | unseen shown: {'tested' in r} | {time.time() - t:.0f}s")
print(call('/backtests/b5b9718e45', method='DELETE'))          # my own trial run from earlier this evening, replaced by the saved one above
for b in call('/backtests'): print(b['id'], b['name'], b['period'], b['timeframe'], b['trades'])
