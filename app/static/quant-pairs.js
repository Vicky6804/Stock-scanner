const $=id=>document.getElementById(id);
let result=null,controller=null,generation=0;
const node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
const number=v=>v==null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:5}).format(Number(v));
const date=v=>new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,dateStyle:'medium',timeStyle:'short'}).format(new Date(v));
function table(id,headers,rows){const e=node('table'),head=e.createTHead().insertRow(),body=e.createTBody();
  for(const t of headers){const th=node('th',t);th.scope='col';head.append(th);}
  for(const values of rows){const row=body.insertRow();for(const t of values)row.append(node('td',String(t??'Unavailable')));}
  $(id).replaceChildren(e);}
function invalidate(){controller?.abort();generation++;result=null;$('pairs-export').disabled=true;
  for(const id of ['pairs-provenance','pairs-selection','pairs-chosen','pairs-trades','pairs-spread','pairs-methods'])$(id).replaceChildren();
  $('pairs-run').disabled=false;}
function spreadChart(points){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),W=900,H=200;
  svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label','Causal spread z-score over the evaluation segment');
  const z=points.map(p=>p.zscore),lim=Math.max(4,...z.filter(v=>v!=null).map(Math.abs));
  const y=v=>H/2-v/lim*(H/2-10),x=i=>i/(Math.max(1,points.length-1))*W;
  for(const level of [0,Number($('pairs-entry').value),-Number($('pairs-entry').value)]){const l=document.createElementNS(ns,'line');
    l.setAttribute('x1',0);l.setAttribute('x2',W);l.setAttribute('y1',y(level));l.setAttribute('y2',y(level));l.setAttribute('class','q-guide');svg.append(l);}
  let d='';points.forEach((p,i)=>{if(p.zscore==null){d+=' ';return;}d+=(d.endsWith(' ')||!d?'M':'L')+x(i).toFixed(1)+','+y(p.zscore).toFixed(1);});
  const path=document.createElementNS(ns,'path');path.setAttribute('d',d.trim());path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');svg.append(path);
  $('pairs-spread').replaceChildren(svg,node('p',`Dashed guides: 0 and ±entry z. Undefined z (warm-up, constant legs) leaves gaps rather than zeros. Range ±${number(lim)}.`));
}
function render(){
  const r=result.research,c=r.chosen_pair,s=r.simulation.summary;
  $('pairs-status').textContent=`${result.status}. ${r.bars} aligned bars: ${r.formation_bars} formation (selection) and ${r.evaluation_bars} evaluation (simulation). Pair ${c.leg_a} / ${c.leg_b} — ${c.rule}.`;
  $('pairs-provenance').replaceChildren(node('p',`${result.engine} · ${result.settings.dataset.product} · ${result.settings.dataset.interval} · ${date(result.settings.dataset.start)} to ${date(result.settings.dataset.end)} · calculated ${date(result.calculated_at)} · analysis SHA-256 ${result.analysis_hash}`),
    ...Object.entries(result.errors).map(([k,v])=>node('p',`${k} unavailable: ${v.detail}`)),
    ...Object.entries(r.dropped_unaligned).filter(([,n])=>n).map(([k,n])=>node('p',`${k}: ${n} bars outside the common timeline were excluded.`)));
  table('pairs-selection',['Leg A','Leg B','Return correlation','Hedge ratio','Engle-Granger p','Holm p','BH q','Half-life (bars)','Stable segments of 4','Classification'],
    r.selection.pairs.map(p=>[p.leg_a,p.leg_b,number(p.return_correlation),number(p.hedge_ratio),number(p.coint_pvalue),number(p.holm_pvalue),number(p.bh_qvalue),number(p.half_life_bars),p.stable_segments,p.reason||p.classification]));
  const f=c.formation,e=c.evaluation;
  table('pairs-chosen',['Segment','Hedge ratio','Engle-Granger p','Residual ADF p','Half-life (bars)','Return correlation'],
    [['Formation (selection)',number(f.hedge_ratio),number(f.coint_pvalue),number(f.residual_adf_pvalue),number(f.half_life_bars),number(f.return_correlation)],
     ['Evaluation (out-of-sample)',number(e.hedge_ratio),number(e.coint_pvalue),number(e.residual_adf_pvalue),number(e.half_life_bars),number(e.return_correlation)]]);
  spreadChart(r.spread);
  $('pairs-summary').replaceChildren(...[['Closed trades',s.trades],['Net realized PnL',number(s.net_realized_pnl)],['Final marked equity',number(s.final_equity)],
    ['Win rate',s.win_rate_pct==null?'Unavailable':number(s.win_rate_pct)+'%'],['Average holding (bars)',number(s.average_holding_bars)],['Stop exits',s.stop_exits],
    ['Entries skipped for capacity',s.skipped_entries],['Position open at sample end',r.simulation.open_position_at_end?'Yes (marked, unrealized)':'No']].flatMap(([k,v])=>[node('dt',k),node('dd',String(v))]));
  table('pairs-trades',['Entry','Exit','Direction','Entry z','Exit z','Exit reason','Bars','Leg A notional','Leg B notional','Leg A PnL','Leg B PnL','Net PnL'],
    r.simulation.trades.map(t=>[date(t.entry_time),date(t.exit_time),t.direction,number(t.entry_z),number(t.exit_z),t.exit_reason,t.holding_bars,number(t.notional_a),number(t.notional_b),number(t.pnl_a),number(t.pnl_b),number(t.net_pnl)]));
  $('pairs-methods').replaceChildren(...result.methods.map(t=>node('p',t)));
  $('pairs-export').disabled=false;
}
$('pairs-form').addEventListener('submit',async event=>{
  event.preventDefault();invalidate();controller=new AbortController();const seq=++generation;
  const pair=$('pairs-pair').value.trim();
  const request={dataset:{product:$('q-product').value,interval:$('q-interval').value,limit:Number($('q-limit').value),closed_only:true,refresh:$('q-refresh').checked},
    symbols:$('pairs-symbols').value.split(',').map(v=>v.trim().toUpperCase()).filter(Boolean),formation_fraction:$('pairs-formation').value,
    window:Number($('pairs-window').value),entry_z:$('pairs-entry').value,exit_z:$('pairs-exit').value,stop_z:$('pairs-stop').value,
    max_holding_bars:Number($('pairs-holding').value),leg_notional:$('pairs-notional').value,max_participation_pct:$('pairs-participation').value,
    fee_bps:$('pairs-fee').value,slippage_bps:$('pairs-slippage').value,spread_bps:$('pairs-spread-bps').value,leg_execution:$('pairs-legging').value};
  if(pair)request.pair=pair.split('/').map(v=>v.trim().toUpperCase());
  $('pairs-run').disabled=true;$('pairs-status').textContent='Collecting aligned datasets, screening pairs and simulating both legs…';
  try{
    const response=await fetch('/api/quant/labs/pairs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request),signal:AbortSignal.any([controller.signal,AbortSignal.timeout(120000)])});
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
    if(seq!==generation)return;result=data;render();
  }catch(error){if(seq===generation)$('pairs-status').textContent='Study unavailable: '+error.message;}
  finally{if(seq===generation)$('pairs-run').disabled=false;}
});
$('pairs-form').addEventListener('input',invalidate);
for(const id of ['q-product','q-interval','q-limit','q-refresh'])$(id).addEventListener('change',invalidate);
$('q-timezone').addEventListener('change',()=>{if(result)render();});
$('pairs-export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=node('a');a.href=url;a.download=`pairs-${result.analysis_hash.slice(0,12)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
