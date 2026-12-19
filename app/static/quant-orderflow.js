const $=id=>document.getElementById(id);
let result=null,generation=0;
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const number=v=>v==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:5}).format(Number(v));
const date=v=>new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(v));
function table(id,headers,rows){const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const t of headers){const th=node('th',t);th.scope='col';head.append(th);}
  for(const values of rows){const row=body.insertRow();for(const t of values)row.append(node('td',String(t??'Unavailable')));}
  $(id).replaceChildren(e);}
function dual(rows){
  // Price and CVD on independent scales; both lines labeled in the legend.
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),W=900,H=220;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label','Close price and cumulative volume delta');
  const path=(key,cls)=>{const v=rows.map(r=>r[key]),lo=Math.min(...v),hi=Math.max(...v),span=hi-lo||1,p=document.createElementNS(ns,'path');
    p.setAttribute('d',v.map((x,i)=>(i?'L':'M')+(i/Math.max(1,v.length-1)*W).toFixed(1)+','+(H-10-(x-lo)/span*(H-20)).toFixed(1)).join(''));p.setAttribute('fill','none');p.setAttribute('class',cls);svg.append(p);};
  path('close','q-line-price');path('cvd','q-line-cvd');
  $('flow-chart').replaceChildren(svg,node('p','Solid: close price. Dashed: cumulative volume delta (window start = 0). Independent vertical scales.'));
}
function render(){
  const r=result.research,rows=r.rows,t=result.tick_level,last=rows[rows.length-1];
  $('flow-status').textContent=`${rows.length} completed ${result.settings.interval} bars for ${result.settings.product} ${result.settings.symbol}. Final CVD ${number(r.final_cvd)}; ${r.divergences} divergence bars.`;
  $('flow-provenance').textContent=`${result.engine} · ${date(result.window.start)} to ${date(result.window.end)} · analysis SHA-256 ${result.analysis_hash} · ${result.unavailable.historical_order_book}`;
  dual(rows);
  const f=r.forward;
  if(f.available)table('flow-forward',['Delta z quintile','Observations','z range','Mean forward net %','Hit rate %'],f.buckets.map(b=>[b.quintile,b.observations,`${number(b.z_min)} to ${number(b.z_max)}`,number(b.mean_forward_pct),number(b.hit_rate_pct)]).concat([['All','—','—',number(f.unconditional_mean_pct),'—']]));
  else $('flow-forward').replaceChildren(node('p',f.reason));
  table('flow-rows',['Bar close','Close','Taker buy','Taker sell','Delta','Delta %','CVD','Taker ratio','Delta z','Divergence'],rows.slice(-80).reverse().map(x=>[date(x.time),number(x.close),number(x.buy),number(x.sell),number(x.delta),number(x.delta_pct),number(x.cvd),number(x.taker_ratio),number(x.delta_zscore),x.divergence??'']));
  if(t.available)table('flow-tick',['Bucket','Tick taker buy','Kline taker buy','Tick volume','Kline volume','Difference %'],t.reconciliation.map(x=>[date(x.start),number(x.tick_buy),number(x.kline_taker_buy),number(x.tick_volume),number(x.kline_volume),number(x.relative_difference_pct)]));
  else $('flow-tick').replaceChildren(node('p','Tick-level data unavailable: '+t.reason));
  $('flow-tick-note').textContent=t.available?`${t.trades} aggregate trades in ${t.requests} requests. ${t.note} Largest bucket volume difference vs klines: ${number(t.max_volume_difference_pct)}%.`:'';
  $('flow-methods').replaceChildren(...result.methods.map(m=>node('p',m)));$('flow-export').disabled=false;
}
$('flow-form').addEventListener('submit',async event=>{event.preventDefault();const seq=++generation;result=null;$('flow-export').disabled=true;
  const request={product:$('flow-product').value,symbol:$('flow-symbol').value.trim().toUpperCase(),interval:$('flow-interval').value,limit:Number($('flow-limit').value),
    window:Number($('flow-window').value),horizon:Number($('flow-horizon').value),fee_bps:Number($('flow-fee').value),tick_hours:Number($('flow-tick-hours').value)};
  $('flow-status').textContent='Collecting completed candles and aggregate trades…';$('flow-run').disabled=true;
  try{const response=await fetch('/api/quant/labs/orderflow',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));if(seq!==generation)return;result=data;render();}
  catch(e){if(seq===generation)$('flow-status').textContent='Study unavailable: '+e.message;}finally{if(seq===generation)$('flow-run').disabled=false;}});
$('flow-export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=node('a');a.href=url;a.download=`orderflow-${result.analysis_hash.slice(0,12)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$('q-timezone').addEventListener('change',()=>{if(result)render();});
