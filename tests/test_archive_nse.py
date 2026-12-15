from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import json
import gzip

from app import archive_nse as nse


class NSEOpeningTests(unittest.TestCase):
    def test_catalog_maps_cash_equity_series_and_rejects_ambiguity(self):
        entries = [dict(segment=segment, instrument_type=series, trading_symbol=symbol, instrument_key=key)
                   for segment, series, symbol, key in (
                       ('NSE_EQ', 'EQ', 'BEL', 'NSE_EQ|A'),
                       ('NSE_EQ', 'BE', 'MOREPENLAB', 'NSE_EQ|B'),
                       ('NSE_FO', 'FUT', 'BEL', 'NSE_FO|123'),
                       ('NSE_EQ', 'EQ', 'AMBIGUOUS', 'NSE_EQ|C'),
                       ('NSE_EQ', 'EQ', 'AMBIGUOUS', 'NSE_EQ|D'))]
        with TemporaryDirectory() as folder, patch.object(nse, 'CACHE_DIR', Path(folder)), \
             patch.object(nse, '_catalog', None), patch.object(nse, '_catalog_day', None), \
             patch.object(nse.requests, 'get') as fetch:
            fetch.return_value.content = gzip.compress(json.dumps(entries).encode())
            now = datetime(2026,12,14,tzinfo=nse.ZONE)
            self.assertEqual(nse.instrument_keys(now), {'BEL':'NSE_EQ|A','MOREPENLAB':'NSE_EQ|B'})
            nse.instrument_keys(now)
            self.assertEqual(fetch.call_count, 1)

    def candles(self, session, path):
        self.paths.append(path)
        now = self.now
        if '/days/1/' in path:
            return [[(now-timedelta(days=n)).replace(hour=0, minute=0).isoformat(), 10, 12, 9, 10, 100_000, 0]
                    for n in range(1, 76) if (now-timedelta(days=n)).weekday() < 5]
        if '/intraday/' in path:
            dates = [now.date()]
        else:
            last, first = [datetime.fromisoformat(d).date() for d in path.split('/')[-2:]]
            self.assertLessEqual((last-first).days, 27)
            dates = [first+timedelta(days=n) for n in range((last-first).days+1)]
        return [[datetime.combine(day, datetime.min.time(), nse.ZONE).replace(hour=9, minute=minute).isoformat(),
                 10, 12, 9, 11, 1234, 0] for day in dates if day.weekday() < 5 for minute in (15, 20)]

    def test_opening_volume_mapping_and_cached_history(self):
        self.now = datetime(2026, 12, 14, 10, tzinfo=nse.ZONE)
        self.paths = []
        with TemporaryDirectory() as folder, patch.object(nse, 'CACHE_DIR', Path(folder)), \
             patch.object(nse, 'instrument_keys', return_value={'BEL': 'NSE_EQ|TEST'}), \
             patch.object(nse, '_candles', side_effect=self.candles):
            opening = nse.load_openings('BEL.NS', self.now, {})
            row = opening[self.now.date()]
            self.assertEqual(row['volume'], 1234)
            self.assertEqual(row['close'], 11)
            self.assertEqual(row['previous_close'], 10)
            self.assertEqual(row['previous_close_day'], '2026-12-11')
            self.assertEqual(row['source'], 'Upstox')
            self.assertEqual(row['as_of'], '2026-12-14T09:20:00+05:30')
            self.paths.clear()
            cached = nse.load_openings('BEL.NS', self.now+timedelta(minutes=30), {})
            self.assertEqual(cached, opening)
            self.assertEqual(len(self.paths), 1)
            self.assertIn('/days/1/', self.paths[0])

    def test_current_opening_not_fetched_before_completion(self):
        self.now = datetime(2026, 12, 14, 9, 19, tzinfo=nse.ZONE)
        self.paths = []
        with TemporaryDirectory() as folder, patch.object(nse, 'CACHE_DIR', Path(folder)), \
             patch.object(nse, 'instrument_keys', return_value={'BEL': 'NSE_EQ|TEST'}), \
             patch.object(nse, '_candles', side_effect=self.candles):
            opening = nse.load_openings('BEL.NS', self.now, {})
            self.assertNotIn(self.now.date(), opening)
            self.assertFalse(any('/intraday/' in p for p in self.paths))

    def test_unmapped_symbol_is_not_substituted(self):
        with patch.object(nse, 'instrument_keys', return_value={}):
            with self.assertRaisesRegex(ValueError, 'No unambiguous'):
                nse.load_openings('UNKNOWN.NS', datetime.now(nse.ZONE), {})

    def test_provider_error_response_is_rejected(self):
        from unittest.mock import Mock
        session = Mock()
        session.get.return_value.json.return_value = {'status': 'error', 'data': {}}
        with self.assertRaisesRegex(ValueError, 'Invalid Upstox'):
            nse._candles(session, '/test')
