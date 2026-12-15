from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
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
