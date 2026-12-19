"""System health: request latency, research backpressure, paper-session freshness and alerts.

Measurements describe this process since it started. Alerts are derived from actual
observations; an absent observation is reported as unknown, never as healthy.
"""
from collections import deque
from contextlib import closing
from threading import Lock
from time import monotonic,perf_counter
import json

from app.quant.api import quant_router,monitoring
from app.quant.market_data import INTERVAL_MS,utc_ms

STARTED=utc_ms()


class LatencyRecorder:
    """Bounded rolling latency and error counts per route template."""
    def __init__(self,window=200):
        self.window=window;self.lock=Lock();self.samples={};self.errors={};self.counts={}

    def record(self,route,seconds,status):
        with self.lock:
            self.samples.setdefault(route,deque(maxlen=self.window)).append(seconds*1000)
            self.counts[route]=self.counts.get(route,0)+1
            if status>=500:self.errors[route]=self.errors.get(route,0)+1

    def snapshot(self):
        with self.lock:
            out={}
            for route,values in self.samples.items():
                ordered=sorted(values);n=len(ordered)
                pick=lambda q:ordered[min(n-1,int(q*(n-1)+0.5))]
                out[route]=dict(requests=self.counts[route],server_errors=self.errors.get(route,0),window=n,
                    p50_ms=round(pick(0.5),2),p95_ms=round(pick(0.95),2),max_ms=round(ordered[-1],2))
            return out


recorder=LatencyRecorder()


async def latency_middleware(request,call_next):
    start=perf_counter();status=500
    try:
        response=await call_next(request);status=response.status_code;return response
    finally:
        route=request.scope.get('route')
        path=getattr(route,'path',None) or 'unmatched'
        if path.startswith('/api/'):recorder.record(f'{request.method} {path}',perf_counter()-start,status)


def paper_health(now):
    from app.quant.paper_trading import paper_db
    out=[]
    with closing(paper_db()) as db:
        for row in db.execute("SELECT s.id,s.strategy_id,s.version,s.status,s.reason,s.request,(SELECT MAX(end_time) FROM paper_ticks t WHERE t.session=s.id) FROM paper_sessions s WHERE s.status!='stopped' ORDER BY s.created DESC LIMIT 50"):
            interval=json.loads(row[5])['dataset']['interval'];duration=INTERVAL_MS.get(interval)
            age=None if row[6] is None else now-row[6]
            stale=row[3]=='active' and (age is None or duration and age>3*duration)
            out.append(dict(session=row[0],strategy=f'{row[1]} v{row[2]}',status=row[3],reason=row[4],interval=interval,
                last_tick=row[6],age_ms=age,stale=bool(stale)))
    return out


# Published default request-weight limits per minute (Binance spot / USD-M); accounts may differ.
WEIGHT_LIMITS={'spot':6000,'perpetual':2400}
PROLONGED_FAILURE_MS=5*60000


def alerts(base,paper,latency,slots_in_use,slot_capacity,now=None):
    found=[];now=now or utc_ms()
    for product,s in base.get('provider_stats',{}).items():
        if s['consecutive_failures']>=3 and s['failing_since'] and now-s['failing_since']>=PROLONGED_FAILURE_MS:
            found.append(dict(severity='critical',source=f'provider:{product}',message=f"Prolonged provider failure: {s['consecutive_failures']} consecutive failures for {(now-s['failing_since'])//60000} min"))
    for product,obs in base['providers'].items():
        weight=obs.get('request_weight')
        if weight is not None and product in WEIGHT_LIMITS and int(weight)>=0.8*WEIGHT_LIMITS[product]:
            found.append(dict(severity='warning',source=f'weight:{product}',message=f'Request weight {weight} of published {WEIGHT_LIMITS[product]}/min; throttle research'))
    gaps=[s for s in base.get('storage',{}).get('series',[]) if s.get('missing_inside_span')]
    if gaps:found.append(dict(severity='info',source='storage',message=f"{len(gaps)} stored series have internal gaps ({sum(s['missing_inside_span'] for s in gaps)} candles); studies report them as unavailable, never filled"))
    for product,obs in base['providers'].items():
        if obs.get('status')!='connected':found.append(dict(severity='warning',source=f'provider:{product}',message=obs.get('message') or 'Provider unavailable'))
    for root,seconds in base['cooldown_seconds'].items():
        if seconds>0:found.append(dict(severity='warning',source=f'rate-limit:{root}',message=f'Rate-limit cooldown active for {seconds}s'))
    for p in paper:
        if p['status']=='diverged':found.append(dict(severity='critical',source=f"paper:{p['session']}",message=p['reason'] or 'Paper session diverged'))
        elif p['stale']:found.append(dict(severity='warning',source=f"paper:{p['session']}",message='Paper session has not ticked within three bars'))
    for route,stats in latency.items():
        if stats['server_errors']:found.append(dict(severity='warning',source=route,message=f"{stats['server_errors']} server errors since start"))
    if slots_in_use>=slot_capacity:found.append(dict(severity='info',source='research-slots',message='All research study slots are busy; new studies receive HTTP 429'))
    if not base['providers']:found.append(dict(severity='info',source='providers',message='No provider request observed since start; connection health unknown'))
    return found


@quant_router.get('/monitoring/health')
def health():
    from app.quant.labs_api import _slots
    now=utc_ms();base=monitoring();latency=recorder.snapshot()
    capacity=2;in_use=capacity-_slots._value
    try:paper=paper_health(now);paper_error=None
    except Exception as error:paper=[];paper_error=type(error).__name__
    found=alerts(base,paper,latency,in_use,capacity,now)
    if paper_error:found.append(dict(severity='warning',source='paper',message='Paper session health unavailable: '+paper_error))
    level='critical' if any(a['severity']=='critical' for a in found) else 'warning' if any(a['severity']=='warning' for a in found) else 'ok'
    return dict(checked_at=now,process_started=STARTED,uptime_s=(now-STARTED)//1000,status=level,alerts=found,latency=latency,
        research_slots=dict(capacity=capacity,in_use=in_use),paper_sessions=paper,providers=base['providers'],cooldown_seconds=base['cooldown_seconds'],
        provider_stats=base.get('provider_stats',{}),storage_gaps=[s for s in base.get('storage',{}).get('series',[]) if s.get('missing_inside_span')][:50],
        live_execution_enabled=False,
        methodology='Latency is measured per API route in this process (rolling 200 requests). Health reflects last observations, not a guarantee of availability.')


@quant_router.post('/monitoring/probe')
def probe():
    """Active check of public market-data endpoints with round-trip time and exchange clock skew."""
    from app.quant.market_data import BinancePublic,ProviderError
    import time
    out={}
    for product in ('spot','perpetual'):
        sent=time.time();
        try:server=BinancePublic(product).server_time();received=time.time()
        except ProviderError as error:out[product]=dict(status='unavailable',message=str(error),retry_after=error.retry_after);continue
        midpoint=(sent+received)/2*1000
        skew=server-midpoint
        rtt=(received-sent)*1000;uncertainty=rtt/2
        out[product]=dict(status='connected',round_trip_ms=round(rtt,1),clock_skew_ms=round(skew,1),skew_uncertainty_ms=round(uncertainty,1),
            clock_alert=abs(skew)-uncertainty>1000,
            note='Skew = exchange time minus local midpoint, uncertain by half the round trip. An alert requires more than 1 s even after that uncertainty; at that size, bar-boundary decisions may select the wrong completed candle.')
    return dict(checked_at=utc_ms(),probes=out)
