"""NSE cash strategies in the saved-strategy engine, and 15s/30s/45s Binance Spot candles."""
from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.quant.api import quant_router
from app.quant.market_data import BinancePublic, Candle, CandleQuery, INTERVAL_MS, ProviderError, expected_bars
from app.quant.portfolio_ledger import digest
from app.quant.strategy_registry import save_version, SaveVersion
from app.quant.strategy_rules import ExecutionSettings, PositionSizing, StrategyDefinition, StrategyRisk
from test_quant_execution_model import T, D, F, candle
from test_quant_position_lifecycle import definition


def variant(**changes):
    body = definition().model_dump(mode='json')
    body.update(changes)
    return StrategyDefinition.model_validate(body)


def nse_definition():
    model = definition(risk=StrategyRisk(min_quote_volume=0), execution=ExecutionSettings(slippage_bps_per_side=0),
                       sizing=PositionSizing(value='1000'))
    body = model.model_dump(mode='json')
    body.update(product='nse', symbols=['RELIANCE'])
    return StrategyDefinition.model_validate(body)


class DefinitionContractTests(unittest.TestCase):
    def test_nse_long_cash_definition_is_valid(self):
        self.assertEqual(nse_definition().product, 'nse')

    def test_nse_rejects_short_and_unsupported_timeframes(self):
        with self.assertRaisesRegex(ValidationError, 'unlevered long'):
            variant(product='nse', symbols=['RELIANCE'], direction='short')
        body = variant(product='nse', symbols=['RELIANCE']).model_dump(mode='json')
        body['entry'] = dict(kind='condition', timeframe='1h', field='close', operator='gt', value=0)  # Yahoo has no NSE 1h source
        with self.assertRaisesRegex(ValidationError, 'NSE strategies support'):
            StrategyDefinition.model_validate(body)

    def test_seconds_timeframes_are_spot_only(self):
        self.assertEqual(variant(timeframe='15s').timeframe, '15s')
        with self.assertRaisesRegex(ValidationError, 'Binance Spot only'):
            variant(product='nse', symbols=['RELIANCE'], timeframe='30s')

    def test_candle_query_rejects_seconds_outside_spot(self):
        self.assertEqual(CandleQuery(product='spot', interval='45s').interval, '45s')
        for product in ('perpetual', 'nse'):
            with self.assertRaisesRegex(ValidationError, 'Binance Spot only'):
                CandleQuery(product=product, interval='15s')


def one_second(t, o, h, l, c, v, trades=1):
    v = Decimal(v)
    return [t, o, h, l, c, str(v), t + 999, str(v * Decimal(c)), trades, '0', '0', '0']


class SecondCandleTests(unittest.TestCase):
    def test_buckets_aggregate_traded_seconds_and_skip_forming_bucket(self):
        start = 1_700_000_010_000  # aligned to 15s and 30s
        rows = [one_second(start, '10', '11', '9', '10', '1'),
                one_second(start + 5000, '10', '12', '10', '11', '2', 3),
                one_second(start + 15000, '11', '11', '11', '11', '1'),   # next 15s bucket
                one_second(start + 30000, '11', '11', '11', '11', '1')]   # forming bucket: excluded
        calls = []

        def fake_get(self, path, **params):
            calls.append(params)
            return [r for r in rows if params['startTime'] <= r[0] <= params['endTime']]

        with patch.object(BinancePublic, 'get', fake_get):
            out = BinancePublic('spot').klines('BTCUSDT', '15s', start, start + 37000)
        self.assertTrue(all(c['interval'] == '1s' for c in calls))
        self.assertEqual([r[0] for r in out], [start, start + 15000])
        first = Candle.from_kline(out[0], start + 60000, '15s')
        self.assertEqual((first.open, first.high, first.low, first.close), (Decimal('10'), Decimal('12'), Decimal('9'), Decimal('11')))
        self.assertEqual((first.base_volume, first.trades, first.end_time - first.open_time), (Decimal('3'), 4, INTERVAL_MS['15s']))

    def test_perpetual_has_no_second_candles(self):
        with self.assertRaises(ProviderError):
            BinancePublic('perpetual').klines('BTCUSDT', '30s', 0, 60000)


class NseBacktestApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); path = Path(self.temp.name) / 'research.sqlite3'
        service = SimpleNamespace(store=SimpleNamespace(connect=lambda: sqlite3.connect(path, timeout=10)))
        self.patches = [patch('app.quant.strategy_registry.service', return_value=service),
                        patch('app.quant.backtest_api.service', return_value=service)]
        for p in self.patches: p.start()
        save_version(SaveVersion(strategy_id='nse', definition=nse_definition()))
        app = FastAPI(); app.include_router(quant_router); self.client = TestClient(app)
        bars = self.bars = [candle(T + i * D, high='101', low='99', close='100').model_dump(mode='json') for i in range(4)]
        self.window = (T, T + 4 * D)

        def dataset(query):
            return dict(bars=bars, start=self.window[0], end=self.window[1], dataset_hash=digest(bars), product='nse', symbol=query.symbol,
                        interval='1m', source='synthetic NSE fixture', quality=dict(missing_count=0), status='available')
        self.collector = patch('app.quant.backtest_api.candles', side_effect=dataset); self.collector.start()
        self.request = dict(dataset=dict(product='nse', symbol='RELIANCE', interval='1m', start=T, end=T + 4 * D, limit=4),
                            quote_asset='INR', spread_bps='0', assumption_source='Explicit synthetic NSE capacity assumptions',
                            instruments={'RELIANCE': dict(**F, buy_capacity_base='10', sell_capacity_base='10')})

    def tearDown(self):
        self.collector.stop(); self.client.close()
        for p in reversed(self.patches): p.stop()
        self.temp.cleanup()

    def test_nse_backtest_runs_in_inr_and_replays(self):
        response = self.client.post('/api/quant/strategies/nse/versions/1/backtests', json=self.request)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['portfolio']['quote_asset'], 'INR')
        self.assertEqual(len(result['decisions']), 4)
        replay = self.client.post('/api/quant/backtests/' + result['run_hash'] + '/replay')
        self.assertEqual(replay.json()['status'], 'verified', replay.text)

    def test_nse_backtest_spans_overnight_session_break(self):
        # Mon 2026-12-14 15:29 IST (last minute of the session), then Tue 09:15 and 09:16 IST. Weekday calendar fallback.
        # The signal at Monday's close must fill at Tuesday's open rather than being cancelled as a missing candle.
        monday_last, tuesday = 1797242340000, 1797306300000
        opens = [monday_last, tuesday, tuesday + D]
        self.bars[:] = [candle(t, high='101', low='99', close='100').model_dump(mode='json') for t in opens]
        self.window = (monday_last, tuesday + 2 * D)
        self.request['dataset'].update(start=monday_last, end=tuesday + 2 * D, limit=3)
        with patch('app.quant.nse_data.trading_days', return_value=(frozenset(), None)):
            self.assertEqual(expected_bars('nse', '1m', monday_last, tuesday + 2 * D), 3)
            response = self.client.post('/api/quant/strategies/nse/versions/1/backtests', json=self.request)
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(len(result['decisions']), 3)
            fills = [e for e in result['order_events'] if e.get('status') == 'fill']
            self.assertEqual([e['time'] for e in fills], [tuesday], result['order_events'])
            replay = self.client.post('/api/quant/backtests/' + result['run_hash'] + '/replay')
            self.assertEqual(replay.json()['status'], 'verified', replay.text)

    def test_nse_backtest_requires_inr(self):
        self.request['quote_asset'] = 'USDT'
        response = self.client.post('/api/quant/strategies/nse/versions/1/backtests', json=self.request)
        self.assertEqual(response.status_code, 422)
        self.assertIn('INR', response.text)


if __name__ == '__main__':
    unittest.main()
