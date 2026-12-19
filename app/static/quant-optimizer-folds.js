const $=id=>document.getElementById(id);
export const isFoldJob=job=>!!job?.window_plan&&!!job?.request?.windows;

export function renderFoldJob(job,study,{table,node,date,format,onInspect}){
  const result=job.result,manifest=study?.manifest;
  $('optimizer-fold-source').textContent=`${job.request_id} · ${job.engine} · ${job.status} · Accepted ${date(job.created)} · Finished ${date(job.completed)} · ${manifest?.product??'Unavailable'} ${manifest?.symbols?.join(', ')??''} ${manifest?.timeframe??''} · ${job.search.method}, seed ${job.search.seed} · Request SHA-256 ${job.request_hash}`;
  for(const id of ['optimizer-fold-overview','optimizer-folds-table','optimizer-fold-temporal','optimizer-fold-heatmap','optimizer-fold-methods'])$(id).replaceChildren();
  if(!result){$('optimizer-fold-overview').append(node('p',job.error||'Accepted fold work has no verified terminal result. Refresh its persisted state before assuming it stopped.'));return;}
  const values=[['Planned folds',result.planned_folds],['Verified later folds',result.verified_forward_folds],['No eligible training candidate',result.folds.filter(f=>f.status==='no_eligible_training_candidate').length],['Parameter switches',result.temporal_stability.selected_parameter_switches]];
  const metrics=node('dl');metrics.className='trade-metrics';for(const[label,value]of values){const item=node('div');item.className='trade-metric';item.append(node('dt',label),node('dd',format(value)));metrics.append(item);}$('optimizer-fold-overview').append(metrics);
  const e=table('optimizer-folds-table',['Fold','Training UTC bounds','Later test UTC bounds','Training state / selected version','Training selection score','Later net return (%)','Later drawdown (%)','Coverage / reason','Training search audit'],result.folds.map(f=>[
    f.fold,`${date(f.train.start)} to ${date(f.train.end)} exclusive`,`${date(f.test.start)} to ${date(f.test.end)} exclusive`,
    f.selection.selected?`${f.selection.selected.strategy_id} v${f.selection.selected.version}`:f.search_status,
    format(f.selection.selected_score),format(f.forward?.summary?.total_return_pct),format(f.forward?.summary?.max_drawdown_pct),
    f.forward?.error||f.selection.reason||f.status.replaceAll('_',' '),f.search_request_id]));
  result.folds.forEach((fold,index)=>{const button=node('button','Inspect search');button.type='button';button.dataset.search=fold.search_request_id;button.addEventListener('click',()=>onInspect(fold.search_request_id));e.tBodies[0].rows[index].lastElementChild.append(button);});
  const temporal=result.temporal_stability;
  table('optimizer-fold-temporal',['Configuration SHA-256','Exact assignments','Eligible / planned training folds','Complete eligible coverage','Worst eligible training score','Eligible training score range','Mean eligible training score','Selected folds'],temporal.configurations.map(c=>[
    c.content_hash,JSON.stringify(c.assignments),`${c.eligible_training_folds} / ${c.planned_folds}`,c.complete_eligible_training_coverage?'Yes':'No',format(c.worst_training_score),format(c.training_score_range),format(c.mean_training_score),c.selected_folds]));
  const heatmap=table('optimizer-fold-heatmap',['Exact assignments',...result.folds.map(f=>'Fold '+f.fold)],temporal.configurations.map(c=>[
    JSON.stringify(c.assignments),...result.folds.map(f=>{const point=c.folds.find(p=>p.fold===f.fold);return !point?.eligible?'Unavailable':format(point.training_score)+(point.selected?' *':'');})]));
  const scale=Math.max(1,...temporal.configurations.flatMap(c=>c.folds.filter(p=>p.eligible).map(p=>Math.abs(Number(p.training_score)))));
  temporal.configurations.forEach((config,i)=>result.folds.forEach((fold,j)=>{const point=config.folds.find(p=>p.fold===fold.fold),cell=heatmap.tBodies[0].rows[i].cells[j+1];cell.title=point?`Training state ${point.training_status}; gate eligible ${point.eligible}; exact score ${point.training_score??'unavailable'}; selected ${point.selected}; later return ${point.forward_return_pct??'unavailable'}%`:'This configuration was not tested in this fold';if(point?.eligible&&Number.isFinite(Number(point.training_score))){const score=Number(point.training_score);cell.style.backgroundColor=`rgba(${score>=0?'102,181,232':'223,185,115'},${.05+.25*Math.abs(score)/scale})`;}}));
  $('optimizer-fold-methods').replaceChildren(...result.limitations.map(t=>node('p',t)),node('p',temporal.interpretation),...temporal.limitations.map(t=>node('p',t)),node('p','Accepted window settings: '+JSON.stringify(job.window_plan)),
    ...(manifest?Object.entries(manifest.data_sources).flatMap(([symbol,frames])=>Object.entries(frames).map(([frame,data])=>node('p',`${symbol} ${frame} · ${data.source} · Collected ${date(data.fetched_at)} · Dataset SHA-256 ${manifest.dataset_hashes[symbol][frame]}`))):[]));
}
