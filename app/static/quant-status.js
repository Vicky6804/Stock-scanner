// Global data-connection and alert indicator, refreshed while the tab is visible.
const chip=document.getElementById('q-health-chip');
const age=ms=>ms==null?'never':ms<60000?Math.round(ms/1000)+' s ago':Math.round(ms/60000)+' min ago';
let timer=null;
async function refresh(){
  try{const r=await fetch('/api/quant/monitoring/health',{cache:'no-store',signal:AbortSignal.timeout(20000)});const h=await r.json();if(!r.ok)throw Error(h.detail||r.status);
    const stats=Object.entries(h.provider_stats||{}),failing=stats.filter(([,s])=>s.consecutive_failures>0);
    const last=Math.max(0,...stats.map(([,s])=>s.last_success||0))||null,alerts=h.alerts||[];
    const critical=alerts.filter(a=>a.severity==='critical').length,warn=alerts.length-critical;
    const level=failing.length||critical?'critical':warn?'warning':stats.length?'ok':'unknown';chip.dataset.level=level;
    const conn=failing.length?`Data: ${failing.map(([k])=>k).join(', ')} failing`:stats.length?`Data: connected (last response ${age(last&&Date.now()-last)})`:'Data: no requests yet this session';
    chip.textContent=`${conn} · ${alerts.length?`${critical} critical, ${warn} warning alert${alerts.length===1?'':'s'}`:'no alerts'}`;
    chip.title=[`Checked ${new Date(h.checked_at).toLocaleTimeString()}. Opens System Monitoring.`,...alerts.slice(0,5).map(a=>`${a.severity}: ${a.message}`)].join('\n');}
  catch(error){chip.dataset.level='critical';chip.textContent='Status unavailable: '+error.message;}}
function schedule(){clearInterval(timer);timer=null;if(!document.hidden){refresh();timer=setInterval(refresh,60000);}}
document.addEventListener('visibilitychange',schedule);
document.addEventListener('quant-scan-complete',refresh);
schedule();
