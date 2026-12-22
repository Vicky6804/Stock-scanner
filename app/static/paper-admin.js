// Paper trading admin: every rule the paper account follows (PaperSettings in app/nse_paper.py).
import { chargesForm, readCharges } from './charges-ui.js';

const $ = id => document.getElementById(id);
const fmt = (n, d = 2) => n == null || Number.isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', {minimumFractionDigits: d, maximumFractionDigits: d});
const inr = n => '₹' + fmt(n);
const signed = n => (n > 0 ? '+' : n < 0 ? '−' : '') + '₹' + fmt(Math.abs(n));
const cls = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
let DEFAULTS = null;

async function api(path, opts = {}) {
  const r = await fetch('/api/nse/paper' + path, {cache: 'no-store', headers: {'Content-Type': 'application/json'}, ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : (d.detail || []).map(x => `${x.loc?.slice(1).join('.')}: ${x.msg}`).join('; ') || r.statusText);
  return d;
}
function toast(text) { const t = $('toast'); t.textContent = text; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => t.hidden = true, 3200); }

$('theme').onclick = () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; document.documentElement.dataset.theme = t; localStorage.setItem('nse.theme', t); };

function status(state) {
  const f = state.funds, k = (label, v, sub = '', c = '') => `<div class="kpi"><span>${label}</span><b class="${c}">${v}</b>${sub ? `<span>${sub}</span>` : ''}</div>`;
  $('a-status').innerHTML = k('Account', state.settings.trading_enabled ? 'Trading on' : 'Trading off', `since ${new Date(f.since).toLocaleDateString('en-IN')}`, state.settings.trading_enabled ? 'up' : 'down')
    + k('Equity', inr(f.equity), `started ${inr(f.starting_capital)}`) + k('Available', inr(f.available), f.margin_used ? `${inr(f.margin_used)} margin in use` : '')
    + k("Today's P&L", signed(f.today_pnl), `${f.today_entries} trade(s) today`, cls(f.today_pnl)) + k('Open positions', state.positions.length, `exposure ${inr(f.exposure)}`)
    + k('Net P&L', signed(f.net_pnl), `${fmt(f.return_pct)}% · charges ${inr(f.charges)}`, cls(f.net_pnl));
}

const LEVELS = ['1', '2', '3', '4', '5'];
function fill(c) {
  $('s-trading').checked = c.trading_enabled;
  const lev = String(c.mis_leverage);
  $('s-lev').value = LEVELS.includes(lev) ? lev : 'custom'; $('s-lev-custom').value = c.mis_leverage; $('s-lev-custom').hidden = LEVELS.includes(lev);
  $('s-sq').value = c.square_off; $('s-short').checked = c.allow_short;
  $('s-fill').value = c.fill_at; $('s-slip-on').checked = c.slippage.enabled; $('s-slip').value = c.slippage.value; $('s-slip-unit').value = c.slippage.unit;
  chargesForm($('s-charges'), c.charges);
  const opt = (id, v, dflt) => { const box = document.querySelector(`[data-opt="${id}"]`); box.checked = v != null; $(id).disabled = v == null; $(id).value = v ?? dflt; };
  opt('s-maxloss', c.max_loss_day, 2000); opt('s-maxtrades', c.max_trades_day, 4); opt('s-maxvalue', c.max_order_value, 500000);
  $('s-exitloss').checked = c.exit_on_max_loss;
  sync();
}
function read() {
  const opt = id => document.querySelector(`[data-opt="${id}"]`).checked ? Number($(id).value) : null;
  return {trading_enabled: $('s-trading').checked,
    mis_leverage: $('s-lev').value === 'custom' ? Number($('s-lev-custom').value) : Number($('s-lev').value),
    allow_short: $('s-short').checked, square_off: $('s-sq').value, fill_at: $('s-fill').value,
    slippage: {enabled: $('s-slip-on').checked, unit: $('s-slip-unit').value, value: Number($('s-slip').value) || 0},
    charges: readCharges($('s-charges')),
    max_loss_day: opt('s-maxloss'), max_trades_day: opt('s-maxtrades'), max_order_value: opt('s-maxvalue'), exit_on_max_loss: $('s-exitloss').checked};
}
function sync() {
  const c = read();
  $('s-lev-custom').hidden = $('s-lev').value !== 'custom';
  $('s-lev-hint').textContent = c.mis_leverage > 0
    ? `With ${c.mis_leverage}x, ₹1,00,000 of margin buys or shorts up to ₹${fmt(100000 * c.mis_leverage, 0)} of stock intraday; a 1% move is ${fmt(c.mis_leverage, 2)}% of the margin.` : '';
  $('s-slip').disabled = $('s-slip-unit').disabled = !c.slippage.enabled;
  $('s-exitloss').disabled = c.max_loss_day == null;
  $('s-msg').textContent = ''; $('s-msg').className = 'msg';
}
document.querySelectorAll('[data-opt]').forEach(box => box.addEventListener('change', () => { $(box.dataset.opt).disabled = !box.checked; sync(); }));
['s-lev', 's-lev-custom', 's-slip-on', 's-slip-unit', 's-slip', 's-fill', 's-sq', 's-short', 's-trading', 's-maxloss', 's-maxtrades', 's-maxvalue', 's-exitloss']
  .forEach(id => $(id).addEventListener(['s-slip', 's-lev-custom', 's-maxloss', 's-maxtrades', 's-maxvalue'].includes(id) ? 'input' : 'change', sync));

function validate(c) {
  if (!(c.mis_leverage >= 1 && c.mis_leverage <= 20)) return 'Leverage must be between 1x and 20x';
  if (!/^\d\d:\d\d$/.test(c.square_off) || c.square_off < '09:15' || c.square_off > '15:29') return 'Square-off time must be between 09:15 and 15:29';
  if (c.slippage.enabled && !(c.slippage.value > 0)) return 'Enter a slippage above 0, or turn slippage off';
  if (c.charges.enabled && ['flat', 'percent'].includes(c.charges.brokerage) && !(c.charges.brokerage_value >= 0)) return 'Enter the brokerage';
  for (const [k, n] of [['max_loss_day', 'Max loss per day'], ['max_trades_day', 'Max trades per day'], ['max_order_value', 'Max order value']])
    if (c[k] != null && !(c[k] > 0)) return `${n} must be above 0`;
  if (c.max_trades_day != null && !Number.isInteger(c.max_trades_day)) return 'Max trades per day must be a whole number';
  return '';
}
$('settings').onsubmit = async e => {
  e.preventDefault();
  const c = read(), err = validate(c), msg = $('s-msg');
  if (err) { msg.className = 'msg err'; msg.textContent = err; return; }
  try {
    const state = await api('/settings', {method: 'PUT', body: c});
    fill(state.settings); status(state); msg.className = 'msg'; msg.textContent = 'Saved · applies to new orders now'; toast('Paper trading settings saved');
  } catch (x) { msg.className = 'msg err'; msg.textContent = x.message; }
};
$('s-defaults').onclick = () => { if (DEFAULTS) { fill(DEFAULTS); $('s-msg').textContent = 'Defaults loaded — click Save settings to apply'; } };
$('r-reset').onclick = async () => {
  const capital = Number($('r-capital').value);
  if (!(capital >= 1000)) return toast('Starting capital must be at least ₹1,000');
  if (!confirm(`Reset the paper account to ₹${fmt(capital)}? Every paper order, trade and position is deleted.`)) return;
  try { status(await api('/reset', {method: 'POST', body: {capital}})); toast('Paper account reset'); } catch (x) { toast(x.message); }
};

(async function init() {
  const s = await api('/settings'); DEFAULTS = s.defaults; fill(s.settings);
  status(await api('/state'));
  setInterval(async () => { if (!document.hidden) try { status(await api('/state')); } catch (e) {} }, 10000);
})();
