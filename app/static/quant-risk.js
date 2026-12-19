const $=id=>document.getElementById(id);
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const num=v=>v==null?'Unavailable':new Intl.NumberFormat(undefined,{maximumFractionDigits:6}).format(Number(v));
async function api(path,options={}){const r=await fetch('/api/quant'+path,{cache:'no-store',headers:{'Content-Type':'application/json'},...options});const d=await r.json();
  if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));return d;}
const metrics=(id,rows)=>$(id).replaceChildren(...rows.map(([k,v])=>{const w=node('div');w.className='trade-metric';w.append(node('dt',k),node('dd',String(v)));return w;}));
async function status(){
  try{const k=await api('/paper/kill-switch');$('risk-kill').textContent=k.engaged?`Kill switch ENGAGED: ${k.reason}. Paper ticks and new sessions are blocked.`:'Kill switch not engaged. Engage it from Paper Trading.';}catch(e){$('risk-kill').textContent='Kill switch status unavailable: '+e.message;}
  try{const l=await api('/live/status');$('live-status').textContent=`Live trading ${l.enabled?'ENABLED':'DISABLED'} · order adapter: ${l.order_adapter}. ${l.reason}`;
    $('live-prereqs').replaceChildren(...l.prerequisites.map(p=>node('li',p)));}catch(e){$('live-status').textContent='Live status unavailable: '+e.message;}}
$('risk-spot-form').addEventListener('submit',async e=>{e.preventDefault();
  try{const r=await api('/risk/spot-size',{method:'POST',body:JSON.stringify({equity:$('risk-equity').value,entry:$('risk-entry').value,stop_loss_pct:$('risk-stop').value,risk_pct:$('risk-pct').value,
      fee_bps:$('risk-fee').value,slippage_bps:$('risk-slip').value,step_size:$('risk-step').value,min_quantity:$('risk-step').value,min_notional:$('risk-min-notional').value})});
    metrics('risk-spot-result',[['Quantity',r.quantity],['Entry cap (with slippage)',num(r.entry_cap)],['Stop price',num(r.stop_price)],['Notional',num(r.notional)],['Exposure (% equity)',num(r.exposure_pct_of_equity)+'%'],
      ['Modeled loss at stop',num(r.modeled_loss_at_stop)],['Loss (% equity)',num(r.loss_pct_of_equity)+'%'],['Binding limit',r.binding_limit],['Allowed',r.allowed?'Yes':'No: '+r.reasons.join('; ')]]);
    $('risk-spot-note').textContent=r.limitation;}catch(err){$('risk-spot-note').textContent='Calculation unavailable: '+err.message;}});
$('risk-perp-form').addEventListener('submit',async e=>{e.preventDefault();
  const body={side:$('risk-side').value,quantity:$('risk-qty').value,price:$('risk-price').value,leverage:$('risk-lev').value,available_margin:$('risk-avail').value,
    maintenance_margin_rate:$('risk-mmr').value,max_leverage:$('risk-maxlev').value,min_liquidation_distance_pct:$('risk-mindist').value};
  if($('risk-pstop').value)body.stop_price=$('risk-pstop').value;
  try{const r=await api('/risk/perp-check',{method:'POST',body:JSON.stringify(body)});
    $('risk-perp-status').textContent=r.allowed?'All pre-trade checks pass.':'Blocked: '+r.reasons.join('; ');$('risk-perp-status').dataset.level=r.allowed?'ok':'warning';
    metrics('risk-perp-result',[['Notional',num(r.notional)],['Initial margin',num(r.initial_margin)],['Entry fee',num(r.fee)],['Maintenance margin',num(r.maintenance_margin)],
      ['Liquidation price',r.liquidation_price==null?'None (fully collateralized)':num(r.liquidation_price)],['Distance to liquidation',r.liquidation_distance_pct==null?'Unavailable':num(r.liquidation_distance_pct)+'%']]);}
  catch(err){$('risk-perp-status').textContent='Check unavailable: '+err.message;}});
window.addEventListener('hashchange',()=>{if(['#risk','#live'].includes(location.hash))status();});
if(['#risk','#live'].includes(location.hash))status();
