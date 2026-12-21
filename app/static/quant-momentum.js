const $ = id => document.getElementById(id);
let result = null, controller = null, generation = 0;
function node(tag, text = '') {const element = document.createElement(tag);element.textContent = text;return element;}
function number(value) {return value == null ? 'Unavailable' : new Intl.NumberFormat(undefined, {maximumSignificantDigits: 6}).format(value);}
function date(value) {return value == null ? 'Unavailable' : new Intl.DateTimeFormat(undefined, {timeZone: $('q-timezone').value,
  year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',timeZoneName:'short'}).format(new Date(value));}
function table(container, headers, rows) {
  const element = node('table'), head = element.createTHead().insertRow(), body = element.createTBody();
  for (const title of headers) {const cell = node('th', title);cell.scope = 'col';head.append(cell);}
  for (const values of rows) {const row = body.insertRow();for (const value of values) row.append(node('td', value));}
  container.replaceChildren(element);
}
function renderEvents() {
  if (!result) return;
  const horizon = $('momentum-display-horizon').value;
  table($('momentum-events'), ['Decision', 'Value', 'Entry reference time', 'Exit time', 'Gross %', 'After modeled costs %', 'MFE %', 'MAE %', 'Unavailable reason'],
    result.research.events.slice(-300).map(event => {
      const outcome = event.outcomes[horizon], label = outcome?.label;
      return [date(event.decision_time), number(event.value), date(label?.entry_time), date(label?.exit_time),
        number(label?.gross_return_pct), number(label?.cost_adjusted_return_pct), number(label?.mfe_pct),
        number(label?.mae_pct), outcome?.unavailable_reason || '—'];
    }));
}
function render() {
  if (!result) return;
  const {dataset, research} = result;
  $('momentum-provenance').textContent = `${dataset.product} · ${dataset.symbol} · ${dataset.interval} · ${dataset.source} · ${date(dataset.start)} to ${date(dataset.end)} (exclusive). ${dataset.quality.returned_bars} completed bars; ${dataset.quality.missing_count} missing. Calculated ${date(result.calculated_at)}.`;
  $('momentum-hash').textContent = `Dataset SHA-256 ${dataset.dataset_hash} · Study ${result.analysis_hash} · ${result.engine}`;
  $('momentum-status').textContent = `Dataset ${dataset.status}. ${research.event_count} events from ${research.eligible_signal_bars} eligible decision bars. Rule: ${research.settings.metric} ${research.settings.operator} ${research.settings.threshold}; ${research.settings.trigger}; spacing ${research.settings.event_spacing_bars} bars. Commission ${research.settings.fee_bps_per_side} bps and slippage ${research.settings.slippage_bps_per_side} bps each side.`;
  table($('momentum-summary'), ['Horizon (bars)', 'Selected count', 'Selected mean gross %', 'Selected mean after costs %', 'Baseline count', 'Baseline mean after costs %', 'Selected median %', 'Positive outcome fraction', 'Mean MFE %', 'Mean MAE %', 'Censored', 'Gap exclusions'],
    Object.entries(research.horizon_summary).map(([h, summary]) => [h, summary.selected.count,
      number(summary.selected.mean_gross_return_pct), number(summary.selected.mean_cost_adjusted_return_pct),
      summary.unconditional_same_sample.count, number(summary.unconditional_same_sample.mean_cost_adjusted_return_pct),
      number(summary.selected.median_cost_adjusted_return_pct), number(summary.selected.positive_outcome_fraction),
      number(summary.selected.mean_mfe_pct), number(summary.selected.mean_mae_pct),
      summary.selected_exclusions.end_of_sample, summary.selected_exclusions.data_gap]));
  const latest = research.observations.at(-1);
  const fields = [['ROC (1 bar, %)','roc_1_pct'],['ROC (3 bars, %)','roc_3_pct'],['ROC (5 bars, %)','roc_5_pct'],
    ['ROC (10 bars, %)','roc_10_pct'],['ROC (20 bars, %)','roc_20_pct'],['ROC (50 bars, %)','roc_50_pct'],
    ['Wilder RSI (14)','rsi'],['MACD histogram','macd_histogram'],['TSI (25,13)','tsi_25_13'],
    ['Stochastic RSI raw','stochastic_rsi'],['Stochastic RSI K','stochastic_rsi_k'],['Stochastic RSI D','stochastic_rsi_d'],
    ['ROC10 acceleration (pp)','momentum_acceleration_10_5_pp'],['Positive-return fraction (20)','positive_return_fraction_20'],
    ['Mean return / volatility (20)','risk_adjusted_return_20'],['Volatility-adjusted momentum (20)','volatility_adjusted_momentum_20'],
    ['Bearish RSI divergence (1/0)','bearish_rsi_divergence'],['Bullish RSI divergence (1/0)','bullish_rsi_divergence'],['Upside exhaustion (1/0)','upside_exhaustion'],['Downside exhaustion (1/0)','downside_exhaustion'],
    ['Momentum direction (+1/-1/0)','momentum_direction']];
  $('momentum-features').replaceChildren(...fields.map(([label,key]) => {
    const element = node('div');element.className = 'trade-metric';element.append(node('dt', label),node('dd', number(latest?.[key])));return element;
  }), (() => {const element = node('div');element.className = 'trade-metric';element.append(node('dt', 'Momentum phase'),node('dd', latest?.momentum_phase ?? 'Unavailable'));return element;})());
  const prior = $('momentum-display-horizon').value;
  $('momentum-display-horizon').replaceChildren(...research.settings.horizons.map(h => {const option = node('option', h + ' bars');option.value = h;return option;}));
  $('momentum-display-horizon').value = research.settings.horizons.includes(Number(prior)) ? prior : String(research.settings.horizons.at(-1));
  $('momentum-methods').replaceChildren(...[...research.methods,...result.limitations,
    dataset.provider_error?.message,...(dataset.limitations || []),
    `Data state: ${dataset.status}; rejected source observations: ${dataset.quality.rejected.length}; recorded revisions: ${dataset.quality.recorded_revisions}.`].filter(Boolean).map(line => node('p', line)));
  $('momentum-export').disabled = false;
  renderEvents();
}
function invalidate() {
  controller?.abort();generation++;result = null;
  $('momentum-export').disabled = true;$('momentum-run').disabled = false;
  for (const id of ['momentum-summary','momentum-events','momentum-features','momentum-provenance','momentum-hash','momentum-methods']) $(id).replaceChildren();
  $('momentum-status').textContent = 'Selection or hypothesis changed. Run a new study for these settings.';
}
$('momentum-form').addEventListener('submit', async event => {
  event.preventDefault();invalidate();controller = new AbortController();const sequence = ++generation;
  $('momentum-run').disabled = true;$('momentum-export').disabled = true;
  $('momentum-status').textContent = 'Collecting completed candles and calculating retrospective outcomes…';
  const request = {dataset:{product:$('q-product').value,symbol:$('q-symbol').value.trim().toUpperCase(),interval:$('q-interval').value,
    limit:Number($('q-limit').value),closed_only:true,refresh:$('q-refresh').checked},metric:$('momentum-metric').value,
    operator:$('momentum-operator').value,threshold:Number($('momentum-threshold').value),trigger:$('momentum-trigger').value,
    horizons:$('momentum-horizons').value.split(',').map(value => Number(value.trim())),event_spacing_bars:Number($('momentum-spacing').value),
    fee_bps_per_side:$('momentum-fee').value,slippage_bps_per_side:$('momentum-slippage').value};
  try {
    const response = await fetch('/api/quant/labs/momentum', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request),
      signal:AbortSignal.any([controller.signal,AbortSignal.timeout(90000)])});
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || data));
    if (sequence !== generation) return;
    result = data;render();
  } catch (error) {if (sequence === generation) {result = null;$('momentum-status').textContent = 'Study unavailable: ' + error.message;}}
  finally {if (sequence === generation) $('momentum-run').disabled = false;}
});
$('momentum-form').addEventListener('change',invalidate);
for (const id of ['q-product','q-symbol','q-interval','q-limit','q-refresh']) $(id).addEventListener('change',invalidate);
$('q-timezone').addEventListener('change',render);
$('momentum-display-horizon').addEventListener('change',renderEvents);
$('momentum-export').addEventListener('click',() => {
  if (!result) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
  const anchor = node('a');anchor.href = url;anchor.download = `momentum-study-${result.dataset.product}-${result.dataset.symbol}-${result.analysis_hash.slice(0,12)}.json`;anchor.click();
  setTimeout(() => URL.revokeObjectURL(url),1000);
});
