const $=id=>document.getElementById(id);
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const date=v=>v==null?'Never':new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'medium'}).format(new Date(v));
let timer=null;
function table(headers,rows){const e=node('table'),h=e.createTHead().insertRow(),b=e.createTBody();for(const t of headers){const th=node('th',t);th.scope='col';h.append(th);}
  for(const r of rows){const row=b.insertRow();for(const v of r)row.append(node('td',String(v??'Unavailable')));}return e;}
async function refresh(){
  try{const response=await fetch('/api/quant/monitoring/health',{cache:'no-store'});const h=await response.json();if(!response.ok)throw Error(h.detail);
    $('health-status').textContent=`Status ${h.status.toUpperCase()} · checked ${date(h.checked_at)} · process up ${Math.round(h.uptime_s/60)} min · research slots ${h.research_slots.in_use}/${h.research_slots.capacity} busy · live execution ${h.live_execution_enabled?'enabled':'disabled'}`;
    $('health-status').dataset.level=h.status;
    $('health-alerts').replaceChildren(h.alerts.length?table(['Severity','Source','Message'],h.alerts.map(a=>[a.severity,a.source,a.message])):node('p','No alerts derived from current observations.'));
    $('health-latency').replaceChildren(Object.keys(h.latency).length?table(['Route','Requests','5xx','p50 ms','p95 ms','Max ms'],Object.entries(h.latency).sort((a,b)=>b[1].p95_ms-a[1].p95_ms).map(([r,s])=>[r,s.requests,s.server_errors,s.p50_ms,s.p95_ms,s.max_ms])):node('p','No API requests measured yet in this process.'));
    $('health-paper').replaceChildren(h.paper_sessions.length?table(['Session','Strategy','Status','Interval','Last tick','Stale'],h.paper_sessions.map(p=>[p.session,p.strategy,p.status,p.interval,date(p.last_tick),p.stale?'Yes':'No'])):node('p','No active or halted paper sessions.'));
    const products=[...new Set([...Object.keys(h.providers),...Object.keys(h.provider_stats||{})])];
    $('health-providers').replaceChildren(products.length?table(['Product','Last status','Observed','Request weight (1m)','Requests','Failures','Consecutive failures','Last success'],
      products.map(p=>{const o=h.providers[p]||{},s=(h.provider_stats||{})[p]||{};return [p,o.status,date(o.observed_at),o.request_weight,s.requests,s.failures,s.consecutive_failures,date(s.last_success)];})):node('p','No provider request observed since this process started.'));
    $('health-gaps').replaceChildren((h.storage_gaps||[]).length?table(['Product','Symbol','Interval','Stored','Span candles','Missing inside span'],h.storage_gaps.map(g=>[g.product,g.symbol,g.interval,g.candles,g.expected_span_candles,g.missing_inside_span])):node('p','No internal gaps in stored series.'));
    $('health-methods').textContent=h.methodology;
  }catch(error){$('health-status').textContent='Health unavailable: '+error.message;}
}
$('health-refresh').addEventListener('click',refresh);
$('health-probe').addEventListener('click',async()=>{$('health-probe-status').textContent='Probing public endpoints…';
  try{const r=await fetch('/api/quant/monitoring/probe',{method:'POST'});const d=await r.json();if(!r.ok)throw Error(d.detail);
    $('health-probe-status').textContent=Object.entries(d.probes).map(([p,x])=>x.status==='connected'?`${p}: ${x.round_trip_ms} ms round trip, clock skew ${x.clock_skew_ms} ± ${x.skew_uncertainty_ms} ms${x.clock_alert?' (ALERT: beyond 1 s)':''}`:`${p}: unavailable (${x.message})`).join(' · ');refresh();}
  catch(e){$('health-probe-status').textContent='Probe failed: '+e.message;}});
$('health-auto').addEventListener('change',()=>{clearInterval(timer);timer=$('health-auto').checked?setInterval(refresh,15000):null;});
window.addEventListener('hashchange',()=>{if(location.hash==='#monitor')refresh();else{clearInterval(timer);timer=null;$('health-auto').checked=false;}});
if(location.hash==='#monitor')refresh();
