from pathlib import Path
import tempfile
from threading import BoundedSemaphore
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from app.quant.market_data import CandleStore
from app.quant.scanner import (ScanRequest, SavedScan, save_scan_config, saved_scan_configs,
                               scan_result, start_scan)


class ScanJobTests(unittest.TestCase):
 def setUp(self):
  self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
  store=CandleStore(Path(self.folder.name)/'test.sqlite3')
  for target,value in [('service',Mock(return_value=SimpleNamespace(store=store))),('_slots',BoundedSemaphore(2)),
                       ('_executor',Mock()),('_active_jobs',set())]:
   replacement=patch('app.quant.scanner.'+target,value);replacement.start();self.addCleanup(replacement.stop)

 def test_configurations_roundtrip_and_clone_without_mutating_prior(self):
  original=save_scan_config(SavedScan(name='First hypothesis',config=ScanRequest(columns=['price','rsi'])))
  cloned=save_scan_config(SavedScan(name='Second hypothesis',config=ScanRequest(columns=['adx'])))
  saved={entry['id']:entry for entry in saved_scan_configs()['configurations']}
  self.assertEqual(saved[original['id']]['config']['columns'],['price','rsi'])
  self.assertEqual(saved[cloned['id']]['config']['columns'],['adx'])
  self.assertNotEqual(original['id'],cloned['id'])

 def test_job_capacity_and_restart_interruption(self):
  from app.quant.scanner import _active_jobs
  one=start_scan(ScanRequest());two=start_scan(ScanRequest())
  self.assertEqual(scan_result(one['id'])['status'],'queued')
  with self.assertRaises(HTTPException) as error:start_scan(ScanRequest())
  self.assertEqual(error.exception.status_code,429)
  _active_jobs.clear()
  self.assertEqual(scan_result(two['id'])['status'],'interrupted')
  self.assertIn('restarted',scan_result(two['id'])['error'])


if __name__=='__main__':unittest.main()
