// Alert delivery status: configured channels, test send and the append-only notification log.
const $=id=>document.getElementById(id);
const node=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
async function api(path,options={}){const r=await fetch('/api/quant'+path,{cache:'no-store',...options});const d=await r.json().catch(()=>({}));
  if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:String(r.status));return d;}
async function load(){
  const s=await api('/notifications/status');
  $('notify-status').textContent=s.configured?`Delivering to: ${s.channels.join(', ')}.`:`No channel configured. ${s.setup}`;
  $('notify-test').disabled=!s.configured;
  const t=node('table'),h=t.createTHead().insertRow(),b=t.createTBody();
  for(const x of ['Time','Severity','Alert','Outcome']){const th=node('th',x);th.scope='col';h.append(th);}
  for(const r of s.log){const row=b.insertRow();for(const v of [window.labTime(r.created),r.severity,`${r.title}: ${r.message}`,r.outcome+(r.detail?' '+JSON.stringify(r.detail):'')])row.append(node('td',v));}
  $('notify-log').replaceChildren(s.log.length?t:node('p','No alerts recorded yet.'));
}
$('notify-test').addEventListener('click',async()=>{try{const r=await api('/notifications/test',{method:'POST'});$('notify-status').textContent=`Test alert ${r.outcome} to ${r.channels.join(', ')}.`;setTimeout(()=>load().catch(()=>{}),2500);}catch(e){$('notify-status').textContent='Test not sent: '+e.message;}});
window.addEventListener('hashchange',()=>{if(location.hash==='#monitor')load().catch(e=>$('notify-status').textContent=e.message);});
if(location.hash==='#monitor')load().catch(e=>$('notify-status').textContent=e.message);
