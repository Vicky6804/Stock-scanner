const $=id=>document.getElementById(id);
let current=null,timer=null,generation=0;
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const number=v=>v==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:7}).format(Number(v));
const date=v=>v==null?'Never':new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(v));
function table(id,headers,rows){const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const t of headers){const th=node('th',t);th.scope='col';head.append(th);}
  for(const values of rows){const row=body.insertRow();for(const t of values)row.append(node('td',String(t??'Unavailable')));}
  $(id).replaceChildren(e);}
async function api(path,options={}){const response=await fetch('/api/quant'+path,{cache:'no-store',headers:{'Content-Type':'application/json'},...options});
  const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));return data;}
async function sessions(){
  const data=await api('/paper/sessions');
  $('paper-session').replaceChildren(...data.sessions.map(s=>{const o=node('option',`${s.id} · ${s.strategy_id} v${s.version} · ${s.status} · equity ${s.equity??'n/a'}`);o.value=s.id;return o;}));
  const live=await api('/live/status');$('paper-live').textContent=`Live trading: ${live.enabled?'enabled':'disabled'} — ${live.reason}`;
}
function render(s){
  current=s;const latest=s.latest;
  $('paper-state').textContent=`${s.id} · ${s.strategy_id} v${s.version} · status ${s.status}${s.reason?' ('+s.reason+')':''} · started ${date(s.start)} · ${s.ticks.length} ticks · last ${date(latest?.end_time)}`+(s.symbols?` · ${s.symbols.length} symbol${s.symbols.length>1?'s':''} (${s.symbols.join(', ')}) · replay horizon ${s.replay.horizon} bars after ${s.replay.warmup} warm-up bars`:'');
  $('paper-stop').disabled=s.status!=='active';$('paper-tick').disabled=s.status!=='active';$('paper-server-schedule').disabled=s.status!=='active';
  api(`/paper/sessions/${s.id}/schedule`).then(x=>{if(current?.id!==s.id)return;$('paper-server-schedule').checked=x.enabled;
    if(x.backoff)$('paper-status').textContent=`Server scheduler backing off (${x.backoff.failures} failures): ${x.backoff.last_error}`;}).catch(()=>{});
  if(!latest){for(const id of ['paper-summary','paper-positions','paper-fills','paper-decisions'])$(id).replaceChildren(node('p','No completed tick yet.'));return;}
  const m=latest.summary;
  $('paper-summary').replaceChildren(...[['Equity',number(m.equity)],['Cash',number(m.cash)],['Realized PnL',number(m.realized_pnl)],['Unrealized PnL',number(m.unrealized_pnl)],['Fees',number(m.fees_quote)],
    ['Open orders',m.open_orders],['Accounting audit',m.audit_status],['Position reconciliation',m.reconciliation.status],['Run SHA-256',latest.run_hash.slice(0,16)+'…']].flatMap(([k,v])=>[node('dt',k),node('dd',String(v))]));
  table('paper-positions',['Symbol','Quantity','Cost','Market value','Unrealized PnL','Mark time'],m.positions.map(p=>[p.symbol,p.quantity,number(p.cost),number(p.market_value),number(p.unrealized_pnl),date(p.mark_asof)]));
  table('paper-fills',['Time','Symbol','Side','Quantity','Price','Fee','Realized PnL'],m.fills.slice(-100).reverse().map(f=>[date(f.time),f.receipt.symbol,f.receipt.side,f.receipt.quantity,number(f.receipt.price),number(f.receipt.fee_quote),number(f.receipt.realized_pnl)]));
  table('paper-decisions',['Decision time','Symbol','Status','Action','Reason'],m.decisions.slice(-60).reverse().map(d=>[date(d.time),d.symbol,d.status,d.proposal?.action,d.reason||d.proposal?.reason||'']));
}
async function open(){const id=$('paper-session').value;if(!id)return;const seq=++generation;const s=await api('/paper/sessions/'+id);if(seq===generation)render(s);}
async function tick(){if(!current)return;$('paper-status').textContent='Collecting completed candles and replaying the saved strategy…';
  try{await api('/paper/sessions/'+current.id+'/tick',{method:'POST'});$('paper-status').textContent='Tick complete; earlier evidence verified unchanged.';}
  catch(e){$('paper-status').textContent='Tick not applied: '+e.message;}
  await open();await sessions();$('paper-session').value=current.id;}
$('paper-create').addEventListener('click',async()=>{
  try{const execution=JSON.parse($('paper-execution').value);
    const s=await api('/paper/sessions',{method:'POST',body:JSON.stringify({strategy_id:$('paper-strategy').value.trim(),version:Number($('paper-version').value),execution})});
    await sessions();$('paper-session').value=s.id;await open();$('paper-status').textContent='Paper session created. It executes only from its start bar; tick after the next completed bar.';}
  catch(e){$('paper-status').textContent='Session not created: '+e.message;}});
$('paper-open').addEventListener('click',()=>open().catch(e=>$('paper-status').textContent=e.message));
$('paper-tick').addEventListener('click',tick);
$('paper-stop').addEventListener('click',async()=>{if(!current||!confirm('Emergency stop is final for this paper session. Continue?'))return;await api('/paper/sessions/'+current.id+'/stop',{method:'POST'});await open();await sessions();});
$('paper-auto').addEventListener('change',()=>{clearInterval(timer);timer=null;if($('paper-auto').checked)timer=setInterval(()=>{if(current?.status==='active')tick();},Number($('paper-auto-seconds').value)*1000);});
$('paper-refresh').addEventListener('click',()=>sessions().catch(e=>$('paper-status').textContent=e.message));
window.addEventListener('hashchange',()=>{if(location.hash==='#paper')sessions().catch(()=>{});else{clearInterval(timer);timer=null;$('paper-auto').checked=false;}});
async function kill(){const k=await api('/paper/kill-switch');$('paper-kill-status').textContent=k.engaged?`ENGAGED since ${date(k.changed)}: ${k.reason}. Halted ${k.halted_sessions.length} session(s). New sessions and ticks are blocked.`:'Not engaged. Engaging it permanently stops every active paper session; positions are frozen at their last evidenced state (no simulated forced exits).';
  $('paper-kill-status').dataset.engaged=k.engaged;$('paper-kill-engage').disabled=k.engaged;$('paper-kill-release').disabled=!k.engaged;}
$('paper-kill-engage').addEventListener('click',async()=>{const reason=$('paper-kill-reason').value.trim();if(reason.length<5){$('paper-kill-status').textContent='Enter a reason of at least 5 characters.';return;}
  if(!confirm('Halt every active paper session permanently?'))return;try{await api('/paper/kill-switch',{method:'POST',body:JSON.stringify({engaged:true,reason})});await kill();await sessions();}catch(e){$('paper-kill-status').textContent=e.message;}});
$('paper-kill-release').addEventListener('click',async()=>{const reason=$('paper-kill-reason').value.trim()||'Released after review';const ack=prompt('Type exactly: I reviewed the halted sessions');if(ack==null)return;
  try{await api('/paper/kill-switch',{method:'POST',body:JSON.stringify({engaged:false,reason,acknowledgement:ack})});await kill();}catch(e){$('paper-kill-status').textContent=e.message;}});
if(location.hash==='#paper'){sessions().catch(()=>{});kill().catch(()=>{});}
window.addEventListener('hashchange',()=>{if(location.hash==='#paper')kill().catch(()=>{});});

async function holdouts(){const data=await api('/holdouts');const box=$('holdout-list');box.replaceChildren();if(!data.holdouts.length){box.append(node('p','No holdouts registered.'));return;}
  const t=node('table'),h=t.createTHead().insertRow();for(const x of ['Holdout','Strategy','Lock (UTC)','Min bars','Registration SHA-256','']){const th=node('th',x);th.scope='col';h.append(th);}
  const body=t.createTBody();for(const x of data.holdouts){const r=body.insertRow();for(const v of [x.id,`${x.strategy_id} v${x.version}`,date(x.lock_time),x.min_bars,x.registration_hash.slice(0,16)+'…'])r.append(node('td',String(v)));
    const b=node('button','Evaluate');b.type='button';b.addEventListener('click',async()=>{try{const e=await api(`/holdouts/${x.id}/evaluate`,{method:'POST'});$('holdout-status').textContent=`${x.id}: ${e.bars} post-lock bars · equity ${e.equity} of ${e.initial_cash} · ${e.closed_campaigns} closed campaigns · run ${e.run_hash.slice(0,16)}… · ${e.limitation}`;}catch(err){$('holdout-status').textContent=err.message;}});
    const c=r.insertCell();c.append(b);}
  box.append(t);}
$('holdout-create').addEventListener('click',async()=>{try{const execution=JSON.parse($('paper-execution').value);
  const h=await api('/holdouts',{method:'POST',body:JSON.stringify({strategy_id:$('paper-strategy').value.trim(),version:Number($('paper-version').value),min_bars:Number($('holdout-min-bars').value),execution})});
  $('holdout-status').textContent=`Registered ${h.id}; locked at ${date(h.lock_time)}.`;await holdouts();}catch(e){$('holdout-status').textContent='Holdout not registered: '+e.message;}});
$('holdout-refresh').addEventListener('click',()=>holdouts().catch(e=>$('holdout-status').textContent=e.message));
if(location.hash==='#paper')holdouts().catch(()=>{});
window.addEventListener('hashchange',()=>{if(location.hash==='#paper')holdouts().catch(()=>{});});
$('paper-server-schedule').addEventListener('change',async event=>{if(!current)return;
  try{const x=await api(`/paper/sessions/${current.id}/schedule`,{method:'POST',body:JSON.stringify({enabled:event.target.checked})});
    $('paper-status').textContent=x.enabled?'Server scheduler enabled: ticks run after each completed bar even when this page is closed.':'Server scheduler disabled.';}
  catch(e){event.target.checked=!event.target.checked;$('paper-status').textContent=e.message;}});
