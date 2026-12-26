// NSE Algo Studio front end: Chart, Algo, Screener and Backtest tabs.
import { TVChart, menu, icon, store } from './tv/chart.js';
import { chargesForm, readCharges, DEFAULT_CHARGES } from './charges-ui.js';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (n, d = 2) => n == null || Number.isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', {minimumFractionDigits: d, maximumFractionDigits: d});
const money = n => n == null ? '—' : (n > 0 ? '+' : '') + fmt(n);
const cls = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
const IST = {timeZone: 'Asia/Kolkata'};
const when = (t, tf) => new Date(t).toLocaleString('en-IN', tf === '1d' ? {...IST, day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC'} : {...IST, day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false});
const ago = iso => { const s = ((window.realNow?.() ?? Date.now()) - new Date(iso)) / 1000; return s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} hours ago` : `${Math.round(s / 86400)} days ago`; };
const armText = a => a.trail_arm?.enabled ? ` after ${levelText(a.trail_arm)} profit` : '';
const TF = {'15s': '15 seconds', '30s': '30 seconds', '45s': '45 seconds', '1m': '1 minute', '3m': '3 minutes', '5m': '5 minutes', '15m': '15 minutes', '1d': '1 day'};
const TF_ADJ = Object.fromEntries(Object.entries(TF).map(([k, v]) => [k, v.replace(' ', '-').replace(/s$/, '')]));   // "5-minute" candles
const SECONDS = new Set(['15s', '30s', '45s']), SHORTLIST_TF = new Set(['3m', '5m', '15m']);
let REC = null;
const HISTORY = {'1m': 90, '3m': 90, '5m': 365, '15m': 365, '1d': null};      // days a backtest can go back
let META = {universe: []}, ALGOS = [], SCREENERS = [], SCREEN_ROWS = [], DASH = {};
let NAMES = {}, ALL_NSE = [], WATCH_ALL = false, WATCH_DEFAULTED = false;  // every NSE-listed equity, for search and the "All NSE" list

async function api(path, opts = {}) {
  const r = await fetch('/api/nse' + path, {headers: {'Content-Type': 'application/json'}, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map(x => `${x.loc?.slice(-1)[0] ?? ''}: ${x.msg}`).join('; ') : d || r.statusText);
  }
  return data;
}
function toast(text) { const t = $('toast'); t.textContent = text; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => t.hidden = true, 2600); }
function busy(btn, on, text) { if (on) { btn._t = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spinner"></span>${text || 'Working…'}`; } else { btn.disabled = false; btn.innerHTML = btn._t; } }

// ------------------------------------------------------------ page tabs
const TABS = [...document.querySelectorAll('.tabs [data-tab]')];
function showTab(name) {
  document.querySelectorAll('.tab').forEach(s => s.classList.toggle('active', s.id === 'tab-' + name));
  TABS.forEach(b => { const on = b.dataset.tab === name; b.classList.toggle('active', on); b.setAttribute('aria-selected', on); });
  history.replaceState(null, '', name === 'chart' ? location.pathname : '#' + name); scrollTo({top: 0, behavior: 'instant'});
}
TABS.forEach(b => { b.setAttribute('role', 'tab'); b.onclick = () => showTab(b.dataset.tab); });

// ------------------------------------------------------------ overview tables
const symCell = s => `<td><button type="button" class="sym-btn" data-s="${esc(s)}">${esc(s)}</button></td>`;
const wireRows = el => el.querySelectorAll('[data-s]').forEach(b => b.onclick = () => chartSymbol(b.dataset.s));
let GAINERS = 'dash-session', SHORT = null;
function renderGainers() {
  const rows = DASH[GAINERS] || [], el = $('o-gainers');
  el.innerHTML = '<thead><tr><th>Symbol</th><th>Company</th><th>Price</th><th>Change</th></tr></thead><tbody>' + (rows.map(r => `<tr>${symCell(r.symbol)}<td class="name">${esc(NAMES[r.symbol] || '')}</td><td>${fmt(r.price)}</td><td class="${cls(r.change_pct)}">${r.change_pct > 0 ? '+' : ''}${fmt(r.change_pct)}%</td></tr>`).join('') || '<tr><td colspan="4" class="muted">No list yet. It fills in after the first market scan.</td></tr>') + '</tbody>'; wireRows(el);
}
document.querySelectorAll('#o-pick button').forEach(b => b.onclick = () => { GAINERS = b.dataset.v; document.querySelectorAll('#o-pick button').forEach(x => x.classList.toggle('active', x === b)); renderGainers(); });
async function loadShortlist() {
  let scanning = false;
  try { const d = await fetch('/api/scan', {cache: 'no-store'}).then(r => r.json()); SHORT = d.indian_stocks || []; scanning = d.loading; } catch (e) { SHORT ??= []; }
  if (scanning) setTimeout(() => { loadShortlist(); loadDashboard(); }, 5000);
  const el = $('o-short'), yes = (ok, a, b) => `<td class="${ok ? 'up' : 'muted'}">${ok ? a : b}</td>`;
  el.innerHTML = '<thead><tr><th>Symbol</th><th>Price</th><th>Change</th><th>Volume vs usual</th><th>VWAP</th><th>EMA 9 / 20</th><th>Breakout</th><th>Turnover ₹ Cr</th><th>Score</th></tr></thead><tbody>' + (SHORT.map(r => `<tr>${symCell(r.symbol)}<td>${fmt(r.price)}</td><td class="${cls(r.change_pct)}">${r.change_pct > 0 ? '+' : ''}${fmt(r.change_pct)}%</td><td>${r.tod_rvol == null ? '—' : fmt(r.tod_rvol, 1) + 'x'}</td>${yes(r.vwap_gap_pct > 0, 'Above', 'Below')}${yes(r.ema_fast > r.ema_slow, '9 above 20', '9 below 20')}<td class="${r.breakout ? 'up' : 'muted'}">${esc(r.breakout ? r.breakout.kind : 'None')}</td><td>${fmt(r.turnover)}</td><td><b>${fmt(r.score, 0)}</b></td></tr>`).join('') || '<tr><td colspan="9" class="muted">' + (scanning ? 'Scanning NSE stocks. This takes about a minute after a start.' : 'No stock meets the rules right now.') + '</td></tr>') + '</tbody>'; wireRows(el);
}
$('o-desk').onclick = () => showTab('desk');

// ------------------------------------------------------------ indicator rule builder (shared)
const KINDS = [['price', 'Close price'], ['open', 'Open'], ['high', 'High'], ['low', 'Low'], ['change_pct', 'Change %'], ['sma', 'SMA'], ['ema', 'EMA'],
  ['macd', 'MACD line'], ['macd_signal', 'MACD signal'], ['macd_hist', 'MACD histogram'], ['rsi', 'RSI'], ['roc', 'ROC %'], ['stoch_k', 'Stochastic %K'],
  ['vwap', 'VWAP'], ['vwap_upper', 'VWAP upper band (σ)'], ['vwap_lower', 'VWAP lower band (σ)'],
  ['supertrend', 'Supertrend line'], ['supertrend_dir', 'Supertrend direction (+1/-1)'],
  ['bb_upper', 'Bollinger upper'], ['bb_mid', 'Bollinger middle'], ['bb_lower', 'Bollinger lower'], ['bb_pct_b', 'Bollinger %B'], ['bb_width', 'Bollinger width %'],
  ['adx', 'ADX (trend strength)'], ['plus_di', '+DI'], ['minus_di', '-DI'], ['cci', 'CCI'], ['mfi', 'MFI (money flow)'], ['obv', 'OBV'],
  ['atr', 'ATR (₹)'], ['atr_pct', 'ATR %'],
  ['prev_day_high', 'Previous day high'], ['prev_day_low', 'Previous day low'], ['prev_day_close', 'Previous day close'],
  ['day_open', 'Day open'], ['day_high', 'Day high so far'], ['day_low', 'Day low so far'], ['orb_high', 'Opening range high'], ['orb_low', 'Opening range low'],
  ['pivot', 'Pivot (P)'], ['r1', 'R1'], ['s1', 'S1'], ['r2', 'R2'], ['s2', 'S2'], ['cpr_top', 'CPR top'], ['cpr_bottom', 'CPR bottom'],
  ['day_change', 'Change today %'], ['week_change', '5-day change %'], ['daily_atr', 'Daily ATR %'],
  ['tod_rvol', 'Day volume vs usual (×)'], ['slot_volume', 'Candle volume vs usual (×)'],
  ['highest', 'High of last N candles'], ['lowest', 'Low of last N candles'], ['ema_touch', 'EMA touch, candles ago'],
  ['volume', 'Volume'], ['volume_sma', 'Volume SMA'], ['number', 'Number']];
const PERIOD = new Set(['sma', 'ema', 'rsi', 'roc', 'stoch_k', 'atr_pct', 'atr', 'volume_sma', 'supertrend', 'supertrend_dir', 'bb_upper', 'bb_mid', 'bb_lower', 'bb_pct_b', 'bb_width', 'adx', 'plus_di', 'minus_di', 'cci', 'mfi', 'orb_high', 'orb_low', 'highest', 'lowest', 'ema_touch']);
const MULT = new Set(['supertrend', 'supertrend_dir', 'bb_upper', 'bb_lower', 'bb_pct_b', 'bb_width', 'vwap_upper', 'vwap_lower']);
const DEFAULT_PERIOD = {supertrend: 10, supertrend_dir: 10, bb_upper: 20, bb_mid: 20, bb_lower: 20, bb_pct_b: 20, bb_width: 20, cci: 20, orb_high: 15, orb_low: 15, highest: 6, lowest: 6, ema_touch: 20};
const DEFAULT_MULT = {supertrend: 3, supertrend_dir: 3, vwap_upper: 1, vwap_lower: 1};
const MACDK = new Set(['macd', 'macd_signal', 'macd_hist']);
const OPS = [['crosses_above', 'crosses above'], ['crosses_below', 'crosses below'], ['>', 'is above (>)'], ['<', 'is below (<)']];
function operandHtml(o = {}) {
  const k = o.kind || 'price';
  return `<div class="opnd"><select class="k">${KINDS.map(([v, t]) => `<option value="${v}"${v === k ? ' selected' : ''}>${t}</option>`).join('')}</select>
    <input class="p" type="number" min="1" title="Period" value="${o.period ?? 14}">
    <input class="f" type="number" min="1" title="Fast" value="${o.fast ?? 12}"><input class="s" type="number" min="2" title="Slow" value="${o.slow ?? 26}"><input class="g" type="number" min="1" title="Signal" value="${o.signal ?? 9}">
    <input class="m" type="number" step="0.1" min="0.1" title="Multiplier (ATR × or standard deviations)" value="${o.mult ?? 2}">
    <input class="v" type="number" step="any" title="Value" value="${o.value ?? 0}"></div>`;
}
function syncOperand(el) {
  const k = el.querySelector('.k').value;
  el.querySelector('.p').hidden = !PERIOD.has(k);
  ['.f', '.s', '.g'].forEach(c => el.querySelector(c).hidden = !MACDK.has(k));
  el.querySelector('.v').hidden = k !== 'number';
  el.querySelector('.m').hidden = !MULT.has(k);
  el.querySelector('.p').title = k.startsWith('orb') ? 'Opening range minutes' : 'Period';
}
function addRule(rows, c = {left: {kind: 'ema', period: 9}, op: 'crosses_above', right: {kind: 'ema', period: 21}}) {
  const div = document.createElement('div'); div.className = 'rule';
  div.innerHTML = `${operandHtml(c.left)}<select class="op">${OPS.map(([v, t]) => `<option value="${v}"${v === c.op ? ' selected' : ''}>${t}</option>`).join('')}</select>${operandHtml(c.right)}<button type="button" class="x" title="Remove">✕</button>`;
  div.querySelectorAll('.opnd').forEach(o => { syncOperand(o); o.querySelector('.k').onchange = () => { const k = o.querySelector('.k').value;
    if (DEFAULT_PERIOD[k]) o.querySelector('.p').value = DEFAULT_PERIOD[k]; if (DEFAULT_MULT[k]) o.querySelector('.m').value = DEFAULT_MULT[k]; syncOperand(o); }; });
  div.querySelector('.x').onclick = () => div.remove();
  rows.append(div);
}
function readOperand(el) {
  const n = c => Number(el.querySelector(c).value);
  return {kind: el.querySelector('.k').value, period: n('.p') || 14, fast: n('.f') || 12, slow: n('.s') || 26, signal: n('.g') || 9, value: n('.v') || 0, mult: n('.m') || 2};
}
const readRules = rows => [...rows.querySelectorAll('.rule')].map(r => { const [a, b] = r.querySelectorAll('.opnd'); return {left: readOperand(a), op: r.querySelector('.op').value, right: readOperand(b)}; });
document.querySelectorAll('.add-rule').forEach(b => b.onclick = () => addRule(b.parentElement.querySelector('.rows')));
const PLAIN = {day_change: () => 'Change today %', week_change: () => '5-day change %', daily_atr: () => 'Daily ATR %', tod_rvol: () => 'Day volume vs usual', slot_volume: () => 'Candle volume vs usual',
  highest: o => `High of last ${o.period} candles`, lowest: o => `Low of last ${o.period} candles`, ema_touch: o => `Candles since touching EMA ${o.period}`};
function describeOperand(o) {
  if (PLAIN[o.kind]) return PLAIN[o.kind](o);
  const nice = KINDS.find(x => x[0] === o.kind)?.[1];
  if (MULT.has(o.kind)) return `${nice} ${PERIOD.has(o.kind) ? o.period + ',' : ''}${o.mult}`;
  if (!['number', 'price', 'sma', 'ema', 'rsi', 'roc', 'stoch_k', 'atr_pct', 'volume_sma', 'macd', 'macd_signal', 'macd_hist'].includes(o.kind)) return PERIOD.has(o.kind) ? `${nice} ${o.period}` : nice;
  return {number: String(o.value), price: 'Close', sma: `SMA ${o.period}`, ema: `EMA ${o.period}`, rsi: `RSI ${o.period}`, roc: `ROC ${o.period}`, stoch_k: `%K ${o.period}`,
    atr_pct: `ATR% ${o.period}`, volume_sma: `Vol SMA ${o.period}`, macd: 'MACD', macd_signal: 'MACD signal', macd_hist: 'MACD hist'}[o.kind] || o.kind;
}
const describeRule = c => `${describeOperand(c.left)} ${OPS.find(o => o[0] === c.op)[1]} ${describeOperand(c.right)}`;

// ------------------------------------------------------------ segmented controls
function seg(id, onChange) {
  const el = $(id);
  el.querySelectorAll('button').forEach(b => b.onclick = () => { setSeg(id, b.dataset.v); onChange?.(b.dataset.v); });
}
function setSeg(id, v) { $(id).querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.v === v)); $(id).dataset.value = v; }

// ------------------------------------------------------------ ALGO
function strategySummary(a) {
  const s = a.strategy;
  if (s.template === 'team') return `Team of ${s.members.length} strategies`;
  let t = s.template === 'macd_cross' ? `MACD ${s.macd_fast},${s.macd_slow},${s.macd_signal} crossover${s.macd_zero_filter ? ' + zero line' : ''}`
    : s.template === 'ma_cross' ? `${s.ma_type.toUpperCase()} ${s.fast}/${s.slow} crossover`
    : s.template === 'supertrend' ? `Supertrend ${s.st_period},${s.st_mult} flip` : s.template === 'vwap_orb' ? `ORB ${s.orb_minutes}m breakout + VWAP` : `Custom: ${s.long_entry.concat(s.short_entry).map(describeRule).join(', ') || 'no rules'}`;
  if (s.trend_filter) t += ` · above ${s.trend_type.toUpperCase()} ${s.trend_period}`;
  if (s.rsi_filter) t += ` · RSI filter`;
  if (s.adx_filter) t += ` · ADX ≥ ${s.adx_min}`;
  if (s.vwap_filter) t += ' · VWAP side';
  if (s.supertrend_filter) t += ' · Supertrend side';
  return t;
}
const levelText = l => `${l.value}${{percent: '%', points: ' pts', atr: ' × ATR', r: ' × risk'}[l.unit]}`;
function exitSummary(a) {
  const lv = (l, name) => l.enabled ? `${name} ${levelText(l)}` : null;
  const c = a.charges || DEFAULT_CHARGES;
  const ch = !c.enabled ? 'no charges' : c.brokerage === 'discount' && c.statutory ? '' : 'custom charges';
  if (a.strategy.template === 'team') return ['each strategy has its own stop and target', `square-off ${a.squareoff}`, ch].filter(Boolean).join(' · ');
  return [lv(a.take_profit, 'TP'), lv(a.stop_loss, 'SL'), lv(a.trailing_stop, 'TSL') && lv(a.trailing_stop, 'TSL') + armText(a), a.intraday && a.timeframe !== '1d' ? `square-off ${a.squareoff}` : 'delivery', ch].filter(Boolean).join(' · ');
}
// one strategy of a team in a line, and the table that shows how each of them works
const sideRules = a => (a.direction === 'short' ? a.strategy.short_entry : a.direction === 'long' ? a.strategy.long_entry : a.strategy.long_entry.concat(a.strategy.short_entry)).map(c => describeRule(c).replace(/ \([<>]\)/, ''));
const memberSummary = a => `${{long: 'Buys', short: 'Shorts', both: 'Buys and shorts'}[a.direction]} · ${a.strategy.template === 'custom' ? sideRules(a).join(', ') : strategySummary(a)}`;
const shortName = n => n.replace(/^Team: /, '');
function membersTable(rows) {
  const out = a => [a.stop_loss.enabled ? `Stop ${levelText(a.stop_loss)}` : 'No stop', a.take_profit.enabled ? `target ${levelText(a.take_profit)}` : '', a.trailing_stop.enabled ? `trailing stop ${levelText(a.trailing_stop)}${armText(a)}` : ''].filter(Boolean).join(', ');
  return `<div class="table-scroll"><table class="how"><thead><tr><th>Strategy</th><th>Side</th><th>Enters when all of these are true at a candle close</th><th>Entry hours</th><th>On the shortlist</th><th>Exit</th></tr></thead><tbody>${rows.map(a =>
    `<tr><td><b>${esc(shortName(a.name))}</b>${a.tested?.about ? `<div class="muted">${esc(a.tested.about)}</div>` : ''}</td><td>${{long: 'Buy', short: 'Short', both: 'Both'}[a.direction]}</td><td>${a.strategy.template === 'custom' ? sideRules(a).map(r => `<div>${esc(r)}</div>`).join('') : esc(strategySummary(a))}</td><td>${a.time_filter ? `${a.time_from}–${a.time_to}` : 'All day'}</td><td>${a.list_within ? `now or in the last ${a.list_within} min` : 'now'}</td><td>${esc(out(a))}</td></tr>`).join('')}</tbody></table></div>`;
}
// every setting a backtest ran with, so a report can be checked against the algo
function settingsUsed(a) {
  const shared = a.symbol_source === 'shortlist' || a.limits_scope === 'all', each = a.symbol_source === 'shortlist' ? '' : shared ? ' for all symbols together' : ' per symbol', cap = (v, unit) => !v ? 'off' : (unit === 'percent' ? `${v}% of capital = ₹${fmt(a.capital * v / 100, 0)}` : '₹' + fmt(v, 0)) + each;
  const lv = l => l.enabled ? levelText(l) : 'off';
  const intraday = a.intraday && a.timeframe !== '1d', daily = a.symbol_source === 'shortlist', team = a.strategy.template === 'team', own = new Set(['Exit on opposite signal', 'Direction', 'Entry time filter', 'Take profit', 'Stop loss', 'Trailing stop']);
  const rows = [
    ['Strategy', strategySummary(a)],
    ['Exit on opposite signal', a.strategy.exit_on_opposite ? 'yes' : 'no'],
    ...(a.strategy.template === 'custom' ? [['Long exit rules', a.strategy.long_exit.map(describeRule).join(' and ') || 'none'], ['Short exit rules', a.strategy.short_exit.map(describeRule).join(' and ') || 'none']] : []),
    ['Symbols', daily ? symbolsSummary(a) : a.symbol_source === 'screener' ? symbolsSummary(a) + (DASH_IDS.has(a.screener_id) ? ' (live list at run time)' : '') : `${a.symbols.length}: ${a.symbols.join(', ')}`],
    ['Timeframe', TF[a.timeframe]], ['Direction', {both: 'Long & short', long: 'Long only', short: 'Short only'}[a.direction] + (!intraday && a.direction !== 'long' ? ' (shorts skipped: not intraday)' : '')],
    ['Quantity', a.qty_mode === 'shares' ? `${a.quantity} shares per entry` : a.qty_mode === 'risk' ? `lose ${a.risk_pct}% of ₹${fmt(a.capital, 0)} if the stop is hit, up to ${a.leverage}x leverage` : `${a.allocation_pct}% of ₹${fmt(a.capital, 0)}${intraday ? ` × ${a.leverage}x leverage` : ''} per entry`],
    [shared ? 'Account capital' : 'Capital per symbol', '₹' + fmt(a.capital, 0)], ...(shared ? [['Positions open at once', a.max_open]] : []),
    ['Entry time filter', a.time_filter ? `${a.time_from}–${a.time_to} IST` : 'off'],
    ['Take profit', lv(a.take_profit)], ['Stop loss', lv(a.stop_loss)], ['Trailing stop', lv(a.trailing_stop) + (a.trailing_stop.enabled ? armText(a) : '')],
    ['Intraday square-off', intraday ? a.squareoff + ' IST (MIS)' : 'off (delivery)'],
    ['Max loss / day', cap(a.max_loss_day, a.max_loss_unit)], ['Max profit / day', cap(a.max_profit_day, a.max_profit_unit)],
    ['Max trades / day', a.max_trades_day ? a.max_trades_day + each : 'off'], ...(daily ? [['Trades per stock', 'one a day']] : [['Re-entry block', a.reentry_block ? a.reentry_block + ' candles' : 'off'],
    ['Pyramid', a.pyramid ? `${a.pyramid} extra entr${a.pyramid > 1 ? 'ies' : 'y'}` : 'single position']]),
    ['Slippage entry / exit', `${lv(a.entry_slippage)} / ${lv(a.exit_slippage)}`],
    ['Charges', chargesText(a.charges)]];
  return `<dl class="used">${rows.filter(([k]) => !team || !own.has(k)).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`;
}
function chargesText(c) {
  c = {...DEFAULT_CHARGES, ...(c || {})};
  if (!c.enabled) return 'off (frictionless)';
  const b = {discount: 'discount broker (₹20 or 0.03% intraday, ₹0 delivery)', flat: `flat ₹${c.brokerage_value} per order`, percent: `${c.brokerage_value}% per order`, zero: 'no brokerage'}[c.brokerage];
  return b + (c.statutory ? ' + STT, exchange, SEBI, GST, stamp, DP' : '; taxes off');
}
const PART_NAMES = {brokerage: 'Brokerage', stt: 'STT', exchange: 'NSE transaction', sebi: 'SEBI fee', gst: 'GST', stamp: 'Stamp duty', dp: 'DP (delivery sell)'};
function chargesBreakdown(r) {
  const b = r.charges_breakdown; if (!b) return '';
  const total = Object.values(b).reduce((x, y) => x + y, 0);
  return `<div class="card table-card"><div class="bar"><b>Charges paid</b><span class="muted small">${esc(r.charges_used || '')}</span></div>
    <table class="reasons"><thead><tr>${Object.keys(b).map(k => `<th>${PART_NAMES[k] || k}</th>`).join('')}<th>Total</th><th>Share of gross P&amp;L</th></tr></thead>
    <tbody><tr>${Object.values(b).map(v => `<td>${fmt(v)}</td>`).join('')}<td><b>${fmt(total)}</b></td><td>${r.overall.gross_pnl ? fmt(Math.abs(total / r.overall.gross_pnl) * 100, 1) + '%' : '—'}</td></tr></tbody></table></div>`;
}
const DASH_IDS = new Set(['dash-all', 'dash-scanner', 'dash-gainers', 'dash-session', 'dash-60d']);
// exit category badge + the exact setting / rule that closed the trade
function whyCell(t) {
  const slug = String(t.reason || '').replace(/[^a-z]+/gi, '-').toLowerCase();
  return `<td class="why"><span class="rz rz-${slug}">${esc(t.reason)}</span>${t.exit_detail ? `<div>${esc(t.exit_detail)}</div>` : ''}${t.entry_detail ? `<div class="muted">In: ${t.strategy ? `<b>${esc(shortName(t.strategy))}</b> · ` : ''}${esc(t.entry_detail)}</div>` : ''}</td>`;
}
function reasonBreakdown(trades) {
  const g = {};
  for (const t of trades) { const x = g[t.reason] ??= {n: 0, wins: 0, net: 0}; x.n++; x.net += t.net; if (t.net > 0) x.wins++; }
  const rows = Object.entries(g).sort((a, b) => b[1].n - a[1].n);
  if (!rows.length) return '';
  return `<table class="reasons"><thead><tr><th>Exit reason</th><th>Trades</th><th>Share</th><th>Win rate</th><th>Net P&amp;L</th><th>Avg / trade</th></tr></thead><tbody>${rows.map(([k, x]) =>
    `<tr><td><span class="rz rz-${k.replace(/[^a-z]+/gi, '-').toLowerCase()}">${esc(k)}</span></td><td>${x.n}</td><td>${fmt(x.n / trades.length * 100, 1)}%</td><td>${fmt(x.wins / x.n * 100, 1)}%</td><td class="${cls(x.net)}">${money(x.net)}</td><td class="${cls(x.net)}">${money(x.net / x.n)}</td></tr>`).join('')}</tbody></table>`;
}
function symbolsSummary(a) {
  if (a.symbol_source === 'shortlist') return `Each day's momentum shortlist${a.list_within ? ` (now or in the last ${a.list_within} min)` : ''}`;
  if (a.symbol_source === 'screener') return 'Screener: ' + (SCREENERS.find(s => s.id === a.screener_id)?.name || 'missing');
  return a.symbols.length > 4 ? `${a.symbols.slice(0, 4).join(', ')} +${a.symbols.length - 4}` : a.symbols.join(', ');
}
const signed = v => `<b class="${cls(v)}">${v > 0 ? '+' : ''}${fmt(v)}%</b>`;
function testedHtml(t) {
  const row = x => `<tr><td>${esc(x.period)}</td><td class="muted">${esc(x.role)}</td><td>${signed(x.avg)} a day</td><td class="muted">${x.trades} trades, ${x.green} of ${x.days} days in profit</td></tr>`;
  const rows = t.rows || (t.month ? [t.month, t.unseen] : []);
  return `<div class="tested"><p>${esc(t.about)}${t.part_of ? ` <span class="muted">Part of “${esc(t.part_of)}”, where its results are shown.</span>` : ''}</p>${rows.length ? `<table><thead><tr><th colspan="4">Backtest on ${TF_ADJ[t.timeframe]} candles, after charges and slippage</th></tr></thead><tbody>${rows.map(row).join('')}</tbody></table>` : ''}${t.verdict ? `<span class="verdict ${rows.at(-1).avg > 0 ? '' : 'down'}">${esc(t.verdict)}</span>` : ''}</div>`;
}
function renderAlgos() {
  $('algo-list').innerHTML = ALGOS.length ? '' : '<p class="muted">No algos yet. Create one with ＋ New Algo.</p>';
  let inTeam = [];
  for (const a of ALGOS) {
    const team = a.strategy.template === 'team' ? a.strategy.members.map(id => ALGOS.find(x => x.id === id)).filter(Boolean) : null;
    if (team) inTeam = a.strategy.members; else if (!inTeam.includes(a.id)) inTeam = [];
    const card = document.createElement('div'); card.className = 'algo-card' + (!team && inTeam.length ? ' member' : '');       // a team's own strategies sit indented below it
    card.innerHTML = `<button class="play" title="Backtest this algo">▶</button>
      <div><h3>${esc(a.name)}</h3><div class="meta"><span class="pill">${TF[a.timeframe]}</span>${a.tested ? '' : `<span>${esc(strategySummary(a))}</span>`}</div>
      <div class="meta"><span>${esc(symbolsSummary(a))}</span><span>${esc(a.direction === 'both' ? 'Long & short' : a.direction === 'long' ? 'Long only' : 'Short only')}</span><span>${esc(exitSummary(a))}</span><span>Last updated: ${new Date(a.updated).toLocaleString('en-IN', {day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit'})}</span></div>${a.tested ? testedHtml(a.tested) : ''}${team ? `<details class="how-box"><summary>How each strategy works</summary>${membersTable(team)}</details>` : ''}</div>
      <div class="menu"><button class="icon-btn" title="More">⋮</button><div class="menu-list" hidden>
        <button data-act="edit">Edit</button>${window.practice ? '' : '<button data-act="chart">Show on chart</button>'}<button data-act="dup">Duplicate</button><button data-act="del">Delete</button></div></div>`;
    card.querySelector('.play').onclick = () => { showTab('backtest'); showSetup(); $('b-algo').value = a.id; algoPicked(); };
    const list = card.querySelector('.menu-list');
    card.querySelector('.menu .icon-btn').onclick = e => { e.stopPropagation(); document.querySelectorAll('.menu-list').forEach(m => m !== list && (m.hidden = true)); list.hidden = !list.hidden; };
    list.onclick = async e => {
      const act = e.target.dataset.act; list.hidden = true;
      if (act === 'edit') openAlgo(a);
      if (act === 'dup') { const copy = structuredClone(a); delete copy.id; copy.name = (a.name + ' copy').slice(0, 50); await api('/algos', {method: 'POST', body: copy}); await loadAlgos(); toast('Duplicated'); }
      if (act === 'del' && confirm(`Delete algo "${a.name}"?`)) { await api('/algos/' + a.id, {method: 'DELETE'}); await loadAlgos(); toast('Deleted'); }
      if (act === 'chart') { $('c-algo').value = a.id; $('c-tf').value = a.timeframe; $('c-symbol').value = (a.symbol_source === 'shortlist' ? DASH['dash-scanner']?.[0]?.symbol : a.symbols[0]) || 'RELIANCE'; showTab('chart'); loadChart(); }
    };
    $('algo-list').append(card);
  }
  const opts = ALGOS.map(a => `<option value="${a.id}">${esc(a.name)} · ${TF[a.timeframe]}</option>`).join('');
  const kept = id => ALGOS.some(a => a.id === $(id).value) ? $(id).value : '', keepB = kept('b-algo'), keepC = kept('c-algo');       // a deleted algo is not kept
  $('b-algo').innerHTML = opts || '<option value="">Create an algo first</option>'; if (keepB) $('b-algo').value = keepB;
  $('c-algo').innerHTML = '<option value="">None</option>' + opts; $('c-algo').value = keepC;
  algoPicked();
}
document.addEventListener('click', () => document.querySelectorAll('.menu-list').forEach(m => m.hidden = true));
async function loadAlgos() { ALGOS = await api('/algos'); renderAlgos(); }

let chips = [];
function renderChips() {
  $('a-chips').innerHTML = chips.map(s => `<span class="chip">${esc(s)}<button type="button" data-s="${esc(s)}" title="Remove">✕</button></span>`).join('') || '<span class="muted small">No symbols yet</span>';
  $('a-chips').querySelectorAll('button').forEach(b => b.onclick = () => { chips = chips.filter(x => x !== b.dataset.s); renderChips(); });
  syncLimits();
}
const MAX_ALGO_SYMBOLS = 200;
function addSymbols(list) {
  const known = ALL_NSE.length ? new Set(ALL_NSE.map(r => r.symbol)) : null, unknown = [];
  let capped = false;
  for (const raw of list) {
    const s = String(raw).trim().toUpperCase().replace(/\.NS$/, '');
    if (!/^[A-Z0-9&-]{1,30}$/.test(s) || chips.includes(s)) continue;
    if (known && !known.has(s)) { unknown.push(s); continue; }
    if (chips.length >= MAX_ALGO_SYMBOLS) { capped = true; break; }
    chips.push(s);
  }
  renderChips();
  const note = [unknown.length ? `Not an NSE symbol: ${unknown.slice(0, 6).join(', ')}${unknown.length > 6 ? '…' : ''}` : '', capped ? `Stopped at ${MAX_ALGO_SYMBOLS} symbols (the per-algo limit).` : ''].filter(Boolean).join(' ');
  $('a-msg').textContent = note; $('a-msg').classList.toggle('err', !!note);
}
function addChip() {
  // entries are separated by commas (or spaces between plain symbols); each is a symbol or part of a company name
  const text = $('a-sym-in').value.trim(), known = new Set(ALL_NSE.map(r => r.symbol)), list = [];
  for (const part of text.split(',').map(x => x.trim()).filter(Boolean)) {
    const words = part.split(/\s+/).map(w => w.toUpperCase().replace(/\.NS$/, ''));
    if (!ALL_NSE.length || words.every(w => known.has(w))) { list.push(...words); continue; }
    const q = part.toUpperCase(), hit = ALL_NSE.find(r => r.symbol === q) || ALL_NSE.find(r => r.name.toUpperCase().startsWith(q)) || ALL_NSE.find(r => r.name.toUpperCase().includes(q));
    list.push(hit ? hit.symbol : part);
  }
  addSymbols(list); $('a-sym-in').value = '';
}
function importOptions() {
  const live = SCREENERS.filter(x => x.live), mine = SCREENERS.filter(x => !x.live);
  const opt = x => `<option value="${x.id}">${esc(x.name)} (${x.symbols.length})</option>`;
  return (live.length ? `<optgroup label="Live from the trading dashboard">${live.map(opt).join('')}</optgroup>` : '')
    + (mine.length ? `<optgroup label="My screeners">${mine.map(opt).join('')}</optgroup>` : '');
}
$('a-import-add').onclick = () => { const s = SCREENERS.find(x => x.id === $('a-import').value); if (s) addSymbols(s.symbols); };
$('a-sym-clear').onclick = () => { chips = []; renderChips(); };
$('a-sym-add').onclick = addChip;
$('a-sym-in').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); addChip(); } };
function syncTemplate() {
  const v = $('a-template').dataset.value;
  document.querySelectorAll('#algo-form [data-for]').forEach(d => d.hidden = d.dataset.for !== v);
  document.querySelectorAll('#algo-form [data-noteam]').forEach(d => d.hidden = v === 'team');
  if (v === 'team' && $('a-source').dataset.value !== 'shortlist') setSeg('a-source', 'shortlist');
  syncSource();
}
seg('a-template', syncTemplate);
let members = [];                               // ids of the algos in the team being edited, in order
function renderMembers() {
  const tf = $('a-tf').value, rows = ALGOS.filter(x => x.symbol_source === 'shortlist' && x.strategy.template !== 'team' && x.id !== $('a-id').value);
  const order = x => { const i = members.indexOf(x.id); return i < 0 ? 99 : i; };
  $('a-members').innerHTML = rows.slice().sort((x, y) => order(x) - order(y)).map(x => `<label class="chk"><input type="checkbox" value="${x.id}"${members.includes(x.id) ? ' checked' : ''}${x.timeframe === tf ? '' : ' disabled'}> <span><b>${esc(x.name)}</b> <span class="muted">${x.timeframe === tf ? esc(memberSummary(x)) : `uses ${TF_ADJ[x.timeframe]} candles; this team uses ${TF_ADJ[tf]}`}</span></span></label>`).join('')
    || '<span class="muted">No single algos on the momentum shortlist yet. Create those first.</span>';
  $('a-members').querySelectorAll('input').forEach(c => c.onchange = () => { members = members.filter(id => id !== c.value); if (c.checked) members.push(c.value); });
}
function syncSource() {
  const src = $('a-source').dataset.value, daily = src === 'shortlist', mode = $('a-qmode').value, team = $('a-template').dataset.value === 'team';
  document.querySelectorAll('#algo-form [data-src]').forEach(d => d.hidden = d.dataset.src !== src);
  document.querySelectorAll('#algo-form [data-notsrc]').forEach(d => d.hidden = d.dataset.notsrc === src);
  document.querySelectorAll('[data-q]').forEach(d => d.hidden = !d.dataset.q.split(' ').includes(mode) && !(daily && d.contains($('a-cap'))));
  $('a-cap-label').textContent = daily ? 'Account capital (₹)' : 'Capital per symbol (₹)';
  $('a-size-note').textContent = {capital: 'Quantity = capital × allocation × leverage ÷ price, in whole shares.', shares: 'Every entry buys or sells this many shares.',
    risk: `Quantity = risk in rupees ÷ distance to the stop, so every trade loses about the same when stopped out. Leverage only caps the size. ${team ? 'Every strategy in the team needs a stop loss.' : 'Needs a stop loss.'}`}[mode]
    + (daily ? ' All stocks share one account; each position can use an equal part of its buying power.' : '');
  $('a-tf').onchange(); syncLimits();
}
seg('a-source', syncSource);
$('a-qmode').onchange = syncSource;
$('a-tfilter').onchange = () => $('a-tfilter-box').hidden = !$('a-tfilter').checked;
$('a-tf').onchange = () => {
  const tf = $('a-tf').value; if ($('a-template').dataset.value === 'team') renderMembers();
  if ($('a-source').dataset.value === 'shortlist') { $('a-tf-note').textContent = SHORTLIST_TF.has(tf) ? 'Signals are read when these candles close. Fills, stops and targets are followed on 1-minute candles.' : 'The shortlist needs 3, 5 or 15-minute candles.'; return; }
  $('a-tf-note').textContent = SECONDS.has(tf) ? `Second candles come from the free live recorder (prices read every ${REC?.poll_seconds ?? 4} s while NSE is open). History starts the day recording began${REC?.days_recorded ? ` — ${REC.days_recorded} day(s) recorded so far` : ''}; highs/lows between readings can be missed. Add this algo's symbols manually so they get recorded.` : HISTORY[tf] ? `Free data keeps ${TF[tf]} candles for the last ${HISTORY[tf]} days, so backtests on this timeframe cover at most that.` : 'Daily candles have many years of free history. Intraday square-off does not apply; trades are delivery (long only).';
};
document.querySelectorAll('.lv').forEach(lv => { const c = lv.querySelector('input[type=checkbox]'); if (c) { c.onchange = () => { lv.classList.toggle('off', !c.checked); syncArm(); }; } });
// the trailing stop's own start: greyed out while the trailing stop is off
function syncArm() {
  const row = k => document.querySelector(`.lv[data-lv="${k}"]`), on = k => row(k).querySelector('input[type=checkbox]').checked, arm = row('trail_arm'), trail = on('trailing_stop');
  arm.querySelectorAll('input, select').forEach(x => x.disabled = !trail); arm.classList.toggle('off', !trail || !on('trail_arm')); const note = $('a-arm-note'); note.hidden = !trail || !on('trail_arm'); if (note.hidden) return;
  const a = getLevel('trail_arm'), t = getLevel('trailing_stop'), stop = on('stop_loss');
  note.textContent = `The trailing stop starts only after a trade has moved ${levelText(a)} in profit. ${stop ? 'Until then only your stop loss protects it.' : 'Until then nothing protects it, because Stop Loss is off.'}`
    + (a.unit === t.unit && a.value < t.value ? ` It trails ${levelText(t)} behind the best price, so it starts below your entry. Make it smaller than ${levelText(a)} to lock in a profit.` : '');
}
document.querySelectorAll('.lv[data-lv=trail_arm], .lv[data-lv=trailing_stop], .lv[data-lv=stop_loss]').forEach(x => x.addEventListener('input', syncArm));
document.querySelectorAll('[data-opt]').forEach(c => { c.onchange = () => { $(c.dataset.opt).disabled = !c.checked; syncLimits(); }; });
// daily limits: ₹ or % of the capital, and a line that says in rupees what they mean for the chosen symbols
const LIMITS = ['a-maxloss', 'a-maxprofit'], limitOn = id => !$(id).disabled, inr0 = n => '₹' + fmt(n, n % 1 ? 2 : 0);
function syncLimits() {
  const src = $('a-source').dataset.value, list = src === 'shortlist', all = list || $('a-scope').value === 'all', cap = Number($('a-cap').value) || 0, n = src === 'manual' ? chips.length : SCREENERS.find(x => x.id === $('a-screener').value)?.symbols.length || 0;
  for (const id of LIMITS) $(id + '-unit').disabled = !limitOn(id);
  const pct = LIMITS.some(id => limitOn(id) && $(id + '-unit').value === 'percent'), box = $('a-cap').closest('[data-q]');
  box.hidden = !all && !pct && !box.dataset.q.split(' ').includes($('a-qmode').value);        // a percentage needs the capital it is taken from
  $('a-cap-label').textContent = all ? 'Account capital (₹)' : 'Capital per symbol (₹)'; $('a-maxopen-box').hidden = !all;
  const rupees = id => { const v = Number($(id).value) || 0; return $(id + '-unit').value === 'percent' ? `${v}% of ${inr0(cap)} = ${inr0(cap * v / 100)}` : inr0(v); }, parts = [], many = !all && n > 1;
  if (limitOn('a-maxtrades')) { const t = Number($('a-maxtrades').value) || 0; parts.push(all ? `At most ${t} trades a day in total.` : `At most ${t} trades a day in each symbol${many ? `, so up to ${t * n} a day across your ${n} symbols` : ''}.`); }
  if (limitOn('a-maxloss')) parts.push(list ? `After losing ${rupees('a-maxloss')} in a day, no new trades open.` : all ? `When all symbols together lose ${rupees('a-maxloss')} in a day, everything is closed and trading stops until the next day.` : `A symbol that loses ${rupees('a-maxloss')} in a day is closed and stops until the next day${many ? '; the others carry on' : ''}.`);
  if (limitOn('a-maxprofit')) parts.push(list ? `After making ${rupees('a-maxprofit')} in a day, no new trades open.` : all ? `When all symbols together make ${rupees('a-maxprofit')} in a day, everything is closed and trading stops until the next day.` : `A symbol that makes ${rupees('a-maxprofit')} in a day is closed and stops until the next day.`);
  if (all && !list) {
    const slots = Number($('a-maxopen').value) || 1, share = Number($('a-alloc').value) || 0, fit = Math.floor(100 / share);
    parts.unshift(`All symbols share one account of ${inr0(cap)}, with at most ${slots} position${slots === 1 ? '' : 's'} open at once.`);
    if ($('a-qmode').value === 'capital' && share > 0 && fit < slots) parts.push(`Allocation per entry is ${share}%, so the money is used up after ${fit} open position${fit === 1 ? '' : 's'}. Set it to ${Math.floor(100 / slots)}% to hold ${slots}.`);
  }
  $('a-limits').textContent = (all ? '' : 'These limits work for each symbol separately, not for all symbols together. ') + parts.join(' ');
}
for (const id of LIMITS) $(id + '-unit').onchange = e => {                      // the same amount, written the other way
  const cap = Number($('a-cap').value), v = Number($(id).value); if (cap > 0 && v > 0) $(id).value = Number((e.target.value === 'percent' ? v / cap * 100 : cap * v / 100).toFixed(2)) || 0.01; syncLimits(); };
['a-maxloss', 'a-maxprofit', 'a-maxtrades', 'a-cap', 'a-maxopen', 'a-alloc', 'a-scope'].forEach(id => $(id).addEventListener('input', syncLimits)); $('a-screener').addEventListener('change', syncLimits);
function setLevel(name, l) {
  const lv = document.querySelector(`.lv[data-lv="${name}"]`); const c = lv.querySelector('input[type=checkbox]');
  if (c) { c.checked = !!l.enabled; lv.classList.toggle('off', !l.enabled); }
  lv.querySelector('select').value = l.unit; lv.querySelector('input[type=number]').value = l.value;
}
function getLevel(name) {
  const lv = document.querySelector(`.lv[data-lv="${name}"]`); const c = lv.querySelector('input[type=checkbox]');
  return {enabled: c ? c.checked : true, unit: lv.querySelector('select').value, value: Number(lv.querySelector('input[type=number]').value) || 0.0001};
}
function setOpt(id, v, dflt) { const c = document.querySelector(`[data-opt="${id}"]`); c.checked = v != null; $(id).disabled = v == null; $(id).value = v ?? dflt; }
const DEFAULT_ALGO = {name: '', timeframe: '5m', direction: 'both', qty_mode: 'capital', quantity: 1, capital: 100000, allocation_pct: 100, leverage: 5, risk_pct: 1, max_open: 3, list_within: 0,
  symbol_source: 'manual', screener_id: null, symbols: ['RELIANCE'], time_filter: false, time_from: '09:30', time_to: '14:45',
  take_profit: {enabled: true, unit: 'percent', value: 1}, stop_loss: {enabled: true, unit: 'percent', value: 0.5}, trailing_stop: {enabled: false, unit: 'percent', value: 0.5}, trail_arm: {enabled: false, unit: 'percent', value: 0.4},
  intraday: true, squareoff: '15:15', max_loss_day: null, max_profit_day: null, max_loss_unit: 'rupees', max_profit_unit: 'rupees', limits_scope: 'symbol', max_trades_day: null, reentry_block: null, pyramid: 0,
  entry_slippage: {enabled: true, unit: 'points', value: 0.05}, exit_slippage: {enabled: true, unit: 'points', value: 0.05}, charges: DEFAULT_CHARGES,
  strategy: {template: 'macd_cross', ma_type: 'ema', fast: 9, slow: 21, macd_fast: 12, macd_slow: 26, macd_signal: 9, macd_zero_filter: false,
    trend_filter: false, trend_type: 'sma', trend_period: 200, rsi_filter: false, rsi_period: 14, rsi_long_max: 70, rsi_short_min: 30,
    long_entry: [], short_entry: [], long_exit: [], short_exit: [], exit_on_opposite: true,
    members: [], st_period: 10, st_mult: 3, orb_minutes: 15, adx_filter: false, adx_period: 14, adx_min: 20, vwap_filter: false, supertrend_filter: false}};
function openAlgo(a) {
  a = structuredClone({...DEFAULT_ALGO, ...a, strategy: {...DEFAULT_ALGO.strategy, ...(a?.strategy || {})}});
  $('algo-list-view').hidden = true; $('algo-form').hidden = false; $('a-msg').textContent = '';
  $('algo-form-title').textContent = a.id ? `Edit Algo · ${a.name}` : 'Create New Algo';
  $('a-id').value = a.id || ''; $('a-name').value = a.name;
  const s = a.strategy; members = [...s.members];
  setSeg('a-template', s.template);
  $('a-ma-type').value = s.ma_type; $('a-fast').value = s.fast; $('a-slow').value = s.slow;
  $('a-mf').value = s.macd_fast; $('a-ms').value = s.macd_slow; $('a-msig').value = s.macd_signal; $('a-mzero').checked = s.macd_zero_filter;
  $('a-trend').checked = s.trend_filter; $('a-trend-type').value = s.trend_type; $('a-trend-n').value = s.trend_period;
  $('a-st-n').value = s.st_period; $('a-st-m').value = s.st_mult; $('a-orb').value = s.orb_minutes;
  $('a-adx').checked = s.adx_filter; $('a-adx-n').value = s.adx_period; $('a-adx-min').value = s.adx_min; $('a-vwapf').checked = s.vwap_filter; $('a-stf').checked = s.supertrend_filter;
  $('a-rsi').checked = s.rsi_filter; $('a-rsi-n').value = s.rsi_period; $('a-rsi-max').value = s.rsi_long_max; $('a-opp').checked = s.exit_on_opposite;
  document.querySelectorAll('#algo-form .rules').forEach(r => { const rows = r.querySelector('.rows'); rows.innerHTML = ''; (s[r.dataset.block] || []).forEach(c => addRule(rows, c)); });
  if (!s.long_entry.length && !s.short_entry.length) {
    addRule(document.querySelector('[data-block=long_entry] .rows'), {left: {kind: 'ema', period: 9}, op: 'crosses_above', right: {kind: 'ema', period: 21}});
    addRule(document.querySelector('[data-block=short_entry] .rows'), {left: {kind: 'ema', period: 9}, op: 'crosses_below', right: {kind: 'ema', period: 21}});
  }
  setSeg('a-source', a.symbol_source); $('a-within').value = String(a.list_within); $('a-maxopen').value = a.max_open; $('a-risk').value = a.risk_pct;
  if ($('a-within').value !== String(a.list_within)) { $('a-within').add(new Option(`now or in the last ${a.list_within} minutes`, a.list_within)); $('a-within').value = String(a.list_within); }
  { const opt = x => `<option value="${x.id}">${esc(x.name)} (${x.live ? 'live · ' + x.symbols.length + ' now' : x.symbols.length + ' symbols'}${x.conditions.length ? ', filtered' : ''})</option>`;
    $('a-screener').innerHTML = `<optgroup label="Live from the trading dashboard — re-read on every run">${SCREENERS.filter(x => x.live).map(opt).join('')}</optgroup>`
      + `<optgroup label="My screeners">${SCREENERS.filter(x => !x.live).map(opt).join('')}</optgroup>`; }
  $('a-import').innerHTML = importOptions();
  if (a.screener_id) $('a-screener').value = a.screener_id;
  chips = [...a.symbols]; renderChips();
  $('a-tf').value = a.timeframe;
  $('a-dir').value = a.direction; $('a-qmode').value = a.qty_mode; syncTemplate();
  $('a-qty').value = a.quantity; $('a-cap').value = a.capital; $('a-alloc').value = a.allocation_pct; $('a-lev').value = String(a.leverage);
  $('a-tfilter').checked = a.time_filter; $('a-tfilter').onchange(); $('a-from').value = a.time_from; $('a-to').value = a.time_to;
  ['take_profit', 'stop_loss', 'trailing_stop', 'trail_arm', 'entry_slippage', 'exit_slippage'].forEach(k => setLevel(k, a[k])); syncArm();
  $('a-intraday').checked = a.intraday; $('a-sq').value = a.squareoff;
  $('a-maxloss-unit').value = a.max_loss_unit; $('a-maxprofit-unit').value = a.max_profit_unit;
  setOpt('a-maxloss', a.max_loss_day, 2000); setOpt('a-maxprofit', a.max_profit_day, 3000); setOpt('a-maxtrades', a.max_trades_day, 4); setOpt('a-reentry', a.reentry_block, 3);
  $('a-pyr').value = String(a.pyramid); $('a-scope').value = a.limits_scope; syncLimits();
  chargesForm($('a-charges'), a.charges);
  showTab('algo'); $('a-name').focus();
}
function readAlgo() {
  const num = id => Number($(id).value);
  const opt = id => document.querySelector(`[data-opt="${id}"]`).checked ? num(id) : null;
  const team = $('a-template').dataset.value === 'team';
  const rules = b => team ? [] : readRules(document.querySelector(`#algo-form [data-block=${b}] .rows`));
  return {id: $('a-id').value || null, name: $('a-name').value.trim(),
    strategy: {template: $('a-template').dataset.value, members: team ? members : [], ma_type: $('a-ma-type').value, fast: num('a-fast'), slow: num('a-slow'),
      macd_fast: num('a-mf'), macd_slow: num('a-ms'), macd_signal: num('a-msig'), macd_zero_filter: $('a-mzero').checked,
      trend_filter: $('a-trend').checked, trend_type: $('a-trend-type').value, trend_period: num('a-trend-n'),
      rsi_filter: $('a-rsi').checked, rsi_period: num('a-rsi-n'), rsi_long_max: num('a-rsi-max'), rsi_short_min: 100 - num('a-rsi-max'),
      st_period: num('a-st-n'), st_mult: num('a-st-m'), orb_minutes: num('a-orb'), adx_filter: $('a-adx').checked, adx_period: num('a-adx-n'),
      adx_min: num('a-adx-min'), vwap_filter: $('a-vwapf').checked, supertrend_filter: $('a-stf').checked,
      long_entry: rules('long_entry'), short_entry: rules('short_entry'), long_exit: rules('long_exit'), short_exit: rules('short_exit'), exit_on_opposite: $('a-opp').checked},
    symbol_source: $('a-source').dataset.value, screener_id: $('a-screener').value || null, symbols: chips.length ? chips : ['RELIANCE'],
    timeframe: $('a-tf').value, direction: team ? 'both' : $('a-dir').value, qty_mode: $('a-qmode').value, quantity: num('a-qty'), capital: num('a-cap'),
    risk_pct: num('a-risk'), max_open: num('a-maxopen'), list_within: num('a-within'), allocation_pct: num('a-alloc'), leverage: num('a-lev'), time_filter: $('a-tfilter').checked, time_from: $('a-from').value, time_to: $('a-to').value,
    take_profit: getLevel('take_profit'), stop_loss: getLevel('stop_loss'), trailing_stop: getLevel('trailing_stop'), trail_arm: getLevel('trail_arm'),
    intraday: $('a-intraday').checked, squareoff: $('a-sq').value, max_loss_day: opt('a-maxloss'), max_profit_day: opt('a-maxprofit'), max_loss_unit: $('a-maxloss-unit').value, max_profit_unit: $('a-maxprofit-unit').value, limits_scope: $('a-scope').value,
    max_trades_day: opt('a-maxtrades'), reentry_block: opt('a-reentry'), pyramid: num('a-pyr'),
    entry_slippage: getLevel('entry_slippage'), exit_slippage: getLevel('exit_slippage'), charges: readCharges($('a-charges'))};
}
function validateAlgo(a) {
  if (a.name.length < 3) return 'Name must be 3-50 characters long';
  const s = a.strategy;
  if (s.template === 'ma_cross' && s.fast >= s.slow) return 'Fast period must be smaller than the slow period';
  if (s.template === 'macd_cross' && s.macd_fast >= s.macd_slow) return 'MACD fast EMA must be smaller than the slow EMA';
  if (s.template === 'custom' && !s.long_entry.length && !s.short_entry.length) return 'Add at least one entry condition';
  if (s.template === 'custom' && a.direction === 'long' && !s.long_entry.length) return 'Direction is Long only but there is no long entry condition';
  if (s.template === 'custom' && a.direction === 'short' && !s.short_entry.length) return 'Direction is Short only but there is no short entry condition';
  if (s.template === 'team' && a.symbol_source !== 'shortlist') return 'A team trades the momentum shortlist. Choose it as the symbols.';
  if (s.template === 'team' && s.members.length < 2) return 'Choose at least two strategies for the team';
  if (a.symbol_source === 'screener' && !a.screener_id) return 'Choose a screener';
  if (a.symbol_source === 'shortlist' && !SHORTLIST_TF.has(a.timeframe)) return 'The momentum shortlist needs 3, 5 or 15-minute candles';
  if (s.template === 'team') return null;                 // stops, targets and hours belong to its strategies
  if (a.qty_mode === 'risk' && !a.stop_loss.enabled) return 'Risk % per trade needs a stop loss';
  if (a.take_profit.enabled && a.take_profit.unit === 'r' && !a.stop_loss.enabled) return 'A target in × risk needs a stop loss';
  if (a.time_filter && a.time_from >= a.time_to) return 'Entry time filter: From must be before To';
  return null;
}
async function saveAlgo(thenTest) {
  const a = readAlgo(); const err = validateAlgo(a);
  const msg = $('a-msg'); msg.className = 'msg' + (err ? ' err' : '');
  if (err) { msg.textContent = err; return; }
  try {
    const saved = await api('/algos', {method: 'POST', body: a});
    await loadAlgos(); toast('Algo saved');
    $('algo-form').hidden = true; $('algo-list-view').hidden = false;
    if (thenTest) { showTab('backtest'); showSetup(); $('b-algo').value = saved.id; algoPicked(); }
  } catch (e) { msg.className = 'msg err'; msg.textContent = e.message; }
}
$('algo-form').onsubmit = e => { e.preventDefault(); saveAlgo(false); };
$('a-test').onclick = () => saveAlgo(true);
$('algo-new').onclick = () => openAlgo({});
$('algo-back').onclick = () => { $('algo-form').hidden = true; $('algo-list-view').hidden = false; };

// ------------------------------------------------------------ SCREENER
function renderScreenerPick() {
  const keep = $('s-pick').value;
  $('s-pick').innerHTML = SCREENERS.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join('');
  if (keep && SCREENERS.some(s => s.id === keep)) $('s-pick').value = keep;
  if (!WATCH_DEFAULTED && SCREENERS.some(s => s.id === 'dash-scanner') && (DASH['dash-scanner'] || []).length) { $('s-pick').value = 'dash-scanner'; WATCH_DEFAULTED = true; }
  const count = x => x.live ? (DASH[x.id] || []).length : x.symbols.length, title = x => x.name.replace('Dashboard: ', '').replace(/^all/, 'All');
  $('watch-pick').innerHTML = `<b>${esc(WATCH_ALL ? 'All NSE stocks' : title(currentScreener() || {name: 'Watchlist'}))}</b>${icon('down')}`;
  const use = id => { WATCH_DEFAULTED = true; WATCH_ALL = id === 'all-nse'; if (!WATCH_ALL) $('s-pick').value = id; $('watch-search').value = ''; renderScreenerPick(); renderWatch(); };
  const row = x => ({ label: title(x), hint: String(count(x)), active: !WATCH_ALL && currentScreener()?.id === x.id, run: () => use(x.id) });
  $('watch-pick').onclick = () => menu($('watch-pick'), [{ head: 'Live lists' }, ...SCREENERS.filter(x => x.live && !x.other).map(row), ...(window.practice ? [] : [{ head: 'My screeners' }, ...SCREENERS.filter(x => !x.live).map(row)]), '-', { label: 'All NSE stocks', hint: ALL_NSE.length.toLocaleString('en-IN'), active: WATCH_ALL, run: () => use('all-nse') }, ...(window.practice ? [] : [{ label: 'New screener…', icon: 'plus', run: () => { showTab('screener'); openScreener(null); } }])]);
}
async function loadScreeners() { SCREENERS = await api('/screeners'); renderScreenerPick(); renderWatch(); }
async function loadRecorder() {
  try {
    REC = await api('/recorder'); const el = $('rec');
    el.classList.toggle('on', REC.market_open && !!REC.last_poll);
    el.textContent = REC.market_open ? `Recording ${REC.symbols.length}` : 'Market closed';
    el.title = REC.market_open ? `Recording 15, 30 and 45-second candles for ${REC.symbols.length} symbols. ${REC.samples_today.toLocaleString('en-IN')} readings today.` : `The recorder for 15, 30 and 45-second candles starts when the market opens. ${REC.days_recorded} day(s) saved so far.`;
  } catch (e) { $('rec').textContent = ''; }
}
async function loadDashboard() {
  try { const d = await api('/dashboard-lists'); DASH = d.lists; renderGainers(); SCREENERS = await api('/screeners'); renderScreenerPick(); renderWatch(); } catch (e) { /* dashboard lists are optional */ }
}
const currentScreener = () => SCREENERS.find(s => s.id === $('s-pick').value);
function openScreener(s) {
  s = s || {name: '', symbols: META.universe, timeframe: '1d', conditions: []};
  $('s-form').hidden = false; $('s-id').value = s.id || ''; $('s-name').value = s.name; $('s-tf').value = s.timeframe; $('s-syms').value = s.symbols.join(', ');
  const rows = document.querySelector('[data-block=screen] .rows'); rows.innerHTML = '';
  (s.conditions.length ? s.conditions : [{left: {kind: 'price'}, op: '>', right: {kind: 'ema', period: 20}}]).forEach(c => addRule(rows, c));
  $('s-del').hidden = !s.id;
}
$('s-new').onclick = () => openScreener(null);
$('s-edit').onclick = () => { const s = currentScreener(); if (s?.live) { openScreener({...s, id: null, name: s.name.replace('Dashboard: ', '') + ' copy'}); toast('Dashboard lists update themselves; this saves your own copy'); } else openScreener(s); };
$('s-cancel').onclick = () => $('s-form').hidden = true;
$('s-pick').onchange = () => { WATCH_ALL = false; $('s-form').hidden = true; renderScreenerPick(); renderWatch(); runScreen(); };
$('s-del').onclick = async () => { if (!confirm('Delete this screener?')) return; await api('/screeners/' + $('s-id').value, {method: 'DELETE'}); $('s-form').hidden = true; await loadScreeners(); };
$('s-form').onsubmit = async e => {
  e.preventDefault();
  const body = {id: $('s-id').value || null, name: $('s-name').value.trim(), timeframe: $('s-tf').value,
    symbols: [...new Set($('s-syms').value.toUpperCase().split(/[\s,]+/).map(x => x.replace(/\.NS$/, '')).filter(x => /^[A-Z0-9&-]{1,30}$/.test(x)))],
    conditions: readRules(document.querySelector('[data-block=screen] .rows'))};
  if (body.name.length < 2) return toast('Give the screener a name');
  if (!body.symbols.length) return toast('Add at least one symbol');
  try { const saved = await api('/screeners', {method: 'POST', body}); await loadScreeners(); $('s-pick').value = saved.id; $('s-form').hidden = true; toast('Screener saved'); runScreen(); }
  catch (err) { toast(err.message); }
};
let sortKey = null, sortDir = -1;
async function runScreen() {
  const s = currentScreener(); if (!s) return;
  const btn = $('s-run'); busy(btn, true, 'Scanning…'); $('s-count').textContent = `Scanning ${s.symbols.length} symbols…`;
  try {
    const res = await api('/screen', {method: 'POST', body: s});
    SCREEN_ROWS = res.rows; renderScreen(); renderWatch();
  } catch (e) { $('s-count').textContent = e.message; }
  busy(btn, false);
}
function renderScreen() {
  const s = currentScreener(); const filt = s?.conditions.length;
  let rows = SCREEN_ROWS.filter(r => !r.error && (!$('s-only').checked || r.match));
  const valueCols = [...new Set(rows.flatMap(r => Object.keys(r.values || {})))];
  const cols = [['symbol', 'Symbol'], ...(filt ? [['match', 'Match']] : []), ['close', 'Close'], ['change_pct', 'Change %'], ['open', 'Open'], ['high', 'High'], ['low', 'Low'], ['volume', 'Volume'], ['rel_volume', 'Rel vol'], ...valueCols.map(v => ['v:' + v, v])];
  const val = (r, k) => k.startsWith('v:') ? r.values?.[k.slice(2)] : r[k];
  if (sortKey) rows = [...rows].sort((a, b) => { const x = val(a, sortKey), y = val(b, sortKey); return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
  const errors = SCREEN_ROWS.filter(r => r.error).length;
  $('s-count').textContent = `Showing ${rows.length} of ${SCREEN_ROWS.length} results` + (filt ? ` · ${SCREEN_ROWS.filter(r => r.match).length} match the conditions` : '') + (errors ? ` · ${errors} without data` : '') +
    (SCREEN_ROWS[0]?.time ? ` · as of ${when(SCREEN_ROWS.find(r => r.time)?.time, s.timeframe)}` : '');
  $('s-table').innerHTML = `<thead><tr>${cols.map(([k, t]) => `<th data-k="${esc(k)}">${esc(t)}${sortKey === k ? (sortDir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>
    <td><span class="sym-link" data-s="${esc(r.symbol)}">${esc(r.symbol)}</span> <span class="tag">NSE</span></td>${filt ? `<td>${r.match ? '<span class="match">✓</span>' : ''}</td>` : ''}
    <td>${fmt(r.close)}</td><td class="${cls(r.change_pct)}">${fmt(r.change_pct)}%</td><td>${fmt(r.open)}</td><td>${fmt(r.high)}</td><td>${fmt(r.low)}</td>
    <td>${fmt(r.volume, 0)}</td><td>${fmt(r.rel_volume)}</td>${valueCols.map(v => `<td>${fmt(r.values?.[v])}</td>`).join('')}</tr>`).join('')}</tbody>`;
  $('s-table').querySelectorAll('th').forEach(th => th.onclick = () => { sortDir = sortKey === th.dataset.k ? -sortDir : -1; sortKey = th.dataset.k; renderScreen(); });
  $('s-table').querySelectorAll('.sym-link').forEach(a => a.onclick = () => chartSymbol(a.dataset.s));
}
$('s-run').onclick = runScreen; $('s-only').onchange = renderScreen;
function csv(name, header, rows) {
  const q = v => /[",\n]/.test(String(v ?? '')) ? `"${String(v).replace(/"/g, '""')}"` : (v ?? '');
  const blob = new Blob([[header, ...rows].map(r => r.map(q).join(',')).join('\n')], {type: 'text/csv'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click(); URL.revokeObjectURL(a.href);
}
$('s-csv').onclick = () => csv('screener.csv', ['symbol', 'match', 'close', 'change_pct', 'open', 'high', 'low', 'volume', 'rel_volume'],
  SCREEN_ROWS.filter(r => !r.error).map(r => [r.symbol, r.match, r.close, r.change_pct, r.open, r.high, r.low, r.volume, r.rel_volume]));

// ------------------------------------------------------------ watchlist
function renderWatch() {
  const s = currentScreener(); const q = $('watch-search').value.trim().toUpperCase();
  const universe = ALL_NSE.length ? ALL_NSE.map(r => r.symbol) : META.universe;
  let syms = WATCH_ALL ? universe : s ? s.symbols : META.universe;
  if (q) {
    const names = Object.fromEntries(ALL_NSE.map(r => [r.symbol, r.name.toUpperCase()]));
    const starts = universe.filter(x => x.startsWith(q)), has = universe.filter(x => !x.startsWith(q) && (x.includes(q) || (q.length > 2 && names[x]?.includes(q))));
    syms = [...new Set([...(universe.includes(q.replace(/\.NS$/, '')) || !ALL_NSE.length ? [q.replace(/\.NS$/, '')] : []), ...starts, ...has])];
  }
  const total = syms.length; syms = syms.slice(0, 250);
  const byS = Object.fromEntries([...Object.values(DASH).flat().map(r => [r.symbol, r]), ...SCREEN_ROWS.filter(r => !r.error).map(r => [r.symbol, r])]);
  $('watch-rows').innerHTML = syms.map(x => { const r = byS[x];
    const px = r && !r.error ? (r.close ?? r.price) : null;
    const chg = px != null && r.change_pct != null ? px - px / (1 + r.change_pct / 100) : null, k = cls(r?.change_pct);
    return `<div class="watch-row${x === $('c-symbol').value.toUpperCase() ? ' active' : ''}" data-s="${esc(x)}" tabindex="0" title="${esc(NAMES[x] || x)}"><b>${esc(x)}</b><span>${px != null ? fmt(px) : ''}</span><span class="${k}">${chg != null ? (chg > 0 ? '+' : '') + fmt(chg) : ''}</span><span class="${k}">${chg != null ? (chg > 0 ? '+' : '') + fmt(r.change_pct) + '%' : ''}</span>
      <span class="trade-btns"><button type="button" class="tb-buy" data-side="BUY" title="Paper buy ${esc(x)}">B</button><button type="button" class="tb-sell" data-side="SELL" title="Paper sell ${esc(x)}">S</button></span></div>`; }).join('')
    + (total > syms.length ? `<div class="watch-more">Showing 250 of ${total.toLocaleString('en-IN')} — type to search all NSE stocks</div>` : '');
  $('watch-rows').querySelectorAll('.watch-row').forEach(d => { d.onclick = () => chartSymbol(d.dataset.s); d.onkeydown = e => { const to = e.key === 'ArrowDown' ? d.nextElementSibling : e.key === 'ArrowUp' ? d.previousElementSibling : null; if (to?.dataset.s) { e.preventDefault(); chartSymbol(to.dataset.s); document.querySelector(`.watch-row[data-s="${CSS.escape(to.dataset.s)}"]`)?.focus(); } }; });
  $('watch-rows').querySelectorAll('.trade-btns button').forEach(b => b.onclick = e => {
    e.stopPropagation();
    window.dispatchEvent(new CustomEvent('paper:order', {detail: {symbol: b.closest('.watch-row').dataset.s, side: b.dataset.side}}));
  });
}
$('watch-search').oninput = renderWatch;
$('watch-search').onkeydown = e => { if (e.key === 'Enter') chartSymbol($('watch-search').value.trim().toUpperCase().replace(/\.NS$/, '')); };
function chartSymbol(s) { if (!/^[A-Z0-9&-]{1,30}$/.test(s)) return toast('Use an NSE symbol such as TCS'); $('c-symbol').value = s; if (!$('tab-chart').classList.contains('active')) showTab('chart'); else if ($('c-host').getBoundingClientRect().top < 60) $('c-host').scrollIntoView({block: 'start'}); loadChart(); renderWatch(); }

// ------------------------------------------------------------ CHART
let CH = null;
const FULL = {'15s': 5, '30s': 5, '45s': 5, '1m': 7, '3m': 7, '5m': 59, '15m': 59, '1d': 3650};        // days of free history to load
const SECS = {'15s': 15, '30s': 30, '45s': 45, '1m': 60, '3m': 180, '5m': 300, '15m': 900, '1d': 86400};
const istNow = () => new Date(Date.now() + 19800000);
const marketOpen = () => { const d = istNow(), m = d.getUTCHours() * 60 + d.getUTCMinutes(); return d.getUTCDay() % 6 !== 0 && m >= 555 && m < 931; };
const chartUrl = (symbol, tf, days, algo) => `/chart?symbol=${encodeURIComponent(symbol)}&timeframe=${tf}&days=${days}${algo ? '&algo_id=' + algo : ''}`;
const NSE_SOURCE = {
  timeframes: Object.entries(TF).map(([v, label]) => ({v, label, s: {'1d': 'D'}[v] || v, sec: SECS[v], fav: ['1m', '3m', '5m', '15m', '1d'].includes(v)})),
  ranges: [{label: '1D', tf: '1m', sessions: 1, title: 'Last session, 1-minute candles'}, {label: '5D', tf: '5m', sessions: 5, title: 'Last 5 sessions, 5-minute candles'}, {label: '1M', tf: '15m', days: 30, title: '1 month, 15-minute candles'}, {label: '3M', tf: '1d', days: 91, title: '3 months, daily candles'}, {label: '6M', tf: '1d', days: 182, title: '6 months, daily candles'}, {label: 'YTD', tf: '1d', ytd: true, title: 'This year'}, {label: '1Y', tf: '1d', days: 365, title: '1 year'}, {label: '5Y', tf: '1d', days: 1826, title: '5 years'}, {label: 'All', tf: '1d', all: true, title: 'Everything loaded'}],
  async search(q) {
    const u = q.toUpperCase(); if (!u) { const live = [...new Set(Object.values(DASH).flat().map(r => r.symbol))]; return (live.length ? live : META.universe).slice(0, 60).map(s => ({symbol: s, name: NAMES[s], exchange: 'NSE'})); }
    const rank = r => r.symbol === u ? 0 : r.symbol.startsWith(u) ? 1 : r.name.toUpperCase().startsWith(u) ? 2 : r.symbol.includes(u) ? 3 : r.name.toUpperCase().includes(u) ? 4 : 9;
    return ALL_NSE.map(r => [rank(r), r]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0] || a[1].symbol.localeCompare(b[1].symbol)).slice(0, 80).map(([, r]) => ({symbol: r.symbol, name: r.name, exchange: r.series === 'EQ' ? 'NSE' : 'NSE ' + r.series}));
  },
  async load({symbol, tf}) {
    const url = chartUrl(symbol, tf, FULL[tf], $('c-algo').value), again = () => new Promise(done => setTimeout(done, 1500)).then(() => api(url));   // the free price source sometimes refuses one request
    const d = await api(url).catch(e => /no .*(candles|data|bars)/i.test(e.message) ? Promise.reject(e) : again()); CH = d;
    const lines = Object.fromEntries(Object.entries(d.overlays).map(([k, values]) => [k, {values}])), css = getComputedStyle(document.documentElement), col = v => css.getPropertyValue(v).trim();
    return {bars: d.bars, intraday: tf !== '1d', tz: tf === '1d' ? 'UTC' : 'Asia/Kolkata', clock: 'Asia/Kolkata', exchange: 'NSE', overlays: lines, panes: d.panes,
      markers: d.markers.map(m => { const up = (m.kind === 'entry') === (m.side === 'long'); return {t: m.t, up, text: m.kind === 'exit' ? 'Exit' : up ? 'Buy' : 'Short', color: m.kind === 'exit' ? col('--muted') : up ? col('--tv-link') : col('--down')}; })};
  },
};
if (window.practice) NSE_SOURCE.timeframes = NSE_SOURCE.timeframes.filter(x => !SECONDS.has(x.v));      // past days have 1-minute prices, not seconds
const chart = new TVChart($('c-host'), {ns: window.practice ? 'practice' : 'nse', source: NSE_SOURCE, symbol: 'RELIANCE', tf: store.get('nse.tf', '5m'), indicators: [['volume'], ['ema', {period: 20}], ['macd']], keys: 'always',
  onSymbol: s => chartSymbol(s), onTf: tf => { $('c-tf').value = tf; }, onTrade: (symbol, side) => window.dispatchEvent(new CustomEvent('paper:order', {detail: {symbol, side}})),
  onLoad: () => { $('c-tf').value = chart.tf; store.set('nse.symbol', chart.symbol); renderChartTrades(); renderDetail(); dailyCloses(chart.symbol); }, onError: () => { CH = null; renderChartTrades(); renderDetail(); }});
{ const box = document.createElement('label'); box.className = 'algo-pick'; box.title = "Draw an algo's lines, entries and exits on the chart"; box.innerHTML = '<span>Algo</span><select id="c-algo" class="tvc-in"><option value="">None</option></select>'; chart.slot.append(box); }
// practice day: the clock moved, so every list and the last candles are read again
addEventListener('practice:tick', () => { loadShortlist(); loadDashboard(); runScreen(); refreshBars(); });
function loadChart() {
  const sym = $('c-symbol').value.trim().toUpperCase().replace(/\.NS$/, ''); $('c-symbol').value = sym;
  return chart.load({symbol: sym, tf: $('c-tf').value});
}
$('c-load').onclick = loadChart; $('c-algo').onchange = loadChart;
// live prices: only the newest day is read again, and only while the market is open and the page is visible
setInterval(async () => {
  if (document.hidden || !marketOpen() || chart.replay || !chart.bars.length) return;
  const {symbol, tf} = chart, algo = $('c-algo').value; if (algo) return Date.now() - (chart._algoAt || 0) > 60000 && (chart._algoAt = Date.now(), chart.load({quiet: true}));
  refreshBars();
}, 10000);
async function refreshBars() {
  const {symbol, tf} = chart; if (chart.replay || !chart.bars.length) return;
  try { const d = await api(chartUrl(symbol, tf, 1)); if (chart.symbol === symbol && chart.tf === tf) { chart.merge(d.bars); renderDetail(); } } catch (e) { /* the next reading tries again */ }
}
// official daily closes: the last 5-minute candle can differ from the exchange's closing price
const DAILY = {};
async function dailyCloses(symbol) {
  const today = istNow().toISOString().slice(0, 10); if (DAILY[symbol]?.on === today) return;
  DAILY[symbol] = {on: today, bars: []};
  try { DAILY[symbol].bars = (await api(chartUrl(symbol, '1d', 15))).bars; if (chart.symbol === symbol) renderDetail(); } catch (e) { delete DAILY[symbol]; }
}
function renderDetail() {
  const el = $('watch-detail'), b = chart.bars, last = b.at(-1); if (!last) { el.innerHTML = ''; return; }
  const day = x => new Date(x.t + (chart.tf === '1d' ? 0 : 19800000)).toISOString().slice(0, 10), today = b.filter(x => day(x) === day(last)), prev = DAILY[chart.symbol]?.bars.findLast(x => new Date(x.t).toISOString().slice(0, 10) < day(last)) || b[b.length - today.length - 1], open = today[0].o, hi = Math.max(...today.map(x => x.h)), lo = Math.min(...today.map(x => x.l)), ch = prev ? last.c - prev.c : null, sym = chart.symbol;
  el.innerHTML = `<div class="wd-head"><b>${esc(sym)}</b><span>${esc(NAMES[sym] || 'NSE')}</span></div><div class="wd-px"><b>${fmt(last.c)}</b><small>INR</small>${ch == null ? '' : `<span class="${cls(ch)}">${ch > 0 ? '+' : ''}${fmt(ch)} (${ch > 0 ? '+' : ''}${fmt(ch / prev.c * 100)}%)</span>`}</div>
    <div class="muted small">${marketOpen() ? '<i class="live"></i>Market open' : 'Market closed'} · ${new Date(last.t).toLocaleDateString('en-IN', {timeZone: chart.tf === '1d' ? 'UTC' : 'Asia/Kolkata', day: 'numeric', month: 'short'})}</div>
    <div class="wd-range"><span>${fmt(lo)}</span><i><u style="left:${hi > lo ? (last.c - lo) / (hi - lo) * 100 : 50}%"></u></i><span>${fmt(hi)}</span></div><div class="wd-cap">Day's range</div>
    <dl><dt>Open</dt><dd>${fmt(open)}</dd><dt>Previous close</dt><dd>${prev ? fmt(prev.c) : '—'}</dd><dt>Volume</dt><dd>${fmt(today.reduce((a, x) => a + x.v, 0), 0)}</dd></dl>
    <div class="wd-btns"><button class="btn buy">Paper buy</button><button class="btn sell">Paper sell</button></div>`;
  [['.buy', 'BUY'], ['.sell', 'SELL']].forEach(([q, side]) => el.querySelector(q).onclick = () => window.dispatchEvent(new CustomEvent('paper:order', {detail: {symbol: sym, side}})));
}
function renderChartTrades() {
  const t = CH?.trades; if (!t) { $('c-trades').innerHTML = ''; return; }
  const net = t.reduce((a, x) => a + x.net, 0), wins = t.filter(x => x.net > 0).length;
  $('c-trades').innerHTML = `<div class="card table-card"><div class="bar"><b>${CH.trades_from === 'shortlist' ? 'Trades from this algo\'s latest saved backtest' : 'Algo trades on this chart'}</b><span class="muted">${t.length} trades · win rate ${t.length ? fmt(wins / t.length * 100, 1) : 0}% · net <span class="${cls(net)}">${money(net)}</span> after charges</span></div>
    <div class="table-scroll" style="max-height:360px"><table><thead><tr><th>Side</th><th>Entry</th><th>Exit</th><th>Qty</th><th>Entry ₹</th><th>Exit ₹</th><th class="why">Why it exited</th><th>Charges</th><th>Net P&amp;L</th></tr></thead><tbody>
    ${t.slice().reverse().map(x => `<tr><td>${x.side}</td><td>${when(x.entry_time, CH.timeframe)}</td><td>${when(x.exit_time, CH.timeframe)}</td><td>${x.qty}</td><td>${fmt(x.entry)}</td><td>${fmt(x.exit)}</td>${whyCell(x)}<td>${fmt(x.charges)}</td><td class="${cls(x.net)}">${money(x.net)}</td></tr>`).join('')}</tbody></table></div></div>`;
}
// ------------------------------------------------------------ BACKTEST
const iso = d => d.toISOString().slice(0, 10);
function setPeriod(days) { const to = new Date(), from = new Date(Date.now() - days * 86400000); $('b-from').value = iso(from); $('b-to').value = iso(to);
  $('b-presets').querySelectorAll('button').forEach(b => b.classList.toggle('active', Number(b.dataset.d) === days)); periodNote(); }
$('b-presets').querySelectorAll('button[data-d]').forEach(b => b.onclick = () => setPeriod(Number(b.dataset.d)));
$('b-last-day').onclick = async () => {
  try { const {date} = await api('/shortlist/last-session'); $('b-from').value = $('b-to').value = date; $('b-presets').querySelectorAll('button').forEach(b => b.classList.toggle('active', b.id === 'b-last-day')); periodNote(); }
  catch (e) { toast(e.message); }
};
$('b-new-days').onclick = () => { const from = $('b-new-days').dataset.from, today = iso(new Date()); $('b-from').value = from; $('b-to').value = today < from ? from : today; $('b-presets').querySelectorAll('button').forEach(b => b.classList.toggle('active', b.id === 'b-new-days')); periodNote(); };
['b-from', 'b-to'].forEach(id => $(id).onchange = () => { $('b-presets').querySelectorAll('button').forEach(b => b.classList.remove('active')); periodNote(); });
function periodNote() {
  const days = Math.round((new Date($('b-to').value) - new Date($('b-from').value)) / 86400000) + 1;
  $('b-dur').textContent = days > 0 ? `Backtest duration: ${days} days` : 'To Date must be after From Date';
  const a = ALGOS.find(x => x.id === $('b-algo').value), daily = a?.symbol_source === 'shortlist', lim = daily ? 190 : a && HISTORY[a.timeframe];
  $('b-limit').hidden = !(lim && days > lim); $('b-daily').hidden = !daily; $('b-last-day').hidden = !daily && !window.practice;
  const fresh = a?.tested?.fresh; $('b-new-days').hidden = !fresh; if (fresh) { $('b-new-days').dataset.from = fresh; $('b-new-days').textContent = `New days since ${new Date(fresh + 'T00:00').toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'})}`; $('b-new-days').title = 'Days that were not used to choose these rules'; }
  if (daily) {
    $('b-daily').textContent = `Every test day trades only the stocks that were on that day's momentum shortlist, on ${TF_ADJ[a.timeframe]} candles. The first test of a period downloads its 1-minute candles (about a minute per month); later tests of the same dates take seconds.`;
    $('b-limit').textContent = 'Shortlist tests cover at most 6 months at a time. Choose a shorter period.';
  } else if (lim) $('b-limit').textContent = `Free ${TF[a.timeframe]} data covers only the last ${lim} days; the test will run on that part. Use the 1 day timeframe for longer tests.`;
}
function algoPicked() {
  const a = ALGOS.find(x => x.id === $('b-algo').value);
  $('b-algo-sum').innerHTML = a ? `${esc(strategySummary(a))} · ${esc(symbolsSummary(a))} · ${TF[a.timeframe]} · ${esc(exitSummary(a))} · <a class="link" href="#algo" id="b-edit">Edit settings</a>` : '';
  const e = $('b-edit'); if (e) e.onclick = ev => { ev.preventDefault(); openAlgo(a); };
  periodNote();
}
$('b-algo').onchange = algoPicked;
function showSetup() { $('b-setup').hidden = false; $('b-history').hidden = true; $('b-report').hidden = true; }
$('b-start').onclick = async () => {
  if (!$('b-algo').value) return toast('Create an algo first');
  const btn = $('b-start'); busy(btn, true, 'Running backtest…'); $('b-msg').textContent = 'Downloading free NSE candles and simulating… this can take up to a minute for many symbols.'; $('b-msg').className = 'msg';
  let poll = null;
  if (ALGOS.find(x => x.id === $('b-algo').value)?.symbol_source === 'shortlist') {
    $('b-bar').hidden = false; $('b-bar').firstElementChild.style.width = '0'; $('b-msg').textContent = 'Starting…';
    poll = setInterval(async () => { try { const p = await api('/shortlist/progress'); if (!poll || !p.running) return;
      $('b-msg').textContent = p.text + (p.total ? ` (${p.done} of ${p.total})` : '…'); $('b-bar').firstElementChild.style.width = p.total ? `${p.done / p.total * 100}%` : '0'; } catch (e) { /* the run itself reports errors */ } }, 700);
  }
  try {
    const r = await api('/backtests', {method: 'POST', body: {algo_id: $('b-algo').value, start: $('b-from').value, end: $('b-to').value, name: $('b-name').value || null, note: $('b-note').value}});
    $('b-msg').textContent = ''; showReport(r);
  } catch (e) { $('b-msg').className = 'msg err'; $('b-msg').textContent = e.message; }
  clearInterval(poll); poll = null; $('b-bar').hidden = true; busy(btn, false);
};
async function showHistory() {
  $('b-setup').hidden = true; $('b-report').hidden = true; $('b-history').hidden = false;
  const list = await api('/backtests');
  $('b-hist-list').innerHTML = list.length ? '' : '<p class="muted">No saved backtests yet.</p>';
  $('b-history').querySelector('h2').textContent = `Saved Backtests · ${list.length} of 50 saved`;
  for (const b of list) {
    const row = document.createElement('div'); row.className = 'hist-row';
    row.innerHTML = `<div class="grow"><h4>${esc(b.name)}</h4><div>${esc(b.note || '')}${b.note ? ' · ' : ''}${TF[b.timeframe]} · ${b.period[0]} → ${b.period[1]} · ${b.trades} trades · ${ago(b.saved)}</div></div>
      <b class="${cls(b.total_pnl)}">${money(b.total_pnl)}</b><button class="icon-btn" data-a="ren" title="Edit name and description">✎</button><button class="icon-btn" data-a="del" title="Delete" style="color:var(--down)">🗑</button>`;
    row.onclick = async e => {
      const a = e.target.dataset.a; e.stopPropagation();
      if (a === 'del') { if (confirm('Delete this backtest?')) { await api('/backtests/' + b.id, {method: 'DELETE'}); showHistory(); } return; }
      if (a === 'ren') { const name = prompt('Backtest name', b.name); if (name == null) return; const note = prompt('Description (optional)', b.note || ''); await api('/backtests/' + b.id, {method: 'PATCH', body: {name: name || b.name, note: note ?? b.note}}); showHistory(); return; }
      showReport(await api('/backtests/' + b.id));
    };
    $('b-hist-list').append(row);
  }
}
$('b-hist-btn').onclick = showHistory; $('b-hist-back').onclick = showSetup; $('b-hist-new').onclick = showSetup;
// one row per test day; a click opens the stocks that were on that day's list
function dayTable(r) {
  const took = {}; for (const t of r.trades) (took[new Date(t.entry_time).toLocaleDateString('en-CA', IST)] ??= new Set()).add(t.symbol);
  const why = x => Object.entries(x.skipped).map(([k, n]) => `${n}: ${k}`).join(', ');
  return `<div class="card table-card"><div class="bar"><b>Day by day</b><span class="muted small">Click a day to see the stocks on its shortlist. Outlined stocks were traded.</span></div><div class="table-scroll" style="max-height:520px"><table id="r-days">
    <thead><tr><th>Date</th><th>Stocks listed during the day</th><th>Listed at any moment</th><th>Entry signals</th><th>Trades</th><th>Net P&amp;L</th><th>% of capital</th><th>Signals not taken</th></tr></thead>
    <tbody>${r.days.map((x, i) => `<tr class="day-row" data-i="${i}"><td>${new Date(x.date + 'T00:00').toLocaleDateString('en-IN', {weekday: 'short', day: '2-digit', month: 'short', year: 'numeric'})}${x.live ? ' (so far)' : ''}</td><td>${x.names.length}</td><td>${fmt(x.size, 0)}</td><td>${x.signals}</td><td>${x.trades}</td><td class="${cls(x.net)}">${money(x.net)}</td><td class="${cls(x.pct)}">${x.pct > 0 ? '+' : ''}${fmt(x.pct)}%</td><td class="muted">${esc(why(x)) || '—'}</td></tr>
      <tr class="day-names" hidden><td colspan="8"><div class="chips">${x.names.map(([s, first, mins, best]) => `<span class="chip${took[x.date]?.has(s) ? ' took' : ''}" data-s="${esc(s)}" title="First listed ${first}, on the list ${mins} min, best position #${best}">${esc(s)} <span class="muted">${first}</span></span>`).join('')}</div></td></tr>`).join('')}</tbody></table></div></div>`;
}
function strategiesTable(r) {
  if (!r.strategies) return '';
  return `<div class="card table-card"><div class="bar"><b>Strategies in this team</b><span class="muted small">What each one added to the shared account</span></div><table class="reasons"><thead><tr><th>Strategy</th><th>Entry signals</th><th>Trades</th><th>Win rate</th><th>Net P&amp;L</th><th>% of capital a day</th></tr></thead><tbody>${r.strategies.map(x =>
    `<tr><td>${esc(shortName(x.name))}</td><td>${x.signals}</td><td>${x.trades}</td><td>${x.trades ? fmt(x.wins / x.trades * 100, 1) + '%' : '—'}</td><td class="${cls(x.net)}">${money(x.net)}</td><td class="${cls(x.avg)}">${x.avg > 0 ? '+' : ''}${fmt(x.avg)}%</td></tr>`).join('')}</tbody></table>
    ${r.team ? `<details class="how-box"><summary>How each strategy works</summary>${membersTable(r.team.map(m => ({...m, tested: ALGOS.find(z => z.id === m.id)?.tested})))}</details>` : ''}</div>`;
}
function dailyKpis(r, k) {
  const d = r.daily; if (!d) return '';
  return `<div class="kpis">${k('Average day', `${d.avg > 0 ? '+' : ''}${fmt(d.avg)}%`, cls(d.avg))}${k('Days in profit', `${d.green} of ${d.days}`)}${k('Days at +1% or more', `${d.target} of ${d.days}`)}${k('Best day', `${d.best > 0 ? '+' : ''}${fmt(d.best)}%`, cls(d.best))}${k('Worst day', `${d.worst > 0 ? '+' : ''}${fmt(d.worst)}%`, cls(d.worst))}</div>
    ${d.low == null ? '' : `<div class="muted small">${d.days} days is a small sample: chance alone can move this average by about ${fmt((d.high - d.low) / 2)}% either way${d.low <= 0 ? ', so this result does not show an edge.' : '. Rules chosen because they did well on these same days look better here than they will later, so check them on other dates.'}</div>`}
    ${r.tested ? testedHtml(r.tested) : ''}`;
}
const tradeRow = (t, tf, name) => `<tr>${name ? `<td><span class="sym-link" data-s="${esc(t.symbol)}">${esc(t.symbol)}</span></td>` : ''}<td>${t.side}</td><td>${when(t.entry_time, tf)}</td><td>${when(t.exit_time, tf)}</td><td>${t.qty}</td><td>${fmt(t.entry)}</td><td>${fmt(t.exit)}</td>${whyCell(t)}<td class="${cls(t.gross)}">${money(t.gross)}</td><td>${fmt(t.charges)}</td><td class="${cls(t.net)}">${money(t.net)}</td></tr>`;
// one symbol's trades from a report, in a pop-up; closes with ✕, Esc or a click outside
function symbolTrades(r, s, openChart) {
  const list = r.trades.filter(t => t.symbol === s.symbol).reverse(); let d = $('sym-trades');
  if (!d) { d = document.createElement('dialog'); d.id = 'sym-trades'; d.className = 'practice-dialog wide'; d.setAttribute('aria-labelledby', 'st-title'); document.body.append(d); d.onclick = e => { if (e.target === d) d.close(); }; }
  d.innerHTML = `<div class="st-body"><div class="bar"><h2 id="st-title">${esc(s.symbol)}</h2><span class="muted">${esc(NAMES[s.symbol] || '')}</span><span class="grow"></span><button class="btn ghost sm" id="st-chart">Open chart</button><button class="btn ghost sm" id="st-close" aria-label="Close">✕</button></div>
    <p><b class="${cls(s.total_pnl)}" style="font-size:20px">${money(s.total_pnl)}</b> <span class="${cls(s.return_pct)}">${fmt(s.return_pct)}%</span> <span class="muted">· ${s.trades} trade${s.trades === 1 ? '' : 's'} · win rate ${fmt(s.win_rate, 1)}% · charges ₹${fmt(s.charges)}</span></p>
    ${list.length < s.trades ? `<p class="muted small">Showing the latest ${list.length} of ${s.trades} trades. A report keeps its last 2,000 trades.</p>` : ''}
    ${list.length ? `<div class="table-scroll" style="max-height:60vh"><table><thead><tr><th>Side</th><th>Entry time</th><th>Exit time</th><th>Qty</th><th>Entry ₹</th><th>Exit ₹</th><th class="why">Why it exited</th><th>Gross</th><th>Charges</th><th>Net P&amp;L</th></tr></thead><tbody>${list.map(t => tradeRow(t, r.timeframe)).join('')}</tbody></table></div>` : s.trades ? '' : '<p class="muted">This symbol had no trades in the test.</p>'}</div>`;
  $('st-close').onclick = () => d.close(); $('st-chart').onclick = () => { d.close(); openChart(s.symbol); }; d.showModal();
}
function showReport(r) {
  r.notes = r.notes.filter(x => !x.startsWith('Practice day: the whole of'));       // reports saved before this note was dropped
  $('b-setup').hidden = true; $('b-history').hidden = true; const el = $('b-report'); el.hidden = false;
  const o = r.overall, a = r.algo;
  const k = (label, v, c = '') => `<div class="kpi"><span>${label}</span><b class="${c}">${v}</b></div>`;
  el.innerHTML = `<div class="bar"><button class="btn ghost sm" id="r-back">← Back to History</button><button class="btn ghost sm" id="r-new">Run New Backtest</button><span class="grow"></span>
      <button class="btn ghost sm" id="r-csv-sym">⤓ Symbols CSV</button><button class="btn ghost sm" id="r-csv-tr">⤓ Trades CSV</button></div>
    <h2 style="margin:4px 0">${esc(r.name)}<span class="tf-chip">${TF_ADJ[r.timeframe]} candles</span></h2><div class="muted small">${esc(r.note || '')} ${r.note ? '·' : ''} ${esc(strategySummary(a))} · ${TF[r.timeframe]} · ${esc(exitSummary(a))} · ${r.period[0]} → ${r.period[1]} · saved ${new Date(r.saved).toLocaleString('en-IN')}</div>
    <div class="card" style="margin-top:12px"><b>Overall Performance</b>
      <div class="kpis">${k('Total P&L (net)', money(o.total_pnl), cls(o.total_pnl))}${k('Return', fmt(o.return_pct) + '%', cls(o.return_pct))}${k('Win Rate', fmt(o.win_rate, 1) + '%')}${k('Total Trades', o.trades)}
      ${k('Sharpe Ratio', fmt(o.sharpe))}${k('Max Drawdown', fmt(o.max_drawdown_pct) + '%', 'down')}${k('Win Streak', o.win_streak, 'up')}${k('Lose Streak', o.lose_streak, 'down')}
      ${k('Profit Factor', o.profit_factor == null ? '—' : fmt(o.profit_factor))}${k('Charges paid', fmt(o.charges))}${k('Gross P&L', money(o.gross_pnl), cls(o.gross_pnl))}${k('Avg P&L / day', money(o.avg_pnl_day), cls(o.avg_pnl_day))}
      ${k('Avg win', money(o.avg_win), 'up')}${k('Avg loss', money(o.avg_loss), 'down')}${k('Long / Short', `${o.long_trades} / ${o.short_trades}`)}${k('Trading days', o.trading_days)}</div>
      ${dailyKpis(r, k)}
      <div class="muted small">${r.days ? `One account of ₹${fmt(a.capital, 0)}, shared by all stocks. ${esc(r.method)}` : r.shared ? `One account of ₹${fmt(a.capital, 0)}, shared by all symbols. When several give a signal at the same moment, they are taken in the order of the symbol list.` : `Capital ₹${fmt(o.capital ?? a.capital, 0)} (₹${fmt(a.capital, 0)} per symbol).`} ${esc(r.source)}</div>
      ${r.notes.length ? `<div class="warn">${r.notes.map(esc).join('<br>')}</div>` : ''}
      <canvas class="eq" id="r-eq"></canvas></div>
    ${strategiesTable(r)}${r.days ? dayTable(r) : ''}${chargesBreakdown(r)}
    <div class="desk-grid"><div class="card table-card"><b>Why trades exited</b>${reasonBreakdown(r.trades) || '<div class="muted small">No trades.</div>'}</div>
      ${''}<div class="card"><b>Settings used in this backtest</b><div class="muted small">A snapshot taken when the test ran; later edits to the algo do not change it.</div>${settingsUsed(a)}</div></div>
    <div class="card table-card"><div class="bar"><b>Symbols</b><span class="muted">Showing ${r.symbols.length} symbols. Click one to see its trades.</span></div><div class="table-scroll" style="max-height:420px"><table id="r-sym"></table></div></div>
    <div class="card table-card"><div class="bar"><b>Trades</b><span class="muted">${r.trades.length} trades (latest first)</span></div><div class="table-scroll" style="max-height:480px"><table>
      <thead><tr><th>Symbol</th><th>Side</th><th>Entry time</th><th>Exit time</th><th>Qty</th><th>Entry ₹</th><th>Exit ₹</th><th class="why">Why it exited</th><th>Gross</th><th>Charges</th><th>Net P&amp;L</th></tr></thead>
      <tbody>${r.trades.slice().reverse().slice(0, 1500).map(t => tradeRow(t, r.timeframe, true)).join('')}</tbody></table></div></div>`;
  let sk = 'total_pnl', sd = -1;
  const COLS = [['symbol', 'Symbol'], ['trades', 'Total Trades'], ['total_pnl', 'Total P&L'], ['return_pct', 'Perc %'], ['max_drawdown_pct', 'Max DD %'], ['win_streak', 'Win Streak'], ['lose_streak', 'Lose Streak'], ['win_rate', 'Win Rate %'], ['sharpe', 'Sharpe'], ['profit_factor', 'Profit Factor'], ['charges', 'Charges']];
  const drawSym = () => { const rows = [...r.symbols].sort((x, y) => ((x[sk] ?? -1e18) > (y[sk] ?? -1e18) ? 1 : -1) * sd);
    $('r-sym').innerHTML = `<thead><tr>${COLS.map(([c, t]) => `<th data-k="${c}">${t}${sk === c ? (sd > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('')}</tr></thead><tbody>${rows.map(s => s.error ? `<tr><td>${esc(s.symbol)}</td><td colspan="10" class="muted" style="text-align:left">${esc(s.error)}</td></tr>` :
      `<tr class="sym-row" data-s="${esc(s.symbol)}" tabindex="0" title="Show the trades of ${esc(s.symbol)}"><td><span class="sym-link">NSE:${esc(s.symbol)}</span></td><td>${s.trades}</td><td class="${cls(s.total_pnl)}">${money(s.total_pnl)}</td><td class="${cls(s.return_pct)}">${fmt(s.return_pct)}%</td><td class="down">${fmt(s.max_drawdown_pct)}</td><td>${s.win_streak}</td><td>${s.lose_streak}</td><td>${fmt(s.win_rate, 1)}%</td><td>${fmt(s.sharpe)}</td><td>${s.profit_factor == null ? '—' : fmt(s.profit_factor)}</td><td>${fmt(s.charges)}</td></tr>`).join('')}</tbody>`;
    $('r-sym').querySelectorAll('th').forEach(th => th.onclick = () => { sd = sk === th.dataset.k ? -sd : -1; sk = th.dataset.k; drawSym(); });
    $('r-sym').querySelectorAll('.sym-row').forEach(tr => { const open = () => symbolTrades(r, r.symbols.find(x => x.symbol === tr.dataset.s), openChart); tr.onclick = open; tr.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } }; }); };
  const openChart = symbol => { $('c-tf').value = r.timeframe; if (!window.practice && ALGOS.some(z => z.id === a.id)) $('c-algo').value = a.id; showTab('chart'); chartSymbol(symbol); };
  el.querySelectorAll('.sym-link[data-s], .day-names .chip').forEach(x => x.onclick = () => openChart(x.dataset.s));
  drawSym();
  el.querySelectorAll('.day-row').forEach(tr => tr.onclick = () => { const names = tr.nextElementSibling; names.hidden = !names.hidden; tr.classList.toggle('open', !names.hidden); if (!names.hidden) names.scrollIntoView({block: 'nearest'}); });
  $('r-back').onclick = showHistory; $('r-new').onclick = showSetup;
  $('r-csv-sym').onclick = () => csv(`${r.name}-symbols.csv`, COLS.map(c => c[0]), r.symbols.map(s => COLS.map(c => s[c[0]] ?? s.error ?? '')));
  $('r-csv-tr').onclick = () => csv(`${r.name}-trades.csv`, ['symbol', 'strategy', 'side', 'entry_time', 'exit_time', 'qty', 'entry', 'exit', 'reason', 'exit_detail', 'entry_detail', 'gross', 'charges', 'net'],
    r.trades.map(t => [t.symbol, t.strategy ?? strategySummary(a), t.side, new Date(t.entry_time).toISOString(), new Date(t.exit_time).toISOString(), t.qty, t.entry, t.exit, t.reason, t.exit_detail ?? '', t.entry_detail ?? '', t.gross, t.charges, t.net]));
  drawEquity($('r-eq'), r.curve, o.capital ?? a.capital);
}
function drawEquity(cv, curve, base) {
  const dpr = devicePixelRatio || 1, W = cv.offsetWidth, H = cv.offsetHeight; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); const css = getComputedStyle(document.documentElement);
  const pts = [[curve[0]?.[0] ?? 0, base], ...curve]; if (pts.length < 2) { g.fillStyle = css.getPropertyValue('--muted'); g.fillText('No trades in this period', 10, 20); return; }
  const vs = pts.map(p => p[1]), hi = Math.max(...vs), lo = Math.min(...vs), span = hi - lo || 1, pl = 70;
  const x = i => pl + i / (pts.length - 1) * (W - pl - 10), y = v => 10 + (hi - v) / span * (H - 30);
  g.font = '11px system-ui'; g.fillStyle = css.getPropertyValue('--muted');
  [hi, base, lo].forEach(v => g.fillText(fmt(v, 0), 4, y(v) + 4));
  g.strokeStyle = css.getPropertyValue('--line'); g.setLineDash([4, 4]); g.beginPath(); g.moveTo(pl, y(base)); g.lineTo(W, y(base)); g.stroke(); g.setLineDash([]);
  const up = vs[vs.length - 1] >= base; g.strokeStyle = up ? css.getPropertyValue('--up') : css.getPropertyValue('--down'); g.lineWidth = 2; g.beginPath();
  pts.forEach((p, i) => i ? g.lineTo(x(i), y(p[1])) : g.moveTo(x(i), y(p[1]))); g.stroke();
  g.fillStyle = css.getPropertyValue('--muted'); g.fillText('Equity after each closed trade (net of charges)', pl, H - 6);
}

// ------------------------------------------------------------ init
(async function init() {
  // the chart opens first and does not wait for the lists below
  const params = new URLSearchParams(location.search), want = params.get('symbol') || store.get('nse.symbol', 'RELIANCE'), tab = location.hash.slice(1);
  if (['desk', 'algo', 'screener', 'backtest', 'paper'].includes(tab)) showTab(tab);
  $('c-symbol').value = want.toUpperCase().replace(/\.NS$/, ''); $('c-tf').value = chart.tf;
  loadChart(); renderGainers(); loadShortlist(); setInterval(() => document.hidden || loadShortlist(), 60000);
  fetch('/api/nse/paper/symbols').then(r => r.ok ? r.json() : null).then(d => { if (d?.symbols?.length) {
    ALL_NSE = d.symbols; NAMES = Object.fromEntries(ALL_NSE.map(r => [r.symbol, r.name])); renderScreenerPick(); renderWatch(); renderGainers();
    // every NSE stock in the symbol suggestions (algo, chart, screener inputs), with the company name
    $('sym-list').innerHTML = ALL_NSE.map(r => `<option value="${esc(r.symbol)}">${esc(r.name)}</option>`).join('');
  } }).catch(() => {});
  META = await api('/meta');
  if (!ALL_NSE.length) $('sym-list').innerHTML = META.universe.map(s => `<option value="${s}">`).join('');
  await loadScreeners(); try { DASH = (await api('/dashboard-lists')).lists; renderScreenerPick(); renderGainers(); } catch (e) {} await loadAlgos(); setPeriod(30);
  if (!$('s-pick').value || !location.hash) $('s-pick').value = (DASH['dash-scanner'] || []).length ? 'dash-scanner' : 'dash-all';
  renderScreenerPick(); renderWatch(); runScreen(); loadDashboard(); setInterval(loadDashboard, 60000); loadRecorder(); setInterval(loadRecorder, 15000);
})().catch(e => toast(e.message));
