import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.nse_algo import SKIPPED, run_account, Algo, Condition, Level, Operand, StrategyConfig, ema, evaluate, macd, metrics, rsi, run_symbol, sma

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


class SettingsAndExitReasonTests(unittest.TestCase):
    """Each algo setting changes the simulation, and each trade says which setting closed it."""
    algo = EngineTests.algo
    up = [99, 99, 101, 101, 101, 101, 101, 101]

    def test_stop_loss_detail_names_level_and_price(self):
        b = bars(self.up); b[4]['l'] = 98
        t = run_symbol(self.algo(stop_loss=Level(enabled=True, unit='percent', value=1)), b, '5m')[0][0]
        self.assertEqual(t['reason'], 'stop loss'); self.assertEqual(t['exit'], 99.99)   # under ₹250 the tick is ₹0.01
        self.assertIn('Stop loss 1% from entry 101.00 = 99.99', t['exit_detail'])
        self.assertIn('crossed above 100', t['entry_detail'])

    def test_fill_rounds_to_the_price_band_tick(self):
        up = [x * 3 for x in self.up]                       # ~₹300: ₹0.05 tick
        b = bars(up); b[4]['l'] = 294
        rule = [Condition(left=Operand(kind='price'), op='crosses_above', right=Operand(kind='number', value=300))]
        t = run_symbol(self.algo(strategy=StrategyConfig(template='custom', long_entry=rule),
                                 stop_loss=Level(enabled=True, unit='percent', value=1)), b, '5m')[0][0]
        self.assertEqual(t['exit'], 299.95)                 # 303 x 0.99 = 299.97 -> nearest ₹0.05
        self.assertIn('filled 299.95 (NSE ₹0.05 tick)', t['exit_detail'])

    def test_stop_and_target_in_same_candle_is_explained(self):
        b = bars(self.up); b[3]['h'] = 110; b[3]['l'] = 90
        t = run_symbol(self.algo(take_profit=Level(enabled=True, unit='points', value=2),
                                 stop_loss=Level(enabled=True, unit='points', value=2)), b, '5m')[0][0]
        self.assertIn('stop is assumed first', t['exit_detail'])

    def test_gap_through_stop_fills_at_open(self):
        b = bars(self.up); b[4].update(o=95, l=94.5, h=95.2, c=95)
        t = run_symbol(self.algo(stop_loss=Level(enabled=True, unit='points', value=1)), b, '5m')[0][0]
        self.assertEqual(t['exit'], 95.0); self.assertIn('opened past it at 95.00', t['exit_detail'])

    def test_trailing_stop_uses_best_price(self):
        closes = [99, 99, 101, 104, 106, 106, 106]
        b = bars(closes); b[5]['l'] = 104
        t = run_symbol(self.algo(trailing_stop=Level(enabled=True, unit='points', value=1.5),
                                 stop_loss=Level(enabled=True, unit='points', value=3)), b, '5m')[0][0]
        self.assertEqual(t['reason'], 'trailing stop'); self.assertEqual(t['exit'], 104.6)   # best high 106.1 - 1.5
        self.assertIn('best price 106.10', t['exit_detail'])

    def test_trailing_stop_waits_until_armed(self):
        b = bars([99, 99, 100.1, 100.3, 100.0, 100.0, 100.0]); pt = lambda v: Level(enabled=True, unit='points', value=v)            # entry 100.1, best high 100.4
        run = lambda book, **k: run_symbol(self.algo(trailing_stop=pt(0.2), **k), book, '5m')[0]
        self.assertEqual(run(b)[0]['reason'], 'trailing stop')                                       # without arming it is stopped out
        self.assertEqual([t['reason'] for t in run(b, trail_arm=pt(0.4))], ['end of test'])           # best profit 0.3: never armed
        t = run(b, trail_arm=pt(0.3))[0]; self.assertEqual((t['reason'], t['exit']), ('trailing stop', 100.2)); self.assertIn('armed at 0.3 pts profit', t['exit_detail'])     # reached exactly
        self.assertEqual(run(b, trail_arm=pt(0.4), stop_loss=pt(0.15))[0]['reason'], 'stop loss')     # the fixed stop works before arming
        jump = bars([99, 99, 100.1, 100.1, 100.1]); jump[3].update(h=101, l=100)                       # arms and falls back inside one candle: only the next candle can use it
        self.assertEqual(run(jump, trail_arm=pt(0.4))[0]['exit_time'], jump[4]['t'])
        short = bars([101, 101, 99.9, 99.7, 100.0, 100.0]); sell = StrategyConfig(template='custom', short_entry=[Condition(left=Operand(kind='price'), op='crosses_below', right=Operand(kind='number', value=100))])
        got = [run(short, direction='short', strategy=sell, trail_arm=pt(v))[0]['reason'] for v in (0.3, 0.4)]; self.assertEqual(got, ['trailing stop', 'end of test'])

    def test_take_profit_detail(self):
        t = run_symbol(self.algo(take_profit=Level(enabled=True, unit='percent', value=1)), bars([99, 99, 101, 101, 103, 103]), '5m')[0][0]
        self.assertEqual(t['reason'], 'take profit'); self.assertIn('Take profit 1% from entry 101.00 = 102.01', t['exit_detail'])

    def test_exit_rule_vs_opposite_signal(self):
        exit_rule = [Condition(left=Operand(kind='price'), op='<', right=Operand(kind='number', value=100.5))]
        s = StrategyConfig(template='custom', exit_on_opposite=False, long_exit=exit_rule,
                           long_entry=[Condition(left=Operand(kind='price'), op='crosses_above', right=Operand(kind='number', value=100))])
        t = run_symbol(self.algo(strategy=s), bars([99, 99, 101, 101, 100, 100, 100]), '5m')[0][0]
        self.assertEqual(t['reason'], 'exit rule'); self.assertIn('Long exit rule: Close is below 100.5', t['exit_detail'])
        s2 = StrategyConfig(template='custom',
                            long_entry=s.long_entry, short_entry=[Condition(left=Operand(kind='price'), op='crosses_below', right=Operand(kind='number', value=100))])
        t2 = run_symbol(self.algo(strategy=s2), bars([99, 99, 101, 101, 99, 99, 99]), '5m')[0][0]
        self.assertEqual(t2['reason'], 'opposite signal'); self.assertIn('Opposite short signal: Close crossed below 100', t2['exit_detail'])

    def test_square_off_detail_and_session_end(self):
        late = bars([99, 99, 101, 102, 102, 102], start=datetime(2026, 12, 1, 14, 55, tzinfo=IST))
        t = run_symbol(self.algo(squareoff='15:15'), late, '5m')[0][0]
        self.assertIn('square-off at 15:15', t['exit_detail'])

    def test_max_loss_per_day_counts_open_position(self):
        b = bars([99, 99, 101, 101, 96, 96, 101, 99, 101])
        t = run_symbol(self.algo(quantity=10, max_loss_day=40), b, '5m')[0]
        self.assertEqual(t[0]['reason'], 'max loss per day')          # open loss ~ -50 at the 96 close, nothing closed yet
        self.assertEqual(len(t), 1)                                    # no more trades that day
        pct = run_symbol(self.algo(quantity=10, capital=2000, max_loss_day=2, max_loss_unit='percent'), b, '5m')[0]      # 2% of 2,000 = 40
        self.assertEqual([(x['reason'], x['net']) for x in pct], [(x['reason'], x['net']) for x in t]); self.assertIn('2% (₹40)', pct[0]['exit_detail'])

    def test_max_profit_per_day_in_percent_equals_rupees(self):
        b = bars([99, 99, 101, 101, 106, 106, 101, 99, 101])
        one, two = (run_symbol(self.algo(quantity=10, capital=2000, **k), b, '5m')[0] for k in (dict(max_profit_day=30), dict(max_profit_day=1.5, max_profit_unit='percent')))
        self.assertEqual(one[0]['reason'], 'max profit per day'); self.assertEqual([x['net'] for x in one], [x['net'] for x in two])

    def test_all_symbols_together_share_limits_and_money(self):
        up = bars([99, 99, 101, 101, 96, 96, 101, 99, 101]); flat = bars([49, 49, 49, 101, 101, 101, 101, 101, 101])            # B's signal comes one candle later
        both = lambda **kw: run_account(self.algo(limits_scope='all', capital=100000, quantity=10, **kw), [up, flat], '5m')
        (a, b), missed = both(); self.assertEqual((len(a[0]) > 0, len(b[0]), missed), (True, 1, {}))
        (a, b), missed = both(max_trades_day=1); self.assertEqual((len(a[0]), len(b[0])), (1, 0))                                # one trade for both, not one each
        (a, b), _ = both(max_loss_day=40); self.assertEqual({(t['reason'], t['exit_time']) for t in a[0] + b[0]}, {('max loss per day', up[4]['t'])})      # A's loss closes B too
        self.assertIn('for all symbols together', b[0][0]['exit_detail'])
        (a, b), missed = both(max_open=1); self.assertEqual((len(b[0]), missed), (0, {SKIPPED['open']: 1}))
        poor = dict(qty_mode='capital', allocation_pct=100, leverage=1)
        (a, b), missed = run_account(self.algo(limits_scope='all', capital=5000, **poor), [up, flat], '5m'); self.assertEqual((len(b[0]), missed), (0, {SKIPPED['money']: 1}))
        (a, b), missed = run_account(self.algo(limits_scope='all', capital=5000, **dict(poor, allocation_pct=50)), [up, flat], '5m'); self.assertEqual((len(b[0]), missed), (1, {}))

    def test_together_report_counts_the_capital_once(self):
        from datetime import date
        from unittest.mock import patch
        from app import nse_algo as A
        book = bars([99, 99, 101] + [101 + i for i in range(40)], start=datetime(2026, 12, 1, 9, 15, tzinfo=IST))
        with patch.object(A, 'backtest_candles', lambda *a: (book, 'x')), patch.object(A, 'db', lambda: dict(algos=[], screeners=[], backtests=[])):
            run = lambda scope: A.backtest(A.BacktestRun(algo=self.algo(symbols=['AAA', 'BBB'], capital=50000, quantity=10, limits_scope=scope), start=date(2026, 12, 1), end=date(2026, 12, 1), save=False))
            one, two = run('all'), run('symbol')
        self.assertEqual((one['overall']['capital'], two['overall']['capital'], one['shared'], two['shared']), (50000, 100000, True, False)); self.assertEqual(one['overall']['total_pnl'], two['overall']['total_pnl'])

    def test_time_filter_reentry_block_and_pyramid(self):
        b = bars([99, 99, 101, 101, 101, 101])                         # entry candle opens 09:30
        self.assertEqual(run_symbol(self.algo(time_filter=True, time_from='09:45', time_to='14:45'), b, '5m')[0], [])
        self.assertEqual(len(run_symbol(self.algo(time_filter=True, time_from='09:30', time_to='14:45'), b, '5m')[0]), 1)
        wave = [99, 99, 101, 99, 101, 99, 101, 99, 101, 99]
        s = StrategyConfig(template='custom', exit_on_opposite=False,
                           long_entry=[Condition(left=Operand(kind='price'), op='crosses_above', right=Operand(kind='number', value=100))],
                           long_exit=[Condition(left=Operand(kind='price'), op='crosses_below', right=Operand(kind='number', value=100))])
        free = run_symbol(self.algo(strategy=s), bars(wave), '5m')[0]
        blocked = run_symbol(self.algo(strategy=s, reentry_block=3), bars(wave), '5m')[0]
        self.assertGreater(len(free), len(blocked))
        climb = [99, 99, 101, 100, 102, 101, 103, 103, 103]
        s3 = StrategyConfig(template='custom', exit_on_opposite=False,
                            long_entry=[Condition(left=Operand(kind='price'), op='>', right=Operand(kind='number', value=100))])
        self.assertEqual(len(run_symbol(self.algo(strategy=s3, pyramid=2), bars(climb), '5m')[0]), 3)
        self.assertEqual(len(run_symbol(self.algo(strategy=s3, pyramid=0), bars(climb), '5m')[0]), 1)

    def test_capital_sizing_slippage_and_no_overnight_shorts(self):
        b = bars([99, 99, 101, 101, 101])
        t = run_symbol(self.algo(qty_mode='capital', capital=10100, allocation_pct=50, leverage=5,
                                 entry_slippage=Level(enabled=True, unit='points', value=0.5)), b, '5m')[0][0]
        self.assertEqual(t['entry'], 101.5); self.assertEqual(t['qty'], int(10100 * 0.5 * 5 / 101.5))
        self.assertIn('50% of ₹10,100 x 5 leverage', t['entry_detail'])
        s = StrategyConfig(template='custom', short_entry=[Condition(left=Operand(kind='price'), op='crosses_below', right=Operand(kind='number', value=100))])
        dn = bars([101, 101, 99, 99, 99])
        self.assertEqual(len(run_symbol(self.algo(strategy=s, direction='short'), dn, '5m')[0]), 1)
        self.assertEqual(run_symbol(self.algo(strategy=s, direction='short', intraday=False), dn, '5m')[0], [])

    def test_no_entries_during_warmup(self):
        b = bars([99, 99, 101, 101, 99, 99, 101, 101, 101])
        trades = run_symbol(self.algo(), b, '5m', start_ms=b[5]['t'])[0]
        self.assertTrue(trades and all(t['entry_time'] >= b[5]['t'] for t in trades))


class ChargesSettingTests(unittest.TestCase):
    algo = EngineTests.algo

    def test_charges_off_flat_and_default(self):
        from app.nse_charges import ChargesConfig
        b = bars([99, 99, 101, 101, 103, 103])
        tp = Level(enabled=True, unit='points', value=1.5)
        off = run_symbol(self.algo(take_profit=tp, charges=ChargesConfig(enabled=False)), b, '5m')[0][0]
        self.assertEqual((off['charges'], off['net'], set(off['charges_parts'].values())), (0, off['gross'], {0}))
        flat = run_symbol(self.algo(take_profit=tp, charges=ChargesConfig(brokerage='flat', brokerage_value=10, statutory=False)), b, '5m')[0][0]
        self.assertEqual((flat['charges'], flat['charges_parts']['brokerage'], flat['charges_parts']['stt']), (20, 20, 0))
        default = run_symbol(self.algo(take_profit=tp), b, '5m')[0][0]
        self.assertGreater(default['charges_parts']['stt'], 0)          # intraday STT on the sell
        self.assertAlmostEqual(sum(default['charges_parts'].values()), default['charges'], places=2)


class AlgoRoundTripTests(unittest.TestCase):
    def test_every_setting_survives_save_and_reload(self):
        import tempfile, os
        from pathlib import Path
        from app import nse_algo
        a = Algo(name='Round trip', timeframe='15m', direction='short', qty_mode='shares', quantity=7, allocation_pct=40, leverage=3,
                 capital=250000, time_filter=True, time_from='10:00', time_to='13:30', symbols=['SBIN', 'tcs'],
                 take_profit=Level(enabled=True, unit='points', value=4), stop_loss=Level(enabled=True, unit='percent', value=0.7),
                 trailing_stop=Level(enabled=True, unit='points', value=2.5), intraday=True, squareoff='15:05', max_loss_day=1500,
                 max_profit_day=2500, max_trades_day=3, reentry_block=4, pyramid=2,
                 entry_slippage=Level(enabled=False, unit='percent', value=0.02), exit_slippage=Level(enabled=True, unit='points', value=0.1),
                 charges=dict(enabled=True, brokerage='percent', brokerage_value=0.05, statutory=False),
                 strategy=StrategyConfig(template='ma_cross', ma_type='sma', fast=5, slow=13, trend_filter=True, trend_type='ema', trend_period=50,
                                         rsi_filter=True, rsi_period=9, rsi_long_max=65, rsi_short_min=35, adx_filter=True, adx_min=25,
                                         vwap_filter=True, supertrend_filter=True, st_period=7, st_mult=2.5, exit_on_opposite=False))
        with tempfile.TemporaryDirectory() as d:
            old = nse_algo.STORE
            nse_algo.STORE = Path(d) / 'store.json'
            try:
                saved = nse_algo.save_algo(a)
                loaded = next(x for x in nse_algo.list_algos() if x['id'] == saved['id'])
                again = Algo(**{k: v for k, v in loaded.items() if k in Algo.model_fields})
            finally:
                nse_algo.STORE = old
        want = a.model_dump(); want['symbols'] = ['SBIN', 'TCS']; want['id'] = saved['id']
        self.assertEqual(again.model_dump(), want)


class ShortlistIndicatorTests(unittest.TestCase):
    """Indicators added for the momentum shortlist, worked out from plain candles."""
    def days(self, n, closes=(100, 101, 102), volume=1000):
        out = []
        for d in range(n):
            day = bars([c + d for c in closes], start=datetime(2026, 11, 2, 9, 15, tzinfo=IST) + timedelta(days=d))
            for b in day: b['v'] = volume
            out += day
        return out

    def value(self, b, kind, interval='5m', **kw):
        from app.nse_algo import series
        return series(b, Operand(kind=kind, **kw), interval)

    def test_changes_and_daily_range_use_earlier_days_only(self):
        b = self.days(16); i = 15 * 3; pc = 102 + 14                       # each day closes at 102 + its number
        self.assertAlmostEqual(self.value(b, 'day_change')[i], ((100 + 15) / pc - 1) * 100)
        self.assertAlmostEqual(self.value(b, 'week_change')[i], (pc / (102 + 9) - 1) * 100)
        self.assertIsNone(self.value(b, 'day_change')[0]); self.assertIsNone(self.value(b, 'week_change')[5 * 3])
        self.assertIsNotNone(self.value(b, 'week_change')[6 * 3])
        daily = self.value(b, 'daily_atr'); self.assertIsNone(daily[14 * 3])
        self.assertAlmostEqual(daily[i], (102.1 - 99.9) / pc * 100)        # every day's true range is 2.2
        before = list(daily); b[-1]['h'] = 500
        self.assertEqual(self.value(b, 'daily_atr'), before)               # today's own range is not used

    def test_volume_against_the_usual_for_the_time_of_day(self):
        b = self.days(12); b[-1]['v'] = 3000
        self.assertEqual(self.value(b, 'slot_volume')[-1], 3.0)
        self.assertAlmostEqual(self.value(b, 'tod_rvol')[-1], 5000 / 3000)
        self.assertIsNone(self.value(b, 'slot_volume')[9 * 3]); self.assertEqual(self.value(b, 'slot_volume')[10 * 3], 1.0)

    def test_recent_extremes_and_ema_touch_restart_each_day(self):
        b = self.days(2, closes=(100, 101, 102, 103)); hi, lo = self.value(b, 'highest', period=2), self.value(b, 'lowest', period=2)
        self.assertEqual(hi[:4], [None, None, 101.1, 102.1]); self.assertEqual(lo[:4], [None, None, 99.9, 99.9]); self.assertEqual(hi[4:6], [None, None])
        x = bars([10, 10, 10, 10, 9, 11, 12, 13]); x[6]['l'], x[7]['l'] = 11.5, 12.5      # EMA 3 is 11.1 and 12.1 there
        self.assertEqual(self.value(x, 'ema_touch', period=3)[4:], [0, 0, 1, 2])


class AtrAndRiskExitTests(unittest.TestCase):
    algo = EngineTests.algo

    def test_atr_stop_and_target_in_multiples_of_risk(self):
        from app.nse_algo import true_range, wilder
        b = bars([99] * 20 + [101, 101, 101, 101]); entry = 101.0
        atr = wilder(true_range(b), 14)[20]; target = entry + 2 * 1.5 * atr; b[22]['h'] = target + 1
        trades, *_ = run_symbol(self.algo(stop_loss=Level(enabled=True, unit='atr', value=1.5), take_profit=Level(enabled=True, unit='r', value=2),
                                          qty_mode='risk', risk_pct=1, capital=100000), b, '5m')
        t = trades[0]
        self.assertEqual(t['reason'], 'take profit'); self.assertAlmostEqual(t['exit'], round(target, 2), places=2)
        self.assertEqual(t['qty'], int(1000 / (1.5 * atr))); self.assertIn('2 × risk', t['exit_detail']); self.assertIn('1% risk', t['entry_detail'])

    def test_no_trade_before_atr_is_known(self):
        self.assertEqual(run_symbol(self.algo(stop_loss=Level(enabled=True, unit='atr', value=2)), bars([99, 99, 101, 102, 103]), '5m')[0], [])

    def test_settings_that_cannot_work_are_refused(self):
        from fastapi import HTTPException
        from app.nse_algo import check_exits
        for bad in (dict(qty_mode='risk'), dict(take_profit=Level(enabled=True, unit='r', value=2)), dict(stop_loss=Level(enabled=True, unit='r', value=1))):
            with self.assertRaises(HTTPException): check_exits(self.algo(**bad))
        check_exits(self.algo(qty_mode='risk', stop_loss=Level(enabled=True, value=1)))

    def test_shortlist_settings_survive_save_and_reload(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from app import nse_algo
        a = self.algo(symbol_source='shortlist', list_within=45, max_open=4, qty_mode='risk', risk_pct=0.75, stop_loss=Level(enabled=True, unit='atr', value=2.5),
                      take_profit=Level(enabled=True, unit='r', value=1.5), trailing_stop=Level(enabled=True, unit='atr', value=4))
        with tempfile.TemporaryDirectory() as d, patch.object(nse_algo, 'STORE', Path(d) / 'store.json'):
            saved = nse_algo.save_algo(a); loaded = next(x for x in nse_algo.list_algos() if x['id'] == saved['id'])
        self.assertEqual(Algo(**{k: v for k, v in loaded.items() if k in Algo.model_fields}).model_dump(), dict(a.model_dump(), id=saved['id']))


def test_backtests_read_older_minutes_from_the_second_source(monkeypatch):
    """Yahoo drops 1-minute prices after about 7 days; an older day must still be testable, inside the asked period only."""
    from datetime import datetime, timedelta
    from app import archive_nse, nse_algo as A, nse_shortlist as N
    day = datetime.now(A.IST).replace(hour=9, minute=15, second=0, microsecond=0) - timedelta(days=20)
    while day.weekday() > 4: day -= timedelta(days=1)
    rows = [[(day + timedelta(minutes=m)).isoformat(), 100 + m, 101 + m, 99 + m, 100.5 + m, 10, 0] for m in range(-5, 380)][::-1]
    monkeypatch.setattr(archive_nse, 'instrument_keys', lambda now: {'OLD': 'NSE_EQ|X'}); monkeypatch.setattr(N, '_candles', lambda path: rows)
    monkeypatch.setattr(A, 'candles', lambda *a: ['yahoo']); A._cache.clear()
    midnight = int(day.replace(hour=0, minute=0).timestamp() * 1000)
    one, source = A.backtest_candles('OLD', '1m', midnight, midnight + 86400000); three, _ = A.backtest_candles('OLD', '3m', midnight, midnight + 86400000)
    assert 'Upstox' in source and len(one) == 375 and [b['o'] for b in one[:2]] == [100, 101]
    assert len(three) == 125 and (three[0]['o'], three[0]['h'], three[0]['c'], three[0]['v']) == (100, 103, 102.5, 30)
    now = int(datetime.now().timestamp() * 1000); assert A.backtest_candles('OLD', '1m', now - 86400000, now) == (['yahoo'], 'Yahoo Finance (free)')
    assert A.backtest_candles('MISSING', '1m', midnight, midnight + 86400000)[0] == ['yahoo']
    A._cache.clear()


def test_last_updated_strategy_is_listed_first_and_teams_stay_together():
    from app.nse_algo import newest_first
    row = lambda i, t, members=(): dict(id=i, updated=t, strategy=dict(members=list(members)))
    names = lambda *rows: [a['id'] for a in newest_first(rows)]
    assert names(row('a', '1'), row('b', '3'), row('c', '2')) == ['b', 'c', 'a']
    assert names(row('t', '1', 'yx'), row('x', '1'), row('n', '1'), row('y', '1')) == ['t', 'y', 'x', 'n']     # same time: the team's own order
    assert names(row('x', '1'), row('y', '1'), row('n', '2'), row('t', '5', 'xy')) == ['t', 'x', 'y', 'n']     # editing a team brings its strategies along
    assert names(row('t', '1', 'xy'), row('x', '1'), row('y', '4'), row('n', '2')) == ['y', 'n', 't', 'x']     # an edited member goes to the top itself
