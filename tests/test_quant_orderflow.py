import unittest
from decimal import Decimal

from app.quant.orderflow import bar_flow,bucket_trades,fetch_agg_trades,forward_by_delta
from app.quant.market_data import Candle

T=1704067200000;M=60000


def bar(i,close,vol,buy,trades=10):
    c=Decimal(str(close))
    return Candle(open_time=T+i*M,end_time=T+(i+1)*M,open=c,high=c,low=c,close=c,base_volume=Decimal(str(vol)),quote_volume=Decimal(str(vol))*c,
        trades=trades,taker_buy_base=Decimal(str(buy)),taker_buy_quote=Decimal(str(buy))*c,closed=True)


class FlowTests(unittest.TestCase):
    def test_delta_cvd_and_ratio(self):
        rows=bar_flow([bar(0,100,10,7),bar(1,101,10,2),bar(2,102,4,4)],window=20)
        self.assertEqual([r['delta'] for r in rows],[4,-6,4]);self.assertEqual([r['cvd'] for r in rows],[4,-2,2])
        self.assertAlmostEqual(rows[0]['taker_ratio'],7/3);self.assertIsNone(rows[2]['taker_ratio'])
        self.assertEqual(rows[1]['delta_pct'],-60)

    def test_zscore_is_causal(self):
        base=[bar(i,100,10,5+(i%3)) for i in range(40)]
        a=bar_flow(base,window=20);b=bar_flow(base[:-1]+[bar(39,100,10,10)],window=20)
        self.assertEqual(a[:39],b[:39])

    def test_bearish_divergence(self):
        bars=[bar(i,100+i*0.1,10,8) for i in range(25)]+[bar(25,200,100,0)]
        self.assertTrue(bar_flow(bars,divergence_lookback=20)[-1]['divergence'].startswith('bearish'))

    def test_forward_quintiles(self):
        rows=[dict(close=100+i,delta_zscore=float(i%7)) for i in range(60)]
        out=forward_by_delta(rows,horizon=1,fee_bps=0)
        self.assertTrue(out['available']);self.assertEqual(sum(b['observations'] for b in out['buckets']),59)
        self.assertFalse(forward_by_delta(rows[:10])['available'])


class TickTests(unittest.TestCase):
    def test_maker_flag_means_aggressive_sell(self):
        trades=[dict(a=1,T=T+1,q='2',m=False),dict(a=2,T=T+2,q='3',m=True),dict(a=3,T=T+M+5,q='1',m=False)]
        b=bucket_trades(trades,M)
        self.assertEqual((b[0]['buy'],b[0]['sell'],b[0]['delta']),(2.0,3.0,-1.0));self.assertEqual(b[1]['start'],T+M)

    def test_paging_by_id_keeps_same_millisecond_trades(self):
        # 2500 trades, five per millisecond: a time cursor of last T + 1 would drop trades at page boundaries.
        book=[dict(a=i,T=T+i//5,q='1',m=bool(i%2)) for i in range(2500)]
        class P:
            calls=[]
            def get(self,path,**p):
                P.calls.append(p)
                if 'fromId' in p:return [t for t in book if t['a']>=p['fromId']][:1000]
                return [t for t in book if p['startTime']<=t['T']<=p['endTime']][:1000]
        trades,calls,truncated=fetch_agg_trades(P(),'X',T,T+500)
        self.assertFalse(truncated);self.assertEqual([t['a'] for t in trades],list(range(2500)))
        self.assertIn('fromId',P.calls[1])
        _,_,cut=fetch_agg_trades(P(),'X',T,T+500,max_requests=2)
        self.assertTrue(cut)

if __name__=='__main__':unittest.main()
