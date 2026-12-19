from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.quant import validation_registry as registry


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();path=Path(self.tmp.name)/'v.sqlite3'
        service=SimpleNamespace(store=SimpleNamespace(connect=lambda:sqlite3.connect(path,timeout=10)))
        self.patch=patch('app.quant.validation_registry.service',return_value=service);self.patch.start()
        with closing(registry.validation_db()) as db:
            db.execute("INSERT INTO quant_validation_studies VALUES('s1',1,'h','{}','{}')")
            registry.append_event(db,'s1','optimizer_started_a','optimizer_started',dict(request_id='a',search=dict(method='grid')))
            registry.append_event(db,'s1','optimizer_started_b','optimizer_started',dict(request_id='b',search=dict(method='grid')))
            registry.append_event(db,'s1','optimizer_finished_b','optimizer_finished',dict(request_id='b',status='completed'))
            registry.append_event(db,'s1','trial_started_t','trial_started',dict(request_id='t'))
            db.commit()

    def tearDown(self):self.patch.stop();self.tmp.cleanup()

    def test_closes_only_unresolved_jobs_append_only_and_idempotent(self):
        with closing(registry.validation_db()) as db:
            self.assertTrue(registry.research_is_running(registry.events(db,'s1')))
            closed=registry.reconcile_interrupted(db)
            self.assertEqual(sorted((c['kind'],c['request_id']) for c in closed),[('optimizer_finished','a'),('trial_finished','t')])
            history=registry.events(db,'s1')
            self.assertFalse(registry.research_is_running(history))
            jobs={j['request_id']:j for j in registry.optimizer_jobs(history)}
            self.assertEqual(jobs['a']['status'],'failed');self.assertIn('Interrupted',jobs['a']['error']);self.assertEqual(jobs['b']['status'],'completed')
            self.assertEqual(registry.reconcile_interrupted(db),[])
            self.assertEqual(len(registry.events(db,'s1')),6)


if __name__=='__main__':unittest.main()
