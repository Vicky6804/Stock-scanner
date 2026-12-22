import copy
import unittest
from unittest.mock import patch
from app import main, scanner


def snapshot():
    return dict(timestamp='2026-12-10T00:00:00Z', elapsed_sec=1, crypto=[], indian_stocks=[], us_stocks=[], errors={}, gainers={'markets': {'crypto': [], 'indian_stocks': [], 'us_stocks': []}, 'errors': {}})


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        main._last_good.clear()
        main._scan_result = None

    def test_failed_market_keeps_last_success_then_expires(self):
        good = snapshot()
        good['crypto'] = [{'symbol': 'TEST'}]
        with patch.object(main, 'run_full_scan', return_value=good), patch.object(main.time, 'time', return_value=1000):
            main._refresh()
        failed = snapshot()
        failed['errors']['crypto'] = 'Unavailable'
        with patch.object(main, 'run_full_scan', side_effect=lambda: copy.deepcopy(failed)), patch.object(main.time, 'time', return_value=1100):
            main._refresh()
        self.assertEqual(main._scan_result['crypto'], [{'symbol': 'TEST'}])
        self.assertEqual(main._scan_result['status']['momentum:crypto']['state'], 'stale')
        with patch.object(main, 'run_full_scan', return_value=failed), patch.object(main.time, 'time', return_value=2000):
            main._refresh()
        self.assertEqual(main._scan_result['crypto'], [])
        self.assertEqual(main._scan_result['status']['momentum:crypto']['state'], 'error')

    def test_initial_request_is_nonblocking(self):
        with patch.object(main, '_start_refresh') as start:
            result = main.api_scan()
        self.assertTrue(result['loading'])
        start.assert_called_once()

    def test_empty_nse_download_is_failure(self):
        from datetime import datetime
        now = datetime(2026, 12, 22, 10, 0, tzinfo=scanner.IST)
        quote = dict(symbol='TEST', price=100.0, change_pct=1.0, vwap=99.8, turnover_cr=50.0, volume=1e6,
                     day_high=101.0, day_low=98.0, session_date=now.date())
        with patch.object(scanner, '_nse_snapshot', return_value=([quote], now, True)), \
             patch.object(scanner.yf, 'download', return_value=None):
            with self.assertRaises(ValueError):
                scanner.scan_indian_stocks(now=now, config=scanner.NseMomentumConfig())

    def test_gainers_sorted_and_bad_quotes_removed(self):
        response = {'quotes': [dict(symbol='B', regularMarketPrice=2, regularMarketChangePercent=4, regularMarketVolume=100), dict(symbol='A', regularMarketPrice=3, regularMarketChangePercent=10, regularMarketVolume=200), dict(symbol='BAD', regularMarketPrice=float('nan'), regularMarketChangePercent=100, regularMarketVolume=100)]}
        with patch.object(scanner.requests, 'get', side_effect=RuntimeError('offline')), patch.object(scanner.yf, 'screen', return_value=response):
            result = scanner.scan_gainers()
        self.assertIn('crypto', result['errors'])
        self.assertEqual([r['symbol'] for r in result['markets']['us_stocks']], ['A', 'B'])


if __name__ == '__main__':
    unittest.main()
