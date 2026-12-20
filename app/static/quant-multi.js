// Multi-asset template simulations: rotation, funding carry, order-flow imbalance.
const $=id=>document.getElementById(id);
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const num=(v,d=4)=>v==null?'Unavailable':Number(v).toLocaleString(undefined,{maximumFractionDigits:d});
const t=v=>window.labTime?window.labTime(v):new Date(v).toISOString();
const costs=k=>({fee_bps:Number($(k+'-fee').value),slippage_bps:Number($(k+'-slip').value),spread_bps:Number($(k+'-spread').value)});
function metrics(id,rows){$(id).replaceChildren(...rows.map(([k,v])=>{const w=node('div');w.className='trade-metric';w.append(node('dt',k),node('dd',String(v)));return w;}));}
function table(id,headers,rows){const e=node('table'),h=e.createTHead().insertRow();for(const x of headers){const th=node('th',x);th.scope='col';h.append(th);}
  const b=e.createTBody();for(const r of rows){const tr=b.insertRow();for(const v of r)tr.insertCell().textContent=v;}$(id).replaceChildren(e);}
function chart(id,series,label){const box=$(id);box.replaceChildren();const all=series.flatMap(s=>s.points);if(all.length<2)return;
  const W=900,H=220,P=34,xs=all.map(p=>p.x),ys=all.map(p=>p.y),x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const X=x=>P+(x-x0)/((x1-x0)||1)*(W-2*P),Y=y=>H-P-(y-y0)/((y1-y0)||1)*(H-2*P);
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label',label);svg.style.width='100%';
  for(const s of series){const path=document.createElementNS(ns,'path');path.setAttribute('d',s.points.map((p,i)=>(i?'L':'M')+X(p.x).toFixed(1)+' '+Y(p.y).toFixed(1)).join(''));
    path.setAttribute('fill','none');path.setAttribute('stroke',s.color);path.setAttribute('stroke-width','1.6');svg.append(path);}
  for(const [v,y] of [[y1,P],[y0,H-P]]){const tx=document.createElementNS(ns,'text');tx.setAttribute('x',2);tx.setAttribute('y',y);tx.setAttribute('font-size','11');tx.setAttribute('fill','currentColor');tx.textContent=num(v,2);svg.append(tx);}
  box.append(svg,node('p',series.map(s=>s.name+' ('+s.colorName+')').join(' · ')));box.lastChild.className='muted panel-note';}
async function run(key,path,body,render){const status=$(key+'-status');$(key+'-run').disabled=true;status.textContent='Running on genuine exchange data…';
  try{const r=await fetch('/api/quant'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(180000)});const d=await r.json();
    if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));render(d);
    $(key+'-methods').replaceChildren(...d.methods.map(m=>node('p',m)));}
  catch(e){status.textContent='Simulation unavailable: '+e.message;}finally{$(key+'-run').disabled=false;}}
$('rot-form').addEventListener('submit',e=>{e.preventDefault();
  run('rot','/labs/rotation',{product:$('q-product').value,symbols:$('rot-symbols').value.split(',').map(s=>s.trim().toUpperCase()).filter(Boolean),mode:$('rot-mode').value,benchmark:$('rot-benchmark').value.trim().toUpperCase(),
    interval:$('rot-interval').value,lookback:Number($('rot-lookback').value),skip:Number($('rot-skip').value),rebalance_every:Number($('rot-every').value),top_k:Number($('rot-k').value),
    absolute_filter:$('rot-abs').value==='true',...costs('rot')},d=>{const r=d.research,s=r.summary;
    $('rot-status').textContent=`${d.status.toUpperCase()} · ${d.window.bars} aligned ${d.settings.interval} bars, ${t(d.window.start)} to ${t(d.window.end)} · ${d.settings.product==='nse'?'NSE (Yahoo)':'Binance '+d.settings.product} · analysis ${d.analysis_hash.slice(0,16)}…`;
    metrics('rot-summary',[['Total return (%)',num(s.total_return_pct,2)],['Equal-weight buy and hold (%)',num(s.buy_and_hold_return_pct,2)],['Max drawdown (%)',num(s.max_drawdown_pct,2)],
      ['Rebalances',s.rebalance_count],['Turnover (× equity)',num(s.turnover,2)],['Total costs',num(s.total_costs,2)]]);
    chart('rot-chart',[{name:'Rotation',color:'#4080ff',colorName:'blue',points:r.equity.map(p=>({x:p.time,y:p.equity}))},{name:'Buy and hold',color:'#808c9e',colorName:'grey',points:r.buy_and_hold.map(p=>({x:p.time,y:p.equity}))}],'Rotation equity versus buy and hold');
    table('rot-table',['Decision','Execution','Holdings','Scores (%)','Cost'],r.rebalances.slice(-40).reverse().map(x=>[t(x.decision_time),t(x.execution_time),x.picks.join(', ')||'Cash',Object.entries(x.scores).map(([k,v])=>`${k} ${num(100*v,2)}`).join('; '),num(x.cost,2)]));});});
$('carry-form').addEventListener('submit',e=>{e.preventDefault();
  run('carry','/labs/funding-carry',{symbol:$('carry-symbol').value.trim().toUpperCase(),interval:$('carry-interval').value,enter_annualized_pct:Number($('carry-enter').value),
    exit_annualized_pct:Number($('carry-exit').value),max_holding_bars:Number($('carry-hold').value),...costs('carry')},d=>{const r=d.research,s=r.summary;
    $('carry-status').textContent=`${d.status.toUpperCase()} · ${d.settings.symbol} ${d.settings.interval} · ${t(d.window.start)} to ${t(d.window.end)} · settlement interval ${d.settings.funding_interval_hours??'unavailable'} h · analysis ${d.analysis_hash.slice(0,16)}…${r.open_position?' · position still open at end (unrealized, excluded from totals)':''}`;
    metrics('carry-summary',[['Closed trades',s.trades],['Net P&L (quote)',num(s.net_pnl,2)],['Funding received',num(s.funding_received,2)],['Return on gross notional (%)',num(s.return_on_notional_pct,3)],
      ['Positive trades',`${s.positive_trades} / ${s.trades}`],['Max drawdown (quote)',num(s.max_drawdown_quote,2)]]);
    chart('carry-chart',[{name:'Cumulative P&L',color:'#4080ff',colorName:'blue',points:r.curve.map(p=>({x:p.time,y:p.pnl}))}],'Funding carry cumulative P&L');
    table('carry-table',['Entry','Exit','Funding','Basis P&L','Costs','Net','Reason'],r.trades.map(x=>[t(x.entry_time),t(x.exit_time),num(x.funding,2),num(x.basis_pnl,2),num(x.costs,2),num(x.net,2),x.reason]));
    if(!r.trades.length)$('carry-table').replaceChildren(node('p','No closed trades: funding did not reach the entry threshold, or the only position is still open.'));});});
$('imb-form').addEventListener('submit',e=>{e.preventDefault();
  run('imb','/labs/orderflow-imbalance',{symbol:$('imb-symbol').value.trim().toUpperCase(),product:$('imb-product').value,interval:$('imb-interval').value,window:Number($('imb-window').value),
    entry_z:Number($('imb-z').value),hold_bars:Number($('imb-hold').value),direction:$('imb-direction').value,...costs('imb')},d=>{const r=d.research,s=r.summary;
    $('imb-status').textContent=`${d.settings.symbol} ${d.settings.product} ${d.settings.interval} · ${t(d.window.start)} to ${t(d.window.end)} · dataset ${d.dataset_hash.slice(0,16)}… · analysis ${d.analysis_hash.slice(0,16)}…`;
    metrics('imb-summary',[['Trades',s.trades],['Mean net per trade (%)',num(s.mean_net_pct,3)],['Positive fraction',s.positive_fraction==null?'Unavailable':num(100*s.positive_fraction,1)+'%'],
      ['Compounded return (%)',num(s.compounded_return_pct,2)],['Max drawdown (%)',num(s.max_drawdown_pct,2)]]);
    chart('imb-chart',[{name:'Compounded equity',color:'#4080ff',colorName:'blue',points:r.curve.map(p=>({x:p.time,y:p.equity}))}],'Imbalance strategy equity');
    table('imb-table',['Signal','Entry','Exit','Side','Delta z','Gross (%)','Net (%)'],r.trades.slice(-60).reverse().map(x=>[t(x.signal_time),t(x.entry_time),t(x.exit_time),x.side+(x.truncated?' (truncated)':''),num(x.zscore,2),num(x.gross_pct,3),num(x.net_pct,3)]));});});
