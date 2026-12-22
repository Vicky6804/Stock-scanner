"""Offline tests for NSE paper trading (app/nse_paper.py): balances, P&L, orders and square-off."""
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

from app import nse_paper as paper
from app.nse_paper import IST, OrderRequest, charges_paise, paise


def at(hh, mm, day=22):
    return datetime(2026, 12, day, hh, mm, tzinfo=IST)  # 22 Dec 2026 is a Tuesday


def quote(ltp, bid=None, ask=None, fresh=True, symbol='SBIN'):
    return dict(symbol=symbol, name=symbol, ltp=ltp, bid=bid, ask=ask, fresh=fresh, market_open=fresh,
                change_pct=0.5, previous_close=ltp, as_of=at(10, 0).isoformat(), source='test')


class PaperTradingTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = self.dir / 'paper.sqlite3'
        paper.reset_account(100_000, db_path=self.db)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def order(self, side, qty, q, now=None, **kw):
        return paper.place_order(OrderRequest(symbol=q['symbol'], side=side, qty=qty, **kw), quote=q,
                                 now=now or at(10, 0), db_path=self.db)

    def state(self, **quotes):
        return paper.snapshot(quotes={k: v for k, v in quotes.items()}, db_path=self.db)

    def test_market_buy_fills_at_ask_and_subtracts_cost_plus_charges(self):
        q = quote(800, bid=799.95, ask=800.05)
        order = self.order('BUY', 10, q)
        self.assertEqual((order['status'], order['fill_price']), ('COMPLETE', 800.05))
        fee = charges_paise('buy', 10, paise(800.05), 'MIS')
        self.assertGreater(fee, 0)
        s = self.state(SBIN=q)
        self.assertEqual(s['funds']['cash'], round(100_000 - 8000.50 - fee / 100, 2))
        self.assertEqual(s['positions'][0]['qty'], 10)
        self.assertEqual(s['positions'][0]['avg_price'], 800.05)
        self.assertEqual(s['positions'][0]['pnl'], round(10 * (800 - 800.05), 2))  # valued at last price
        self.assertEqual(len(s['trades']), 1)

    def test_profit_is_added_back_and_pnl_reconciles(self):
        self.order('BUY', 10, quote(800, bid=799.95, ask=800))
        self.order('SELL', 4, quote(820, bid=820, ask=820.05))
        mid = self.state(SBIN=quote(830, bid=830, ask=830.05))
        f = mid['funds']
        self.assertEqual(f['realized_pnl'], 80.0)  # 4 x (820 - 800)
        self.assertEqual(mid['positions'][0]['qty'], 6)
        self.assertEqual(mid['positions'][0]['avg_price'], 800.0)  # partial sell keeps average cost
        self.assertEqual(f['unrealized_pnl'], 180.0)  # 6 x (830 - 800)
        self.assertAlmostEqual(f['net_pnl'], f['realized_pnl'] + f['unrealized_pnl'] - f['charges'], places=2)
        self.order('SELL', 6, quote(830, bid=830, ask=830.05))
        done = self.state()
        f = done['funds']
        self.assertEqual(done['positions'], [])
        self.assertEqual(f['realized_pnl'], 260.0)
        self.assertAlmostEqual(f['cash'], 100_000 + 260 - f['charges'], places=2)
        self.assertEqual(f['equity'], f['cash'])
        self.assertEqual(f['trades'], 3)

    def test_rejections(self):
        q = quote(800, bid=799.95, ask=800.05)
        with self.assertRaisesRegex(HTTPException, 'Insufficient balance'):
            self.order('BUY', 200, q)
        with self.assertRaisesRegex(HTTPException, 'Short selling'):
            self.order('SELL', 1, q)
        with self.assertRaisesRegex(HTTPException, 'Market is closed'):
            self.order('BUY', 1, quote(800, fresh=False))
        with self.assertRaisesRegex(HTTPException, 'multiple of'):
            self.order('BUY', 1, q, order_type='LIMIT', limit_price=799.93)
        with self.assertRaisesRegex(HTTPException, '15:20'):
            self.order('BUY', 1, q, now=at(15, 21))
        self.order('BUY', 5, q)
        with self.assertRaisesRegex(HTTPException, 'at most 5'):
            self.order('SELL', 6, q)
        self.assertEqual(self.state(SBIN=q)['funds']['trades'], 1)

    def test_limit_order_blocks_cash_then_fills_or_cancels(self):
        q = quote(800, bid=799.95, ask=800.05)
        order = self.order('BUY', 10, q, order_type='LIMIT', limit_price=790)
        self.assertEqual(order['status'], 'OPEN')
        need = 7900 + charges_paise('buy', 10, paise(790), 'MIS') / 100
        f = self.state(SBIN=q)['funds']
        self.assertEqual((f['blocked'], f['cash']), (need, 100_000))
        self.assertEqual(f['available'], round(100_000 - need, 2))
        paper.cancel_order(order['id'], db_path=self.db)
        self.assertEqual(self.state()['funds']['available'], 100_000)
        with self.assertRaises(HTTPException):
            paper.cancel_order(order['id'], db_path=self.db)

        order = self.order('BUY', 10, q, order_type='LIMIT', limit_price=790)
        self.assertEqual(paper.match_open_orders(now=at(10, 5), quotes={'SBIN': quote(795, bid=794.95, ask=795)}, db_path=self.db), 0)
        self.assertEqual(paper.match_open_orders(now=at(10, 6), quotes={'SBIN': quote(789, bid=788.9, ask=789)}, db_path=self.db), 1)
        s = self.state(SBIN=quote(789))
        filled = next(o for o in s['orders'] if o['id'] == order['id'])
        self.assertEqual((filled['status'], filled['fill_price'], s['funds']['blocked']), ('COMPLETE', 789.0, 0))

    def test_marketable_limit_fills_immediately_and_stale_quote_never_fills(self):
        order = self.order('BUY', 2, quote(800, bid=799.95, ask=800.05), order_type='LIMIT', limit_price=805)
        self.assertEqual((order['status'], order['fill_price']), ('COMPLETE', 800.05))
        self.order('SELL', 2, quote(800, fresh=False), order_type='LIMIT', limit_price=700)
        self.assertEqual(self.state(SBIN=quote(800))['positions'][0]['qty'], 2)
        with self.assertRaisesRegex(HTTPException, 'at most 0'):
            self.order('SELL', 1, quote(800, bid=800, ask=800.05))  # the 2 shares are reserved by the open sell

    def test_intraday_square_off_at_1520_but_not_delivery(self):
        self.order('BUY', 3, quote(800, bid=799.95, ask=800), product='MIS')
        self.order('BUY', 2, quote(800, bid=799.95, ask=800), product='CNC')
        late = quote(810, bid=810, ask=810.05)
        self.assertEqual(paper.match_open_orders(now=at(15, 10), quotes={'SBIN': late}, db_path=self.db), 0)
        self.assertEqual(paper.match_open_orders(now=at(15, 20), quotes={'SBIN': late}, db_path=self.db), 1)
        s = self.state(SBIN=late)
        self.assertEqual([(p['product'], p['qty']) for p in s['positions']], [('CNC', 2)])
        self.assertEqual(s['orders'][0]['note'], 'Auto square-off 15:20')
        self.assertEqual(s['funds']['realized_pnl'], 30.0)
        self.assertEqual(paper.charges_paise('sell', 3, paise(810), 'MIS') < paper.charges_paise('sell', 3, paise(810), 'CNC'), True)

    def test_reset_sets_new_capital(self):
        self.order('BUY', 1, quote(800, bid=799.95, ask=800))
        paper.reset_account(250_000, db_path=self.db)
        f = self.state()['funds']
        self.assertEqual((f['starting_capital'], f['cash'], f['trades']), (250_000, 250_000, 0))


if __name__ == '__main__':
    unittest.main()
