const $=id=>document.getElementById(id);
let result=null,generation=0,backtests=[];
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const number=v=>v==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:5}).format(Number(v));
const date=v=>new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(v));
const label=h=>{const b=backtests.find(x=>x.run_hash===h);return b?`${b.strategy_id} v${b.version} · ${h.slice(0,8)}`:h.slice(0,12);};
function table(id,headers,rows){const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const t of headers){const th=node('th',t);th.scope='col';head.append(th);}
  for(const values of rows){const row=body.insertRow();for(const t of values)row.append(node('td',String(t??'Unavailable')));}
  $(id).replaceChildren(e);}
function heatmap(id,names,matrix,title){
  // Diverging scale around zero; text values always shown so color is never the only cue.
  const e=node('table');e.className='q-heatmap';const head=e.createTHead().insertRow();head.append(node('th',''));
  for(const n of names){const th=node('th',label(n));th.scope='col';head.append(th);}
  const body=e.createTBody();matrix.forEach((row,i)=>{const r=body.insertRow();const th=node('th',label(names[i]));th.scope='row';r.append(th);
    row.forEach(v=>{const c=node('td',v==null?'n/a':v.toFixed(2));if(v!=null){const a=Math.min(1,Math.abs(v));c.style.background=v>=0?`rgba(80,140,220,${a*0.55})`:`rgba(220,120,60,${a*0.55})`;}r.append(c);});});
  $(id).replaceChildren(node('h3',title),e);}
function chart(curve){const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),W=900,H=200,v=curve.map(p=>Number(p.equity));
  const lo=Math.min(...v),hi=Math.max(...v),span=hi-lo||1;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label','Combined portfolio equity over the holding segment');
  const path=document.createElementNS(ns,'path');path.setAttribute('d',v.map((x,i)=>(i?'L':'M')+(i/Math.max(1,v.length-1)*W).toFixed(1)+','+(H-8-(x-lo)/span*(H-16)).toFixed(1)).join(''));
  path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');svg.append(path);
  $('portfolio-equity').replaceChildren(svg,node('p',`Holding segment ${date(curve[0].time)} to ${date(curve[curve.length-1].time)}; range ${number(lo)} to ${number(hi)}.`));}
async function load(){
  const response=await fetch('/api/quant/backtests',{cache:'no-store'});const data=await response.json();backtests=data.backtests;
  $('portfolio-backtests').replaceChildren(...backtests.map(b=>{const l=node('label'),c=node('input');c.type='checkbox';c.value=b.run_hash;l.append(c,' '+`${b.strategy_id} v${b.version} · ${date(b.created)} · final equity ${b.final_equity}`);return l;}));
  $('portfolio-status').textContent=backtests.length?`${backtests.length} immutable backtests available. Select at least two.`:'No saved backtests yet. Run backtests in the Backtesting Engine first.';
}
function render(){
  const r=result.research,s=r.summary;
  $('portfolio-status').textContent=`${r.method} allocation over ${r.strategies.length} strategies. Weights estimated on ${r.estimation_returns} returns; held over ${r.holding_points} later points.`;
  $('portfolio-provenance').textContent=`${result.engine} · calculated ${date(result.calculated_at)} · analysis SHA-256 ${result.analysis_hash}`;
  $('portfolio-summary').replaceChildren(...[['Capital',number(s.initial)],['Final equity (holding)',number(s.final)],['Total return',number(s.total_return_pct)+'%'],['Maximum drawdown',number(s.max_drawdown_pct)+'%'],
    ['Unallocated cash',number(r.unallocated_cash)],['Effective N (weights)',number(r.concentration.weights.effective_n)],['Effective N (risk)',number(r.concentration.risk.effective_n)],
    ['Estimated portfolio volatility / period',number(r.estimation.portfolio_volatility)],['Realized holding volatility / period',number(r.holding.portfolio_volatility)],['Scaled full-run fees',number(s.scaled_full_run_fees)],
    ...(s.usage?[['Holding-window fees (exact)',number(s.usage.holding_fees_total)],['Fees / capital',number(s.usage.fees_pct_of_capital)+'%'],['Mean utilization',number(s.usage.mean_utilization_pct)+'%'],['Maximum utilization',number(s.usage.max_utilization_pct)+'%'],['Maximum gross leverage',number(s.usage.max_leverage)+'×']]:[['Utilization and exact fees','Unavailable']])].flatMap(([k,v])=>[node('dt',k),node('dd',String(v))]));
  table('portfolio-allocation',['Strategy','Timeframe','Weight','Allocated capital','Estimation volatility','Risk contribution (estimation) %','Risk contribution (holding) %'],
    r.strategies.map(h=>[label(h),result.sources[h].timeframe,number(r.weights[h]),number(r.allocated_capital[h]),number(r.estimation.volatility[h]),number(r.estimation.risk_contribution_pct[h]),number(r.holding.risk_contribution_pct[h])]));
  heatmap('portfolio-corr-est',r.strategies,r.estimation.correlation,'Strategy return correlation — estimation segment');
  heatmap('portfolio-corr-hold',r.strategies,r.holding.correlation,'Strategy return correlation — holding segment');
  chart(r.equity_curve);$('portfolio-methods').replaceChildren(...result.methods.map(t=>node('p',t)));$('portfolio-export').disabled=false;
}
$('portfolio-form').addEventListener('submit',async event=>{
  event.preventDefault();const seq=++generation;result=null;$('portfolio-export').disabled=true;
  const run_hashes=[...$('portfolio-backtests').querySelectorAll('input:checked')].map(c=>c.value);
  const request={run_hashes,method:$('portfolio-method').value,capital:$('portfolio-capital').value,invested_fraction:$('portfolio-invested').value,estimation_fraction:$('portfolio-estimation').value};
  try{const extra=JSON.parse($('portfolio-weights').value||'{}');if(request.method==='fixed')request.weights=extra;if(request.method==='risk_budget'&&Object.keys(extra).length)request.budgets=extra;}
  catch{$('portfolio-status').textContent='Weights/budgets must be JSON keyed by run hash.';return;}
  $('portfolio-status').textContent='Combining immutable backtests…';
  try{const response=await fetch('/api/quant/portfolio/allocate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
    if(seq!==generation)return;result=data;render();
  }catch(error){if(seq===generation)$('portfolio-status').textContent='Allocation unavailable: '+error.message;}
});
$('portfolio-refresh').addEventListener('click',()=>load().catch(e=>$('portfolio-status').textContent=e.message));
$('portfolio-export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=node('a');a.href=url;a.download=`portfolio-${result.analysis_hash.slice(0,12)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
window.addEventListener('hashchange',()=>{if(location.hash==='#portfolio')load().catch(()=>{});});
if(location.hash==='#portfolio')load().catch(()=>{});
