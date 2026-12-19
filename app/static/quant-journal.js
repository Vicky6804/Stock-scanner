const $=id=>document.getElementById(id);
let data=null,generation=0;
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const number=v=>v==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:7}).format(Number(v));
const date=v=>v==null?'Unavailable':new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(v));
async function api(path,options={}){const response=await fetch('/api/quant'+path,{cache:'no-store',headers:{'Content-Type':'application/json'},...options});
  const body=await response.json();if(!response.ok)throw Error(typeof body.detail==='string'?body.detail:JSON.stringify(body.detail));return body;}
function table(id,headers,rows,onSelect){const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const t of headers){const th=node('th',t);th.scope='col';head.append(th);}
  for(const [item,values] of rows){const row=body.insertRow();for(const t of values)row.append(node('td',String(t??'Unavailable')));
    if(onSelect){const cell=row.insertCell(),b=node('button','Annotate');b.type='button';b.addEventListener('click',()=>onSelect(item));cell.append(b);}}
  if(onSelect)head.append(node('th','Note'));$(id).replaceChildren(e);}
async function targets(){
  const [b,p]=await Promise.all([api('/backtests'),api('/paper/sessions')]);
  const options=[...b.backtests.map(x=>['backtest:'+x.run_hash,`Backtest · ${x.strategy_id} v${x.version} · ${date(x.created)}`]),
    ...p.sessions.map(x=>['paper:'+x.id,`Paper · ${x.strategy_id} v${x.version} · ${x.status}`])];
  $('journal-target').replaceChildren(...options.map(([v,l])=>{const o=node('option',l);o.value=v;return o;}));
  $('journal-compare-list').replaceChildren(...b.backtests.map(x=>{const l=node('label'),c=node('input');c.type='checkbox';c.value=x.run_hash;l.append(c,` ${x.strategy_id} v${x.version} · ${x.run_hash.slice(0,10)}`);return l;}));
}
function select(item){$('journal-item').value=item;$('journal-note').focus();}
function render(){
  const notesBy={};for(const n of data.notes)(notesBy[n.item||'']??=[]).push(n);
  const summary=item=>(notesBy[item]||[]).map(n=>`${n.tags.map(t=>'#'+t).join(' ')} ${n.note}`.trim()).join(' | ');
  table('journal-entries',['Time','Symbol','Side','Qty','Executed','Limit/cap','Fee','Spread/slip bps','Realized PnL','Decision reason','Exit reason','Notes'],
    data.entries.map(e=>[e.item,[date(e.time),e.symbol,e.side,e.quantity,number(e.executed_price),`${e.requested.limit??'—'} / ${e.requested.cap??'—'}`,number(e.fee_quote),
      `${e.assumed_spread_bps??'—'} / ${e.assumed_slippage_bps??'—'}`,number(e.realized_pnl),e.decision_reason??'',e.exit_reason??'',summary(e.item)]]),select);
  table('journal-rejected',['Time','Symbol','Action','Rejection reason','Notes'],data.rejected_signals.map(r=>[r.item,[date(r.time),r.symbol,r.action,r.reason,summary(r.item)]]),select);
  $('journal-tags').replaceChildren(node('option','All entries'),...data.tags.map(t=>{const o=node('option','#'+t);o.value=t;return o;}));
  $('journal-tags').firstChild.value='';
  $('journal-general').replaceChildren(...(notesBy['']||[]).map(n=>node('p',`${date(n.created)} · ${n.tags.map(t=>'#'+t).join(' ')} ${n.note}`)));
  $('journal-status').textContent=`${data.entries.length} fills and ${data.rejected_signals.length} rejected signals; ${data.notes.length} current notes (${data.note_history.length} including superseded).`;
}
async function load(tag=''){const [kind,target]=$('journal-target').value.split(/:(.*)/s);if(!target)return;const seq=++generation;
  const body=await api(`/journal/${kind}/${encodeURIComponent(target)}`+(tag?`?tag=${encodeURIComponent(tag)}`:''));if(seq!==generation)return;data=body;render();if(tag)$('journal-tags').value=tag;}
$('journal-load').addEventListener('click',()=>load().catch(e=>$('journal-status').textContent=e.message));
$('journal-tags').addEventListener('change',()=>load($('journal-tags').value).catch(e=>$('journal-status').textContent=e.message));
$('journal-save').addEventListener('click',async()=>{const [kind,target]=$('journal-target').value.split(/:(.*)/s);
  try{await api('/journal/notes',{method:'POST',body:JSON.stringify({target_kind:kind,target_id:target,item:$('journal-item').value||null,
    tags:$('journal-new-tags').value.split(',').map(t=>t.trim()).filter(Boolean),note:$('journal-note').value})});
    $('journal-note').value='';$('journal-new-tags').value='';await load();}
  catch(e){$('journal-status').textContent='Note not saved: '+e.message;}});
$('journal-compare').addEventListener('click',async()=>{const run_hashes=[...$('journal-compare-list').querySelectorAll('input:checked')].map(c=>c.value);
  try{const r=await api('/journal/compare',{method:'POST',body:JSON.stringify({run_hashes})});
    const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
    for(const t of ['Experiment','Timeframe','Symbols','Bars','Return %','Fees','Fills','Winning closes','Rejected signals','Risk events','Risk budget'])head.append(node('th',t));
    for(const x of r.experiments){const row=body.insertRow();for(const v of [`${x.strategy_id} v${x.version} · ${x.run_hash.slice(0,10)}`,x.timeframe,(x.symbols||[]).join(', '),x.bars,number(x.return_pct),number(x.fees_quote),x.fills,`${x.winning_closing_fills}/${x.closing_fills}`,x.rejected_signals,x.risk_events,x.risk_budget?'Yes':'No'])row.append(node('td',String(v??'Unavailable')));}
    $('journal-comparison').replaceChildren(e,node('p',r.note));}
  catch(err){$('journal-comparison').replaceChildren(node('p','Comparison unavailable: '+err.message));}});
window.addEventListener('hashchange',()=>{if(location.hash==='#journal')targets().catch(()=>{});});
if(location.hash==='#journal')targets().catch(()=>{});
