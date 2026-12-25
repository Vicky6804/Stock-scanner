// Intraday Desk tab: session clock, market context, live setups, exact-charges calculator and day guard.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = (n, d = 2) => n == null || Number.isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', {minimumFractionDigits: d, maximumFractionDigits: d});
const cls = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
const money = n => n == null ? '—' : (n > 0 ? '+' : '') + '₹' + fmt(n);
let DESK = null;

async function api(path, body) {
  const r = await fetch('/api/nse/desk' + path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {cache: 'no-store'});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : (d.detail || []).map(x => x.msg).join('; ') || r.statusText);
  return d;
}

// ------------------------------------------------------------ clock (ticks locally every 15 s)
function clock() {
  const now = new Date(new Date().toLocaleString('en-US', {timeZone: 'Asia/Kolkata'}));
  const m = now.getHours() * 60 + now.getMinutes(), weekend = now.getDay() === 0 || now.getDay() === 6;
  const c = DESK?.clock || {};
  const left = 15 * 60 + 20 - m, el = $('d-clock');
  el.className = 'clock' + (!weekend && m >= 15 * 60 && m < 15 * 60 + 30 ? ' hot' : !weekend && m >= 9 * 60 + 30 && m < 15 * 60 ? ' go' : '');
  el.innerHTML = `<span class="phase">${esc(c.phase || '…')}</span><span>${esc(c.advice || '')}</span>
    <span class="count">${!weekend && left > 0 && m >= 9 * 60 ? `${Math.floor(left / 60)}h ${left % 60}m to 15:20 square-off` : now.toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit'}) + ' IST'}</span>`;
}

// ------------------------------------------------------------ context + setups
async function load() {
  const btn = $('d-refresh'); btn.disabled = true; btn.textContent = 'Scanning…';
  try {
    DESK = await api('');
    renderContext(); renderOverview(); renderSetups(); renderMovers(); clock();
    $('d-source').textContent = DESK.source + (DESK.errors.length ? ' · ' + DESK.errors.join(', ') : '');
  } catch (e) { $('d-bias').textContent = 'Could not load market data: ' + e.message; if (!DESK) $('o-context').innerHTML = `<p class="muted">Index prices could not be loaded: ${esc(e.message)}</p>`; }
  btn.disabled = false; btn.textContent = '↻ Refresh';
}
function renderContext() {
  const t = DESK.as_of ? new Date(DESK.as_of) : null;
  const stale = t && (Date.now() - t) > 20 * 60000;
  $('d-asof').textContent = t ? `as of ${t.toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'})} IST${stale ? ' (last session)' : ''}` : '';
  $('d-context').innerHTML = Object.entries(DESK.context).map(([name, x]) => `<div class="kpi"><span>${esc(name)}</span><b>${fmt(x.last)}</b>
      <div class="small ${cls(x.change_pct)}">${fmt(x.change_pct)}%${name === 'INDIA VIX' ? '' : ` · ${x.above_vwap ? 'above' : 'below'} VWAP · 5m trend ${x.ema_trend}`}</div></div>`).join('') +
    `<div class="kpi"><span>Breadth (${DESK.breadth.stocks} stocks)</span><b><span class="up">${DESK.breadth.advancing}</span> / <span class="down">${DESK.breadth.declining}</span></b>
      <div class="small">${DESK.breadth.above_vwap} above VWAP</div></div>`;
  $('d-bias').className = 'bias ' + DESK.bias;
  $('d-bias').innerHTML = `<b>${esc(DESK.bias)}</b> — ${esc(DESK.advice)}${stale ? ' <i>(market closed: this is the last session\'s picture)</i>' : ''}`;
}
// the same facts, short, on the Overview tab
function renderOverview() {
  const card = (name, value, change, note) => `<div class="index"><h2>${esc(name)}</h2><b>${value}</b>${change}<p>${esc(note)}</p></div>`, when = $('d-asof').textContent, b = DESK.breadth;
  $('o-context').innerHTML = Object.entries(DESK.context).map(([name, x]) => card(name, fmt(x.last), `<span class="${cls(x.change_pct)}">${x.change_pct > 0 ? '+' : ''}${fmt(x.change_pct)}%</span>`, name === 'INDIA VIX' ? when : `${x.above_vwap ? 'Above' : 'Below'} VWAP · 5m trend ${x.ema_trend}`)).join('') +
    card('Breadth', `<span class="up">${b.advancing}</span> / <span class="down">${b.declining}</span>`, '', `${b.stocks} stocks · ${b.above_vwap} above VWAP`) + card('Market mood', esc(DESK.bias[0].toUpperCase() + DESK.bias.slice(1)), '', DESK.advice);
  const rows = DESK.setups.slice(0, 10); $('o-setups-note').textContent = when;
  $('o-setups').innerHTML = '<thead><tr><th>Symbol</th><th>Setup</th><th>Side</th><th>Entry</th><th>Stop</th><th>Target</th></tr></thead><tbody>' + (rows.map(s => `<tr title="${esc(s.why)}"><td><button type="button" class="sym-btn">${esc(s.symbol)}</button></td><td>${esc(s.setup)}</td><td><span class="side-${s.side}">${s.side === 'long' ? 'BUY' : 'SELL'}</span></td><td>${fmt(s.entry)}</td><td>${fmt(s.stop)}</td><td>${fmt(s.target)}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">No setups match right now.</td></tr>') + '</tbody>';
  $('o-setups').querySelectorAll('.sym-btn').forEach(b => b.onclick = () => openChart(b.textContent));
}
function renderSetups() {
  const only = $('d-aligned').checked;
  const rows = DESK.setups.filter(s => !only || (DESK.bias === 'bullish' && s.side === 'long') || (DESK.bias === 'bearish' && s.side === 'short'));
  $('d-setups').innerHTML = `<thead><tr><th>Symbol</th><th>Setup</th><th>Side</th><th>Last</th><th>Entry</th><th>Stop</th><th>Target (2R)</th><th>Risk %</th><th>RVOL</th><th>Day %</th><th>Score</th><th></th></tr></thead><tbody>` +
    (rows.length ? rows.map((s, i) => `<tr title="${esc(s.why)}"><td><b>${esc(s.symbol)}</b></td><td>${esc(s.setup)}${s.also.length ? ` <span class="muted small">+ ${esc(s.also.join(', '))}</span>` : ''}</td>
      <td><span class="side-${s.side}">${s.side === 'long' ? 'BUY' : 'SELL'}</span></td><td>${fmt(s.last)}</td><td>${fmt(s.entry)}</td><td>${fmt(s.stop)}</td><td>${fmt(s.target)}</td><td>${fmt(s.risk_pct)}</td>
      <td>${fmt(s.rvol, 1)}x</td><td class="${cls(s.change_pct)}">${fmt(s.change_pct)}%</td><td>${fmt(s.score, 0)}</td>
      <td><button class="btn ghost sm" data-calc="${i}">Calc</button> <button class="btn ghost sm" data-chart="${esc(s.symbol)}">Chart</button></td></tr>`).join('')
      : `<tr><td colspan="12" class="muted" style="text-align:left">No setups match right now. Patience is a position.</td></tr>`) + '</tbody>';
  $('d-setups').querySelectorAll('[data-calc]').forEach(b => b.onclick = () => { const s = rows[b.dataset.calc];
    $('k-sym').value = s.symbol; $('k-side').value = s.side; $('k-entry').value = s.entry; $('k-stop').value = s.stop; $('k-target').value = s.target; $('k-qty').value = '';
    calc(); $('k-out').scrollIntoView({behavior: 'smooth', block: 'center'}); });
  $('d-setups').querySelectorAll('[data-chart]').forEach(b => b.onclick = () => openChart(b.dataset.chart));
}
function openChart(sym) {
  $('c-symbol').value = sym; $('c-tf').value = '5m';
  document.querySelector('.tabs [data-tab=chart]').click(); $('c-load').click();
}
function renderMovers() {
  $('d-movers').innerHTML = '<thead><tr><th>Symbol</th><th>Last</th><th>Day %</th><th>Gap %</th><th>RVOL</th><th>VWAP</th></tr></thead><tbody>' +
    DESK.movers.map(m => `<tr><td><span class="sym-link" data-s="${esc(m.symbol)}">${esc(m.symbol)}</span></td><td>${fmt(m.last)}</td><td class="${cls(m.change_pct)}">${fmt(m.change_pct)}%</td>
      <td class="${cls(m.gap_pct)}">${fmt(m.gap_pct)}%</td><td>${m.rvol == null ? '—' : fmt(m.rvol, 1) + 'x'}</td><td class="${m.above_vwap ? 'up' : 'down'}">${m.above_vwap ? 'above' : 'below'}</td></tr>`).join('') + '</tbody>';
  $('d-movers').querySelectorAll('.sym-link').forEach(a => a.onclick = () => openChart(a.dataset.s));
}
$('d-refresh').onclick = load; $('d-aligned').onchange = () => DESK && renderSetups();

// ------------------------------------------------------------ calculator
let LAST = null;
async function calc() {
  const n = id => Number($(id).value) || null;
  try {
    LAST = await api('/calc', {side: $('k-side').value, entry: n('k-entry'), stop: n('k-stop'), target: n('k-target'), capital: n('g-cap') || 100000,
      risk_pct: n('k-risk') || 0.5, leverage: n('k-lev'), quantity: n('k-qty')});
    const r = LAST, k = (l, v, c = '') => `<div class="kpi"><span>${l}</span><b class="${c}">${v}</b></div>`;
    $('k-out').innerHTML = `<div class="calc-out">${k('Quantity', r.quantity + ` <small class="muted">(${r.limited_by})</small>`)}${k('Position value', '₹' + fmt(r.position_value, 0))}
      ${k('Margin used', '₹' + fmt(r.margin, 0) + ` <small class="muted">${r.margin_pct}%</small>`)}${k('Net at target', money(r.net_at_target), 'up')}${k('Net at stop', money(r.net_at_stop), 'down')}
      ${k('Charges (round trip)', '₹' + fmt(r.charges_at_target))}${k('Breakeven exit', fmt(r.breakeven) + ` <small class="muted">${r.breakeven_move_pct}%</small>`)}
      ${k('Net reward : risk', r.net_rr == null ? '—' : r.net_rr + ' : 1', r.net_rr >= 1.5 ? 'up' : 'down')}${k('Target = % of capital', fmt(r.target_pct_of_capital) + '%')}
      ${k('Wins needed for 1%', r.wins_for_1pct ?? '—')}</div>
      <p class="small ${r.net_rr != null && r.net_rr < 1.5 ? 'down' : 'muted'}">${r.net_rr != null && r.net_rr < 1.5 ? 'After charges this trade pays less than 1.5× its risk — skip it or move the target. ' : ''}Charges eat ${r.charges_share_of_target ?? '—'}% of the gross profit at target.
      <button class="btn ghost sm" id="k-log-win">Log as win</button> <button class="btn ghost sm" id="k-log-loss">Log as loss</button></p>`;
    $('k-log-win').onclick = () => addTrade(r.net_at_target, $('k-sym').value);
    $('k-log-loss').onclick = () => addTrade(r.net_at_stop, $('k-sym').value);
  } catch (e) { $('k-out').innerHTML = `<p class="down small">${esc(e.message)}</p>`; }
}
$('k-go').onclick = calc;

// ------------------------------------------------------------ day guard (stored in this browser, per IST date)
const today = () => new Date().toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'});
const KEY = window.practice ? 'practice.guard' : 'nse.guard';
function guard() { const g = JSON.parse(localStorage.getItem(KEY) || '{}'); if (g.day !== today()) { g.day = today(); g.trades = []; } return g; }
function saveGuard(g) { localStorage.setItem(KEY, JSON.stringify(g)); }
['g-cap', 'g-tgt', 'g-loss', 'g-max'].forEach(id => { const v = localStorage.getItem('nse.' + id); if (v) $(id).value = v; $(id).oninput = () => { localStorage.setItem('nse.' + id, $(id).value); renderGuard(); }; });
function addTrade(pnl, sym = '') {
  if (!Number.isFinite(pnl)) return;
  const g = guard(); g.trades.push({pnl, sym, t: Date.now()}); saveGuard(g); renderGuard();
}
$('g-add').onclick = () => { addTrade(Number($('g-pnl').value)); $('g-pnl').value = ''; };
$('g-reset').onclick = () => { if (confirm('Clear today\'s trades?')) { saveGuard({day: today(), trades: []}); renderGuard(); } };
function renderGuard() {
  const g = guard(), cap = Number($('g-cap').value) || 100000, goal = cap * Number($('g-tgt').value) / 100, maxLoss = cap * Number($('g-loss').value) / 100, maxT = Number($('g-max').value) || 4;
  const pnl = g.trades.reduce((a, t) => a + t.pnl, 0), n = g.trades.length;
  const pct = Math.max(-100, Math.min(100, pnl / (pnl >= 0 ? goal : maxLoss) * 100));
  let msg = '', kind = 'ok';
  if (pnl >= goal) { msg = '🎯 Daily target reached. Stop trading and protect the day.'; }
  else if (pnl <= -maxLoss) { msg = '⛔ Max daily loss hit. Stop for today — no revenge trades.'; kind = 'stop'; }
  else if (n >= maxT) { msg = '⛔ Trade limit reached. Done for the day.'; kind = 'stop'; }
  else if (n && g.trades.slice(-2).every(t => t.pnl < 0) && n >= 2) { msg = '⚠ Two losses in a row. Take a 15-minute break before the next trade.'; kind = 'stop'; }
  else msg = `${maxT - n} trade(s) left · ${money(goal - pnl)} to target · ₹${fmt(maxLoss + pnl)} loss room left`;
  $('g-status').innerHTML = `<div class="bar"><b class="${cls(pnl)}" style="font-size:20px">${money(pnl)}</b><span class="muted">${fmt(pnl / cap * 100)}% of capital · ${n} trade(s) today</span></div>
    <div class="meter"><i style="width:${Math.abs(pct)}%;background:${pnl >= 0 ? 'var(--up)' : 'var(--down)'}"></i></div>
    <div class="guard-msg ${kind}">${msg}</div>
    ${n ? `<div class="small muted" style="margin-top:6px">${g.trades.map((t, i) => `#${i + 1} ${esc(t.sym || '')} <span class="${cls(t.pnl)}">${money(t.pnl)}</span>`).join(' · ')}</div>` : ''}`;
}

renderGuard(); clock(); load();
setInterval(clock, 15000);
addEventListener('practice:tick', () => { load(); renderGuard(); });
setInterval(() => { if (document.querySelector('#tab-desk.active, #tab-chart.active') && !document.hidden && DESK?.clock?.trading) load(); }, 60000);
