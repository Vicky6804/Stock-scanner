const $=id=>document.getElementById(id);
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const n=value=>value==null?'Unavailable':Number(value).toLocaleString(undefined,{maximumSignificantDigits:7});
const date=value=>new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'medium'}).format(new Date(value));
let result=null,generation=0,controller=null,busy=false,page=0,schemaLoaded=false;
function table(id,headers,rows){
  const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const text of headers){const cell=node('th',text);cell.scope='col';head.append(cell);}
  for(const values of rows){const row=body.insertRow();for(const value of values){const cell=row.insertCell();cell.textContent=String(value??'Unavailable');}}
  $(id).replaceChildren(e);return e;
}
function options(id,rows){const previous=$(id).value;$(id).replaceChildren(...rows.map(([v,text])=>{const e=node('option',text);e.value=v;return e;}));if(rows.some(([v])=>String(v)===previous))$(id).value=previous;}
function controls(){$('factor-run').disabled=busy;$('factor-export').disabled=!result;$('factor-replay').disabled=busy||!result;}
function invalidate(){controller?.abort();controller=null;generation++;busy=false;result=null;page=0;$('factor-result').hidden=true;controls();}
async function api(path,body,signal){const response=await fetch('/api/quant'+path,{cache:'no-store',method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,signal:AbortSignal.any([signal||new AbortController().signal,AbortSignal.timeout(300000)])});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data));return data;}
async function definitions(){if(schemaLoaded)return;const data=await api('/labs/factors/schema');table('factor-definitions',['Factor','Measurement','Unit'],Object.entries(data.factors).map(([id,f])=>[id,f.label,f.unit]));schemaLoaded=true;}
function ranking(){
  if(!result)return;const panel=result.research.timeline.find(p=>String(p.decision_time)===$('factor-time').value);
  if(!panel){table('factor-rankings',['Status'],[['No source decision timestamps available']]);$('factor-exposures').replaceChildren();return;}
  $('factor-decision-detail').textContent=`${date(panel.decision_time)} · Complete fixed-universe eligibility: ${panel.eligible}. Score unit: ${result.research.score_unit}. High cohort ${panel.cohorts?.high.join(', ')||'Unavailable'}; low cohort ${panel.cohorts?.low.join(', ')||'Unavailable'}. Consecutive target turnover: ${panel.target_turnover==null?'Unavailable':n(panel.target_turnover)}. Benchmark regime known at decision: ${panel.benchmark_regime_direction??'Unavailable'}.`;
  const ordered=[...panel.rows].sort((a,b)=>a.rank==null?1:b.rank==null?-1:Number(a.rank)-Number(b.rank)||a.symbol.localeCompare(b.symbol));
  const e=table('factor-rankings',['Symbol','Score','Midrank','Quote volume','Order participation (%)','Known NATR (%)','Gate / availability reasons'],ordered.map(row=>[row.symbol,n(row.score),row.rank,n(row.gate_evidence.quote_volume),n(row.gate_evidence.order_participation_pct),n(row.gate_evidence.normalized_atr_pct),row.gate_reasons.join('; ')||'All declared gates passed']));
  for(const [i,row] of ordered.entries())if(row.score!=null){const cell=e.tBodies[0].rows[i].cells[1];cell.title='Exact model score: '+row.score;const value=Number(row.score),unit=result.settings.model.normalization;const width=unit==='percentile'?100*value:50+50*value/Number(result.settings.model.robust_z_clip);cell.style.background=`linear-gradient(90deg,rgba(102,181,232,.20) ${Math.max(0,Math.min(100,width))}%,transparent 0)`;}
  const factors=result.settings.model.factors;
  table('factor-exposures',['Symbol','Factor','Weight','Orientation / target','Raw measurement','Normalized exposure','Normalization state'],panel.rows.flatMap(row=>factors.map(f=>[row.symbol,f.factor,f.weight,f.direction+(f.target==null?'':' '+f.target),row.raw[f.factor],row.normalized[f.factor],Number(f.weight)===0?'Zero weight; not imputed':panel.normalizations[f.factor]?.reason||panel.normalizations[f.factor]?.status||'Not normalized: full panel blocked'])));
}
function diagnostics(){
  if(!result)return;const h=$('factor-horizon').value,rows=result.research.summary[h]||{},exposure=$('factor-exposure').value;
  table('factor-summary',['Exposure / omission','Complete decisions','Valid IC decisions','Mean IC','Mean rank IC','High net (%)','High gross (%)','Low net (%)','Universe net (%)','High minus low (pp)'],Object.entries(rows).map(([key,r])=>[key,r.complete_outcome_decisions,r.valid_ic_decisions,n(r.means.information_coefficient),n(r.means.rank_information_coefficient),n(r.means.high_mean_net_pct),n(r.means.high_mean_gross_pct),n(r.means.low_mean_net_pct),n(r.means.universe_mean_net_pct),n(r.means.high_minus_low_pp)]));
  const selected=rows[exposure];$('factor-decile-status').textContent=result.research.decile_reason||'Ten ascending midrank buckets; ties can leave empty bins. Counts are complete asset-label observations; no empty bin is assigned zero return.';
  table('factor-deciles',['Decile','Complete asset-label observations','Mean net forward return (%)'],(selected?.deciles||[]).map(row=>[row.decile,row.count,n(row.mean_net_return_pct)]));
  table('factor-regimes',['Known benchmark direction','Complete decisions','Valid IC','Mean IC','Mean rank IC','High net (%)'],result.research.regime_summary.filter(r=>r.horizon===h&&r.exposure===exposure).map(r=>[r.benchmark_regime_direction,r.complete_outcome_decisions,r.valid_ic_decisions,n(r.means.information_coefficient),n(r.means.rank_information_coefficient),n(r.means.high_mean_net_pct)]));
  bars('factor-decile-chart',(selected?.deciles||[]).map(r=>[String(r.decile),r.mean_net_return_pct]),'Mean net forward return by factor decile (%)');
  const decay=result.research.matched_horizon_decay;
  $('factor-decay-detail').textContent=`${decay.complete_decisions} identical decision dates. ${decay.convention}. Overlapping forward outcomes are still dependent.`;
  bars('factor-decay-chart',Object.entries(decay.summary).map(([h,summary])=>[h+' bars',summary[exposure]?.means.rank_information_coefficient]),'Mean rank IC by forward horizon (matched decisions)');
  table('factor-decay',['Forward bars','Matched decisions','Valid IC','Mean IC','Mean rank IC','High net (%)','High minus low (pp)'],Object.entries(decay.summary).map(([h,summary])=>{const r=summary[exposure];return [h,r.complete_outcome_decisions,r.valid_ic_decisions,n(r.means.information_coefficient),n(r.means.rank_information_coefficient),n(r.means.high_mean_net_pct),n(r.means.high_minus_low_pp)];}));
}
function bars(id,items,label){
  // Zero-based bar chart; unavailable values are labeled, never drawn as zero.
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),W=600,H=180,pad=28,known=items.map(i=>i[1]).filter(v=>v!=null).map(Number);
  const box=$(id);if(!box)return;if(!known.length){box.replaceChildren(node('p',label+': unavailable.'));return;}
  const lo=Math.min(0,...known),hi=Math.max(0,...known),span=hi-lo||1,y=v=>pad+(hi-v)/span*(H-2*pad),w=(W-20)/items.length;
  svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label',label);
  const axis=document.createElementNS(ns,'line');axis.setAttribute('x1',10);axis.setAttribute('x2',W-10);axis.setAttribute('y1',y(0));axis.setAttribute('y2',y(0));axis.setAttribute('class','q-guide');svg.append(axis);
  items.forEach(([name,v],i)=>{const x=10+i*w,t=document.createElementNS(ns,'text');t.setAttribute('x',x+w/2);t.setAttribute('y',H-6);t.setAttribute('text-anchor','middle');t.setAttribute('font-size','11');t.setAttribute('fill','currentColor');t.textContent=name;svg.append(t);
    if(v==null){const u=document.createElementNS(ns,'text');u.setAttribute('x',x+w/2);u.setAttribute('y',y(0)-4);u.setAttribute('text-anchor','middle');u.setAttribute('font-size','10');u.setAttribute('fill','currentColor');u.textContent='n/a';svg.append(u);return;}
    const r=document.createElementNS(ns,'rect'),val=Number(v);r.setAttribute('x',x+w*.15);r.setAttribute('width',w*.7);r.setAttribute('y',Math.min(y(0),y(val)));r.setAttribute('height',Math.max(1,Math.abs(y(val)-y(0))));
    r.setAttribute('fill',val>=0?'rgba(102,181,232,.75)':'rgba(223,185,115,.75)');const tip=document.createElementNS(ns,'title');tip.textContent=`${name}: ${v}`;r.append(tip);svg.append(r);});
  box.replaceChildren(node('h3',label),svg);
}
function correlations(){
  const names=result.settings.model.factors.filter(f=>Number(f.weight)>0).map(f=>f.factor),pairs=result.research.factor_correlations;
  const lookup=(a,b)=>pairs.find(p=>p.first===a&&p.second===b||p.first===b&&p.second===a);
  const e=table('factor-correlations',['Factor',...names],names.map(a=>[a,...names.map(b=>a===b?'Self':n(lookup(a,b)?.mean_correlation))]));
  for(const [i,a]of names.entries())for(const [j,b]of names.entries()){const p=lookup(a,b);if(p?.mean_correlation!=null){const cell=e.tBodies[0].rows[i].cells[j+1];cell.title=`${p.valid_decisions} complete nonconstant decisions; exact mean ${p.mean_correlation}`;cell.style.backgroundColor=`rgba(102,181,232,${.05+.3*Math.abs(p.mean_correlation)})`;}}
  table('factor-redundancy-table',['First','Second','Status','Valid decisions','Mean correlation','Mean absolute correlation','Redundant at declared threshold','Reason'],pairs.map(p=>[p.first,p.second,p.status,p.valid_decisions,n(p.mean_correlation),n(p.mean_absolute_correlation),p.redundant_at_declared_threshold,p.reason]));
}
function coverage(){
  if(!result)return;const rows=result.research.timeline,start=page*25;
  table('factor-coverage',['Decision time','Complete eligibility','Target turnover','Unavailable assets / reasons'],rows.slice(start,start+25).map(p=>[date(p.decision_time),p.eligible,n(p.target_turnover),p.rows.filter(r=>r.gate_reasons.length).map(r=>r.symbol+': '+r.gate_reasons.join('; ')).join(' | ')||'None']));
  $('factor-page').textContent=rows.length?`${start+1}–${Math.min(start+25,rows.length)} of ${rows.length} source decision timestamps; all decisions remain in export`:'No source timestamps available';$('factor-prev').disabled=page===0;$('factor-next').disabled=start+25>=rows.length;
}
function render(){
  if(!result)return;const r=result.research,s=result.settings;$('factor-result').hidden=false;
  $('factor-fingerprint').textContent=`${s.model.name} · ${result.engines.factor} · ${result.status} · ${s.dataset.product} ${s.dataset.interval} · Fixed universe ${s.symbols.join(', ')}; benchmark ${s.benchmark} · ${date(s.dataset.start)} to ${date(s.dataset.end)} exclusive · Calculated ${date(result.calculated_at)} · Analysis SHA-256 ${result.analysis_hash} · Result SHA-256 ${result.result_hash} · Source snapshot SHA-256 ${result.source_snapshot_hash}`;
  $('factor-counts').replaceChildren(...Object.entries({'Source decisions':r.total_decisions,'Complete eligible decisions':r.eligible_decisions,'Bounded work units':r.work_units,'Consecutive target changes':r.turnover.valid_consecutive_changes,'Mean target turnover':n(r.turnover.mean_target_weight_turnover)}).flatMap(([key,value])=>[node('dt',key),node('dd',value)]));
  table('factor-sources',['Symbol','Product / interval','Status','Source','Bars','Missing candles','Dataset hash'],s.symbols.concat(s.benchmark).map(symbol=>{const d=result.datasets[symbol];return [symbol,`${s.dataset.product} ${s.dataset.interval}`,d?.status||'unavailable',d?.source||JSON.stringify(result.errors[symbol]),d?.bars.length??0,d?.quality?.missing_count,d?.dataset_hash];}));
  options('factor-time',r.timeline.map(p=>[String(p.decision_time),`${date(p.decision_time)} · ${p.eligible?'eligible':'unavailable'}`]));
  const latest=r.timeline.filter(p=>p.eligible).at(-1)||r.timeline.at(-1);if(latest)$('factor-time').value=String(latest.decision_time);
  options('factor-horizon',s.horizons.map(h=>[String(h),h+' native bars']));
  options('factor-exposure',Object.keys(r.summary[String(s.horizons[0])]||{}).map(id=>[id,id]));
  $('factor-methods').replaceChildren(...result.methods.map(text=>node('p',text)),node('p',r.interpretation),node('p',r.turnover.convention));
  $('factor-status').textContent=`${result.status}: ${r.eligible_decisions}/${r.total_decisions} complete decisions. Export retains every gate, normalized exposure, horizon outcome and ablation; missing inputs stay unavailable.`;
  ranking();diagnostics();correlations();coverage();controls();
}
$('factor-form').addEventListener('submit',async event=>{
  event.preventDefault();invalidate();const sequence=generation;controller=new AbortController();busy=true;controls();$('factor-status').textContent='Collecting bounded completed datasets and calculating the declared model…';
  try{
    const dataset={product:$('q-product').value,interval:$('q-interval').value,limit:Number($('q-limit').value),closed_only:true,refresh:$('q-refresh').checked};
    for(const key of ['start','end'])if($('factor-'+key).value)dataset[key]=Date.parse($('factor-'+key).value+'Z');
    const body={dataset,symbols:$('factor-symbols').value.split(',').map(v=>v.trim().toUpperCase()),benchmark:$('factor-benchmark').value.trim().toUpperCase(),
      model:{name:$('factor-model-name').value,normalization:$('factor-normalization').value,robust_z_clip:$('factor-clip').value,factors:JSON.parse($('factor-weights').value)},
      momentum_lookback:Number($('factor-lookback').value),horizons:$('factor-horizons').value.split(',').map(Number),top_n:Number($('factor-top').value),
      fee_bps_per_side:$('factor-fee').value,slippage_bps_per_side:$('factor-slip').value,redundancy_threshold:$('factor-redundancy').value,
      parameters:JSON.parse($('factor-parameters').value),gates:{min_quote_volume:$('factor-min-volume').value,order_quote:$('factor-order').value,max_participation_pct:$('factor-participation').value,max_natr_pct:$('factor-max-natr').value,max_declared_roundtrip_bps:$('factor-max-cost').value,require_historical_spread:$('factor-require-spread').checked}};
    const data=await api('/labs/factors',body,controller.signal);if(sequence!==generation)return;result=data;render();
  }catch(error){if(sequence===generation)$('factor-status').textContent='Factor study unavailable: '+error.message;}
  finally{if(sequence===generation){busy=false;controls();}}
});
$('factor-form').addEventListener('input',invalidate);
for(const id of ['q-product','q-interval','q-limit','q-refresh'])$(id).addEventListener('change',invalidate);
$('factor-time').addEventListener('change',ranking);$('factor-horizon').addEventListener('change',diagnostics);$('factor-exposure').addEventListener('change',diagnostics);
$('factor-prev').addEventListener('click',()=>{page=Math.max(0,page-1);coverage();});$('factor-next').addEventListener('click',()=>{page++;coverage();});
$('q-timezone').addEventListener('change',render);
$('factor-export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'})),a=node('a');a.href=url;a.download='factor-research-'+result.analysis_hash.slice(0,12)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$('factor-replay').addEventListener('click',async()=>{
  if(!result||busy)return;const sequence=generation,saved=result;controller=new AbortController();busy=true;controls();$('factor-status').textContent='Recalculating from frozen exported candles; no provider calls…';
  try{const verified=await api('/labs/factors/replay',{report:saved},controller.signal);if(sequence===generation)$('factor-status').textContent=`Replay ${verified.status}: ${verified.eligible_decisions} eligible decisions. ${verified.scope}`;}
  catch(error){if(sequence===generation)$('factor-status').textContent=error.message;}
  finally{if(sequence===generation){busy=false;controls();}}
});
window.addEventListener('hashchange',()=>{if(location.hash!=='#factors')invalidate();else definitions().catch(error=>$('factor-status').textContent=error.message);});
controls();if(location.hash==='#factors')definitions().catch(error=>$('factor-status').textContent=error.message);
