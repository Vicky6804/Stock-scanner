// Paper portfolios: several paper sessions (strategy versions) reported and ticked together.
const $=id=>document.getElementById(id);
const node=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
const num=v=>v==null?'Unavailable':new Intl.NumberFormat(undefined,{maximumFractionDigits:2}).format(Number(v));
const date=v=>v==null?'No tick yet':window.labTime(v);
let current=null,generation=0;

async function api(path,options={}){
  const r=await fetch('/api/quant'+path,{cache:'no-store',headers:{'Content-Type':'application/json'},...options});
  const data=await r.json().catch(()=>({}));
  if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail??r.status));
  return data;
}
function table(id,headers,rows){
  const t=node('table'),h=t.createTHead().insertRow(),b=t.createTBody();
  for(const x of headers){const th=node('th',x);th.scope='col';h.append(th);}
  for(const row of rows){const tr=b.insertRow();for(const v of row)tr.append(node('td',String(v??'')));}
  $(id).replaceChildren(rows.length?t:node('p','None.'));
}
async function refresh(){
  const [sessions,portfolios]=await Promise.all([api('/paper/sessions'),api('/paper/portfolios')]);
  $('pp-sessions').replaceChildren(...sessions.sessions.map(s=>{const o=node('option',`${s.id} · ${s.strategy_id} v${s.version} · ${s.status}`);o.value=s.id;return o;}));
  $('pp-list').replaceChildren(...portfolios.portfolios.map(p=>{const o=node('option',`${p.name} · ${p.members.length} strategies · ${p.id}`);o.value=p.id;return o;}));
  if(current)$('pp-list').value=current.id;
}
function render(p){
  current=p;$('pp-tick').disabled=false;
  const t=p.totals,list=$('pp-totals');list.replaceChildren();
  for(const [k,v] of [['Initial capital',t.initial_cash],['Equity',t.equity],['PnL',p.pnl],['Return %',p.return_pct],['Cash',t.cash],['Realized PnL',t.realized_pnl],['Unrealized PnL',t.unrealized_pnl],['Fees',t.fees_quote],['Gross market value',p.gross_market_value]]){
    const d=node('div');d.className='trade-metric';d.append(node('dt',k),node('dd',num(v)));list.append(d);}
  table('pp-sleeves',['Strategy','Session','Status','Last tick','Capital weight %','Equity','PnL','Return %','Share of portfolio PnL %'],
    p.sleeves.map(s=>[`${s.strategy_id} v${s.version}`,s.session,s.status,date(s.last_tick),num(s.capital_weight_pct),num(s.equity),num(s.pnl),num(s.return_pct),s.share_of_portfolio_pnl_pct==null?'n/a':num(s.share_of_portfolio_pnl_pct)]));
  table('pp-exposure',['Symbol','Net quantity','Market value','Held by'],
    p.exposure.map(e=>[e.symbol+(e.shared?' (shared)':''),e.quantity,num(e.market_value),e.holders.map(h=>`${h.strategy_id} v${h.version}: ${h.quantity}`).join('; ')]));
}
async function open(){const id=$('pp-list').value;if(!id)return;const seq=++generation;const p=await api('/paper/portfolios/'+id);if(seq===generation){render(p);$('pp-status').textContent=`${p.name}: ${p.sleeves.length} strategies. ${p.limitations.join(' ')}`;}}

$('pp-create').addEventListener('click',async()=>{
  const sessions=[...$('pp-sessions').selectedOptions].map(o=>o.value);
  if(sessions.length<2){$('pp-status').textContent='Select at least two paper sessions.';return;}
  try{const p=await api('/paper/portfolios',{method:'POST',body:JSON.stringify({name:$('pp-name').value.trim()||'Paper portfolio',sessions})});
    current=p;await refresh();render(p);$('pp-status').textContent=`Created ${p.name} with ${sessions.length} strategies.`;}
  catch(e){$('pp-status').textContent='Portfolio not created: '+e.message;}
});
$('pp-open').addEventListener('click',()=>open().catch(e=>$('pp-status').textContent=e.message));
$('pp-refresh').addEventListener('click',()=>refresh().catch(e=>$('pp-status').textContent=e.message));
$('pp-tick').addEventListener('click',async()=>{
  if(!current)return;$('pp-tick').disabled=true;$('pp-status').textContent='Ticking every active member…';
  try{const p=await api(`/paper/portfolios/${current.id}/tick`,{method:'POST'});render(p);
    const o=Object.entries(p.outcomes).map(([id,x])=>`${id}: ${x.status}${x.detail?' ('+x.detail+')':''}`);$('pp-status').textContent='Tick results · '+o.join(' · ');}
  catch(e){$('pp-status').textContent='Tick failed: '+e.message;}finally{$('pp-tick').disabled=!current;}
});
window.addEventListener('hashchange',()=>{if(location.hash==='#paper')refresh().catch(()=>{});});
if(location.hash==='#paper')refresh().catch(()=>{});
