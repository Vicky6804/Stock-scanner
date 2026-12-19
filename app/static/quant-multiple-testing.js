const $ = id => document.getElementById(id);
let study = null, source = null, job = null, busy = false, generation = 0, controller = null, page = 0;
const node = (tag, text = '') => { const n = document.createElement(tag); n.textContent = text; return n; };
const date = time => time == null ? 'Unavailable' : new Date(time).toISOString();
const status = text => { $('multiple-status').textContent = text; };
async function api(path, options = {}) {
  const response = await fetch('/api/quant' + path, {headers:{'Content-Type':'application/json'}, ...options});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data;
}
function options(id, rows) {
  $(id).replaceChildren(...rows.map(([value, label]) => { const n = node('option', label); n.value = value; return n; }));
}
function table(id, headers, rows) {
  if (!rows.length) { $(id).replaceChildren(node('p', 'No recorded rows for this diagnostic.')); return; }
  const t = node('table'), head = node('thead'), hr = node('tr'), body = node('tbody');
  for (const title of headers) hr.append(node('th', title));
  head.append(hr);
  for (const values of rows) { const tr = node('tr'); for (const value of values) tr.append(node('td', value ?? 'Unavailable')); body.append(tr); }
  t.append(head, body); $(id).replaceChildren(t);
}
function controls() {
  const active = study && ['trials','walk_forward_jobs','optimizer_jobs','parameter_walk_forward_jobs','scenario_jobs','stress_jobs','multiple_testing_jobs','mean_evidence_jobs']
    .some(key => (study[key] || []).some(row => row.status === 'running'));
  $('multiple-run').disabled = busy || !study || !source || !!study.selection || active;
  const whole = $('multiple-scope').value === 'study_training';
  $('multiple-source-wrap').hidden = whole;
  $('multiple-source').disabled = busy || !study || whole;
  $('multiple-jobs').disabled = busy || !study;
  $('multiple-source-load').disabled = busy || !study || (!whole && !$('multiple-source').options.length);
  $('multiple-source-load').textContent = whole ? 'Inspect whole-study training census' : 'Inspect recorded family';
  $('multiple-job-load').disabled = busy || !study || !(study.multiple_testing_jobs || []).length;
  $('multiple-export').disabled = !job;
  $('multiple-replay').disabled = busy || job?.status !== 'completed';
}
function invalidate() {
  generation++; controller?.abort(); controller = null; busy = false; job = null; page = 0;
  $('multiple-result').hidden = true; controls();
}
function clearStudy() {
  study = null; source = null;
  options('multiple-source', []); options('multiple-jobs', []);
  $('multiple-study-detail').textContent = ''; $('multiple-source-detail').textContent = '';
  controls();
}
async function loadStudy(id, seq) {
  const data = await api('/validation/studies/' + encodeURIComponent(id));
  if (seq !== generation) return;
  study = data;
  const prior = $('multiple-source').value;
  options('multiple-source', (study.optimizer_jobs || []).filter(row => row.status === 'completed')
    .map(row => [row.request_id, `${row.request_id} · ${row.method} · ${row.verified_configurations}/${row.planned_candidates} verified`]));
  if ([...$('multiple-source').options].some(row => row.value === prior)) $('multiple-source').value = prior;
  options('multiple-jobs', (study.multiple_testing_jobs || []).map(row => [row.request_id, `${row.request_id} · ${row.status}`]));
  if (job) $('multiple-jobs').value = job.request_id;
  $('multiple-study-detail').textContent = `${id} · ${study.manifest.timeframe} · ${study.manifest.symbols.join(', ')} · Final ${study.holdout_state} · Prior exposure ${study.manifest.prior_data_exposure}`;
  controls();
}
async function refresh() {
  invalidate(); clearStudy();
  const seq = generation, prior = $('multiple-study').value, data = await api('/validation/studies');
  if (seq !== generation) return;
  options('multiple-study', data.studies.map(row => [row.study_id, `${row.manifest.name} · ${row.study_id}`]));
  if (data.studies.some(row => row.study_id === prior)) $('multiple-study').value = prior;
  if ($('multiple-study').value) await loadStudy($('multiple-study').value, seq);
}
function renderFolds() {
  const rows = job?.result?.pbo?.folds || [], start = page * 25;
  table('multiple-folds', ['IS blocks (zero based)','Status','IS winner','OOS midrank','Relative rank','Logit','Below median','Median tie'],
    rows.slice(start, start + 25).map(row => [row.train_blocks.join(', '), row.status, row.selected_candidate,
      row.test_rank, row.relative_rank, row.logit, row.below_median, row.median_tie]));
  $('multiple-page').textContent = rows.length ? `${start + 1}–${Math.min(start + 25, rows.length)} of ${rows.length} recorded splits; full scores in export` : 'No eligible splits';
  $('multiple-prev').disabled = page === 0;
  $('multiple-next').disabled = start + 25 >= rows.length;
}
function render() {
  const r = job.result; $('multiple-result').hidden = false;
  $('multiple-fingerprint').textContent = `${job.request_id} · ${job.engine} · ${job.status} · Accepted ${date(job.created)} · Source ${job.source_scope === 'study_training' ? 'Whole-study training census' : job.source_optimizer_id} (${job.source_method}) · History through sequence ${job.history_through_sequence} · Request SHA-256 ${job.request_hash} · Source report SHA-256 ${job.source_optimizer_result_hash || job.source_evidence_hash}`;
  table('multiple-metrics', ['Diagnostic','Status','Value','Reason / scope'], ['deflated_sharpe','pbo'].map(key => {
    const item = r?.[key]; return [key, item?.status || job.status, item?.value, item?.reason || item?.interpretation || job.error];
  }));
  $('multiple-methodology').replaceChildren(node('p', `Recorded family complete: ${job.complete_recorded_family}; fixed before outcomes: ${job.fixed_family}. Declared independent trials: ${job.plan.independent_trials ?? 'Unknown'}. Diagnostic Sharpe winner: ${r?.selected_candidate ?? 'Unavailable'}.`),
    ...(r?.limitations || []).map(text => node('p', text)),
    ...Object.entries(r?.conventions || {}).map(([key, value]) => node('p', `${key}: ${value}`)),
    node('p', `DSR benchmark (native SR): ${r?.deflated_sharpe?.benchmark_sharpe_native ?? 'Unavailable'}; measured trial variance: ${r?.deflated_sharpe?.cross_trial_sharpe_sample_variance ?? 'Unavailable'}; CSCV available/planned splits: ${r?.pbo?.available_splits ?? 0}/${r?.pbo?.planned_splits ?? 0}; median ties: ${r?.pbo?.median_tie_splits ?? 'Unavailable'}.`));
  table('multiple-attempts', ['Origin / parent','Slot','Outcome','Candidate content hash','Trial','Duplicate of','Error'], job.attempts.map(row => [row.origin ? `${row.origin} · ${row.parent_job || 'manual'}` : job.source_optimizer_id,row.index,row.status,row.content_hash,row.request_id,row.duplicate_of,row.error]));
  const groups = job.context_groups || [];
  $('multiple-context-panel').hidden = groups.length === 0;
  const descriptive = groups.length ? groups.flatMap(g => g.candidates.map(c => ({...c,context_id:g.context_id}))) : (r?.candidates || []);
  table('multiple-candidates', ['Context','Candidate content hash','Moment status','Native Sharpe','Skewness','Pearson kurtosis','Returns','Reason'], descriptive.map(row => [row.context_id || 'Single optimizer family',row.candidate_id,row.moments.status,row.moments.sharpe_native,row.moments.skewness,row.moments.kurtosis,row.moments.sample_returns,row.moments.reason]));
  $('multiple-coverage').textContent = job.coverage_scope;
  $('multiple-census-counts').replaceChildren(...Object.entries(job.counts || {}).flatMap(([key,value]) => [node('dt',key.replaceAll('_',' ')),node('dd',value)]));
  table('multiple-contexts', ['Context','Window start','Window end','Native returns','Initial cash','Unique hypotheses','Verified executions'], groups.map(g => [g.context_id,date(g.window.start),date(g.window.end),g.window.bars,g.initial_equity,g.unique_candidates,g.verified_executions]));
  table('multiple-aliases', ['Context','Hypothesis content hash','Alias reconciliation','Accepted executions'], groups.flatMap(g => g.candidates.map(c => [g.context_id,c.candidate_id,(job.conflicts || []).some(x => x.context_id === g.context_id && x.content_hash === c.candidate_id) ? 'Conflicting net equity; no pooled inference' : 'Exact audited net equity for every listed alias',c.aliases.map(a => a.request_id).join(', ')])));
  table('multiple-searches', ['Optimizer','Method','Status','Planned slots','Recorded slots'], (job.recorded_search_audit || []).map(j => [j.request_id,j.method,j.status,j.planned_slots,j.recorded_outcomes.length]));
  table('multiple-research-jobs', ['Research kind','Request','Status'], (job.recorded_research_jobs || []).map(j => [j.kind,j.request_id,j.status]));
  table('multiple-history', ['Trial','Partition','Status','Strategy','Parent','Financial use'], job.recorded_trial_audit.map(row => [row.request_id,row.partition,row.status,`${row.candidate.strategy_id} v${row.candidate.version}`,row.parent_job,row.financial_use || 'Legacy metadata ledger']));
  renderFolds(); controls();
}
$('multiple-request-id').value = 'multiple-' + crypto.randomUUID();
$('multiple-refresh').addEventListener('click', () => refresh().catch(e => status(e.message)));
$('multiple-study').addEventListener('change', () => { invalidate(); clearStudy(); });
$('multiple-study-load').addEventListener('click', async () => {
  const id = $('multiple-study').value; if (!id) return;
  invalidate(); clearStudy(); const seq = generation;
  try { await loadStudy(id, seq); if (seq === generation) status('Inspect one completed optimizer family; final and tuning outcomes are excluded.'); }
  catch (e) { if (seq === generation) status(e.message); }
});
for (const id of ['multiple-source','multiple-scope']) $(id).addEventListener('change', () => { invalidate(); source = null; $('multiple-source-detail').textContent = ''; controls(); });
$('multiple-source-load').addEventListener('click', async () => {
  if (!study) return;
  const id = study.study_id, request = $('multiple-source').value, whole = $('multiple-scope').value === 'study_training'; invalidate(); source = null; controls(); const seq = generation;
  try {
    const data = await api(`/validation/studies/${encodeURIComponent(id)}/${whole ? 'experiment-coverage' : 'optimizer/' + encodeURIComponent(request)}`);
    if (seq !== generation) return; source = data;
    $('multiple-source-detail').textContent = whole ? `Whole-study preview through sequence ${data.history_through_sequence} · ${data.counts.accepted_training_trials} accepted training / ${data.counts.verified_training_executions} verified executions · ${data.counts.unique_hypothesis_contexts} unique hypothesis-contexts / ${data.counts.execution_aliases} reconciled execution aliases · ${data.counts.financial_contexts} financial contexts · Source SHA-256 ${data.source_evidence_hash}`
      : `${data.request_id} · ${data.search.method} · ${data.result.planned_candidates} planned / ${data.result.verified_configurations} verified · Training ${date(data.execution_window.start)} to ${date(data.execution_window.end)} · ${data.execution_window.bars} native returns per completed candidate · Source request SHA-256 ${data.request_hash}`;
    status(whole ? 'Census preview inspected. Acceptance records all then-current training attempts; incompatible contexts and unknown fixed-family evidence cannot acquire pooled inference.' : 'Family inspected. Unknown trial count or insufficient data will remain unavailable.'); controls();
  } catch (e) { if (seq === generation) status(e.message); }
});
$('multiple-new-id').addEventListener('click', () => { invalidate(); $('multiple-request-id').value = 'multiple-' + crypto.randomUUID(); });
$('multiple-form').addEventListener('submit', async event => {
  event.preventDefault(); if (!study || !source || busy) return;
  const id = study.study_id, scope = $('multiple-scope').value, sourceId = scope === 'study_training' ? null : source.request_id; invalidate(); const seq = generation;
  busy = true; controller = new AbortController(); controls(); status('Recording exact candidate coverage and assumptions before calculating diagnostics…');
  try {
    const data = await api(`/validation/studies/${encodeURIComponent(id)}/multiple-testing`, {method:'POST', signal:controller.signal,
      body:JSON.stringify({request_id:$('multiple-request-id').value, source_optimizer_id:sourceId, source_scope:scope,
        plan:{blocks:Number($('multiple-blocks').value), independent_trials:$('multiple-trials').value === '' ? null : Number($('multiple-trials').value)}})});
    if (seq !== generation) return; job = data; await loadStudy(id, seq); if (seq !== generation) return;
    render(); status(`Audit ${job.status}. DSR ${job.result?.deflated_sharpe.status || 'unavailable'}; PBO ${job.result?.pbo.status || 'unavailable'}. Reproducibility does not verify statistical assumptions.`);
  } catch (e) { if (seq === generation) status(e.message + ' Inspect accepted work and retain the same ID for an identical retry.'); }
  finally { if (seq === generation) { busy = false; controls(); } }
});
$('multiple-job-load').addEventListener('click', async () => {
  if (!study || !$('multiple-jobs').value) return;
  const id = study.study_id, request = $('multiple-jobs').value; invalidate(); const seq = generation;
  try { const data = await api(`/validation/studies/${encodeURIComponent(id)}/multiple-testing/${encodeURIComponent(request)}`);
    if (seq !== generation) return; job = data; render(); status('Loaded exact accepted policy, attempt coverage and diagnostic results.');
  } catch (e) { if (seq === generation) status(e.message); }
});
$('multiple-export').addEventListener('click', () => {
  if (!job) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(job, null, 2)], {type:'application/json'})), link = node('a');
  link.href = url; link.download = `multiple-testing-${job.request_id}.json`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
$('multiple-replay').addEventListener('click', async () => {
  if (!study || !job || busy) return;
  const id = study.study_id, request = job.request_id, seq = generation; busy = true; controls(); status('Recalculating from accepted training equity and exposure cutoff…');
  try { const data = await api(`/validation/studies/${encodeURIComponent(id)}/multiple-testing/${encodeURIComponent(request)}/replay`, {method:'POST'});
    if (seq === generation) status(`Replay ${data.status}: ${job.source_candidates.length} accepted training executions reconciled; ${data.candidate_series_verified} pooled candidate columns. ${data.scope}.`);
  } catch (e) { if (seq === generation) status(e.message); }
  finally { if (seq === generation) { busy = false; controls(); } }
});
$('multiple-prev').addEventListener('click', () => { page--; renderFolds(); });
$('multiple-next').addEventListener('click', () => { page++; renderFolds(); });
for (const input of $('multiple-form').querySelectorAll('input,select')) input.addEventListener('input', invalidate);
window.addEventListener('hashchange', () => {
  if (location.hash === '#multiple-testing') refresh().catch(e => status(e.message)); else invalidate();
});
if (location.hash === '#multiple-testing') refresh().catch(e => status(e.message));
controls();
