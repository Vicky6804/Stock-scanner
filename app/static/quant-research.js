const $ = id => document.getElementById(id);
let contract = null, selected = null, result = null, controller = null, generation = 0;
function node(tag,text='') {const element=document.createElement(tag);element.textContent=text;return element;}
function number(value) {return value == null ? 'Unavailable' : new Intl.NumberFormat(undefined,{maximumSignificantDigits:6}).format(value);}
function date(value) {return value == null ? 'Unavailable' : new Intl.DateTimeFormat(undefined,{timeZone:$('q-timezone').value,year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',timeZoneName:'short'}).format(new Date(value));}
function table(container,headers,rows) {
  const element=node('table'), head=element.createTHead().insertRow(), body=element.createTBody();
  for(const title of headers) {const cell=node('th',title);cell.scope='col';head.append(cell);}
  for(const values of rows) {const row=body.insertRow();for(const value of values) row.append(node('td',value));}
  container.replaceChildren(element);
}
function invalidate(message='Selection or hypothesis changed. Run a new study.') {
  controller?.abort();generation++;result=null;
  $('research-export').disabled=true;$('research-run').disabled=!contract || !selected;
  for(const id of ['research-summary','research-events','research-measurements','research-state','research-provenance','research-higher-source','research-hash','research-methods','research-volume-source','research-volume-profile']) $(id).replaceChildren();
  $('research-volume-panel').hidden=true;
  $('research-regime-panel').hidden=true;
  $('research-structure-panel').hidden=true;
  $('research-structure-pivots').replaceChildren();$('research-structure-events').replaceChildren();
  for(const id of ['research-regime-evidence','research-regime-inputs','research-regime-history']) $(id).replaceChildren();
  $('research-status').textContent=message;
}
function higherFrames() {
  if(!contract) return;
  const prior=$('research-higher-frame').value;
  const frames=Object.entries(contract.interval_ms).filter(([,duration])=>duration>contract.interval_ms[$('q-interval').value]);
  $('research-higher-frame').replaceChildren(...frames.map(([frame])=>{const option=node('option',frame);option.value=frame;return option;}));
  $('research-higher-frame').value=frames.some(([frame])=>frame===prior) ? prior : frames.some(([frame])=>frame==='4h') ? '4h' : frames[0]?.[0] || '';
  $('research-confirm').disabled=!frames.length;
  if(!frames.length) $('research-confirm').checked=false;
  $('research-confirm-fields').disabled=!$('research-confirm').checked;
}
function metricHelp() {
  const field=contract?.modules[selected]?.metrics[$('research-metric').value];
  $('research-metric-help').textContent=field ? `${field.label} · ${field.unit}. Periods and confirmation rules are defined by the indicator parameters below.` : '';
}
function activate() {
  const name=location.hash.slice(1);
  if(!contract) return;
  if(!contract.modules[name]) {if(selected) invalidate();selected=null;return;}
  if(selected===name) return;
  selected=name;const module=contract.modules[name];
  $('research-title').textContent=module.title+' hypothesis';$('research-purpose').textContent=module.purpose;
  $('research-metric').replaceChildren(...Object.entries(module.metrics).map(([key,definition])=>{const option=node('option',definition.label+' · '+definition.unit);option.value=key;return option;}));
  $('research-metric').value=module.default_metric;$('research-threshold').value=module.default_threshold;
  $('research-trigger').value=module.default_trigger;$('research-operator').value=name==='mean-reversion' ? 'lt' : 'gt';
  $('research-mr-guard-label').hidden=name!=='mean-reversion';
  higherFrames();metricHelp();invalidate('Ready to test this editable research hypothesis.');
}
function parameters() {
  return Object.fromEntries(Object.keys(contract.parameters.properties).map(key=>[key,Number($('research-param-'+key).value)]));
}
function renderEvents() {
  if(!result) return;
  const h=$('research-display-horizon').value;
  table($('research-events'),['Decision time','Metric value','Higher bar end','Higher evidence','Entry reference time','Exit time','After modeled costs %','MFE %','MAE %','Unavailable reason'],result.research.events.slice(-300).map(event=>{
    const outcome=event.outcomes[h],label=outcome?.label, evidence=event.features.higher_timeframe_evidence;
    return [date(event.decision_time),number(event.value),evidence ? date(evidence.bar_end) : 'Not requested',
      evidence ? `${number(evidence.value)} · ${evidence.passed===true ? 'passed' : 'unknown/rejected'}` : 'Not requested',
      date(label?.entry_time),date(label?.exit_time),number(label?.cost_adjusted_return_pct),number(label?.mfe_pct),number(label?.mae_pct),outcome?.unavailable_reason || '—'];
  }));
}
function render() {
  if(!result) return;
  const {dataset,research}=result, settings=research.settings;
  $('research-status').textContent=`Dataset ${dataset.status}. ${research.event_count} events from ${research.eligible_signal_bars} eligible context bars. ${research.confirmation_unknown_bars} unknown and ${research.confirmation_rejected_bars} rejected confirmations. Rule ${settings.metric} ${settings.operator} ${settings.threshold}; ${settings.trigger}; ${settings.event_spacing_bars}-bar spacing. Costs: ${settings.fee_bps_per_side} bps commission and ${settings.slippage_bps_per_side} bps slippage each side.`;
  $('research-provenance').textContent=`${dataset.product} · ${dataset.symbol} · ${dataset.interval} · ${dataset.source} · ${date(dataset.start)} to ${date(dataset.end)} (exclusive). ${dataset.quality.returned_bars} bars; ${dataset.quality.missing_count} missing. Calculated ${date(result.calculated_at)}.`;
  const higher=result.confirmation_dataset;
  $('research-higher-source').textContent=higher ? `Confirmation ${higher.interval} · ${higher.source} · ${date(higher.start)} to ${date(higher.end)} · ${higher.quality.missing_count} missing · SHA-256 ${higher.dataset_hash}` : 'Higher-timeframe filter not requested.';
  $('research-hash').textContent=`Dataset SHA-256 ${dataset.dataset_hash} · Study ${result.analysis_hash} · ${result.engine}`;
  table($('research-summary'),['Horizon (bars)','Selected count','Selected mean gross %','Selected mean after costs %','Baseline count','Baseline mean after costs %','Median after costs %','Positive outcome fraction','Mean MFE %','Mean MAE %','Censored / gap exclusions'],Object.entries(research.horizon_summary).map(([h,s])=>[
    h,s.selected.count,number(s.selected.mean_gross_return_pct),number(s.selected.mean_cost_adjusted_return_pct),
    s.unconditional_same_sample.count,number(s.unconditional_same_sample.mean_cost_adjusted_return_pct),number(s.selected.median_cost_adjusted_return_pct),
    number(s.selected.positive_outcome_fraction),number(s.selected.mean_mfe_pct),number(s.selected.mean_mae_pct),`${s.selected_exclusions.end_of_sample} / ${s.selected_exclusions.data_gap}`]));
  const latest=research.observations.at(-1), metrics=contract.modules[settings.module].metrics;
  if(settings.module==='structure') {
    $('research-structure-panel').hidden=false;
    table($('research-structure-pivots'),['Side','Price','Pivot time','Actual confirmation time'],research.observations.flatMap(row=>row.pivot_events).map(event=>[event.side,event.price,date(event.pivot_time),date(event.confirmed_at)]));
    table($('research-structure-events'),['Event','Side','Frozen lower','Frozen upper','Pivot time','Zone confirmation','Break time','Actual event time'],research.observations.flatMap(row=>row.structure_zone_events).map(event=>[event.kind,event.side,number(event.lower),number(event.upper),date(event.zone_pivot_time),date(event.zone_confirmed_at),date(event.break_time),date(event.confirmed_at)]));
  }
  if(settings.module==='regime') {
    $('research-regime-panel').hidden=false;
    table($('research-regime-evidence'),['Dimension','Held state','Candidate code','Pending code','Consecutive pending bars','Confirmed since','Duration (bars)','Evidence agreement'],Object.entries(latest?.regime_evidence || {}).map(([key,value])=>[
      key.replaceAll('_',' '),value.label,number(value.candidate),number(value.pending),value.pending_bars,date(value.since),value.duration_bars,number(value.evidence_agreement)]));
    $('research-regime-inputs').replaceChildren(...Object.entries(latest?.regime_inputs || {}).map(([key,value])=>{const item=node('div');item.className='trade-metric';item.append(node('dt',key.replaceAll('_',' ')),node('dd',number(value)));return item;}));
    table($('research-regime-history'),['Dimension','Previous code','Confirmed code','Confirmation time','Reason'],(research.regime_transitions || []).map(event=>[event.dimension,number(event.previous),number(event.current),date(event.confirmed_at),event.reason]));
  }
  if(settings.module==='volume') {
    $('research-status').textContent+=` Mandatory candle-capacity screen: ${research.volume_capacity_gate.rejected} rejected bars. Intended quote order ${settings.parameters.volume_order_quote}; minimum candle quote ${settings.parameters.volume_min_quote}; maximum participation ${settings.parameters.volume_max_participation_pct}%. Historical books and executable impact are unavailable.`;
    $('research-volume-panel').hidden=false;
    const profile=research.volume_profile;
    $('research-volume-source').textContent=profile ? `${date(profile.start)} to ${date(profile.end)}. Base volume ${profile.total_base_volume}; approximate POC ${profile.poc_price ?? 'Unavailable'}.` : 'Insufficient contiguous history for the configured profile window.';
    if(profile) table($('research-volume-profile'),['Lower price','Upper price','Approximate base volume'],profile.bins.map(bin=>[bin.lower,bin.upper,bin.base_volume]));
  }
  if(settings.module==='mean-reversion') {
    const guard=research.mean_reversion_guard;
    $('research-status').textContent+=` ADX safeguard ${guard.enabled ? 'enabled' : 'explicitly disabled'}: ${guard.rejected} rejected, ${guard.unknown} unavailable bars. Context counts above include this gate.`;
  }
  $('research-measurements').replaceChildren(...Object.entries(metrics).map(([key,definition])=>{const item=node('div');item.className='trade-metric';item.append(node('dt',definition.label+' · '+definition.unit),node('dd',number(latest?.[key])));return item;}));
  $('research-state').textContent=latest ? `Last completed bar ${date(latest.end_time)}. Trend description: ${latest.trend_phase || 'Unavailable'}; instantaneous volatility rank: ${latest.volatility_state || 'Unavailable'}. These are measurements, not calibrated forecasts.` : 'No completed observations.';
  const prior=$('research-display-horizon').value;
  $('research-display-horizon').replaceChildren(...settings.horizons.map(h=>{const option=node('option',h+' bars');option.value=h;return option;}));
  $('research-display-horizon').value=settings.horizons.includes(Number(prior)) ? prior : String(settings.horizons.at(-1));
  $('research-methods').replaceChildren(...[...research.methods,...research.indicator_methods,...result.limitations,
    ...(dataset.limitations || []),...(higher?.limitations || []),
    dataset.provider_error?.message,higher?.provider_error?.message,
    `Primary rejected observations: ${dataset.quality.rejected.length}; source revisions: ${dataset.quality.recorded_revisions}.`,
    ...Object.entries(research.horizon_summary).map(([h,s])=>`Horizon ${h} baseline exclusions: ${s.baseline_exclusions.end_of_sample} sample end; ${s.baseline_exclusions.data_gap} data gaps.`)].filter(Boolean).map(text=>node('p',text)));
  $('research-export').disabled=false;renderEvents();
}
$('research-form').addEventListener('submit',async event=>{
  event.preventDefault();if(!selected || !contract) return;
  invalidate();controller=new AbortController();const sequence=++generation;
  $('research-run').disabled=true;$('research-status').textContent='Collecting exact completed datasets and calculating causal research outcomes…';
  const request={module:selected,dataset:{product:$('q-product').value,symbol:$('q-symbol').value.trim().toUpperCase(),interval:$('q-interval').value,
    limit:Number($('q-limit').value),closed_only:true,refresh:$('q-refresh').checked},metric:$('research-metric').value,
    operator:$('research-operator').value,threshold:Number($('research-threshold').value),trigger:$('research-trigger').value,
    horizons:$('research-horizons').value.split(',').map(v=>Number(v.trim())),event_spacing_bars:Number($('research-spacing').value),
    fee_bps_per_side:$('research-fee').value,slippage_bps_per_side:$('research-slippage').value,parameters:parameters(),mean_reversion_guard:$('research-mr-guard').checked,
    confirmation:$('research-confirm').checked ? {timeframe:$('research-higher-frame').value,metric:$('research-higher-metric').value,
      operator:$('research-higher-operator').value,threshold:Number($('research-higher-threshold').value)} : null};
  try {
    const response=await fetch('/api/quant/labs/research',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request),
      signal:AbortSignal.any([controller.signal,AbortSignal.timeout(90000)])});
    const data=await response.json();if(!response.ok) throw Error(typeof data.detail==='string' ? data.detail : JSON.stringify(data.detail || data));
    if(sequence!==generation) return;
    result=data;render();
  } catch(error) {if(sequence===generation) {result=null;$('research-status').textContent='Study unavailable: '+error.message;}}
  finally {if(sequence===generation) $('research-run').disabled=false;}
});
$('research-form').addEventListener('change',()=>{higherFrames();metricHelp();invalidate();});
for(const id of ['q-product','q-symbol','q-interval','q-limit','q-refresh']) $(id).addEventListener('change',()=>{higherFrames();invalidate();});
$('q-timezone').addEventListener('change',render);
$('research-display-horizon').addEventListener('change',renderEvents);
$('research-export').addEventListener('click',()=>{
  if(!result) return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
  const anchor=node('a');anchor.href=url;anchor.download=`${result.research.settings.module}-study-${result.dataset.product}-${result.dataset.symbol}-${result.analysis_hash.slice(0,12)}.json`;anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
window.addEventListener('hashchange',activate);
fetch('/api/quant/labs/contract').then(async response=>{if(!response.ok) throw Error('Research contract unavailable');return response.json();}).then(data=>{
  contract=data;
  $('research-parameters').replaceChildren(...Object.entries(data.parameters.properties).map(([key,spec])=>{
    const label=node('label',spec.title);label.title=spec.description || spec.title;
    const input=node('input');input.id='research-param-'+key;input.type='number';input.value=spec.default;input.step=spec.type==='integer' ? '1' : 'any';input.required=true;
    if(spec.minimum!==undefined || spec.exclusiveMinimum!==undefined) input.min=spec.minimum ?? spec.exclusiveMinimum;
    if(spec.maximum!==undefined) input.max=spec.maximum;label.append(input);return label;
  }));
  const definitions=Object.assign({},...Object.values(data.modules).map(module=>module.metrics));
  $('research-higher-metric').replaceChildren(...data.confirmation_metrics.map(key=>{const option=node('option',definitions[key]?.label || key.replaceAll('_',' '));option.value=key;return option;}));
  $('research-higher-metric').value='trend_direction';higherFrames();activate();
}).catch(error=>{$('research-status').textContent=error.message;$('research-run').disabled=true;});
