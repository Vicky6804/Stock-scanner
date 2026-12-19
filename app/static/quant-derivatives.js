const $=id=>document.getElementById(id);
let result=null,controller=null,generation=0;
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const number=v=>v==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:5}).format(Number(v));
const date=v=>new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(v));
function table(id,headers,rows){const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const t of headers){const th=node('th',t);th.scope='col';head.append(th);}
  for(const values of rows){const row=body.insertRow();for(const t of values)row.append(node('td',String(t??'Unavailable')));}
  $(id).replaceChildren(e);}
function line(id,rows,key,label){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),W=900,H=140,v=rows.map(r=>r[key]);
  const known=v.filter(x=>x!=null);svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label',label);
  if(!known.length){$(id).replaceChildren(node('p',`${label}: unavailable for this window.`));return;}
  const lo=Math.min(0,...known),hi=Math.max(0,...known),span=hi-lo||1,y=x=>H-8-(x-lo)/span*(H-16),x=i=>i/Math.max(1,v.length-1)*W;
  const zero=document.createElementNS(ns,'line');zero.setAttribute('x1',0);zero.setAttribute('x2',W);zero.setAttribute('y1',y(0));zero.setAttribute('y2',y(0));zero.setAttribute('class','q-guide');svg.append(zero);
  let d='',pen=false;v.forEach((p,i)=>{if(p==null){pen=false;return;}d+=(pen?'L':'M')+x(i).toFixed(1)+','+y(p).toFixed(1);pen=true;});
  const path=document.createElementNS(ns,'path');path.setAttribute('d',d);path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');svg.append(path);
  $(id).replaceChildren(node('h3',label),svg,node('p',`Range ${number(lo)} to ${number(hi)}; gaps are unavailable observations, not zeros.`));
}
function invalidate(){controller?.abort();generation++;result=null;$('deriv-export').disabled=true;$('deriv-run').disabled=false;
  for(const id of ['deriv-provenance','deriv-summary','deriv-latest','deriv-outcomes','deriv-charts-basis','deriv-charts-funding','deriv-charts-oi','deriv-rows','deriv-methods'])$(id).replaceChildren();}
function render(){
  const r=result.research,rows=r.rows,last=rows[rows.length-1];
  $('deriv-status').textContent=`${result.status}. ${rows.length} completed ${result.settings.interval} perpetual bars for ${result.settings.symbol}. Venue-specific evidence; not global positioning.`;
  $('deriv-provenance').replaceChildren(node('p',`${result.engine} · ${date(result.window.start)} to ${date(result.window.end)} · calculated ${date(result.calculated_at)} · analysis SHA-256 ${result.analysis_hash}`),
    ...Object.entries(result.errors).map(([k,v])=>node('p',`${k} unavailable: ${v}`)),node('p',result.unavailable.liquidations),
    node('p','Coverage (bars with a value): '+Object.entries(r.coverage).map(([k,n])=>`${k} ${n}/${rows.length}`).join(' · ')));
  const s=r.summaries;
  $('deriv-summary').replaceChildren(...[['Funding settlement interval',r.funding_interval_hours==null?'Unavailable':r.funding_interval_hours+' h'],
    ['Latest funding (annualized, simple)',r.latest_funding_annualized_pct==null?'Unavailable':number(r.latest_funding_annualized_pct)+'%'],
    ['Mean basis (bps)',number(s.basis_bps.mean)],['Mean premium mark/index (bps)',number(s.premium_bps.mean)],['Max |mark/last| (bps)',number(Math.max(Math.abs(s.mark_last_bps.minimum??0),Math.abs(s.mark_last_bps.maximum??0)))],
    ...Object.entries(r.price_oi_counts).map(([k,n])=>[k,n+' bars']),...Object.entries(r.crowding_counts).map(([k,n])=>['Heuristic: '+k,n+' bars'])].flatMap(([k,v])=>[node('dt',k),node('dd',String(v))]));
  table('deriv-latest',['Metric','Latest value'],[['Last / spot',`${number(last.last)} / ${number(last.spot)}`],['Basis (bps)',number(last.basis_bps)],['Mark / index',`${number(last.mark)} / ${number(last.index)}`],
    ['Funding rate',number(last.funding_rate)],['Funding percentile / z',`${number(last.funding_percentile)} / ${number(last.funding_zscore)}`],['Open interest (quote)',number(last.open_interest)],
    [`OI change over ${result.settings.oi_change_bars} bars (%)`,number(last.oi_change_pct)],['Price/OI quadrant',last.price_oi],['Global account long/short',number(last.global_account_long_short)],
    ['Top-trader position long/short',number(last.top_trader_position_long_short)],['Taker buy/sell',number(last.taker_buy_sell)],['Crowding heuristic',last.crowding]]);
  const co=r.conditional_outcomes,pct=v=>v==null?'Unavailable':number(v);
  if(co){$('deriv-outcome-method').textContent=`${co.horizon_bars}-bar horizon, ${co.fee_bps_per_side} bps per side. ${co.method}`;
    table('deriv-outcomes',['Label','Observations','Mean net forward (%)','Positive fraction'],[['All bars (baseline)',co.baseline.count,pct(co.baseline.mean_net_pct),pct(co.baseline.positive_fraction)],
      ...Object.entries(co.by_price_oi).map(([k,v])=>['Price/OI: '+k,v.count,pct(v.mean_net_pct),pct(v.positive_fraction)]),...Object.entries(co.by_crowding).map(([k,v])=>['Crowding: '+k,v.count,pct(v.mean_net_pct),pct(v.positive_fraction)])]);}
  line('deriv-charts-basis',rows,'basis_bps','Perpetual basis vs spot (bps)');line('deriv-charts-funding',rows,'funding_zscore','Funding rate z-score (as-of)');line('deriv-charts-oi',rows,'oi_change_pct','Open interest change (%)');
  table('deriv-rows',['Bar close','Basis bps','Premium bps','Funding','Funding pct','OI chg %','Price chg %','Quadrant','Acct L/S','Taker B/S','Crowding'],
    rows.slice(-100).reverse().map(x=>[date(x.time),number(x.basis_bps),number(x.premium_bps),number(x.funding_rate),number(x.funding_percentile),number(x.oi_change_pct),number(x.price_change_pct),x.price_oi,number(x.global_account_long_short),number(x.taker_buy_sell),x.crowding]));
  $('deriv-methods').replaceChildren(...result.methods.map(t=>node('p',t)));$('deriv-export').disabled=false;
}
$('deriv-form').addEventListener('submit',async event=>{
  event.preventDefault();invalidate();controller=new AbortController();const seq=++generation;
  const request={symbol:$('deriv-symbol').value.trim().toUpperCase(),interval:$('deriv-interval').value,limit:Number($('deriv-limit').value),
    window:Number($('deriv-window').value),oi_change_bars:Number($('deriv-oi-bars').value),horizon:Number($('deriv-horizon').value),fee_bps:Number($('deriv-fee').value),refresh:$('q-refresh').checked};
  $('deriv-run').disabled=true;$('deriv-status').textContent='Collecting perpetual, spot, mark, index, funding, open-interest and positioning data…';
  try{const response=await fetch('/api/quant/labs/derivatives',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request),signal:AbortSignal.any([controller.signal,AbortSignal.timeout(120000)])});
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
    if(seq!==generation)return;result=data;render();
  }catch(error){if(seq===generation)$('deriv-status').textContent='Study unavailable: '+error.message;}
  finally{if(seq===generation)$('deriv-run').disabled=false;}
});
$('deriv-form').addEventListener('input',invalidate);
$('q-timezone').addEventListener('change',()=>{if(result)render();});
$('deriv-export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=node('a');a.href=url;a.download=`derivatives-${result.analysis_hash.slice(0,12)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
