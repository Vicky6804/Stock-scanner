// Charges setting (shared by the algo form and the paper-trading admin page) with a live cost example.
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const inr = n => '₹' + Number(n).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
export const DEFAULT_CHARGES = {enabled: true, brokerage: 'discount', brokerage_value: 20, statutory: true};

export function chargesForm(el, cfg) {
  cfg = {...DEFAULT_CHARGES, ...(cfg || {})};
  el.innerHTML = `
    <div class="ch-row">
      <label class="chk"><input type="checkbox" data-c="enabled"> Apply charges</label>
      <select data-c="brokerage" title="How brokerage is charged on each executed order">
        <option value="discount">Discount broker (Zerodha / Dhan): ₹20 or 0.03% per intraday order, whichever is lower; ₹0 delivery</option>
        <option value="flat">Flat ₹ per order</option>
        <option value="percent">% of order value</option>
        <option value="zero">No brokerage</option>
      </select>
      <input type="number" data-c="brokerage_value" step="any" min="0" title="₹ per order (flat) or % of order value">
    </div>
    <label class="chk ch-stat"><input type="checkbox" data-c="statutory"> Taxes and exchange fees: STT, NSE transaction charge, SEBI fee, GST, stamp duty, DP charge on delivery sells</label>
    <div class="ch-preview"></div>`;
  const q = k => el.querySelector(`[data-c="${k}"]`);
  q('enabled').checked = cfg.enabled; q('brokerage').value = cfg.brokerage; q('brokerage_value').value = cfg.brokerage_value; q('statutory').checked = cfg.statutory;
  let timer = null;
  const sync = () => {
    const c = readCharges(el);
    el.classList.toggle('ch-off', !c.enabled);
    q('brokerage_value').hidden = !['flat', 'percent'].includes(c.brokerage);
    q('brokerage_value').placeholder = c.brokerage === 'flat' ? '₹ per order' : '% per order';
    clearTimeout(timer); timer = setTimeout(() => preview(el, c), 200);
  };
  el.querySelectorAll('[data-c]').forEach(x => x.addEventListener(x.type === 'checkbox' || x.tagName === 'SELECT' ? 'change' : 'input', sync));
  sync();
}

export function readCharges(el) {
  const q = k => el.querySelector(`[data-c="${k}"]`);
  if (!q('enabled')) return {...DEFAULT_CHARGES};
  return {enabled: q('enabled').checked, brokerage: q('brokerage').value,
    brokerage_value: Math.max(0, Number(q('brokerage_value').value) || 0), statutory: q('statutory').checked};
}

async function preview(el, cfg) {
  const out = el.querySelector('.ch-preview');
  try {
    const r = await fetch('/api/nse/charges/preview', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({charges: cfg})});
    const d = await r.json(); if (!r.ok) throw new Error(d.detail?.[0]?.msg || d.detail || r.statusText);
    const line = x => `<tr><td>${esc(x.label)}</td>${d.parts.map(p => `<td>${inr(x.parts[p])}</td>`).join('')}<td><b>${inr(x.total)}</b></td><td>${x.pct.toFixed(3)}%</td></tr>`;
    out.innerHTML = `<div class="muted small">Example round trip (buy, then sell at the same price) on ${inr(d.value)} of a ₹${d.price} share:</div>
      <div class="table-scroll"><table class="ch-table"><thead><tr><th></th>${d.parts.map(p => `<th>${esc(d.names[p])}</th>`).join('')}<th>Total</th><th>of value</th></tr></thead>
      <tbody>${line(d.intraday)}${line(d.delivery)}</tbody></table></div>`;
  } catch (e) { out.innerHTML = `<div class="msg err">${esc(e.message)}</div>`; }
}
