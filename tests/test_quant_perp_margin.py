import unittest
from decimal import Decimal as D,localcontext

from app.quant.perp_margin import (funding_payment,initial_margin,liquidation_price,maintenance_margin,margin_ratio,pretrade_check)
from app.quant.portfolio_ledger import LedgerError


class MarginTests(unittest.TestCase):
    def test_reference_liquidation_prices(self):
        # Long 1 @ 100, 10x isolated (margin 10), MMR 0.4%: LP = 100*0.9/0.996
        with localcontext() as c:
            c.prec=50;long_ref=D(90)/D('0.996');short_ref=D(110)/D('1.004')
        self.assertEqual(liquidation_price('long','1','100','10','0.004'),long_ref)
        self.assertEqual(liquidation_price('short','1','100','10','0.004'),short_ref)

    def test_margin_ratio_reaches_one_at_liquidation_price(self):
        q=D('1e-12')  # realistic price precision; the ledger rejects 50-digit inputs
        lp=liquidation_price('long','2','100','20','0.004','0').quantize(q)
        self.assertAlmostEqual(float(margin_ratio('long','2','100',lp,'20','0.004')),1.0,places=10)
        lp=liquidation_price('short','2','100','20','0.01','0.5').quantize(q)
        self.assertAlmostEqual(float(margin_ratio('short','2','100',lp,'20','0.01','0.5')),1.0,places=10)

    def test_fully_collateralized_long_cannot_liquidate(self):
        self.assertIsNone(liquidation_price('long','1','100','100','0.004'))

    def test_funding_direction(self):
        self.assertEqual(funding_payment('long','2','100','0.0001'),D('-0.02'))
        self.assertEqual(funding_payment('short','2','100','0.0001'),D('0.02'))
        self.assertEqual(funding_payment('short','2','100','-0.0001'),D('-0.02'))

    def test_initial_and_maintenance_and_brackets(self):
        self.assertEqual(initial_margin('1000','20'),D(50))
        self.assertEqual(maintenance_margin('1000','0.005','1'),D(4))
        with self.assertRaises(LedgerError):maintenance_margin('100','0.005','1')
        with self.assertRaises(LedgerError):initial_margin('1000','200')

    def test_pretrade_checks(self):
        ok=pretrade_check('long','1','100','5','100','4','0.004',max_leverage='10',min_liquidation_distance_pct='5',stop_price='95')
        self.assertTrue(ok['allowed']);self.assertEqual(ok['initial_margin'],'20')
        high=pretrade_check('long','1','100','50','100','4','0.004',max_leverage='20')
        self.assertIn('Leverage exceeds the configured maximum',high['reasons']);self.assertIn('Liquidation distance below the configured minimum',high['reasons'])
        poor=pretrade_check('short','1','100','2','10','4','0.004')
        self.assertIn('Insufficient available margin for initial margin plus fee',poor['reasons'])
        beyond=pretrade_check('long','1','100','10','100','4','0.004',min_liquidation_distance_pct='1',stop_price='85')
        self.assertIn('Protective stop lies beyond the liquidation price',beyond['reasons'])


if __name__=='__main__':unittest.main()
