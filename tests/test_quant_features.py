from decimal import Decimal
import unittest

from app.quant.features import features
from app.quant.market_data import Candle
from app.quant.stream import stream_candle

START = 1704067200000
STEP = 60000


def candles(count=220):
    output = []
    for index in range(count):
        close = Decimal(100) + Decimal(index)
        output.append(Candle(open_time=START + index * STEP, end_time=START + (index + 1) * STEP,
                             open=close, high=close+1, low=close-1, close=close,
                             base_volume=10, quote_volume=10*close, trades=10,
                             taker_buy_base=6, taker_buy_quote=6*close, closed=True))
    return output


class FeatureTests(unittest.TestCase):
    def test_independent_linear_ema_warmup_and_roc(self):
        series = features(candles(), '1m')
        self.assertIsNone(series[18]['ema_20'])
        self.assertAlmostEqual(series[19]['ema_20'], 109.5)
        self.assertIsNone(series[198]['ema_200'])
        self.assertAlmostEqual(series[199]['ema_200'], 199.5)
        self.assertAlmostEqual(series[10]['roc_10_pct'], 10)
        self.assertEqual(series[20]['rsi'], 100)
        self.assertAlmostEqual(series[20]['normalized_atr'], 2/120*100)
        self.assertAlmostEqual(series[20]['volume_ratio'], 1)
        self.assertEqual(series[20]['taker_delta_base'], '2')

    def test_future_values_do_not_rewrite_prior_features(self):
        original = candles()
        prefix = features(original[:80], '1m')
        original[-1] = original[-1].model_copy(update={'close': Decimal(1000), 'high': Decimal(1001), 'quote_volume': Decimal(10000)})
        self.assertEqual(prefix, features(original, '1m')[:80])

    def test_gaps_reset_indicator_warmup(self):
        data = candles(60)
        output = features(data[:30] + data[31:], '1m')
        self.assertEqual(output[30]['bars_since_gap'], 1)
        self.assertIsNone(output[30]['ema_20'])
        self.assertIsNone(output[48]['ema_20'])
        self.assertIsNotNone(output[49]['ema_20'])

    def test_truncated_session_and_unfinished_bars_are_not_full_research(self):
        output = features(candles(10)[3:], '1m')
        self.assertTrue(all(row['vwap'] is None for row in output))
        invalid = candles(3)
        invalid[-1] = invalid[-1].model_copy(update={'closed': False})
        with self.assertRaises(ValueError):
            features(invalid, '1m')

    def test_flat_series_has_neutral_rsi_and_undefined_zscore(self):
        data = [c.model_copy(update={'open': Decimal(100), 'close': Decimal(100), 'high': Decimal(100), 'low': Decimal(100), 'quote_volume': Decimal(1000)}) for c in candles(30)]
        result = features(data, '1m')[-1]
        self.assertEqual(result['rsi'], 50)
        self.assertEqual(result['realized_volatility_20_pct'], 0)
        self.assertIsNone(result['price_zscore'])


class StreamNormalizationTests(unittest.TestCase):
    def payload(self):
        return dict(e='kline', E=START+STEP, s='BTCUSDT', k=dict(t=START, T=START+STEP-1,
                    s='BTCUSDT', i='1m', o='100', h='101', l='99', c='100', v='10', q='1000',
                    n=10, V='6', Q='600', x=True))

    def test_completed_and_forming_status_and_exchange_time(self):
        payload = self.payload()
        bar, observed = stream_candle(payload, 'BTCUSDT', '1m')
        self.assertTrue(bar.closed)
        self.assertEqual(observed, START+STEP)
        payload['k']['x'] = False
        self.assertFalse(stream_candle(payload, 'BTCUSDT', '1m')[0].closed)

    def test_wrong_product_symbol_interval_future_confirmation_rejected(self):
        for change in ['symbol', 'interval', 'event', 'future']:
            payload = self.payload()
            if change == 'symbol':payload['s'] = 'ETHUSDT'
            if change == 'interval':payload['k']['i'] = '5m'
            if change == 'event':payload['e'] = 'trade'
            if change == 'future':payload['E'] = START+STEP-2
            with self.subTest(change=change), self.assertRaises(ValueError):
                stream_candle(payload, 'BTCUSDT', '1m')


if __name__ == '__main__':
    unittest.main()


class SimpleMovingAverageFeatureTests(unittest.TestCase):
    def test_sma_50_and_200_are_plain_trailing_means(self):
        data = candles()
        out = features(data, '1m')
        closes = [float(c.close) for c in data]
        for i in (49, 120, 219):
            self.assertAlmostEqual(out[i]['sma_50'], sum(closes[i - 49:i + 1]) / 50, places=9)
        self.assertAlmostEqual(out[219]['sma_200'], sum(closes[20:220]) / 200, places=9)
        self.assertIsNone(out[48]['sma_50'])
        self.assertIsNone(out[198]['sma_200'])
