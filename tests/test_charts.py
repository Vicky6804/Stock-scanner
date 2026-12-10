from datetime import date, datetime, timezone
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi import HTTPException
import pandas as pd

from app import charts


class ChartTests(unittest.TestCase):
    def setUp(self):
        charts._cache.clear()

    def test_intraday_change_uses_previous_trading_session_close(self):
        tz = ZoneInfo("America/New_York")
        frame = pd.DataFrame(
            [(98, 102, 95, 100, 4), (102, 107, 100, 105, 5), (105, 111, 101, 110, 7)],
            index=pd.to_datetime(["2025-03-07 15:55", "2025-03-10 09:30", "2025-03-10 09:35"]).tz_localize(tz),
            columns=["Open", "High", "Low", "Close", "Volume"],
        )
        with patch.object(charts.yf, "Ticker") as ticker:
            ticker.return_value.history.return_value = frame
            result = charts.get_chart("us_stocks", "brk.b", "1d")
            cached_result = charts.get_chart("us_stocks", "BRK-B", "1d")
        ticker.assert_called_once_with("BRK-B")
        self.assertEqual(result, cached_result)
        self.assertEqual(result["range"], "1d")
        self.assertEqual(result["interval"], "5m")
        self.assertEqual(result["previous_close"], 100)
        self.assertEqual(result["change"], 5)
        self.assertEqual(len(result["points"]), 2)
        last = result["points"][-1]
        self.assertEqual(last["time"], "2025-03-10T13:35:00+00:00")
        self.assertEqual(last["session_date"], "2025-03-10")
        self.assertAlmostEqual(last["day_change_pct"], 10)

    def test_old_single_day_uses_daily_bars_and_includes_end(self):
        selected = date(2025, 2, 21)
        frame = pd.DataFrame(
            [(48, 52, 47, 50, 4), (51, 57, 50, 55, 5), (54, 58, 51, 56, 7)],
            index=pd.to_datetime(["2025-02-20", "2025-02-21", "2025-02-24"]).tz_localize("Asia/Kolkata"),
            columns=["Open", "High", "Low", "Close", "Volume"],
        )
        with patch.object(charts.yf, "Ticker") as ticker:
            ticker.return_value.history.return_value = frame
            result = charts.get_chart("indian_stocks", "M&M", "custom", start=selected, end=selected)
        ticker.assert_called_once_with("M&M.NS")
        parameters = ticker.return_value.history.call_args.kwargs
        self.assertEqual(parameters["start"], "2025-02-11")
        self.assertEqual(parameters["end"], "2025-02-22")
        self.assertEqual(result["interval"], "1d")
        self.assertEqual(result["points"][0]["session_date"], "2025-02-21")
        self.assertEqual(len(result["points"]), 1)
        self.assertEqual(result["points"][0]["day_change"], 5)

    def test_binance_pages_until_end_and_converts_to_utc(self):
        start = date(2025, 1, 2)
        start_ms = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
        bars = [[start_ms + day * 86400000, "1", "2", "1", "2", "3"] for day in range(1001)]
        window = charts.Window("1d", start, date(2027, 12, 1))
        with patch.object(charts, "_binance_batch", side_effect=[bars[:1000], bars[1000:]]) as batch:
            points = charts._binance_points("BTCUSDT", window)
        self.assertEqual(len(points), 1001)
        self.assertEqual(points[0]["session_date"], "2025-01-01")
        self.assertEqual(batch.call_args_list[1].args[0]["startTime"], bars[999][0] + 1)
        self.assertEqual(charts.normalize_symbol("crypto", "btc/usdt"), "BTCUSDT")

    def test_old_intraday_and_oversized_ranges_are_explicitly_rejected(self):
        with self.assertRaises(HTTPException) as invalid:
            charts.get_chart("us_stocks", "AAPL", "custom", "5m", date(2024, 1, 2), date(2024, 1, 2))
        self.assertEqual(invalid.exception.status_code, 422)
        with self.assertRaises(HTTPException) as oversized:
            charts.get_chart("crypto", "BTC", "5d", "1m")
        self.assertEqual(oversized.exception.status_code, 422)

    def test_missing_and_unavailable_provider_data_have_distinct_errors(self):
        with patch.object(charts, "_binance_points", return_value=[]):
            with self.assertRaises(HTTPException) as missing:
                charts.get_chart("crypto", "BTC")
        self.assertEqual(missing.exception.status_code, 404)
        with patch.object(charts, "_binance_points", side_effect=RuntimeError("provider detail")), self.assertLogs(charts.logger):
            with self.assertRaises(HTTPException) as unavailable:
                charts.get_chart("crypto", "BTC")
        self.assertEqual(unavailable.exception.status_code, 502)
        self.assertNotIn("provider detail", unavailable.exception.detail)
