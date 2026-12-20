import unittest
from decimal import Decimal as D

from app.quant.perp_backtest import simulate_perp
from test_quant_execution_model import T,candle

M=60000
BASE=dict(side='long',leverage='5',mmr='0.004',cum='0',fee_bps='0',slippage_bps='0',stop_loss_pct='10',max_holding_bars=100,
    margin_per_trade='100',initial_wallet='1000',max_leverage='10',min_liquidation_distance_pct='1')


def bars(rows):return [candle(T+i*M,opening=o,high=h,low=l,close=c) for i,(o,h,l,c) in enumerate(rows)]


class PerpSimulationTests(unittest.TestCase):
    def test_long_round_trip_pnl_and_wallet(self):
        b=bars([('100','101','99','100'),('100','111','99','110'),('110','111','109','110'),('110','111','109','110')])
        sig=[dict(entry=True),dict(exit=True),{},{}]
        out=simulate_perp(b,sig,[],BASE)
        t=out['trades'][0]
        # 100 margin x5 = 500 notional at 100 -> qty 5; exit at 110 -> +50
        self.assertEqual(D(t['net_pnl']),D(50));self.assertEqual(D(out['summary']['final_equity']),D(1050))

    def test_short_gains_when_price_falls(self):
        b=bars([('100','101','99','100'),('100','101','89','90'),('90','91','89','90'),('90','91','89','90')])
        out=simulate_perp(b,[dict(entry=True),dict(exit=True),{},{}],[],{**BASE,'side':'short'})
        self.assertEqual(D(out['trades'][0]['net_pnl']),D(50))

    def test_liquidation_forfeits_isolated_margin(self):
        # 5x long liquidates near 100*0.8/0.996 = 80.32; a gap open at 78 jumps past the 90 stop and the liquidation price.
        b=bars([('100','101','99','100'),('100','101','99','100'),('78','79','77','78')])
        out=simulate_perp(b,[dict(entry=True),{},{}],[],BASE)
        t=out['trades'][0]
        self.assertTrue(t['liquidated']);self.assertEqual(D(t['net_pnl']),D(-100));self.assertEqual(D(out['summary']['final_equity']),D(900))

    def test_stop_beyond_liquidation_is_rejected_before_entry(self):
        b=bars([('100','101','99','100'),('100','101','99','100')])
        out=simulate_perp(b,[dict(entry=True),{}],[],{**BASE,'stop_loss_pct':'50'})
        self.assertFalse(out['trades']);self.assertIn('Protective stop lies beyond the liquidation price',out['events'][0]['reasons'])

    def test_stop_before_liquidation_and_gap_through(self):
        b=bars([('100','101','99','100'),('100','100','75','80'),('80','81','79','80')])
        out=simulate_perp(b,[dict(entry=True),{},{}],[],BASE)
        t=out['trades'][0];self.assertFalse(t['liquidated']);self.assertEqual(t['exit_reason'],'protective stop');self.assertEqual(D(t['exit_price']),D(90))
        gap=bars([('100','101','99','100'),('100','100','99','100'),('70','71','69','70')])
        out=simulate_perp(gap,[dict(entry=True),{},{}],[],BASE)
        self.assertTrue(out['trades'][0]['liquidated']);self.assertIn('gap',out['trades'][0]['exit_reason'])

    def test_funding_charged_to_longs_and_paid_to_shorts(self):
        b=bars([('100','101','99','100'),('100','101','99','100'),('100','101','99','100'),('100','101','99','100')])
        funding=[(T+2*M+1,'0.001')]
        long=simulate_perp(b,[dict(entry=True),{},dict(exit=True),{}],funding,BASE)
        short=simulate_perp(b,[dict(entry=True),{},dict(exit=True),{}],funding,{**BASE,'side':'short'})
        self.assertEqual(D(long['summary']['funding_total']),D('-0.5'));self.assertEqual(D(short['summary']['funding_total']),D('0.5'))
        self.assertEqual(D(long['trades'][0]['net_pnl']),D('-0.5'))

    def test_margin_check_rejects_excess_leverage(self):
        b=bars([('100','101','99','100'),('100','101','99','100')])
        out=simulate_perp(b,[dict(entry=True),{}],[],{**BASE,'leverage':'20','max_leverage':'10'})
        self.assertFalse(out['trades']);self.assertEqual(out['events'][0]['event'],'entry_rejected')


    def test_half_spread_cost_and_entry_limits(self):
        b=bars([('100','101','99','100'),('100','111','99','110'),('110','111','109','110'),('110','111','109','110')])
        sig=[dict(entry=True),dict(exit=True),{},{}]
        t=simulate_perp(b,sig,[],{**BASE,'spread_bps':'20'})['trades'][0]
        self.assertEqual(D(t['entry_price']),D('100.1'));self.assertEqual(D(t['exit_price']),D('109.89'))  # 10 bps each side
        wide=simulate_perp(b,sig,[],{**BASE,'spread_bps':'30','max_spread_bps':'20'})
        self.assertFalse(wide['trades']);self.assertIn('Assumed spread exceeds strategy entry limit',wide['events'][0]['reasons'])
        thin=simulate_perp(b,sig,[],{**BASE,'min_quote_volume':'1e15'})
        self.assertFalse(thin['trades']);self.assertIn('Signal candle quote volume below strategy minimum',thin['events'][0]['reasons'])


if __name__=='__main__':unittest.main()


class BothDirectionTests(unittest.TestCase):
    FLAT=('100','101','99','100')
    BOTH={**BASE,'side':'both'}

    def test_long_then_short_with_independent_pnl(self):
        b=bars([self.FLAT,('100','111','99','110'),('110','111','109','110'),('110','111','99','100'),('100','101','99','100'),('100','101','99','100')])
        sig=[dict(long_entry=True),dict(long_exit=True),dict(short_entry=True),dict(short_exit=True),{},{}]
        out=simulate_perp(b,sig,[],self.BOTH)
        self.assertEqual([t['side'] for t in out['trades']],['long','short'])
        self.assertEqual(D(out['trades'][0]['net_pnl']),D(50))   # 5 @100 -> 110
        self.assertAlmostEqual(D(out['trades'][1]['net_pnl']),D(500)/D(110)*D(10),places=8) # qty 500/110 short 110 -> 100
        self.assertEqual([e['side'] for e in out['events'] if e['event']=='open'],['long','short'])

    def test_conflicting_entries_are_skipped(self):
        b=bars([self.FLAT,self.FLAT,self.FLAT])
        out=simulate_perp(b,[dict(long_entry=True,short_entry=True),{},{}],[],self.BOTH)
        self.assertFalse(out['trades']);self.assertFalse(out['open_position_at_end'])
        self.assertIn('conflicting',out['events'][0]['reasons'][0])

    def test_opposite_entry_closes_without_same_bar_reversal(self):
        b=bars([self.FLAT,self.FLAT,self.FLAT,self.FLAT,self.FLAT])
        sig=[dict(long_entry=True),dict(short_entry=True),{},dict(short_entry=True),{}]
        out=simulate_perp(b,sig,[],self.BOTH)
        self.assertEqual(out['trades'][0]['exit_reason'],'reversal exit')
        self.assertEqual(out['trades'][0]['exit_time'],b[2].open_time)
        opens=[e for e in out['events'] if e['event']=='open']
        self.assertEqual([(e['side'],e['time']) for e in opens],[('long',b[1].open_time),('short',b[4].open_time)])

    def test_short_side_stop_and_single_side_output_unchanged(self):
        b=bars([self.FLAT,('100','101','99','100'),('100','115','99','112')])
        out=simulate_perp(b,[dict(short_entry=True),{},{}],[],self.BOTH)
        self.assertEqual(out['trades'][0]['exit_reason'],'protective stop');self.assertEqual(out['trades'][0]['side'],'short')
        single=simulate_perp(b,[dict(entry=True),{},{}],[],{**BASE,'side':'short'})
        self.assertNotIn('side',[k for e in single['events'] for k in e if e['event']=='open'])
        self.assertEqual(single['trades'],out['trades'])


class CrossMarginTests(unittest.TestCase):
    SMALL={**BASE,'initial_wallet':'120','min_liquidation_distance_pct':'0'}

    def test_cross_collateral_moves_liquidation_beyond_an_isolated_gap(self):
        b=bars([('100','101','99','100'),('100','101','99','100'),('78','79','77','78')])
        isolated=simulate_perp(b,[dict(entry=True),{},{}],[],self.SMALL)
        self.assertTrue(isolated['trades'][0]['liquidated'])
        self.assertEqual(D(isolated['summary']['final_equity']),D(20))
        cross=simulate_perp(b,[dict(entry=True),{},{}],[],{**self.SMALL,'margin_mode':'cross'})
        t=cross['trades'][0]
        self.assertFalse(t['liquidated']);self.assertEqual(t['exit_reason'],'protective stop')
        self.assertEqual(D(t['net_pnl']),D(-110))                      # 5 qty, 100 -> 78
        self.assertEqual(D(cross['summary']['final_equity']),D(10))

    def test_cross_liquidation_forfeits_the_whole_wallet(self):
        b=bars([('100','101','99','100'),('100','101','99','100'),('70','71','69','70')])
        out=simulate_perp(b,[dict(entry=True),{},{}],[],{**self.SMALL,'margin_mode':'cross'})
        t=out['trades'][0]
        self.assertTrue(t['liquidated']);self.assertEqual(D(t['net_pnl']),D(-120))
        self.assertEqual(D(out['summary']['final_equity']),D(0))
