import unittest
from app.indicators import ema, indicator_series


class IndicatorTests(unittest.TestCase):
    def test_ema_warmup_and_seed(self):
        self.assertEqual(ema([1, 2, 3, 4], 3), [None, None, 2, 3])

    def test_future_bars_do_not_change_past_outputs(self):
        bars = [dict(time=str(i), open=10+i, high=12+i, low=9+i, close=11+i, volume=100+i) for i in range(70)]
        self.assertEqual(indicator_series(bars[:55]), indicator_series(bars)[:55])
        result = indicator_series(bars)
        self.assertIsNone(result[32]['macd_signal'])
        self.assertIsNotNone(result[33]['macd_signal'])
        self.assertIsNone(result[19]['volume_ratio'])
        self.assertIsNotNone(result[20]['volume_ratio'])

    def test_inconsistent_prices_are_rejected(self):
        with self.assertRaises(ValueError):
            indicator_series([dict(time='x', open=10, high=9, low=8, close=10)])
