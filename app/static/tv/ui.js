// Small interface kit shared by the chart: icons, menus, dialogs and saved preferences.
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const store = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem('tv.' + key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem('tv.' + key, JSON.stringify(value)); } catch { /* private window: kept for this visit only */ } },
};
const P = {
  search: '<circle cx="8.5" cy="8.5" r="5"/><path d="m12.5 12.5 4 4"/>', down: '<path d="m6 8 4 4 4-4"/>', close: '<path d="m5 5 10 10M15 5 5 15"/>', check: '<path d="m4 10 4 4 8-8"/>',
  candles: '<path d="M6 3v3m0 8v3M14 2v4m0 6v4"/><rect x="4" y="6" width="4" height="8"/><rect x="12" y="6" width="4" height="6"/>', hollow: '<path d="M6 3v3m0 8v3M14 2v4m0 6v4"/><rect x="4" y="6" width="4" height="8"/><rect x="12" y="6" width="4" height="6" fill="currentColor"/>',
  bars: '<path d="M6 3v14M6 6H3m3 8h3M14 3v14m0-12h3m-3 9h-3"/>', line: '<path d="m2 14 5-6 4 4 7-8"/>', area: '<path d="m2 12 5-6 4 4 7-6"/><path d="M2 16h1m2 0h1m2 0h1m2 0h1m2 0h1m2 0h1M5 13h1m2-1h1m3 1h1m2-2h1"/>', base: '<path d="M2 10h2m2 0h2m2 0h2m2 0h2M2 14l4-8 5 9 6-10"/>', heikin: '<rect x="3" y="9" width="4" height="6"/><rect x="8" y="6" width="4" height="6"/><rect x="13" y="3" width="4" height="6"/>',
  fx: '<path d="M3 16c3 0 3-2 3.5-5S8 4 11 4M4 9h5M11 10l6 6m0-6-6 6"/>', gear: '<circle cx="10" cy="10" r="2.6"/><path d="M10 2.500v2.200M10 15.300v2.200M2.5 10h2.200M15.3 10h2.200M4.7 4.700l1.6 1.600M13.7 13.700l1.6 1.600M15.3 4.700l-1.6 1.600M6.3 13.700l-1.6 1.6"/>', full: '<path d="M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4"/>', camera: '<path d="M3 6h3l1.5-2h5L14 6h3v10H3z"/><circle cx="10" cy="11" r="3"/>',
  undo: '<path d="M7 4 3 8l4 4M3 8h9a4 4 0 0 1 0 8H9"/>', redo: '<path d="m13 4 4 4-4 4m4-4H8a4 4 0 0 0 0 8h3"/>', replay: '<path d="m9 5-6 5 6 5zM17 5l-6 5 6 5z"/>', play: '<path d="m6 4 10 6-10 6z"/>', pause: '<path d="M7 4v12M13 4v12"/>', step: '<path d="m4 4 8 6-8 6zM15 4v12"/>',
  eye: '<path d="M2 10s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5z"/><circle cx="10" cy="10" r="2.2"/>', eyeoff: '<path d="M2 10s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5zM3 17 17 3"/>', trash: '<path d="M4 6h12M8 6V4h4v2M6 6l1 11h6l1-11M9 9v5m2-5v5"/>', star: '<path d="m10 3 2.2 4.6 5 .7-3.6 3.5.9 5L10 14.400l-4.5 2.4.9-5L2.8 8.300l5-.7z"/>', plus: '<path d="M10 4v12M4 10h12"/>', calendar: '<path d="M3 5h14v12H3zM3 9h14M7 3v4m6-4v4"/>',
  cross: '<path d="M10 2v6m0 4v6M2 10h6m4 0h6"/>', trend: '<path d="m5.5 14.5 9-9"/><circle cx="4" cy="16" r="1.7"/><circle cx="16" cy="4" r="1.7"/>', ray: '<path d="m5.5 14.5 12-12"/><circle cx="4" cy="16" r="1.7"/><circle cx="11" cy="9" r="1.7"/>', hline: '<path d="M2 10h6m4 0h6"/><circle cx="10" cy="10" r="1.7"/>', hray: '<path d="M6 10h12"/><circle cx="4" cy="10" r="1.7"/>', vline: '<path d="M10 2v6m0 4v6"/><circle cx="10" cy="10" r="1.7"/>', rect: '<rect x="4" y="5" width="12" height="10"/><circle cx="4" cy="5" r="1.5"/><circle cx="16" cy="15" r="1.5"/>',
  fib: '<path d="M3 4h14M3 8h14M3 12h14M3 16h14"/>', long: '<rect x="3" y="3" width="14" height="7"/><path d="M3 10v6h14v-6M10 8V5m-1.5 1.500L10 5l1.5 1.5"/>', short: '<rect x="3" y="10" width="14" height="7"/><path d="M3 10V4h14v6M10 12v3m-1.5-1.500L10 15l1.5-1.5"/>', change: '<path d="m5.3 13.7 9.400-7.400"/><circle cx="4" cy="15" r="1.7"/><circle cx="16" cy="5" r="1.7"/><path d="M4 6h5M6.5 3.500v5"/>', measure: '<path d="M4 3v14M16 3v14M4 10h12M7 7l-3 3 3 3M13 7l3 3-3 3"/>', text: '<path d="M4 5V4h12v1M10 4v12M8 16h4"/>', brush: '<path d="M3 16c4 1 3-4 6-3s-1 5 3 3 1-8 5-12"/>',
  magnet: '<path d="M4 3v7a6 6 0 0 0 12 0V3h-4v7a2 2 0 0 1-4 0V3zM4 6h4m4 0h4"/>', reset: '<path d="M4 10a6 6 0 1 0 2-4.500M4 3v3.500h3.5"/>', list: '<path d="M3 5h14M3 10h14M3 15h14"/>',
};
export const icon = name => `<svg class="tvi" viewBox="0 0 20 20" aria-hidden="true">${P[name] || ''}</svg>`;
export function el(tag, cls = '', html = '') { const e = document.createElement(tag); if (cls) e.className = cls; if (html) e.innerHTML = html; if (tag === 'button') e.type = 'button'; return e; }

let open = null;
export function closeMenu() { open?.remove(); open = null; }
// items: {label, icon, hint, active, danger, run} | {head} | '-'
export function menu(at, items) {
  closeMenu(); const m = el('div', 'tvc tvc-pop tvc-menu'); m.dataset.noHelp = ''; m.setAttribute('role', 'menu');
  for (const it of items.filter(Boolean)) {
    if (it === '-') { m.append(el('div', 'tvc-hr')); continue; } if (it.head) { m.append(el('div', 'tvc-head', esc(it.head))); continue; }
    const b = el('button', 'tvc-item' + (it.active ? ' on' : '') + (it.danger ? ' danger' : ''), `${it.icon ? icon(it.icon) : '<i></i>'}<span>${esc(it.label)}</span>${it.hint ? `<kbd>${esc(it.hint)}</kbd>` : ''}`);
    b.setAttribute('role', 'menuitem'); b.onclick = () => { closeMenu(); it.run(); }; m.append(b);
  }
  place(m, at); return m;
}
function place(m, at) {
  document.body.append(m); open = m;
  const r = at.getBoundingClientRect ? at.getBoundingClientRect() : { left: at.x, bottom: at.y, top: at.y }, w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(4, Math.min(r.left, innerWidth - w - 4)) + 'px'; m.style.top = (r.bottom + h + 6 > innerHeight ? Math.max(4, r.top - h - 4) : r.bottom + 4) + 'px';
}
addEventListener('pointerdown', e => { if (open && !open.contains(e.target)) closeMenu(); }, true);
addEventListener('keydown', e => { if (e.key === 'Escape') closeMenu(); });
addEventListener('blur', closeMenu);

export function dialog(title, { cls = '', onClose } = {}) {
  const back = el('div', 'tvc tvc-back'), box = el('div', 'tvc-dialog ' + cls, `<header><h2>${esc(title)}</h2><button type="button" class="tvc-icon" aria-label="Close">${icon('close')}</button></header><div class="tvc-body"></div>`), before = document.activeElement;
  back.dataset.noHelp = ''; box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-label', title); back.append(box); document.body.append(back);
  const close = () => { if (!back.isConnected) return; back.remove(); removeEventListener('keydown', key, true); onClose?.(); before?.focus?.({ preventScroll: true }); };
  const key = e => { if (e.key === 'Escape' && !open) { e.stopPropagation(); close(); }
    if (e.key === 'Tab') { const f = [...box.querySelectorAll('button,input,select,a')].filter(x => x.offsetParent), a = f[0], z = f.at(-1); if (e.shiftKey ? document.activeElement === a : document.activeElement === z) { e.preventDefault(); (e.shiftKey ? z : a)?.focus(); } } };
  addEventListener('keydown', key, true); back.onpointerdown = e => { if (e.target === back) close(); }; box.querySelector('header button').onclick = close;
  return { box, body: box.querySelector('.tvc-body'), close };
}
export const typing = e => /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) || e.target.isContentEditable;
