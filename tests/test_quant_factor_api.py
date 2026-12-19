from copy import deepcopy
from threading import BoundedSemaphore
import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.quant import factor_api as api
from app.quant.portfolio_ledger import digest
import test_quant_factor_research as fixtures
from test_quant_research_labs import START, STEP


class FactorApiTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.FactorResearchTests();self.data=self.fixture.data()
        self.body=self.fixture.request().model_dump(mode='json')
        self.body['dataset'].update(start=START,end=START+40*STEP,limit=40)
        self.calls=[]
        self.mock=patch.object(api,'candles',side_effect=self.dataset).start()
        app=FastAPI();app.include_router(api.quant_router);self.client=TestClient(app)

    def tearDown(self):patch.stopall()

    def dataset(self,query):
        self.calls.append(query)
        identity=dict(schema=1,venue='binance',product=query.product,symbol=query.symbol,interval=query.interval,
            start=query.start,end=query.end,bars=[c.model_dump(mode='json') for c in self.data[query.symbol]])
        return dict(identity,status='ok',dataset_hash=digest(identity),source='Explicit synthetic factor API fixture, not market data',
                    quality=dict(missing_count=0),fetched_at=START+40*STEP)

    def run_lab(self):
        response=self.client.post('/api/quant/labs/factors',json=self.body)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_fixed_windows_provenance_hash_replay_and_no_provider_call(self):
        report=self.run_lab();self.assertEqual(report['status'],'ok')
        self.assertEqual(len(self.calls),5)
        self.assertEqual({q.start for q in self.calls},{START});self.assertEqual({q.end for q in self.calls},{START+40*STEP})
        self.assertEqual(report['research']['eligible_decisions'],38)
        self.assertEqual(report['research']['summary']['3']['model']['complete_outcome_decisions'],35)
        self.assertEqual(report['result_hash'],digest(report['research']))
        with patch.object(api,'candles',side_effect=AssertionError('Replay must not use providers')):
            response=self.client.post('/api/quant/labs/factors/replay',json=dict(report=report))
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['result_hash'],report['result_hash'])
        self.assertEqual(self.run_lab()['analysis_hash'],report['analysis_hash'])
        self.body['model']['factors'][0]['weight']='4'
        self.assertNotEqual(self.run_lab()['analysis_hash'],report['analysis_hash'])

    def test_provider_failures_retain_whole_universe_no_subset_normalization(self):
        original=self.dataset
        def failing(query):
            if query.symbol=='BBBUSDT':raise HTTPException(503,'Deliberately unavailable source')
            return original(query)
        self.mock.side_effect=failing
        report=self.run_lab();self.assertEqual(report['status'],'partial')
        self.assertEqual(set(report['errors']),{'BBBUSDT'})
        self.assertEqual(report['research']['eligible_decisions'],0)
        self.assertTrue(all(len(p['rows'])==4 and not p['eligible'] for p in report['research']['timeline']))
        response=self.client.post('/api/quant/labs/factors/replay',json=dict(report=report))
        self.assertEqual(response.status_code,200,response.text)

    def test_replay_detects_engine_result_source_and_request_tampering(self):
        report=self.run_lab()
        for section,change,expected in [
            ('engines',lambda r:r['engines'].update(factor='changed'),409),
            ('result',lambda r:r['research'].update(eligible_decisions=999),409),
            ('source',lambda r:r['datasets']['AAAUSDT']['bars'][0].update(close='999'),422),
            ('settings',lambda r:r['settings']['model'].update(normalization='robust_z'),409),
            ('metadata',lambda r:r['datasets']['AAAUSDT'].update(interval='1h'),422),
            ('provenance',lambda r:r['datasets']['AAAUSDT'].update(source='changed'),409),
            ('status',lambda r:r.update(status='false-status'),409),
            ('method',lambda r:r.update(methods=[]),409),
            ('missing',lambda r:r['datasets'].pop('AAAUSDT'),422),
            ('badtype',lambda r:r['datasets'].update(AAAUSDT=None),422),
            ('malformed',lambda r:r.update(datasets=[]),422),
        ]:
            with self.subTest(section=section):
                changed=deepcopy(report);change(changed)
                response=self.client.post('/api/quant/labs/factors/replay',json=dict(report=changed))
                self.assertEqual(response.status_code,expected,response.text)

    def test_bounds_budget_validation_and_closed_data_fail_before_provider(self):
        for change in [dict(closed_only=False),dict(limit=1001),dict(start=START+1),dict(start=START,end=START+2000*STEP,limit=1000)]:
            with self.subTest(change=change):
                body=deepcopy(self.body);body['dataset'].update(change)
                response=self.client.post('/api/quant/labs/factors',json=body)
                self.assertEqual(response.status_code,422,response.text)
        body=deepcopy(self.body);body['symbols']=['S'+str(i).zfill(2)+'USDT' for i in range(20)]
        body['dataset'].update(start=START,end=START+1000*STEP,limit=1000)
        body['horizons']=[1,2,3,4,5,6]
        body['model']['factors']=[dict(factor=name,weight=1) for name in api.FACTOR_DEFINITIONS]
        response=self.client.post('/api/quant/labs/factors',json=body)
        self.assertEqual(response.status_code,422,response.text);self.assertIn('work units',response.text)
        self.assertEqual(self.calls,[])

    def test_slots_schema_partial_quality_and_product_separation(self):
        locked=BoundedSemaphore(1);locked.acquire()
        with patch.object(api,'_slots',locked):
            self.assertEqual(self.client.post('/api/quant/labs/factors',json=self.body).status_code,429)
            self.assertEqual(self.client.post('/api/quant/labs/factors/replay',json=dict(report={})).status_code,429)
        schema=self.client.get('/api/quant/labs/factors/schema').json()
        self.assertEqual(schema['maximum_work_units'],300000);self.assertEqual(len(schema['factors']),11)
        self.body['dataset']['product']='perpetual'
        report=self.run_lab();self.assertEqual({q.product for q in self.calls},{'perpetual'})
        self.assertTrue(all(d['product']=='perpetual' for d in report['datasets'].values()))
        self.assertTrue(any('funding' in method for method in report['methods']))
        original=self.dataset
        def partial(query):
            result=original(query);result['status']='partial';result['quality']['missing_count']=1;return result
        self.mock.side_effect=partial;self.assertEqual(self.run_lab()['status'],'partial')
