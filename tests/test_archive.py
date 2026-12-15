from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, AsyncMock
import asyncio
from contextlib import closing
import json

from app import archive


class ArchiveTests(unittest.TestCase):
    def test_retains_30_days_updates_latest_and_preserves_failed_section(self):
        with TemporaryDirectory() as folder, patch.object(archive, "DB_PATH", Path(folder) / "archive.sqlite3"):
            now = datetime.now(archive.ZONE)
            for age in range(35, -1, -1):
                archive.save_scan({"crypto": [{"symbol": "BTC", "score": 80}], "errors": {}, "timestamp": now.isoformat()},
                                  now - timedelta(days=age))
            self.assertEqual(len(archive.archive_dates()["days"]), 30)
            failed = {"crypto": [], "errors": {"crypto": "Unavailable"}, "timestamp": now.isoformat()}
            archive.save_scan(failed, now)
            saved = archive.archive_day(now.date())["scan"]
            self.assertEqual(saved["crypto"][0]["symbol"], "BTC")
            self.assertEqual(saved["status"]["momentum:crypto"]["state"], "stale")
            self.assertEqual(failed["crypto"], [])
            archive.save_scan({"crypto": [{"symbol": "ETH"}], "errors": {}}, now)
            self.assertEqual(archive.archive_day(now.date())["scan"]["crypto"][0]["symbol"], "ETH")

    def test_all_dates_exist_without_saved_live_scans(self):
        with TemporaryDirectory() as folder, patch.object(archive, 'DB_PATH', Path(folder) / 'archive.sqlite3'):
            days = archive.archive_dates()['days']
            self.assertEqual(len(days), 30)
            today = datetime.now(archive.ZONE).date()
            self.assertEqual(days[0]['day'], today.isoformat())
            self.assertEqual(days[-1]['day'], (today-timedelta(days=29)).isoformat())
            response = archive.archive_day(today)
            self.assertIsNone(response['scan'])
            self.assertEqual(response['historical'], {})

    def test_window_advances_when_calendar_date_changes(self):
        with TemporaryDirectory() as folder, patch.object(archive, 'DB_PATH', Path(folder) / 'archive.sqlite3'), \
             patch.object(archive, 'datetime') as clock:
            clock.now.return_value = datetime(2026, 12, 14, 23, 59, tzinfo=archive.ZONE)
            first = archive.archive_dates()['days']
            clock.now.return_value = datetime(2026, 12, 15, 0, 1, tzinfo=archive.ZONE)
            second = archive.archive_dates()['days']
            self.assertEqual(second[0]['day'], '2026-12-15')
            self.assertEqual(second[1]['day'], first[0]['day'])
            self.assertNotIn(first[-1]['day'], [d['day'] for d in second])
            self.assertEqual(len(second), 30)

    def test_history_pruned_even_if_providers_are_offline(self):
        with TemporaryDirectory() as folder, patch.object(archive, 'DB_PATH', Path(folder) / 'archive.sqlite3'):
            with closing(archive._connect()) as db:
                old = (datetime.now(archive.ZONE).date()-timedelta(days=30)).isoformat()
                db.execute('INSERT INTO historical VALUES (?,?,?)', (old, 'crypto', '{}'))
                db.commit()
            archive.archive_dates()
            with closing(archive._connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM historical').fetchone()[0], 0)

    def test_failed_historical_refresh_keeps_previously_available_phase(self):
        with TemporaryDirectory() as folder, patch.object(archive, 'DB_PATH', Path(folder) / 'archive.sqlite3'), \
             patch.object(archive, '_history_status', {}), \
             patch('app.gainers._stock_candidates', return_value=(['TEST'], False)), \
             patch('app.gainers._crypto_candidates', return_value=['TEST']), \
             patch('app.archive_history.build_market') as build:
            today = datetime.now(archive.ZONE).date().isoformat()
            old = {'phases': {phase: {'status': 'available', 'gainers': [{'symbol': 'SAVED'}]}
                              for phase in ('opening', 'closing')}}
            with closing(archive._connect()) as db:
                for market in ('crypto', 'indian_stocks', 'us_stocks'):
                    db.execute('INSERT INTO historical VALUES (?,?,?)', (today, market, json.dumps(old)))
                db.commit()
            build.side_effect = lambda *args, **kwargs: {today: {'phases': {
                phase: {'status': 'unavailable', 'gainers': []} for phase in ('opening', 'closing')}}}
            archive.refresh_history()
            saved = archive.archive_day(datetime.now(archive.ZONE).date())['historical']
            for market in saved.values():
                self.assertEqual(market['phases']['opening']['gainers'][0]['symbol'], 'SAVED')
                self.assertTrue(market['phases']['closing']['stale'])


class ArchiveScheduleTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeats_without_browser_requests(self):
        with patch.object(archive.asyncio, 'to_thread', new_callable=AsyncMock) as work, \
             patch.object(archive.asyncio, 'sleep', new_callable=AsyncMock) as sleep:
            sleep.side_effect = [None, asyncio.CancelledError()]
            with self.assertRaises(asyncio.CancelledError):
                await archive.history_loop()
            self.assertEqual(work.await_count, 2)
            sleep.assert_awaited_with(1800)
