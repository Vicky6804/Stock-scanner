const $ = id => document.getElementById(id);
const node = (tag, text = '') => { const e = document.createElement(tag); e.textContent = text; return e; };
const date = t => t == null ? 'Unavailable' : new Date(t).toISOString();
let study = null, source = null, job = null, busy = false, generation = 0, controller = null, page = 0;
const kinds = ['trials','walk_forward_jobs','optimizer_jobs','parameter_walk_forward_jobs','scenario_jobs','stress_jobs','multiple_testing_jobs','mean_evidence_jobs'];
async function api(path, options = {}) {
  const response = await fetch('/api/quant' + path, {cache:'no-store', headers:{'Content-Type':'application/json'},
    ...options, signal:AbortSignal.any([options.signal || new AbortController().signal, AbortSignal.timeout(300000)])});
  const data = await response.json();
  if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || data));
  return data;
}
function status(text) { $('mean-status').textContent = text; }
function options(id, rows) {
  const prior = $(id).value;
  $(id).replaceChildren(...rows.map(([value, label]) => { const e = node('option', label); e.value = value; return e; }));
  if (rows.some(([value]) => value === prior)) $(id).value = prior;
}
function table(id, headers, rows) {
  const e = node('table'), head = e.createTHead().insertRow();
  headers.forEach(text => { const h = node('th', text); h.scope = 'col'; head.append(h); });
  const body = e.createTBody();
  rows.forEach(values => { const row = body.insertRow(); values.forEach(value => row.insertCell().textContent = String(value ?? 'Unavailable')); });
  $(id).replaceChildren(e);
}
function controls() {
  const active = study && kinds.some(key => (study[key] || []).some(row => row.status === 'running'));
  $('mean-source').disabled = busy || !study;
  $('mean-jobs').disabled = busy || !study;
  $('mean-source-load').disabled = busy || !study || !$('mean-source').options.length;
  $('mean-job-load').disabled = busy || !study || !$('mean-jobs').options.length;
  $('mean-run').disabled = busy || !source?.inference_protocol || !!study?.selection || active;
  $('mean-export').disabled = !job;
  $('mean-replay').disabled = busy || job?.status !== 'completed';
}
function invalidate(clearSource = false) {
  generation++; controller?.abort(); controller = null; busy = false; job = null; page = 0;
  $('mean-result').hidden = true;
  if (clearSource) { source = null; $('mean-protocol').textContent = 'Inspect the source protocol before calculating evidence.'; }
  controls();
}
function clearStudy() {
  study = null; source = null; options('mean-source', []); options('mean-jobs', []);
  $('mean-study-detail').textContent = ''; controls();
}
function renderStudy() {
  const m = study.manifest, b = m.partitions.train;
  $('mean-study-detail').textContent = `${study.study_id} · ${m.product} ${m.symbols.join(', ')} ${m.timeframe} · Training ${date(b.start)} to ${date(b.end)} exclusive · Final segment ${study.holdout_state}. ${m.holdout_claim}`;
  options('mean-source', (study.optimizer_jobs || []).filter(row => row.status === 'completed')
    .map(row => [row.request_id, `${row.request_id} · ${row.method} · inspect for pre-outcome protocol`]));
  options('mean-jobs', (study.mean_evidence_jobs || []).map(row => [row.request_id, `${row.request_id} · ${row.status}`]));
  if (job) $('mean-jobs').value = job.request_id;
  controls();
}
async function loadStudy(id, seq) {
  const data = await api('/validation/studies/' + encodeURIComponent(id));
  if (seq !== generation) return;
  study = data; renderStudy();
}
async function refresh() {
  invalidate(true); clearStudy(); const seq = generation, data = await api('/validation/studies');
  if (seq !== generation) return;
  options('mean-study', data.studies.map(row => [row.study_id, `${row.manifest.name} · ${row.study_id}`]));
  if ($('mean-study').value) await loadStudy($('mean-study').value, seq);
}
function protocolText(binding) {
  if (!binding) return 'This source has no pre-outcome inference protocol. Create a new search with the protocol enabled.';
  const p = binding.plan;
  return `Accepted protocol ${binding.protocol_hash} · Alpha ${p.alpha}, annual cash hurdle ${p.annual_cash_return_pct}%, HAC lags ${p.hac_lags}, block bars ${p.block_bars}, replicates ${p.replicates}, seed ${p.seed}. ${binding.scope}. Environment ${JSON.stringify(binding.numerical_environment)}. Settings cannot be replaced after source results.`;
}
function renderDraws() {
  const row = job?.result?.candidates?.find(c => c.candidate_id === $('mean-candidate').value), m = row?.studentized;
  const count = m?.resample_mean_standardized?.length || 0, start = page * 25;
  table('mean-draws', ['Replicate (zero based)','Standardized centered mean','Standardized HAC SE','Null pivot','Failure'],
    Array.from({length:Math.min(25, Math.max(0, count - start))}, (_, offset) => {
      const i = start + offset; return [i, m.resample_mean_standardized[i], m.resample_hac_se_standardized[i], m.null_pivots[i],
        (m.failed_replicates || []).includes(i) ? 'Undefined; retained' : ''];
    }));
  $('mean-page').textContent = count ? `${start + 1}–${Math.min(start + 25, count)} of ${count} retained resamples. Full arrays and block-start traces are included in the export.` : m?.reason || 'No numerical resamples are available.';
  $('mean-sampling').textContent = m?.sampling_sha256 ? `Candidate seed ${m.candidate_seed} · Block-start SHA-256 ${m.sampling_sha256} · ${m.sampling_convention}` : '';
  $('mean-prev').disabled = page === 0; $('mean-next').disabled = start + 25 >= count;
}
function render() {
  const r = job.result, binding = job.inference_protocol;
  $('mean-result').hidden = false;
  $('mean-fingerprint').textContent = `${job.request_id} · ${job.engine} · ${job.status} · Source ${job.source_optimizer_id} (${job.source_method}) · Accepted ${date(job.created)} · History through sequence ${job.history_through_sequence} · Request SHA-256 ${job.request_hash} · Source snapshot SHA-256 ${job.source_snapshot_hash}`;
  $('mean-methodology').replaceChildren(node('p', protocolText(binding)),
    node('p', `Recorded family complete: ${job.complete_recorded_family}; fixed before outcomes: ${job.fixed_family}. Production eligible: false. ${r?.hypothesis || job.error || ''}`),
    node('p', `Family adjustment: ${r?.holm?.status || job.status}. ${r?.holm?.reason || 'Holm includes every recorded candidate; no failed hypothesis is removed.'}`),
    node('p', `Synthetic validation: ${r?.calibration?.status || 'Unavailable'}. Parameter profile match: ${r?.calibration?.settings_match_synthetic_profile ?? 'Unavailable'}; this does not validate a market-generating process.`),
    ...(r?.limitations || []).map(text => node('p', text)),
    ...Object.entries(r?.conventions || {}).map(([key, value]) => node('p', `${key}: ${value}`)));
  const adjusted = new Map((r?.holm?.hypotheses || []).map(row => [row.candidate_id, row]));
  table('mean-candidates', ['Candidate content hash','Returns','Status','Native excess mean (%)','Native confidence interval (%)','Bootstrap mean SE (%)','Raw one-sided p','Holm adjusted p','Reject H0','Reason'],
    (r?.candidates || []).map(row => { const m = row.studentized, a = adjusted.get(row.candidate_id);
      return [row.candidate_id,row.sample_returns,m.status,m.mean_native_excess_pct,m.confidence_interval_native_pct?.join(' to '),m.bootstrap_mean_se_native_pct,m.p_value,a?.adjusted_p_value,a?.reject,m.reason]; }));
  $('mean-coverage').textContent = job.coverage_scope;
  table('mean-attempts', ['Slot','Outcome','Candidate content hash','Trial','Duplicate of','Error'], job.attempts.map(row => [row.index,row.status,row.content_hash,row.request_id,row.duplicate_of,row.error]));
  table('mean-history', ['Trial','Partition','Status','Strategy','Parent'], job.recorded_trial_audit.map(row => [row.request_id,row.partition,row.status,`${row.candidate.strategy_id} v${row.candidate.version}`,row.parent_job]));
  options('mean-candidate', (r?.candidates || []).map(row => [row.candidate_id, row.candidate_id]));
  renderDraws(); controls();
}
$('mean-request-id').value = 'mean-' + crypto.randomUUID();
$('mean-refresh').addEventListener('click', () => refresh().catch(error => status(error.message)));
$('mean-study').addEventListener('change', () => { invalidate(true); clearStudy(); });
$('mean-study-load').addEventListener('click', async () => {
  const id = $('mean-study').value; if (!id) return;
  invalidate(true); clearStudy(); const seq = generation;
  try { await loadStudy(id, seq); if (seq === generation) status('Inspect a completed optimizer for its accepted protocol.'); }
  catch (error) { if (seq === generation) status(error.message); }
});
$('mean-source').addEventListener('change', () => invalidate(true));
$('mean-source-load').addEventListener('click', async () => {
  const id = study?.study_id, request = $('mean-source').value; if (!id || !request) return;
  invalidate(true); const seq = generation; busy = true; controls();
  try {
    const data = await api(`/validation/studies/${encodeURIComponent(id)}/optimizer/${encodeURIComponent(request)}`);
    if (seq !== generation) return;
    source = data; $('mean-protocol').textContent = protocolText(data.inference_protocol);
    status(data.inference_protocol ? 'Accepted settings inspected. No settings can be overridden here.' : 'Pre-outcome protocol missing; inference cannot be declared retroactively.');
  } catch (error) { if (seq === generation) status(error.message); }
  finally { if (seq === generation) { busy = false; controls(); } }
});
$('mean-new-id').addEventListener('click', () => { invalidate(); $('mean-request-id').value = 'mean-' + crypto.randomUUID(); });
$('mean-request-id').addEventListener('input', () => invalidate());
$('mean-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy || !study || !source?.inference_protocol) return;
  const id = study.study_id, sourceID = source.request_id;
  invalidate(); const seq = generation; controller = new AbortController(); busy = true; controls();
  status('Accepting the source snapshot and calculating its saved conditional procedure…');
  try {
    const data = await api(`/validation/studies/${encodeURIComponent(id)}/mean-evidence`, {method:'POST',
      body:JSON.stringify({request_id:$('mean-request-id').value, source_optimizer_id:sourceID}), signal:controller.signal});
    if (seq !== generation) return;
    job = data; await loadStudy(id, seq); if (seq !== generation) return;
    render(); status(`Evidence ${job.status}. ${job.error || 'Unavailable estimates retain their reasons; final holdout is unchanged.'}`);
  } catch (error) { if (seq === generation) status(error.message + ' Keep the request ID and reload accepted evidence before assuming work stopped.'); }
  finally { if (seq === generation) { busy = false; controls(); } }
});
$('mean-job-load').addEventListener('click', async () => {
  const id = study?.study_id, request = $('mean-jobs').value; if (!id || !request) return;
  invalidate(true); const seq = generation;
  try {
    const data = await api(`/validation/studies/${encodeURIComponent(id)}/mean-evidence/${encodeURIComponent(request)}`);
    if (seq !== generation) return;
    job = data; render(); status('Loaded the original accepted evidence, protocol and exposure cutoff.');
  } catch (error) { if (seq === generation) status(error.message); }
});
$('mean-replay').addEventListener('click', async () => {
  if (!job || !study || busy) return;
  const id = study.study_id, request = job.request_id, seq = generation; busy = true; controls();
  status('Recalculating from the accepted training sources and pre-outcome protocol…');
  try {
    const data = await api(`/validation/studies/${encodeURIComponent(id)}/mean-evidence/${encodeURIComponent(request)}/replay`, {method:'POST'});
    if (seq === generation) status(`Replay ${data.status}: ${data.candidate_series_verified} candidate series. ${data.scope}`);
  } catch (error) { if (seq === generation) status(error.message); }
  finally { if (seq === generation) { busy = false; controls(); } }
});
$('mean-export').addEventListener('click', () => {
  if (!job) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(job, null, 2)], {type:'application/json'})), a = node('a');
  a.href = url; a.download = 'mean-evidence-' + job.request_id + '.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
$('mean-candidate').addEventListener('change', () => { page = 0; renderDraws(); });
$('mean-prev').addEventListener('click', () => { page = Math.max(0, page - 1); renderDraws(); });
$('mean-next').addEventListener('click', () => { page++; renderDraws(); });
window.addEventListener('hashchange', () => {
  if (location.hash === '#mean-evidence') refresh().catch(error => status(error.message));
  else invalidate(true);
});
controls();
if (location.hash === '#mean-evidence') refresh().catch(error => status(error.message));
