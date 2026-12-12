from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app import paper
from app.strategy import StrategyRequest, StrategySettings


def history(count=44):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return [dict(time=(start + timedelta(minutes=i * 15)).isoformat(), session_date="2025-01-01",
                 open=100, high=101, low=99, close=100.5, volume=100) for i in range(count)]


def series(bars, *args):
    return [dict(time=bar["time"], atr=2, ema_fast=101, ema_slow=100, macd_histogram=1 if i in (39, 41, 42, 43) else -1,
                 macd=1, macd_signal=0, rsi=60, vwap=100, volume_ratio=1) for i, bar in enumerate(bars)]


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.database = patch.object(paper, "DB_PATH", Path(self.directory.name) / "paper.sqlite3")
        self.database.start()
        self.created = datetime(2025, 1, 1, 10, 1, tzinfo=timezone.utc)
        self.clock = patch.object(paper, "_now", return_value=self.created)
        self.clock.start()
        self.indicators = patch("app.strategy.indicator_series", side_effect=series)
        self.indicators.start()
        self.chart = dict(symbol="BTCUSDT", timezone="UTC", currency="USDT", source="Test fixture")
        self.bars = history()
        settings = StrategySettings(trend_filter=False, min_volume_ratio=0, session_exit=False,
                                    fee_bps=0, slippage_bps=0, cooldown_bars=0, stop_atr=1,
                                    exit_on_opposite=False)
        self.request = StrategyRequest(market="crypto", symbol="BTCUSDT", settings=settings)

    def tearDown(self):
        self.indicators.stop()
        self.clock.stop()
        self.database.stop()
        self.directory.cleanup()

    def start(self):
        with patch.object(paper, "_provider", return_value=(self.chart, self.bars[:40])):
            return paper.start_paper(self.request)

    def test_no_historical_trades_or_past_open_fills(self):
        run = self.start()
        self.assertEqual(run["trades"], 0)
        with patch.object(paper, "_provider", return_value=(self.chart, self.bars[:43])):
            paper.refresh_paper_runs()
        updated = paper.get_paper(run["id"])
        self.assertEqual(updated["trades"], 0)
        self.assertEqual(updated["open_position"]["entry_time"], self.bars[42]["time"])
        self.assertEqual(updated["result"]["blocked"]["Entry open precedes runner start"], 1)

    def test_refresh_and_stop_are_idempotent_and_ledger_persists(self):
        run = self.start()
        self.bars[43].update(open=95, high=96, low=94, close=95)
        with patch.object(paper, "_provider", return_value=(self.chart, self.bars)):
            paper.refresh_paper_runs()
            first = paper.get_paper(run["id"])
            paper.refresh_paper_runs()
        second = paper.get_paper(run["id"])
        self.assertEqual(first["result"], second["result"])
        self.assertEqual(second["trades"], 1)
        self.assertEqual(second["result"]["trades"][0]["exit_fill"], 95)
        stopped = paper.stop_paper(run["id"])
        self.assertEqual(paper.stop_paper(run["id"])["result"], stopped["result"])
        self.assertEqual(paper.list_paper()["runs"][0]["status"], "stopped")

    def test_duplicate_start_is_rejected(self):
        self.start()
        with self.assertRaises(HTTPException) as caught:
            self.start()
        self.assertEqual(caught.exception.status_code, 409)

    def test_provider_failure_retains_history_and_retries_without_fills(self):
        run = self.start()
        with patch.object(paper, "_provider", side_effect=RuntimeError("offline")):
            paper.refresh_paper_runs()
        updated = paper.get_paper(run["id"])
        self.assertEqual(updated["status"], "running")
        self.assertEqual(updated["trades"], 0)
        self.assertIn("Provider unavailable", updated["message"])
        self.assertEqual(updated["last_bar"], self.bars[39]["time"])

    def test_missing_history_requires_review(self):
        run = self.start()
        with patch.object(paper, "_provider", return_value=(self.chart, self.bars[41:])):
            paper.refresh_paper_runs()
        updated = paper.get_paper(run["id"])
        self.assertEqual(updated["status"], "needs_review")
        self.assertEqual(updated["trades"], 0)

    def test_manual_stop_closes_only_open_paper_position(self):
        run = self.start()
        with patch.object(paper, "_provider", return_value=(self.chart, self.bars[:43])):
            paper.refresh_paper_runs()
        stopped = paper.stop_paper(run["id"])
        self.assertIsNone(stopped["open_position"])
        self.assertEqual(stopped["trades"], 1)
        self.assertEqual(stopped["result"]["trades"][0]["reason"], "Paper stop at last observed close")

    def test_stop_during_provider_request_wins(self):
        run = self.start()

        def stop_while_loading(request):
            paper.stop_paper(run["id"])
            return self.chart, self.bars

        with patch.object(paper, "_provider", side_effect=stop_while_loading):
            paper.refresh_paper_runs()
        updated = paper.get_paper(run["id"])
        self.assertEqual(updated["status"], "stopped")
        self.assertEqual(updated["trades"], 0)
