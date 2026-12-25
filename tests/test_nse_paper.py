"""Offline tests for NSE paper trading (app/nse_paper.py): balances, P&L, orders and square-off."""
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

from app import nse_paper as paper
from app.nse_paper import IST, OrderRequest, PaperSettings, charges_paise, paise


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
        self.assertEqual(s['funds']['cash'], round(100_000 - fee / 100, 2))            # MIS: cash pays only the charges
        self.assertEqual(s['funds']['margin_used'], 1600.1)                              # 8000.50 / 5x leverage
        self.assertEqual(s['funds']['available'], round(100_000 - fee / 100 - 1600.1, 2))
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
            self.order('BUY', 700, q)                       # ₹5.6 lakh needs ₹1.12 lakh margin at 5x
        with self.assertRaisesRegex(HTTPException, 'Delivery cannot be sold short'):
            self.order('SELL', 1, q, product='CNC')
        with self.assertRaisesRegex(HTTPException, 'Market is closed'):
            self.order('BUY', 1, quote(800, fresh=False))
        with self.assertRaisesRegex(HTTPException, 'multiple of'):
            self.order('BUY', 1, q, order_type='LIMIT', limit_price=799.93)
        with self.assertRaisesRegex(HTTPException, '15:20'):
            self.order('BUY', 1, q, now=at(15, 21))
        self.order('BUY', 5, q, product='CNC')
        with self.assertRaisesRegex(HTTPException, 'at most 5'):
            self.order('SELL', 6, q, product='CNC')
        self.assertEqual(self.state(SBIN=q)['funds']['trades'], 1)

    def test_limit_order_blocks_cash_then_fills_or_cancels(self):
        q = quote(800, bid=799.95, ask=800.05)
        order = self.order('BUY', 10, q, order_type='LIMIT', limit_price=790)
        self.assertEqual(order['status'], 'OPEN')
        need = 7900 / 5 + charges_paise('buy', 10, paise(790), 'MIS') / 100   # 5x intraday margin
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
        paper.save_settings(PaperSettings(allow_short=False), db_path=self.db)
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

    def test_unfilled_day_order_expires_at_close_and_releases_cash(self):
        order = self.order('BUY', 10, quote(800, bid=799.95, ask=800.05), order_type='LIMIT', limit_price=790, product='CNC')
        paper.match_open_orders(now=at(15, 29), quotes={'SBIN': quote(795, fresh=False)}, db_path=self.db)
        self.assertEqual(self.state()['orders'][0]['status'], 'OPEN')
        paper.match_open_orders(now=at(15, 30), quotes={'SBIN': quote(795, fresh=False)}, db_path=self.db)
        o = self.state()['orders'][0]
        self.assertEqual((o['id'], o['status'], o['blocked']), (order['id'], 'CANCELLED', 0))
        self.assertIn('Expired', o['note'])
        self.assertEqual(self.state()['funds']['available'], 100_000)
        # it must not fill the next morning even though the price is now below the limit
        self.assertEqual(paper.match_open_orders(now=at(10, 0, day=23), quotes={'SBIN': quote(780, bid=779.95, ask=780)}, db_path=self.db), 0)
        self.assertEqual(self.state()['positions'], [])

    def test_intraday_buy_limit_cannot_fill_after_1520(self):
        self.order('BUY', 5, quote(800, bid=799.95, ask=800.05), order_type='LIMIT', limit_price=790, product='MIS')
        self.assertEqual(paper.match_open_orders(now=at(15, 25), quotes={'SBIN': quote(780, bid=779.95, ask=780)}, db_path=self.db), 0)
        s = self.state()
        self.assertEqual((s['orders'][0]['status'], s['positions']), ('CANCELLED', []))
        self.assertIn('15:20', s['orders'][0]['note'])

    def test_after_market_order_waits_for_the_next_session(self):
        self.order('BUY', 5, quote(800, fresh=False), now=at(18, 0), order_type='LIMIT', limit_price=790, product='MIS')
        paper.match_open_orders(now=at(18, 30), quotes={'SBIN': quote(800, fresh=False)}, db_path=self.db)
        self.assertEqual(self.state()['orders'][0]['status'], 'OPEN')
        self.assertEqual(paper.match_open_orders(now=at(9, 20, day=23), quotes={'SBIN': quote(789, bid=788.95, ask=789)}, db_path=self.db), 1)
        self.assertEqual(self.state()['positions'][0]['qty'], 5)
        self.assertEqual(paper.session_close(at(18, 0, day=25)).date().isoformat(), '2026-12-28')   # Friday evening -> Monday

    def test_configurable_leverage(self):
        q = quote(1000, bid=999.95, ask=1000)
        self.order('BUY', 400, q)                                   # ₹4 lakh at 5x = ₹80k margin
        self.assertEqual(self.state(SBIN=q)['funds']['margin_used'], 80_000)
        paper.reset_account(100_000, db_path=self.db)
        paper.save_settings(PaperSettings(mis_leverage=2), db_path=self.db)
        with self.assertRaisesRegex(HTTPException, r'2x intraday margin'):
            self.order('BUY', 400, q)                               # needs ₹2 lakh at 2x
        self.order('BUY', 150, q)
        self.assertEqual(self.state(SBIN=q)['funds']['margin_used'], 75_000)
        self.order('BUY', 10, q, product='CNC')                     # delivery is always fully paid
        self.assertEqual(self.state(SBIN=q)['funds']['cash'], round(100_000 - 10_000 - self.state(SBIN=q)['funds']['charges'], 2))

    def test_intraday_short_profit_and_square_off_buys_back(self):
        self.order('SELL', 10, quote(800, bid=800, ask=800.05))     # short at the bid
        s = self.state(SBIN=quote(790))
        p = s['positions'][0]
        self.assertEqual((p['side'], p['qty'], p['avg_price'], p['margin'], p['pnl']), ('SHORT', -10, 800.0, 1600.0, 100.0))
        paper.match_open_orders(now=at(15, 20), quotes={'SBIN': quote(790, bid=789.95, ask=790)}, db_path=self.db)
        s = self.state()
        f = s['funds']
        self.assertEqual((s['positions'], f['realized_pnl'], f['margin_used']), ([], 100.0, 0))
        self.assertEqual(s['orders'][0]['side'], 'BUY'); self.assertIn('square-off', s['orders'][0]['note'])
        self.assertAlmostEqual(f['cash'], 100_000 + 100 - f['charges'], places=2)

    def test_sell_more_than_held_flips_to_short(self):
        self.order('BUY', 5, quote(800, bid=799.95, ask=800))
        self.order('SELL', 8, quote(810, bid=810, ask=810.05))
        s = self.state(SBIN=quote(810))
        self.assertEqual((s['positions'][0]['qty'], s['positions'][0]['avg_price'], s['funds']['realized_pnl']), (-3, 810.0, 50.0))
        self.assertEqual(s['funds']['margin_used'], 486.0)        # 3 x 810 / 5

    def test_admin_settings_apply(self):
        q = quote(800, bid=799.9, ask=800.1)
        paper.save_settings(PaperSettings(trading_enabled=False), db_path=self.db)
        with self.assertRaisesRegex(HTTPException, 'switched off'):
            self.order('BUY', 1, q)
        paper.save_settings(PaperSettings(fill_at='ltp', slippage=dict(enabled=True, unit='points', value=0.5)), db_path=self.db)
        self.assertEqual(self.order('BUY', 1, q)['fill_price'], 800.5)          # LTP + 0.5 slippage
        paper.reset_account(100_000, db_path=self.db)
        paper.save_settings(PaperSettings(charges=dict(enabled=False)), db_path=self.db)
        self.assertEqual(self.order('BUY', 1, q)['charges'], 0)
        paper.save_settings(PaperSettings(charges=dict(brokerage='flat', brokerage_value=10, statutory=False)), db_path=self.db)
        self.assertEqual(self.order('BUY', 1, q)['charges'], 10.0)
        paper.save_settings(PaperSettings(max_order_value=5000), db_path=self.db)
        with self.assertRaisesRegex(HTTPException, 'max order value'):
            self.order('BUY', 10, q)
        paper.reset_account(100_000, db_path=self.db)
        paper.save_settings(PaperSettings(max_trades_day=2), db_path=self.db)
        self.order('BUY', 1, q); self.order('SELL', 1, q); self.order('BUY', 1, q)
        with self.assertRaisesRegex(HTTPException, 'Max 2 trades per day'):
            self.order('BUY', 1, q)
        self.order('SELL', 1, q)                                                 # exits are still allowed
        paper.save_settings(PaperSettings(square_off='15:00'), db_path=self.db)
        with self.assertRaisesRegex(HTTPException, 'stop at 15:00'):
            self.order('BUY', 1, q, now=at(15, 5))
        self.assertEqual(PaperSettings().mis_leverage, 5)

    def test_max_loss_per_day_squares_off_and_blocks_entries(self):
        paper.save_settings(PaperSettings(max_loss_day=500), db_path=self.db)
        self.order('BUY', 100, quote(800, bid=799.95, ask=800))
        paper.match_open_orders(now=at(11, 0), quotes={'SBIN': quote(796, bid=795.95, ask=796)}, db_path=self.db)
        self.assertEqual(len(self.state(SBIN=quote(796))['positions']), 1)        # -400 so far
        paper.match_open_orders(now=at(11, 5), quotes={'SBIN': quote(794, bid=793.95, ask=794)}, db_path=self.db)
        s = self.state()
        self.assertEqual(s['positions'], []); self.assertIn('Max loss per day', s['orders'][0]['note'])
        with self.assertRaisesRegex(HTTPException, 'Max loss per day reached'):
            self.order('BUY', 1, quote(794, bid=793.95, ask=794), now=at(11, 10))

    def test_reset_keeps_settings(self):
        paper.save_settings(PaperSettings(mis_leverage=3), db_path=self.db)
        paper.reset_account(50_000, db_path=self.db)
        self.assertEqual(self.state()['settings']['mis_leverage'], 3)

    def test_exit_is_allowed_when_the_cash_left_is_below_its_charges(self):
        q, qty = quote(800), 700
        while True:                                                     # buy as many shares as the balance allows
            try: self.order('BUY', qty, q); break
            except HTTPException: qty -= 1
        self.assertLess(self.state(SBIN=q)['funds']['available'], charges_paise('sell', qty, paise(800), 'MIS') / 100)
        with self.assertRaises(HTTPException): self.order('BUY', 1, q)
        self.assertEqual(self.order('SELL', qty, q)['status'], 'COMPLETE'); self.assertEqual(self.state()['positions'], [])

    def test_waiting_buy_order_does_not_count_as_shares_held(self):
        for product in ('MIS', 'CNC'):
            self.order('BUY', 10, quote(800), order_type='LIMIT', limit_price=780, product=product)
        with self.assertRaises(HTTPException) as e: self.order('SELL', 10, quote(800), product='CNC')      # used to crash
        self.assertIn('at most 0', e.exception.detail)
        with paper.closing(paper.connect(self.db)) as db: cfg = paper.get_settings(db)
        paper.save_settings(cfg.model_copy(update=dict(allow_short=False)), db_path=self.db)
        with self.assertRaises(HTTPException) as e: self.order('SELL', 10, quote(800))                       # used to open a short
        self.assertIn('Short selling is switched off', e.exception.detail); self.assertEqual(self.state()['positions'], [])

    def test_reset_sets_new_capital(self):
        self.order('BUY', 1, quote(800, bid=799.95, ask=800))
        paper.reset_account(250_000, db_path=self.db)
        f = self.state()['funds']
        self.assertEqual((f['starting_capital'], f['cash'], f['trades']), (250_000, 250_000, 0))


if __name__ == '__main__':
    unittest.main()
