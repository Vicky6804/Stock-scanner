// Paper trading tab: order ticket, funds, positions, order book and trade book (simulated; nothing is sent).
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = (n, d = 2) => n == null || Number.isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', {minimumFractionDigits: d, maximumFractionDigits: d});
const inr = n => n == null ? '—' : '₹' + fmt(n);
const signed = n => n == null ? '—' : (n > 0 ? '+' : n < 0 ? '−' : '') + '₹' + fmt(Math.abs(n));
const cls = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
const time = iso => iso ? new Date(iso).toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false}) : '—';
let STATE = null, FILTER = 'all', TICKET = {symbol: null, side: 'BUY', quote: null};

async function api(path, opts = {}) {
  const r = await fetch('/api/nse/paper' + path, {cache: 'no-store', headers: {'Content-Type': 'application/json'}, ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : (d.detail || []).map(x => x.msg).join('; ') || r.statusText);
  return d;
}
function toast(text) { const t = $('toast'); t.textContent = text; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => t.hidden = true, 3200); }
const showPaperTab = () => document.querySelector('.tabs button[data-tab="paper"]').click();

// ------------------------------------------------------------ state
async function refresh() {
  try { render(await api('/state')); } catch (e) { $('p-pos-note').textContent = e.message; }
}
function render(state) {
  if (document.activeElement?.dataset?.level) return;      // do not redraw while a stop or target is being typed
  STATE = state; const f = state.funds;
  $('p-chip').textContent = (state.practice ? 'Practice balance ' : 'Paper balance ') + inr(f.available) + ' · P&L ' + signed(f.net_pnl);
  $('p-chip').className = 'paper-chip';
  const card = (label, value, sub, tone = '') => `<div class="kpi"><span>${label}</span><b class="${tone}">${value}</b>${sub ? `<span>${sub}</span>` : ''}</div>`;
  $('p-funds').innerHTML = [
    card('Available balance', inr(f.available), [f.margin_used ? `${inr(f.margin_used)} intraday margin in use` : '', f.blocked ? `${inr(f.blocked)} blocked for open orders` : ''].filter(Boolean).join(' · ') || 'Cash you can use now'),
    card("Today's P&L", signed(f.today_pnl), `${f.today_entries} entr${f.today_entries === 1 ? 'y' : 'ies'} today · after charges`, cls(f.today_pnl)),
    card('Total equity', inr(f.equity), `Started with ${inr(f.starting_capital)}`),
    card('Net P&L', signed(f.net_pnl), `${f.return_pct > 0 ? '+' : ''}${fmt(f.return_pct)}% after charges`, cls(f.net_pnl)),
    card('Realized P&L', signed(f.realized_pnl), 'Closed trades, before charges', cls(f.realized_pnl)),
    card('Unrealized P&L', signed(f.unrealized_pnl), `${state.positions.length} open position(s)`, cls(f.unrealized_pnl)),
    card('Exposure', inr(f.exposure), `Intraday ${state.settings.mis_leverage}x · margin + delivery ${inr(f.invested)}`),
    card('Charges paid', inr(f.charges), `${f.trades} trade(s)`),
  ].join('');
  $('p-pos-note').textContent = (state.practice ? 'Practice day' : state.market_open ? 'Market open · live prices' : 'Market closed · last prices') + ' · updated ' + time(state.as_of);
  $('p-positions').innerHTML = state.positions.length ? `<thead><tr><th>Symbol</th><th>Side</th><th>Product</th><th>Qty</th><th>Avg price</th><th>LTP</th><th>Day %</th><th>Value</th><th>Margin</th><th>P&amp;L</th><th>P&amp;L %</th>${state.practice ? '<th>Stop ₹</th><th>Target ₹</th>' : ''}<th></th></tr></thead><tbody>${
    state.positions.map(p => `<tr><td><b>${esc(p.symbol)}</b></td><td><span class="${p.side === 'SHORT' ? 'side-short' : 'side-long'}">${p.side}</span></td><td>${p.product}</td><td>${Math.abs(p.qty)}</td><td>${fmt(p.avg_price)}</td><td>${fmt(p.ltp)}</td>
      <td class="${cls(p.day_change_pct)}">${p.day_change_pct == null ? '—' : fmt(p.day_change_pct) + '%'}</td><td>${fmt(p.value)}</td><td>${p.product === 'MIS' ? fmt(p.margin) : '—'}</td>
      <td class="${cls(p.pnl)}">${signed(p.pnl)}</td><td class="${cls(p.pnl_pct)}" title="${p.pnl_on_margin_pct == null ? '' : 'On margin: ' + fmt(p.pnl_on_margin_pct) + '%'}">${fmt(p.pnl_pct)}%</td>${state.practice ? ['stop', 'target'].map(k => `<td><input class="level-in" type="number" step="any" min="0" data-level="${k}" data-s="${esc(p.symbol)}" value="${p[k] ?? ''}" placeholder="None" aria-label="${k === 'stop' ? 'Stop' : 'Target'} price for ${esc(p.symbol)}"></td>`).join('') : ''}
      <td><button class="btn sm ghost" data-act="add" data-s="${esc(p.symbol)}" data-p="${p.product}" data-side="${p.qty > 0 ? 'BUY' : 'SELL'}">Add</button> <button class="btn sm danger" data-act="exit" data-s="${esc(p.symbol)}" data-p="${p.product}" data-q="${Math.abs(p.qty)}" data-side="${p.qty > 0 ? 'SELL' : 'BUY'}">Exit</button></td></tr>`).join('')}</tbody>`
    : '<tbody><tr><td class="muted">No open positions. Use B on any watchlist stock or “+ New order”.</td></tr></tbody>';
  $('p-positions').querySelectorAll('button[data-act]').forEach(b => b.onclick = () =>
    openTicket(b.dataset.s, b.dataset.side, {product: b.dataset.p, qty: b.dataset.act === 'exit' ? Number(b.dataset.q) : null}));
  $('p-positions').querySelectorAll('[data-level]').forEach(i => i.onchange = async () => {
    const row = Object.fromEntries([...i.closest('tr').querySelectorAll('[data-level]')].map(x => [x.dataset.level, Number(x.value) || null]));
    i.blur(); try { render(await api('/bracket', {method: 'POST', body: {symbol: i.dataset.s, ...row}})); toast('Stop and target saved'); } catch (e) { toast(e.message); refresh(); }
  });
  $('p-exit-all').hidden = !state.positions.length;
  const c = state.settings;
  $('p-rules').innerHTML = [`Intraday ${c.mis_leverage}x leverage`, c.allow_short ? 'intraday shorts on' : 'shorts off', `square-off ${c.square_off}`,
    c.fill_at === 'ltp' ? 'fills at last price' : 'fills at bid/ask', c.slippage.enabled ? `slippage ${c.slippage.value}${c.slippage.unit === 'percent' ? '%' : ' pts'}` : '',
    state.charges_text, c.max_loss_day ? `max loss ₹${fmt(c.max_loss_day, 0)}/day` : '', c.max_trades_day ? `max ${c.max_trades_day} trades/day` : '',
    c.trading_enabled ? '' : '<b class="down">TRADING OFF</b>'].filter(Boolean).join(' · ');
  renderOrders();
  $('p-trades').innerHTML = state.trades.length ? `<thead><tr><th>Time</th><th>Symbol</th><th>Side</th><th>Product</th><th>Qty</th><th>Price</th><th>Value</th><th>Charges</th><th>Realized</th><th>Order #</th></tr></thead><tbody>${
    state.trades.map(t => `<tr><td>${time(t.time)}</td><td><b>${esc(t.symbol)}</b></td><td class="${t.side === 'BUY' ? 'up' : 'down'}">${t.side}</td><td>${t.product}</td><td>${t.qty}</td>
      <td>${fmt(t.price)}</td><td>${fmt(t.value)}</td><td>${fmt(t.charges)}</td><td class="${cls(t.realized)}">${t.side === 'SELL' ? signed(t.realized) : '—'}</td><td>${t.order_id}</td></tr>`).join('')}</tbody>`
    : '<tbody><tr><td class="muted">No trades yet.</td></tr></tbody>';
}
function renderOrders() {
  const rows = STATE.orders.filter(o => FILTER === 'all' || o.status === FILTER);
  $('p-orders').innerHTML = rows.length ? `<thead><tr><th>#</th><th>Placed</th><th>Symbol</th><th>Side</th><th>Type</th><th>Product</th><th>Qty</th><th>Limit</th><th>Avg fill</th><th>Charges</th><th>Status</th><th></th></tr></thead><tbody>${
    rows.map(o => `<tr><td>${o.id}</td><td>${time(o.placed)}</td><td><b>${esc(o.symbol)}</b></td><td class="${o.side === 'BUY' ? 'up' : 'down'}">${o.side}</td><td>${o.order_type}</td><td>${o.product}</td>
      <td>${o.qty}</td><td>${o.limit_price == null ? '—' : fmt(o.limit_price)}</td><td>${o.fill_price == null ? '—' : fmt(o.fill_price)}</td><td>${o.charges ? fmt(o.charges) : '—'}</td>
      <td><span class="status ${o.status}" title="${esc(o.note)}">${o.status === 'COMPLETE' ? 'EXECUTED' : o.status}</span>${o.note ? ` <span class="muted small" style="display:inline">${esc(o.note)}</span>` : ''}</td>
      <td>${o.status === 'OPEN' ? `<button class="btn sm ghost" data-cancel="${o.id}">Cancel</button>` : ''}</td></tr>`).join('')}</tbody>`
    : `<tbody><tr><td class="muted">No ${FILTER === 'all' ? '' : FILTER === 'COMPLETE' ? 'executed ' : FILTER.toLowerCase() + ' '}orders.</td></tr></tbody>`;
  $('p-orders').querySelectorAll('[data-cancel]').forEach(b => b.onclick = async () => {
    try { render(await api('/orders/' + b.dataset.cancel, {method: 'DELETE'})); toast('Order cancelled; blocked cash released'); } catch (e) { toast(e.message); }
  });
}
$('p-order-filter').querySelectorAll('button').forEach(b => b.onclick = () => {
  FILTER = b.dataset.f; $('p-order-filter').querySelectorAll('button').forEach(x => x.classList.toggle('active', x === b)); renderOrders();
});

// ------------------------------------------------------------ order ticket
function setSide(side) {
  TICKET.side = side;
  $('t-form').classList.toggle('sell', side === 'SELL');
  document.querySelectorAll('.ticket-side button').forEach(b => b.classList.toggle('active', b.dataset.side === side));
  $('t-submit').textContent = side === 'BUY' ? 'Buy' : 'Sell';
  estimate();
}
async function openTicket(symbol, side = 'BUY', preset = {}) {
  symbol = String(symbol || '').toUpperCase().replace(/\.NS$/, '');
  if (!/^[A-Z0-9&-]{1,20}$/.test(symbol)) return toast('Pick an NSE symbol from the watchlist first');
  TICKET = {symbol, side, quote: null};
  $('t-sym').textContent = symbol; $('t-name').textContent = window.practice ? 'Reading the price…' : 'Loading live quote…'; $('t-ltp').textContent = '—'; $('t-chg').textContent = ''; $('t-book').textContent = '';
  $('t-msg').textContent = ''; $('t-msg').className = 'msg';
  if (preset.product) $('t-product').value = preset.product;
  $('t-bracket').hidden = !window.practice || !!preset.qty; ['t-stop', 't-stop-pct', 't-target', 't-target-pct'].forEach(id => $(id).value = '');
  $('t-qty').value = preset.qty || 1; $('t-type').value = 'MARKET'; $('t-price').value = ''; $('t-price').disabled = true;
  $('ticket').hidden = false; setSide(side); $('t-qty').focus(); $('t-qty').select();
  try {
    const q = await api('/quote/' + encodeURIComponent(symbol)); if (TICKET.symbol !== symbol) return;
    TICKET.quote = q;
    $('t-name').textContent = q.name + ' · ' + q.source + (q.fresh ? '' : ' · market closed or quote stale');
    $('t-ltp').textContent = inr(q.ltp); $('t-chg').textContent = q.change_pct == null ? '' : (q.change_pct > 0 ? '+' : '') + fmt(q.change_pct) + '%'; $('t-chg').className = cls(q.change_pct);
    $('t-book').textContent = (q.bid || q.ask ? `Bid ${fmt(q.bid)} · Ask ${fmt(q.ask)}` : window.practice ? 'Bid and ask are not available for past days' : 'Order book unavailable') + ` · tick ₹${tickSize(q.ltp)}`;
    if (!q.fresh) { $('t-type').value = 'LIMIT'; $('t-price').disabled = false; $('t-price').value = q.ltp.toFixed(2); }
    estimate();
  } catch (e) { $('t-name').textContent = e.message; }
}
// NSE tick by price band (mirrors app/nse_ticks.py); the server makes the final check
const tickSize = p => p < 250 ? '0.01' : p < 1000 ? '0.05' : p < 5000 ? '0.10' : p < 10000 ? '0.50' : p < 20000 ? '1.00' : '5.00';
const closeTicket = () => { $('ticket').hidden = true; TICKET.symbol = null; };
let estTimer = null;
function estimate() { clearTimeout(estTimer); estTimer = setTimeout(runEstimate, 150); }
function body() {
  const limit = $('t-type').value === 'LIMIT' ? Number($('t-price').value) : null;
  return {symbol: TICKET.symbol, side: TICKET.side, qty: Math.floor(Number($('t-qty').value)), order_type: $('t-type').value, product: $('t-product').value, limit_price: limit || null,
    ...($('t-bracket').hidden ? {} : {stop_points: Number($('t-stop').value) || null, target_points: Number($('t-target').value) || null})};
}
// stop and target: points and percent are two views of one distance from the price
const refPrice = () => ($('t-type').value === 'LIMIT' && Number($('t-price').value)) || TICKET.quote?.ltp;
for (const id of ['t-stop', 't-target']) {
  $(id).oninput = () => { const p = refPrice(), v = Number($(id).value); $(id + '-pct').value = p && v ? (v / p * 100).toFixed(2) : ''; estimate(); };
  $(id + '-pct').oninput = () => { const p = refPrice(), v = Number($(id + '-pct').value); $(id).value = p && v ? (p * v / 100).toFixed(2) : ''; estimate(); };
}
async function runEstimate() {
  const b = body(); if (!TICKET.symbol || !TICKET.quote || !(b.qty > 0) || (b.order_type === 'LIMIT' && !b.limit_price)) { $('t-est').innerHTML = ''; return; }
  try {
    const e = await api('/estimate', {method: 'POST', body: b});
    const buy = b.side === 'BUY', mis = b.product === 'MIS';
    const what = e.closes && e.opens ? `Closes ${e.closes}, then opens a ${buy ? 'long' : 'short'} of ${e.opens}` : e.closes ? `Closes ${e.closes} of your ${e.position > 0 ? 'long' : 'short'} position` : buy ? `Opens a long of ${e.opens}` : `Opens a short of ${e.opens}`;
    const warn = e.short_blocked ? (b.product === 'CNC' ? 'Delivery (CNC) cannot be sold short; you can sell ' + fmt(e.sellable, 0) + '. Use Intraday (MIS) to short.' : 'Short selling is switched off on the admin page.')
      : e.balance_after < 0 ? 'Not enough balance for this order.' : '';
    $('t-est').innerHTML = `<span>${b.order_type === 'MARKET' ? (window.practice ? 'Expected price' : 'Expected price (' + (buy ? 'ask' : 'bid') + ')') : 'Limit price'}</span><b>${inr(e.price)}</b>
      <span>Order value</span><b>${inr(e.value)}</b><span>Effect</span><b>${esc(what)}</b>
      ${e.opens ? `<span>${mis ? `Margin (${e.leverage}x intraday)` : 'Paid in full (delivery)'}</span><b>${inr(e.margin)}</b>` : ''}
      <span title="${esc(e.charges_text)}">Charges (${mis ? 'intraday' : 'delivery'})</span><b>${inr(e.charges)}</b>
      <span>Needed now</span><b>${inr(e.need)}</b>
      <span>Available balance</span><b>${inr(e.available)}</b><span>Balance after order</span><b class="${e.balance_after < 0 ? 'down' : ''}">${inr(e.balance_after)}</b>
      <span>Max quantity ${mis ? 'at ' + e.leverage + 'x' : 'you can buy'}</span><b>${fmt(e.max_buy_qty, 0)}</b>
      ${[['stop_points', 'Stop loss', -1], ['target_points', 'Target', 1]].filter(([k]) => b[k]).map(([k, t, s]) => { const at = e.price + (buy ? s : -s) * b[k]; return `<span>${t} at about</span><b class="${s > 0 ? 'up' : 'down'}">${inr(at)} (${s > 0 ? '+' : '−'}₹${fmt(b[k] * b.qty)})</b>`; }).join('')}
      ${warn ? `<div class="warn-row">${esc(warn)}</div>` : ''}`;
  } catch (e) { $('t-est').innerHTML = `<div class="warn-row">${esc(e.message)}</div>`; }
}
document.querySelectorAll('.ticket-side button').forEach(b => b.onclick = () => setSide(b.dataset.side));
$('t-type').onchange = () => { const lim = $('t-type').value === 'LIMIT'; $('t-price').disabled = !lim; if (lim && !$('t-price').value && TICKET.quote) $('t-price').value = TICKET.quote.ltp.toFixed(2); estimate(); };
['t-qty', 't-price', 't-product'].forEach(id => $(id).addEventListener('input', estimate));
$('t-close').onclick = closeTicket;
$('ticket').onclick = e => { if (e.target === $('ticket')) closeTicket(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('ticket').hidden) closeTicket(); });
$('t-form').onsubmit = async e => {
  e.preventDefault();
  const b = body(), btn = $('t-submit'); btn.disabled = true; $('t-msg').className = 'msg'; $('t-msg').textContent = 'Placing paper order…';
  try {
    const res = await api('/orders', {method: 'POST', body: b});
    const o = res.order; render(res.state); closeTicket();
    toast(o.status === 'COMPLETE' ? `${o.side === 'BUY' ? 'Bought' : 'Sold'} ${o.qty} ${o.symbol} at ₹${fmt(o.fill_price)} · charges ₹${fmt(o.charges)}`
      : `Limit order #${o.id} placed: ${o.side} ${o.qty} ${o.symbol} at ₹${fmt(o.limit_price)} (waiting in the order book)`);
  } catch (err) { $('t-msg').className = 'msg err'; $('t-msg').textContent = err.message; }
  btn.disabled = false;
};

// ------------------------------------------------------------ actions
window.addEventListener('paper:order', e => openTicket(e.detail.symbol, e.detail.side));
$('p-new').onclick = () => openTicket(document.getElementById('c-symbol')?.value || 'RELIANCE', 'BUY');
$('p-chip').onclick = showPaperTab;
$('p-exit-all').onclick = async () => {
  if (!STATE?.positions.length || !confirm(`Exit all ${STATE.positions.length} position(s) at market?`)) return;
  for (const p of STATE.positions) {
    try { await api('/orders', {method: 'POST', body: {symbol: p.symbol, side: p.qty > 0 ? 'SELL' : 'BUY', qty: Math.abs(p.qty), order_type: 'MARKET', product: p.product}}); }
    catch (err) { toast(`${p.symbol}: ${err.message}`); }
  }
  refresh();
};
$('p-csv').onclick = () => {
  const rows = [['time', 'symbol', 'side', 'product', 'qty', 'price', 'value', 'charges', 'realized', 'order_id'],
    ...(STATE?.trades || []).map(t => [t.time, t.symbol, t.side, t.product, t.qty, t.price, t.value, t.charges, t.realized, t.order_id])];
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([rows.map(r => r.join(',')).join('\n')], {type: 'text/csv'}));
  a.download = window.practice ? 'practice-trades.csv' : 'paper-trades.csv'; a.click(); URL.revokeObjectURL(a.href);
};

refresh();
addEventListener('practice:tick', refresh);
setInterval(() => { if (!document.hidden) refresh(); }, 5000);
