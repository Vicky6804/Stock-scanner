from datetime import datetime, timezone
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from app import market_overview, scanner


class BenchmarkTests(unittest.TestCase):
    def test_does_not_use_previous_sessions_metadata_as_latest_quote_time(self):
        ticker = Mock()
        ticker.history.return_value = pd.DataFrame(
            {"Close": [100, 104]},
            index=pd.DatetimeIndex(["2025-01-02", "2025-01-03"], tz="America/New_York"),
        )
        ticker.history_metadata = {
            "regularMarketTime": datetime(2025, 1, 2, 21, tzinfo=timezone.utc).timestamp(),
        }
        with patch.object(market_overview.yf, "Ticker", return_value=ticker):
            row = market_overview._stock_benchmark("^GSPC", "S&P 500", "us_stocks")
        self.assertEqual(row["session_date"], "2025-01-03")
        self.assertAlmostEqual(row["change_pct"], 4)
        self.assertIsNone(row["as_of"])

    def test_missing_or_invalid_crypto_quotes_remain_unavailable(self):
        response = Mock()
        response.json.return_value = [
            {"symbol": "BTCUSDT", "lastPrice": "123", "priceChangePercent": "NaN",
             "closeTime": 1744291800000},
            {"symbol": "ETHUSDT", "lastPrice": "NaN"},
        ]
        with patch.object(market_overview.requests, "get", return_value=response):
            rows = market_overview._crypto_benchmarks()
        self.assertEqual([row["status"] for row in rows], ["ok", "unavailable", "unavailable"])
        self.assertIsNone(rows[0]["change_pct"])
        self.assertIsNotNone(rows[0]["as_of"])
        self.assertIsNone(rows[1]["price"])

    def test_stock_activity_uses_shares_and_losers_use_lowest_return(self):
        quotes = {"quotes": [
            dict(symbol="HOT", regularMarketPrice=4, regularMarketChangePercent=-4, regularMarketVolume=9500),
            dict(symbol="DROP", regularMarketPrice=40, regularMarketChangePercent=-12, regularMarketVolume=5000),
            dict(symbol="UP", regularMarketPrice=30, regularMarketChangePercent=2, regularMarketVolume=1000),
        ]}
        with patch.object(scanner.yf, "screen", return_value=quotes) as screen:
            self.assertEqual([row["symbol"] for row in scanner.scan_session_movers("us_stocks", "active")],
                             ["HOT", "DROP", "UP"])
            self.assertEqual(screen.call_args.kwargs["sortField"], "dayvolume")
            self.assertEqual([row["symbol"] for row in scanner.scan_session_movers("us_stocks", "losers")],
                             ["DROP", "HOT"])
            self.assertTrue(screen.call_args.kwargs["sortAsc"])


if __name__ == "__main__":
    unittest.main()
