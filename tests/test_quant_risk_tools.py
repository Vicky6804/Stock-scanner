import unittest
from decimal import Decimal as D

from app.quant.risk_tools import SpotSizeRequest,spot_size,perp_check,PerpCheckRequest


class RiskToolTests(unittest.TestCase):
    def test_spot_size_matches_hand_calculation(self):
        r=spot_size(SpotSizeRequest(equity='10000',entry='100',stop_loss_pct='2',risk_pct='1',fee_bps='0',slippage_bps='0',step_size='0.01',min_quantity='0.01',min_notional='1'))
        self.assertEqual(r['quantity'],'50.00');self.assertEqual(D(r['modeled_loss_at_stop']),D(100));self.assertEqual(r['binding_limit'],'risk budget')
        capped=spot_size(SpotSizeRequest(equity='10000',entry='100',stop_loss_pct='0.1',risk_pct='1',fee_bps='0',slippage_bps='0',step_size='0.01',min_quantity='0.01',min_notional='1'))
        self.assertEqual(capped['binding_limit'],'available equity');self.assertEqual(capped['quantity'],'100.00')
        tiny=spot_size(SpotSizeRequest(equity='10',entry='100',stop_loss_pct='2',risk_pct='0.1',step_size='0.01',min_quantity='0.01',min_notional='5'))
        self.assertFalse(tiny['allowed'])

    def test_costs_reduce_size_and_loss_stays_within_budget(self):
        r=spot_size(SpotSizeRequest(equity='10000',entry='100',stop_loss_pct='2',risk_pct='1',fee_bps='10',slippage_bps='5',step_size='0.01',min_quantity='0.01',min_notional='1'))
        self.assertLess(D(r['quantity']),D(50));self.assertLessEqual(D(r['modeled_loss_at_stop']),D(100))

    def test_perp_check_delegates_to_engine(self):
        out=perp_check(PerpCheckRequest(side='long',quantity='1',price='100',leverage='10',available_margin='100',fee_bps='0',maintenance_margin_rate='0.004'))
        self.assertAlmostEqual(float(out['liquidation_price']),90/0.996,places=9)


if __name__=='__main__':unittest.main()
