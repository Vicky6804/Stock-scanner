from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pandas as pd

from app import trade_context as context


class TradeContextTests(unittest.TestCase):
    def test_opening_range_requires_complete_observed_bars(self):
        start = datetime(2026, 12, 9, 9, 30, tzinfo=ZoneInfo('America/New_York'))
        period = context.Period(start, start + timedelta(hours=6, minutes=30))
        bars = [
            context.Bar(start + context.BAR_INTERVAL * index, 100, 101 + index, 98, 100, 50)
            for index in range(3)
        ]
        self.assertEqual(context._opening_range(bars, period, 1, bars[1].start), {'high': 101, 'low': 98})
        self.assertIsNone(context._opening_range(bars, period, 3, bars[-1].start))
        self.assertEqual(context._opening_range(bars, period, 3, start + timedelta(minutes=15)),
                         {'high': 103, 'low': 98})
        self.assertIsNone(context._opening_range(bars[1:], period, 3, period.end))
        self.assertIsNone(context._stock_vwap(bars[1:], period))

    def test_completed_history_sets_atr_and_full_session_volume_ratio(self):
        start = datetime(2026, 11, 1, tzinfo=timezone.utc)
        bars = [
            context.Bar(start + timedelta(days=index), 100, 104, 98, 102, 1000)
            for index in range(20)
        ]
        current = context.Bar(start + timedelta(days=20), 101, 107, 100, 106, 600)
        self.assertEqual(context._historical_metrics(bars, current),
                         {'atr_14': 6, 'average_daily_volume_20': 1000, 'volume_vs_full_day_avg': .6})
        self.assertIsNone(context._historical_metrics(bars[1:], current)['volume_vs_full_day_avg'])

    def test_same_time_rvol_excludes_partial_bars_and_discontinuous_sessions(self):
        start = datetime(2026, 12, 9, 9, 30, tzinfo=ZoneInfo('America/New_York'))
        schedules, bars = {}, []
        samples = [[80, 30, 900], [10, 20, 300], [25, 25, 1000], [700, None, 700]]
        for day_offset, volumes in enumerate(samples):
            opening = start - timedelta(days=day_offset)
            schedules[opening.date()] = {'regular': context.Period(
                opening, opening + timedelta(hours=6, minutes=30),
            )}
            bars.extend(context.Bar(opening + context.BAR_INTERVAL * index, 100, 101, 99, 100, volume)
                        for index, volume in enumerate(volumes) if volume is not None)

        regular = schedules[start.date()]['regular']
        latest = start + 2 * context.BAR_INTERVAL
        result = context._same_time_stock_rvol(bars, schedules, regular, latest, None)
        self.assertEqual(result, dict(same_time_rvol=2.75, same_time_sessions=2,
                                      same_time_elapsed_minutes=10))
        incomplete = context._same_time_stock_rvol(bars, schedules, regular, start, None)
        self.assertTrue(all(value is None for value in incomplete.values()))
        fewer_sessions = {day: schedule for day, schedule in schedules.items()
                          if day != (start - timedelta(days=1)).date()}
        unsupported = context._same_time_stock_rvol(bars, fewer_sessions, regular, latest, None)
        self.assertTrue(all(value is None for value in unsupported.values()))

    def test_yahoo_keeps_premarket_outside_regular_levels(self):
        tz = ZoneInfo('America/New_York')
        previous = datetime(2026, 12, 8, tzinfo=tz)
        today = datetime(2026, 12, 9, tzinfo=tz)
        pre = today.replace(hour=4)
        start = today.replace(hour=9, minute=30)
        end = today.replace(hour=16)
        fields = ['Open', 'High', 'Low', 'Close', 'Volume']
        daily = pd.DataFrame([[98, 101, 97, 100, 500], [102, 107, 101, 106, 1000]],
                             columns=fields, index=[previous, today])
        intraday = pd.DataFrame([[100, 140, 99, 119, 0], [102, 104, 101, 103, 120],
                                 [103, 107, 103, 106, 150]], columns=fields,
                                index=[pre, start, start + context.BAR_INTERVAL])
        metadata = dict(currency='USD', regularMarketTime=start.timestamp(), regularMarketPrice=106,
                        currentTradingPeriod={
                            'pre': dict(start=pre.timestamp(), end=start.timestamp()),
                            'regular': dict(start=start.timestamp(), end=end.timestamp()),
                        })
        with patch.object(context.yf, 'Ticker') as ticker:
            ticker.return_value.history.side_effect = [daily, intraday]
            ticker.return_value.get_history_metadata.return_value = metadata
            result = context._stock_context('us_stocks', 'AAPL', today.replace(hour=12), tz)
        self.assertEqual(result['session']['high'], 107)
        self.assertEqual(result['session']['state'], 'current')
        self.assertAlmostEqual(result['session']['gap_pct'], 2)
        self.assertEqual(result['session']['opening_range_5m'], {'high': 104, 'low': 101})
        self.assertIsNone(result['session']['opening_range_15m'])
        self.assertEqual(result['extended']['pre_market']['high'], 140)
        self.assertIsNone(result['extended']['pre_market']['volume'])
        self.assertIsNone(result['extended']['post_market'])

    def test_crypto_vwap_uses_actual_quote_and_base_volumes(self):
        start = datetime(2026, 12, 9, tzinfo=timezone.utc)
        day = context.Bar(start, 100, 113, 99, 111, 100, 10500)
        with patch.object(context, '_from_binance', side_effect=[[day], []]):
            result = context._crypto_context('BTCUSDT', start + timedelta(hours=5))
        self.assertEqual(result['session']['vwap'], 105)
        self.assertEqual(result['session']['state'], 'current')
        self.assertIsNone(result['last']['time'])
        self.assertIsNone(result['session']['gap_pct'])


if __name__ == '__main__':
    unittest.main()
