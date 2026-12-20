const $=id=>document.getElementById(id);
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const num=v=>v==null?'Unavailable':new Intl.NumberFormat(undefined,{maximumFractionDigits:4}).format(Number(v));
let current=null;
async function api(path,options={}){const r=await fetch('/api/quant'+path,{cache:'no-store',headers:{'Content-Type':'application/json'},...options});const d=await r.json();
  if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));return d;}
function render(r){const s=r.result.summary;current=r;$('perp-replay').disabled=false;
  $('perp-status').textContent=`${r.symbol} ${r.settings.side} · ${r.settings.leverage}x ${r.settings.margin_mode||'isolated'} · ${window.labTime(r.window.start)} to ${window.labTime(r.window.end)} · ${r.funding_settlements} funding settlements · run ${r.run_hash}`;
  const list=node('dl');list.className='trade-metrics';
  for(const [k,v] of [['Initial wallet',s.initial_wallet],['Final equity',s.final_equity],['Closed trades',s.closed_trades],['Liquidations',s.liquidations],['Net closed PnL',s.net_closed_pnl],['Funding (net, + received)',s.funding_total],['Fees',s.fees_total],['Winning trades',s.wins],['Long / short trades',`${r.result.trades.filter(x=>x.side==='long').length} / ${r.result.trades.filter(x=>x.side==='short').length}`],['Rejected entries',r.result.events.filter(e=>e.event==='entry_rejected').length]]){
    const d=node('div');d.className='trade-metric';d.append(node('dt',k),node('dd',typeof v==='string'&&v.includes(' / ')?v:num(v)));list.append(d);}
  $('perp-summary').replaceChildren(list);
  const t=node('table'),h=t.createTHead().insertRow();for(const x of ['Side','Entry (UTC)','Exit (UTC)','Entry','Exit','Quantity','Margin','Funding','Fees','Net PnL','Exit reason']){const th=node('th',x);th.scope='col';h.append(th);}
  const b=t.createTBody();for(const x of r.result.trades.slice(-200).reverse()){const row=b.insertRow();if(x.liquidated)row.className='q-liquidated';
    for(const v of [x.side,window.labTime(x.entry_time),window.labTime(x.exit_time),num(x.entry_price),num(x.exit_price),num(x.quantity),num(x.margin),num(x.funding),num(x.fees),num(x.net_pnl),x.exit_reason])row.append(node('td',String(v)));}
  $('perp-trades').replaceChildren(r.result.trades.length?t:node('p','No closed trades in this window.'));
  $('perp-limitations').replaceChildren(...r.limitations.map(x=>node('p',x)));}
$('perp-run').addEventListener('click',async()=>{const body={limit:Number($('perp-limit').value),leverage:$('perp-leverage').value,max_leverage:$('perp-max-leverage').value,
    maintenance_margin_rate:$('perp-mmr').value,maintenance_amount:$('perp-cum').value,min_liquidation_distance_pct:$('perp-min-distance').value,margin_mode:$('perp-margin-mode').value,
    initial_wallet:$('perp-wallet').value,margin_per_trade:$('perp-margin').value,assumption_source:$('perp-source').value.trim(),spread_bps:$('perp-spread').value};
  $('perp-status').textContent='Collecting perpetual candles and funding history…';$('perp-run').disabled=true;
  try{render(await api(`/strategies/${encodeURIComponent($('perp-strategy').value.trim())}/versions/${Number($('perp-version').value)}/perp-backtests`,{method:'POST',body:JSON.stringify(body)}));}
  catch(e){$('perp-status').textContent='Perpetual backtest unavailable: '+e.message;}finally{$('perp-run').disabled=false;}});
$('perp-replay').addEventListener('click',async()=>{if(!current)return;$('perp-status').textContent='Replaying the frozen window…';
  try{const r=await api(`/perp-backtests/${current.run_hash}/replay`,{method:'POST'});$('perp-status').textContent=`Replay ${r.status}: ${r.replay_hash}`;}catch(e){$('perp-status').textContent='Replay failed: '+e.message;}});
