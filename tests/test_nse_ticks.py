import unittest

from fastapi import HTTPException

from app.nse_ticks import on_tick, round_tick, tick_size


class TickTests(unittest.TestCase):
    def test_price_bands(self):
        self.assertEqual([str(tick_size(p)) for p in (63.82, 249.99, 250, 999.95, 1000, 4999.9, 5000, 10000, 20000)],
                         ['0.01', '0.01', '0.05', '0.05', '0.10', '0.10', '0.50', '1.00', '5.00'])
        self.assertEqual((round_tick(63.824), round_tick(300.03), round_tick(1655.44), round_tick(7000.3)), (63.82, 300.05, 1655.4, 7000.5))
        self.assertTrue(on_tick(63.82)); self.assertFalse(on_tick(300.03)); self.assertTrue(on_tick(1655.4)); self.assertFalse(on_tick(1655.45))

    def test_paper_limit_price_uses_the_band_tick(self):
        import shutil, tempfile
        from datetime import datetime
        from pathlib import Path
        from app import nse_paper as paper
        d = Path(tempfile.mkdtemp()); db = d / 'p.sqlite3'
        try:
            paper.reset_account(100_000, db_path=db)
            q = lambda px: dict(symbol='SJVN', name='SJVN', ltp=px, bid=None, ask=None, fresh=False, market_open=False,
                                change_pct=0, previous_close=px, as_of=None, source='test')
            now = datetime(2026, 12, 22, 10, 0, tzinfo=paper.IST)
            order = paper.place_order(paper.OrderRequest(symbol='SJVN', side='BUY', qty=1, order_type='LIMIT', limit_price=63.82),
                                      quote=q(64), now=now, db_path=db)
            self.assertEqual(order['status'], 'OPEN')
            with self.assertRaisesRegex(HTTPException, 'multiple of ₹0.05'):
                paper.place_order(paper.OrderRequest(symbol='SJVN', side='BUY', qty=1, order_type='LIMIT', limit_price=300.03),
                                  quote=q(300), now=now, db_path=db)
        finally:
            shutil.rmtree(d, ignore_errors=True)
