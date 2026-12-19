import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.quant.monitoring import LatencyRecorder,alerts,latency_middleware


class MonitoringTests(unittest.TestCase):
    def test_latency_percentiles_and_errors(self):
        r=LatencyRecorder(window=100)
        for ms in range(1,101):r.record('GET /x',ms/1000,200)
        r.record('GET /x',0.5,503)
        s=r.snapshot()['GET /x']
        self.assertEqual(s['requests'],101);self.assertEqual(s['server_errors'],1);self.assertEqual(s['window'],100)
        self.assertEqual(s['max_ms'],500.0);self.assertGreater(s['p95_ms'],s['p50_ms'])

    def test_alerts_never_report_unknown_as_healthy(self):
        found=alerts(dict(providers={},cooldown_seconds={}),[],{},0,2)
        self.assertTrue(any('unknown' in a['message'] for a in found))
        found=alerts(dict(providers={'spot':dict(status='unavailable',message='down')},cooldown_seconds={'h':30}),
            [dict(session='s1',status='diverged',reason='changed',stale=False),dict(session='s2',status='active',reason=None,stale=True)],
            {'GET /a':dict(server_errors=2)},2,2)
        self.assertEqual(sorted(a['severity'] for a in found),['critical','info','warning','warning','warning','warning'])

    def test_middleware_records_route_templates_only_for_api(self):
        from app.quant import monitoring
        monitoring.recorder=LatencyRecorder()
        app=FastAPI();app.middleware('http')(latency_middleware)
        @app.get('/api/item/{x}')
        def item(x:str):return dict(x=x)
        @app.get('/page')
        def page():return {}
        with TestClient(app) as client:client.get('/api/item/1');client.get('/api/item/2');client.get('/page')
        snap=monitoring.recorder.snapshot()
        self.assertEqual(list(snap),['GET /api/item/{x}']);self.assertEqual(snap['GET /api/item/{x}']['requests'],2)


class ProviderHealthTests(unittest.TestCase):
    def test_prolonged_failure_weight_and_gap_alerts(self):
        now=10_000_000
        base=dict(providers={'spot':dict(status='connected',request_weight='5000'),'perpetual':dict(status='connected',request_weight='100')},cooldown_seconds={},
            provider_stats={'spot':dict(requests=10,failures=4,consecutive_failures=4,last_success=1,failing_since=now-6*60000),
                            'perpetual':dict(requests=3,failures=3,consecutive_failures=3,last_success=None,failing_since=now-60000)},
            storage=dict(series=[dict(product='spot',symbol='X',interval='1h',missing_inside_span=2),dict(product='spot',symbol='Y',interval='1h',missing_inside_span=0)]))
        found=alerts(base,[],{},0,2,now)
        sources={(a['severity'],a['source']) for a in found}
        self.assertIn(('critical','provider:spot'),sources)
        self.assertNotIn(('critical','provider:perpetual'),sources)  # failing, but not yet prolonged
        self.assertIn(('warning','weight:spot'),sources);self.assertNotIn(('warning','weight:perpetual'),sources)
        self.assertTrue(any(a['source']=='storage' and '2 candles' in a['message'] for a in found))

    def test_failure_streak_tracking(self):
        from app.quant.market_data import BinancePublic
        with BinancePublic._lock:
            saved=BinancePublic._stats.pop('test',None)
            BinancePublic._track('test',False);BinancePublic._track('test',False)
            s=dict(BinancePublic._stats['test'])
            BinancePublic._track('test',True);after=dict(BinancePublic._stats['test'])
            BinancePublic._stats.pop('test')
        self.assertEqual((s['consecutive_failures'],s['failures']),(2,2));self.assertIsNotNone(s['failing_since'])
        self.assertEqual(after['consecutive_failures'],0);self.assertIsNone(after['failing_since']);self.assertEqual(after['requests'],3)


if __name__=='__main__':unittest.main()
