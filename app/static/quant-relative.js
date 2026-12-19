const $=id=>document.getElementById(id);
let result=null,controller=null,generation=0;
const node=(tag,text='')=>{const element=document.createElement(tag);element.textContent=text;return element;};
const number=value=>value==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:6}).format(value);
const date=value=>new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(value));
function table(id,headers,rows) {
  const element=node('table'),head=element.createTHead().insertRow(),body=element.createTBody();
  for(const text of headers){const th=node('th',text);th.scope='col';head.append(th);}
  for(const values of rows){const row=body.insertRow();for(const text of values)row.append(node('td',text));}
  $(id).replaceChildren(element);
}
function invalidate(){controller?.abort();generation++;result=null;$('relative-export').disabled=true;
  for(const id of ['relative-provenance','relative-ranks','relative-summary','relative-methods','relative-coverage'])$(id).replaceChildren();
  $('relative-time').replaceChildren();$('relative-run').disabled=false;$('relative-status').textContent='Selection changed. Run an aligned fixed-universe study.';
}
function ranking(){
  if(!result)return;
  const panel=result.research.timeline.find(p=>p.decision_time===Number($('relative-time').value));
  if(!panel)return;
  table('relative-ranks',['Symbol','Average rank','Percentile (1 strongest)','Score %','Top / bottom','Correlation','Beta','Trailing momentum by bars','Benchmark-relative by bars'],panel.rankings.map(row=>[
    row.symbol,number(row.rank),number(row.percentile),number(row.score),`${row.top} / ${row.bottom}`,number(row.correlation),number(row.beta),
    Object.entries(row.momentum_pct).map(([h,v])=>`${h}: ${number(v)}%`).join('; '),Object.entries(row.relative_pct).map(([h,v])=>`${h}: ${number(v)}%`).join('; ')]));
}
function render(){
  if(!result)return;
  const {research}=result;
  $('relative-status').textContent=`${result.status}. ${research.eligible_decisions} complete decision panels of ${research.total_decisions}. Universe ${result.settings.symbols.join(', ')}; benchmark ${result.settings.benchmark}. Ranking does not use future labels.`;
  $('relative-provenance').replaceChildren(node('p',`${result.engine} · ${result.settings.dataset.product} · ${result.settings.dataset.interval} · ${date(result.settings.dataset.start)} to ${date(result.settings.dataset.end)} (exclusive) · calculated ${date(result.calculated_at)} · Study SHA-256 ${result.analysis_hash}`),
    ...Object.entries(result.datasets).map(([symbol,data])=>node('p',`${symbol} · ${data.source} · fetched ${date(data.fetched_at)} · ${data.bars.length} bars · ${data.quality.missing_count} missing · SHA-256 ${data.dataset_hash}${data.provider_error ? ' · Provider error; retained source history used' : ''}`)));
  const panels=research.timeline.filter(p=>p.eligible);
  const prior=$('relative-time').value;
  $('relative-time').replaceChildren(...panels.map(p=>{const option=node('option',date(p.decision_time));option.value=p.decision_time;return option;}));
  $('relative-time').value=panels.some(p=>String(p.decision_time)===prior) ? prior : String(panels.at(-1)?.decision_time || '');
  ranking();
  table('relative-summary',['Forward bars','Complete panels','Excluded forward panels','Top net %','Bottom net %','Universe net %','Benchmark net %','Top minus bottom (pp)','Mean IC','Mean rank IC','Valid IC panels'],Object.entries(research.summary).map(([h,s])=>[h,s.complete_decisions,s.excluded_forward_panels,...['top_mean_net_pct','bottom_mean_net_pct','universe_mean_net_pct','benchmark_net_pct','top_minus_bottom_pp','information_coefficient','rank_information_coefficient'].map(key=>number(s.means[key])),s.ic_valid_decisions]));
  table('relative-coverage',['Decision time','Complete panel','Eligible / requested','Exclusions'],research.timeline.slice(-200).map(p=>[date(p.decision_time),p.eligible,`${p.valid_symbols} / ${p.requested_symbols}`,Object.entries(p.excluded).map(([s,reason])=>`${s}: ${reason}`).join('; ') || 'None']));
  $('relative-methods').replaceChildren(...result.methods.map(text=>node('p',text)),...Object.entries(result.errors).map(([s,error])=>node('p',`${s}: collection unavailable (${error.status})`)));
  $('relative-export').disabled=false;
}
$('relative-form').addEventListener('submit',async event=>{
  event.preventDefault();invalidate();controller=new AbortController();const sequence=++generation;
  const list=id=>$(id).value.split(',').map(v=>v.trim());
  const request={dataset:{product:$('q-product').value,interval:$('q-interval').value,limit:Number($('q-limit').value),closed_only:true,refresh:$('q-refresh').checked},
    symbols:list('relative-symbols').map(s=>s.toUpperCase()),benchmark:$('relative-benchmark').value.trim().toUpperCase(),
    lookbacks:list('relative-lookbacks').map(Number),horizons:list('relative-horizons').map(Number),ranking:$('relative-ranking').value,
    top_n:Number($('relative-top').value),regression_window:Number($('relative-regression').value),
    min_quote_volume:$('relative-min-volume').value,order_quote:$('relative-order').value,max_participation_pct:$('relative-participation').value,
    fee_bps_per_side:$('relative-fee').value,slippage_bps_per_side:$('relative-slippage').value};
  $('relative-run').disabled=true;$('relative-status').textContent='Collecting bounded, aligned datasets and calculating rankings…';
  try{
    const response=await fetch('/api/quant/labs/cross-sectional',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request),signal:AbortSignal.any([controller.signal,AbortSignal.timeout(120000)])});
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string' ? data.detail : JSON.stringify(data.detail));
    if(sequence!==generation)return;result=data;render();
  }catch(error){if(sequence===generation)$('relative-status').textContent='Study unavailable: '+error.message;}
  finally{if(sequence===generation)$('relative-run').disabled=false;}
});
$('relative-form').addEventListener('input',invalidate);$('relative-time').addEventListener('change',ranking);
for(const id of ['q-product','q-interval','q-limit','q-refresh'])$(id).addEventListener('change',invalidate);
$('q-timezone').addEventListener('change',render);
window.addEventListener('hashchange',()=>{if(location.hash!=='#relative')invalidate();});
$('relative-export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const link=node('a');link.href=url;link.download=`cross-sectional-${result.analysis_hash.slice(0,12)}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
