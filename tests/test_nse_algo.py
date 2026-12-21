import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.nse_algo import Algo, Condition, Level, Operand, StrategyConfig, ema, evaluate, macd, metrics, rsi, run_symbol, sma

IST = ZoneInfo('Asia/Kolkata')


def bars(closes, start=datetime(2026, 12, 1, 9, 15, tzinfo=IST), step=5):
    out = []
    for i, c in enumerate(closes):
        t = int((start + timedelta(minutes=step * i)).timestamp() * 1000)
        o = closes[i - 1] if i else c
        out.append(dict(t=t, end=t + step * 60000 - 1, o=o, h=max(o, c) + 0.1, l=min(o, c) - 0.1, c=c, v=1000))
    return out


class IndicatorTests(unittest.TestCase):
    def test_sma_ema_rsi_macd(self):
        xs = [float(i) for i in range(1, 41)]
        self.assertEqual(sma(xs, 3)[2], 2.0)
        self.assertIsNone(sma(xs, 3)[1])
        self.assertAlmostEqual(ema(xs, 3)[2], 2.0)
        self.assertAlmostEqual(ema(xs, 3)[3], 3.0)  # linear series: EMA lags by (n-1)/2
        self.assertEqual(rsi(xs, 14)[20], 100.0)
        line, sig, hist = macd(xs, 12, 26, 9)
        self.assertIsNone(line[24]); self.assertAlmostEqual(line[30], 7.0)
        self.assertAlmostEqual(hist[-1], 0.0, places=6)

    def test_cross_conditions(self):
        b = bars([10, 10, 10, 9, 8, 9, 11, 12])
        cond = Condition(left=Operand(kind='price'), op='crosses_above', right=Operand(kind='number', value=10))
        self.assertEqual([i for i, x in enumerate(evaluate(b, [cond], '5m')) if x], [6])
        cond = Condition(left=Operand(kind='price'), op='<', right=Operand(kind='number', value=10))
        self.assertEqual([i for i, x in enumerate(evaluate(b, [cond], '5m')) if x], [3, 4, 5])


class IntradayIndicatorTests(unittest.TestCase):
    def test_supertrend_flips_with_trend(self):
        from app.nse_algo import supertrend
        closes = [100 + i for i in range(30)] + [130 - 2 * i for i in range(30)]
        line, d = supertrend(bars(closes), 10, 3)
        self.assertEqual(d[25], 1); self.assertLess(line[25], closes[25])
        self.assertEqual(d[-1], -1); self.assertGreater(line[-1], closes[-1])

    def test_bollinger_adx_cci(self):
        from app.nse_algo import adx, bollinger, cci
        up, mid, lo = bollinger([10.0] * 25, 20, 2)
        self.assertEqual((up[-1], mid[-1], lo[-1]), (10.0, 10.0, 10.0))
        a, pdi, mdi = adx(bars([100 + i for i in range(60)]), 14)
        self.assertGreater(a[-1], 50); self.assertGreater(pdi[-1], mdi[-1])
        self.assertGreater(cci(bars([100 + i for i in range(30)]), 20)[-1], 100)

    def test_daily_levels_pivots_and_opening_range(self):
        from app.nse_algo import daily_levels, opening_range, pivots
        d1 = bars([100, 104, 98, 101], start=datetime(2026, 12, 17, 9, 15, tzinfo=IST))
        d2 = bars([102, 103, 105, 106, 107], start=datetime(2026, 12, 18, 9, 15, tzinfo=IST))
        b = d1 + d2
        lv = daily_levels(b, '5m'); i = len(d1)
        self.assertEqual((lv['ph'][i], lv['pl'][i], lv['pc'][i]), (104.1, 97.9, 101))
        self.assertIsNone(lv['ph'][0]); self.assertEqual(lv['do'][i], 102)  # day open = first candle's open
        p = pivots(b, '5m')
        self.assertAlmostEqual(p['pivot'][i], (104.1 + 97.9 + 101) / 3)
        hi, lo = opening_range(b, 15, '5m')
        self.assertIsNone(hi[i + 2]); self.assertEqual(hi[i + 3], 105.1)   # range known once 09:30 candle starts

    def test_rule_with_new_kinds(self):
        b = bars([100 + i for i in range(40)])
        cond = Condition(left=Operand(kind='adx', period=14), op='>', right=Operand(kind='number', value=25))
        self.assertTrue(evaluate(b, [cond], '5m')[-1])
        cond = Condition(left=Operand(kind='supertrend_dir', period=10, mult=3), op='>', right=Operand(kind='number', value=0))
        self.assertTrue(evaluate(b, [cond], '5m')[-1])


class AggregateTests(unittest.TestCase):
    def test_three_minute_buckets_align_to_open(self):
        from app.nse_algo import aggregate
        one = bars([100, 101, 102, 103, 104, 105, 106], step=1)
        three = aggregate(one, 3)
        self.assertEqual(len(three), 3)
        self.assertEqual(three[0]['t'], one[0]['t'])
        self.assertEqual((three[0]['o'], three[0]['c'], three[0]['v']), (100, 102, 3000))
        self.assertEqual(three[0]['h'], 102.1); self.assertEqual(three[1]['t'], one[3]['t'])
        self.assertEqual(three[2]['c'], 106)


class EngineTests(unittest.TestCase):
    def algo(self, **kw):
        base = dict(name='test', timeframe='5m', direction='long', qty_mode='shares', quantity=10,
                    strategy=StrategyConfig(template='custom', long_entry=[Condition(left=Operand(kind='price'), op='crosses_above',
                                                                                     right=Operand(kind='number', value=100))]),
                    stop_loss=Level(enabled=False), take_profit=Level(enabled=False),
                    entry_slippage=Level(enabled=False), exit_slippage=Level(enabled=False))
        base.update(kw)
        return Algo(**base)

    def test_next_open_fill_and_take_profit(self):
        closes = [99, 99, 101, 101.5, 103, 103, 103]
        trades, curve, *_ = run_symbol(self.algo(take_profit=Level(enabled=True, unit='points', value=1.5)), bars(closes), '5m')
        t = trades[0]
        self.assertEqual(t['entry'], 101.0)        # signal at bar 2 close -> bar 3 open (= 101)
        self.assertEqual(t['exit'], 102.5)
        self.assertEqual(t['reason'], 'take profit')
        self.assertAlmostEqual(t['gross'], 15.0)
        self.assertGreater(t['charges'], 0)
        self.assertAlmostEqual(t['net'], 15.0 - t['charges'], places=2)

    def test_stop_before_target_and_squareoff(self):
        closes = [99, 99, 101, 101, 101]
        b = bars(closes); b[3]['h'] = 110; b[3]['l'] = 90
        trades, *_ = run_symbol(self.algo(take_profit=Level(enabled=True, unit='points', value=2),
                                          stop_loss=Level(enabled=True, unit='points', value=2)), b, '5m')
        self.assertEqual(trades[0]['reason'], 'stop loss')
        late = bars([99, 99, 101, 102, 102, 102], start=datetime(2026, 12, 1, 14, 55, tzinfo=IST))
        trades, *_ = run_symbol(self.algo(squareoff='15:15'), late, '5m')
        self.assertEqual(trades[0]['reason'], 'square-off')
        self.assertEqual(trades[0]['exit_time'], late[4]['t'])  # 15:15 candle open

    def test_short_reverse_and_daily_trade_limit(self):
        s = StrategyConfig(template='ma_cross', ma_type='sma', fast=2, slow=3)
        closes = [100, 100, 100, 103, 106, 104, 100, 96, 99, 104, 108, 104, 98]
        trades, *_ = run_symbol(self.algo(strategy=s, direction='both'), bars(closes), '5m')
        self.assertGreaterEqual(len(trades), 2)
        self.assertEqual({t['side'] for t in trades}, {'long', 'short'})
        limited, *_ = run_symbol(self.algo(strategy=s, direction='both', max_trades_day=1), bars(closes), '5m')
        self.assertEqual(len(limited), 1)

    def test_metrics(self):
        trades = [dict(net=100, gross=110, charges=10, side='long'), dict(net=-50, gross=-40, charges=10, side='short'),
                  dict(net=30, gross=40, charges=10, side='long')]
        m = metrics(trades, [[1, 100100], [2, 100050], [3, 100080]], 100000)
        self.assertEqual(m['total_pnl'], 80); self.assertEqual(m['win_rate'], 66.7)
        self.assertEqual(m['profit_factor'], 2.6); self.assertEqual(m['win_streak'], 1); self.assertEqual(m['lose_streak'], 1)


if __name__ == '__main__':
    unittest.main()
