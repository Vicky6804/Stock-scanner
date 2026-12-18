from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

from pydantic import ValidationError

from app.quant.api import depth_metrics
from app.quant.market_data import (BinancePublic, Candle, CandleQuery, CandleStore, INTERVAL_MS,
                                   ProviderError, ResearchData, aggregate, bucket_start)

START = 1704067200000  # Monday 2024-01-01 00:00 UTC.
MINUTE = 60000


def raw(index=0, close='100', interval='1m'):
    opened = START + index * INTERVAL_MS[interval]
    return [opened, '100', '102', '99', close, '10', opened + INTERVAL_MS[interval] - 1,
            '1000', 20, '6', '600', '0']


class Provider:
    root = 'fixture://deterministic-test-only'

    def __init__(self, rows, now=START + 3 * MINUTE):
        self.rows, self.now, self.calls = rows, now, []

    def server_time(self):
        return self.now

    def klines(self, symbol, interval, start, end):
        self.calls.append((start, end))
        return [r for r in self.rows if start <= r[0] < end]


class DataTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = CandleStore(Path(self.directory.name) / 'test.sqlite3')

    def history(self, provider, **kwargs):
        query = CandleQuery(interval='1m', start=START, end=START + 3 * MINUTE, **kwargs)
        return ResearchData(self.store, lambda product: provider).history(query)

    def test_decimal_precision_roundtrip_and_hash_reproducibility(self):
        provider = Provider([raw(i, '100.00000001') for i in range(3)])
        result = self.history(provider)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['bars'][0]['close'], '100.00000001')
        again = self.history(provider)
        self.assertEqual(result['dataset_hash'], again['dataset_hash'])
        self.assertTrue(again['cache_used'])
        self.assertEqual(len(provider.calls), 1)

    def test_incremental_update_and_product_separation(self):
        provider = Provider([raw(i) for i in range(3)], START + 2 * MINUTE)
        short_query = CandleQuery(interval='1m', start=START, end=START + 2 * MINUTE)
        engine = ResearchData(self.store, lambda product: provider)
        engine.history(short_query)
        provider.now += MINUTE
        result = self.history(provider)
        self.assertEqual(provider.calls[-1][0], START + MINUTE)  # Reconcile overlapping last completed bar.
        self.assertEqual(result['quality']['returned_bars'], 3)
        self.assertEqual(self.store.read('perpetual', 'BTCUSDT', '1m', START, START + 3 * MINUTE), [])
        other = self.history(provider, product='perpetual')
        self.assertNotEqual(result['dataset_hash'], other['dataset_hash'])

    def test_gaps_and_incomplete_are_not_filled(self):
        provider = Provider([raw(0), raw(2), raw(3)], START + 3 * MINUTE + 1000)
        query = CandleQuery(interval='1m', start=START, end=provider.now)
        result = ResearchData(self.store, lambda product: provider).history(query)
        self.assertEqual(result['quality']['missing_open_times'], [START + MINUTE])
        self.assertEqual(result['quality']['incomplete_withheld'], 1)
        self.assertEqual(len(result['bars']), 2)
        self.assertEqual(result['status'], 'partial')

    def test_duplicates_and_conflicts_are_quarantined_persistently(self):
        provider = Provider([raw(0), raw(0), raw(1), raw(1, '101'), raw(1), raw(2)])
        result = self.history(provider)
        self.assertEqual(result['quality']['duplicate_count'], 3)
        self.assertEqual(result['quality']['conflicting_duplicates'], 1)
        self.assertEqual(result['quality']['missing_open_times'], [START + MINUTE])
        stored = self.store.read('spot', 'BTCUSDT', '1m', START, START + 3 * MINUTE)
        self.assertEqual(len(stored), 2)
        provider.rows = [raw(i) for i in range(3)]
        self.assertEqual(self.history(provider)['status'], 'ok')

    def test_revisions_and_delayed_updates_cannot_reopen_final(self):
        provider = Provider([raw(i) for i in range(3)])
        before = self.history(provider)
        provider.rows[0] = raw(0, '101')
        after = self.history(provider, refresh=True)
        self.assertEqual(after['quality']['recorded_revisions'], 1)
        self.assertNotEqual(before['dataset_hash'], after['dataset_hash'])
        delayed = Candle.from_kline(raw(0), START, '1m')
        self.store.write('spot', 'BTCUSDT', '1m', [delayed], START)
        first = self.store.read('spot', 'BTCUSDT', '1m', START, START + MINUTE)[0]
        self.assertTrue(first.closed)
        self.assertEqual(first.close, Decimal('101'))

    def test_invalid_bars_are_reported_not_synthesized(self):
        bad = raw(1); bad[4] = '200'
        result = self.history(Provider([raw(0), bad, raw(2)]))
        self.assertEqual(len(result['bars']), 2)
        self.assertEqual(result['quality']['missing_count'], 1)
        self.assertEqual(len(result['quality']['rejected']), 1)

    def test_failed_provider_retains_explicitly_partial_cached_history(self):
        self.store.write('spot', 'BTCUSDT', '1m', [Candle.from_kline(raw(), START + 3 * MINUTE, '1m')], START)
        provider = Provider([])
        provider.klines = Mock(side_effect=ProviderError('offline'))
        result = self.history(provider)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(len(result['bars']), 1)
        self.assertEqual(result['provider_error']['message'], 'offline')

    def test_concurrent_upserts_preserve_single_candle_identity(self):
        candle = Candle.from_kline(raw(), START + MINUTE, '1m')
        barrier = Barrier(4)
        def write(_):
            barrier.wait(timeout=5)
            self.store.write('spot', 'BTCUSDT', '1m', [candle], START)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(write, range(4)))
        self.assertEqual(len(self.store.read('spot', 'BTCUSDT', '1m', START, START + MINUTE)), 1)
        self.assertEqual(self.store.revision_count('spot', 'BTCUSDT', '1m', START, START + MINUTE), 0)

    def test_aggregation_requires_all_completed_constituents(self):
        candles = [Candle.from_kline(raw(i), START + 5 * MINUTE, '1m') for i in range(5)]
        result, rejected = aggregate(candles, '1m', '5m')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].base_volume, Decimal('50'))
        self.assertEqual(result[0].quote_volume, Decimal('5000'))
        self.assertEqual(result[0].trades, 100)
        self.assertEqual(rejected, [])
        self.assertEqual(aggregate(candles[:-1], '1m', '5m'), ([], [START]))
        self.assertEqual(aggregate(candles + [candles[0]], '1m', '5m'), ([], [START]))
        unfinished = candles[-1].model_copy(update={'closed': False})
        self.assertEqual(aggregate(candles[:-1] + [unfinished], '1m', '5m'), ([], [START]))

    def test_week_alignment_request_bounds_and_all_native_intervals(self):
        self.assertEqual(bucket_start(START + 2 * 86400000, '1w'), START)
        for interval in INTERVAL_MS:
            CandleQuery(interval=interval)
        for kwargs in [dict(start=START + 1), dict(end=START + 99 * MINUTE), dict(start=START + 3 * MINUTE)]:
            with self.assertRaises(ValueError):
                CandleQuery(interval='1m', **kwargs).bounds(START + 3 * MINUTE)
        with self.assertRaises(ValueError):
            CandleQuery(interval='1m', start=START, end=START + 6000 * MINUTE).bounds(START + 6000 * MINUTE)
        with self.assertRaises(ValidationError):
            CandleQuery(product='coin_margined')

    def test_invalid_volume_nan_and_timestamp_alignment(self):
        for position, value in [(4, 'NaN'), (5, '-1'), (9, '11'), (7, '1')]:
            values = raw(); values[position] = value
            with self.assertRaises(ValueError):
                Candle.from_kline(values, START + MINUTE, '1m')
        values = raw();values[0] += 1
        with self.assertRaises(ValueError):
            Candle.from_kline(values, START + MINUTE, '1m')


class PublicProviderTests(unittest.TestCase):
    def setUp(self):
        BinancePublic._cooldowns.clear()

    def test_rate_limit_is_shared_and_respects_retry_after(self):
        response = Mock(status_code=429, headers={'Retry-After': '10'})
        with patch('app.quant.market_data.requests.get', return_value=response) as request:
            with self.assertRaises(ProviderError) as error:
                BinancePublic('spot').get('/time')
            self.assertEqual(error.exception.retry_after, 10)
            with self.assertRaises(ProviderError):
                BinancePublic('spot').get('/time')
            self.assertEqual(request.call_count, 1)
        self.assertNotIn('https://fapi.binance.com', BinancePublic._cooldowns)

    def test_depth_costs_and_insufficient_liquidity(self):
        book = dict(bids=[['99', '2'], ['98', '1']], asks=[['101', '2'], ['102', '1']])
        metrics = depth_metrics(book, Decimal('202'))
        self.assertEqual(metrics['spread_bps'], '200.00')
        self.assertEqual(metrics['execution_estimate']['buy']['estimated_average_price'], '101')
        self.assertEqual(Decimal(metrics['execution_estimate']['buy']['adverse_bps']), Decimal('100'))
        too_large = depth_metrics(book, Decimal('1000'))
        self.assertFalse(too_large['execution_estimate']['buy']['covered'])
        self.assertIsNone(too_large['execution_estimate']['buy']['estimated_average_price'])
        with self.assertRaises(ValueError):
            depth_metrics(dict(bids=[['102', '1']], asks=[['101', '1']]), Decimal('100'))


if __name__ == '__main__':
    unittest.main()
