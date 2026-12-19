import unittest
from decimal import Decimal

from app.quant.market_data import Candle
from app.quant.multi_asset import simulate_rotation,simulate_carry,simulate_imbalance,max_drawdown,RotationRequest

H=3600000


def bars(prices,taker=None):
    out=[]
    for i,p in enumerate(prices):
        out.append(Candle(open_time=i*H,end_time=(i+1)*H,open=Decimal(str(p)),high=Decimal(str(p)),low=Decimal(str(p)),close=Decimal(str(p)),
            base_volume=Decimal('100'),quote_volume=Decimal(str(100*p)),trades=10,taker_buy_base=Decimal(str(taker[i] if taker else 50)),taker_buy_quote=Decimal(str((taker[i] if taker else 50)*p)),closed=True))
    return out


BASE=dict(lookback=2,skip=0,rebalance_every=100,top_k=1,absolute_filter=True,fee_bps=0,slippage_bps=0,spread_bps=0,initial_cash=1000,mode='cross_sectional')


class RotationTests(unittest.TestCase):
    def test_picks_strongest_and_compounds_without_costs(self):
        up=[1,1,2,4,8];flat=[1]*5;down=[2,2,1,1,1]
        r=simulate_rotation({'A':bars(up),'B':bars(flat),'C':bars(down)},BASE)
        self.assertEqual(r['rebalances'][0]['picks'],['A'])
        self.assertEqual(r['rebalances'][0]['execution_time'],3*H)  # decided at close of bar 2, filled at next open
        self.assertAlmostEqual(r['summary']['final_equity'],1000*8/4)

    def test_absolute_filter_holds_cash_and_costs_reduce_equity(self):
        down=[4,4,2,1,1]
        r=simulate_rotation({'A':bars(down),'B':bars(down),'C':bars(down)},BASE)
        self.assertEqual(r['rebalances'][0]['picks'],[]);self.assertEqual(r['summary']['final_equity'],1000)
        costly=simulate_rotation({'A':bars([1,1,2,4,8]),'B':bars([1]*5),'C':bars([1]*5)},dict(BASE,fee_bps=100))
        self.assertAlmostEqual(costly['summary']['final_equity'],1000*0.99*2)

    def test_relative_strength_subtracts_benchmark(self):
        r=simulate_rotation({'A':bars([1,1,2,2,2]),'B':bars([1,1,1.5,1.5,1.5]),'C':bars([1]*5)},dict(BASE,mode='relative_strength'),bars([1,1,3,3,3]))
        self.assertEqual(r['rebalances'][0]['picks'],[])  # all underperform the benchmark

    def test_request_validation(self):
        with self.assertRaises(Exception):RotationRequest(symbols=['A1X','B1X'])
        with self.assertRaises(Exception):RotationRequest(symbols=['AAA','BBB','CCC'],top_k=3)

    def test_drawdown(self):self.assertAlmostEqual(max_drawdown([1,2,1,3]),-50)


class CarryTests(unittest.TestCase):
    def test_funding_received_and_exit(self):
        times=[(i+1)*H for i in range(6)]
        perp=[dict(end_time=t,close=100.0) for t in times];spot=[dict(end_time=t,close=100.0) for t in times]
        funding=[dict(time=H,rate=0.001),dict(time=3*H,rate=0.001),dict(time=5*H,rate=0.0)]
        r=simulate_carry(perp,spot,funding,dict(funding_interval_hours=2,fee_bps=0,slippage_bps=0,spread_bps=0,notional=1000,enter_annualized_pct=10,exit_annualized_pct=3,max_holding_bars=50))
        self.assertEqual(r['summary']['trades'],1)
        self.assertAlmostEqual(r['trades'][0]['funding'],1.0)  # one settlement while held: 0.001 x 10 units x 100
        self.assertAlmostEqual(r['summary']['net_pnl'],1.0);self.assertEqual(r['trades'][0]['reason'],'funding below exit')


class ImbalanceTests(unittest.TestCase):
    def test_enters_next_open_after_signal(self):
        prices=[100]*60+[100,101,102,103,104,105]
        taker=[50+(i%3) for i in range(60)]+[95,50,50,50,50,50]
        b=bars(prices,taker)
        from app.quant.orderflow import bar_flow
        r=simulate_imbalance(b,bar_flow(b,20),dict(entry_z=2,hold_bars=2,direction='long',fee_bps=0,slippage_bps=0,spread_bps=0))
        self.assertEqual(r['summary']['trades'],1);t=r['trades'][0]
        self.assertEqual(t['entry_time'],61*H);self.assertAlmostEqual(t['gross_pct'],100*(103/101-1))


if __name__=='__main__':unittest.main()
