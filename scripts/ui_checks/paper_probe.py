from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
import sys, tempfile, shutil
from pathlib import Path
sys.path.insert(0, str(REPO))
sys.argv=['x']
sys.path.insert(0, str(REPO / 'tests')); from test_nse_paper import at, quote
from app import nse_paper as paper
from app.nse_paper import OrderRequest
d=Path(tempfile.mkdtemp()); db=d/'p.sqlite3'
def fresh(**kw): paper.reset_account(100000, db_path=db)
def funds(): return paper.snapshot(quotes={'SBIN':quote(100)}, db_path=db)['funds']
def orders(): return [(o['id'],o['side'],o['product'],o['status'],o['note']) for o in paper.snapshot(quotes={'SBIN':quote(100)}, db_path=db)['orders']]

print('1) unfilled day order carried to the next day')
fresh(); paper.place_order(OrderRequest(symbol='SBIN', side='BUY', qty=100, order_type='LIMIT', limit_price=95, product='CNC'), quote=quote(100, 99.95, 100.05), now=at(10,0), db_path=db)
paper.match_open_orders(now=at(16,0), quotes={'SBIN': quote(100, fresh=False)}, db_path=db)
print('   after close same day:', orders(), 'available', funds()['available'])
paper.match_open_orders(now=at(10,0,23), quotes={'SBIN': quote(94, 93.95, 94)}, db_path=db)
print('   next day at 94:', orders())

print('2) MIS buy limit filling after 15:20')
fresh(); paper.place_order(OrderRequest(symbol='SBIN', side='BUY', qty=10, order_type='LIMIT', limit_price=95, product='MIS'), quote=quote(100, 99.95, 100.05), now=at(14,0), db_path=db)
paper.match_open_orders(now=at(15,25), quotes={'SBIN': quote(94, 93.95, 94)}, db_path=db)
print('   orders:', orders(), '| positions:', [(p['symbol'],p['product'],p['qty']) for p in paper.snapshot(quotes={'SBIN':quote(94)},db_path=db)['positions']])

print('3) MIS limit buy placed after market close')
fresh()
try:
    paper.place_order(OrderRequest(symbol='SBIN', side='BUY', qty=10, order_type='LIMIT', limit_price=95, product='MIS'), quote=quote(100, fresh=False), now=at(18,0), db_path=db)
    print('   accepted:', orders())
except Exception as e: print('   rejected:', e)

print('4) MIS leverage: 100,000 cash, buy 4,000 SBIN @100 (= 4 lakh, needs 80k margin at 5x)')
fresh()
try: paper.place_order(OrderRequest(symbol='SBIN', side='BUY', qty=4000, product='MIS'), quote=quote(100,99.95,100), now=at(10,0), db_path=db); print('   filled')
except Exception as e: print('   rejected:', getattr(e,'detail',e))
print('5) MIS short sell')
try: paper.place_order(OrderRequest(symbol='SBIN', side='SELL', qty=10, product='MIS'), quote=quote(100,99.95,100), now=at(10,0), db_path=db); print('   filled')
except Exception as e: print('   rejected:', getattr(e,'detail',e))

print('6) MIS position bought, square-off at 15:20 and P&L reconcile')
fresh(); paper.place_order(OrderRequest(symbol='SBIN', side='BUY', qty=100, product='MIS'), quote=quote(100,99.95,100), now=at(10,0), db_path=db)
paper.match_open_orders(now=at(15,20), quotes={'SBIN': quote(102,101.95,102.05)}, db_path=db)
f=funds(); s=paper.snapshot(quotes={},db_path=db)
print('   positions', s['positions'], '| cash', f['cash'], 'net', f['net_pnl'], '= realized', f['realized_pnl'], '- charges', f['charges'], '->', round(f['realized_pnl']-f['charges'],2))
shutil.rmtree(d, ignore_errors=True)
