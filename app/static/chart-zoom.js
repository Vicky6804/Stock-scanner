// Shared zoom and pan for canvas price charts.
//   wheel / trackpad pinch  -> zoom around the cursor
//   horizontal scroll, drag -> pan
//   two-finger pinch (touch)-> zoom
//   double-click, "0"       -> reset;  "+" / "-" -> zoom in / out
// The chart keeps its own data and drawing; it tells the helper how many bars it has, where its plot area is,
// and redraws when the visible window [from, to) changes.
let styled = false;
function injectStyle() {
  if (styled) return; styled = true;
  const css = document.createElement('style');
  css.textContent = `.cz-controls{position:absolute;top:8px;right:76px;display:flex;gap:2px;z-index:3;background:var(--panel,rgba(20,22,28,.85));border:1px solid var(--line,rgba(128,128,128,.3));border-radius:8px;padding:2px;opacity:.55;transition:opacity .15s}
.cz-host:hover .cz-controls,.cz-controls:focus-within{opacity:1}
.cz-controls button{border:0;background:none;color:inherit;width:26px;height:24px;border-radius:6px;cursor:pointer;font:600 14px/1 system-ui;padding:0}
.cz-controls button:hover{background:var(--soft,rgba(128,128,128,.18))}
.cz-controls span{font:11px system-ui;opacity:.7;padding:0 6px;align-self:center;white-space:nowrap}`;
  document.head.append(css);
}

export function attachZoom(canvas, opts) {
  const minBars = opts.minBars ?? 10;
  const total = () => opts.total() || 0;
  const bounds = () => opts.plotBounds?.() ?? {left: 0, right: canvas.getBoundingClientRect().width};
  let view = null;               // null = everything
  // a chart may keep its own window state: opts.getView() -> [from, to], opts.setView(from, to)
  const get = () => opts.getView ? opts.getView() : (view ?? [0, total()]);

  function set(from, to) {
    const n = total();
    if (!n) return;
    let span = Math.max(Math.min(minBars, n), Math.min(n, to - from));
    from = Math.max(0, Math.min(from, n - span));
    const next = [Math.round(from), Math.round(from + span)];
    if (opts.setView) opts.setView(...next);
    view = next[0] === 0 && next[1] === n ? null : next;
    opts.onChange?.(get());
    opts.redraw();
    label();
  }
  function zoomAt(factor, clientX) {
    const n = total(); if (!n) return;
    const [f, t] = get(), span = t - f, {left, right} = bounds();
    const r = canvas.getBoundingClientRect();
    const frac = clientX == null ? 1 : Math.min(1, Math.max(0, (clientX - r.left - left) / Math.max(1, right - left)));
    const ns = Math.max(Math.min(minBars, n), Math.min(n, span * factor));
    const anchor = f + frac * span;
    set(anchor - frac * ns, anchor - frac * ns + ns);
  }
  function panPixels(dx) {
    const [f, t] = get(), {left, right} = bounds();
    const perBar = Math.max(1e-6, (right - left) / Math.max(1, t - f));
    set(f - dx / perBar, t - dx / perBar);
  }
  const reset = () => { view = null; if (opts.setView) opts.setView(0, total()); opts.onChange?.(get()); opts.redraw(); label(); };

  canvas.addEventListener('wheel', e => {
    if (!total()) return;
    e.preventDefault();
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return panPixels(-e.deltaX);
    const factor = e.ctrlKey ? Math.exp(e.deltaY * 0.01) : (e.deltaY > 0 ? 1.2 : 1 / 1.2);  // ctrlKey = trackpad pinch
    zoomAt(factor, e.clientX);
  }, {passive: false});

  // drag to pan; pinch on touch screens
  const touches = new Map(); let drag = null, moved = false, pinch = null;
  canvas.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    touches.set(e.pointerId, e.clientX);
    if (touches.size === 2) {
      const [a, b] = [...touches.values()];
      pinch = {dist: Math.abs(a - b) || 1, view: get(), mid: (a + b) / 2}; drag = null; return;
    }
    drag = {x: e.clientX, last: e.clientX}; moved = false;
  });
  canvas.addEventListener('pointermove', e => {
    if (!touches.has(e.pointerId)) return;
    touches.set(e.pointerId, e.clientX);
    if (pinch && touches.size === 2) {
      const [a, b] = [...touches.values()]; const d = Math.abs(a - b) || 1;
      view = pinch.view[0] === 0 && pinch.view[1] === total() ? null : pinch.view;
      if (opts.setView) opts.setView(...pinch.view);
      zoomAt(pinch.dist / d, pinch.mid); moved = true; return;
    }
    if (!drag) return;
    if (!moved && Math.abs(e.clientX - drag.x) < 5) return;
    if (!moved) { moved = true; canvas.setPointerCapture?.(e.pointerId); canvas.style.cursor = 'grabbing'; }
    panPixels(e.clientX - drag.last); drag.last = e.clientX;
  });
  const end = e => {
    touches.delete(e.pointerId);
    if (touches.size < 2) pinch = null;
    if (!touches.size) { drag = null; canvas.style.cursor = ''; }
  };
  canvas.addEventListener('pointerup', end); canvas.addEventListener('pointercancel', end);
  // a drag must not also count as a click on the chart
  canvas.addEventListener('click', e => { if (moved) { e.stopImmediatePropagation(); e.preventDefault(); moved = false; } }, true);
  canvas.addEventListener('dblclick', e => { e.preventDefault(); reset(); opts.onDoubleClick?.(); });
  canvas.addEventListener('keydown', e => {
    const k = {'+': () => zoomAt(1 / 1.3), '=': () => zoomAt(1 / 1.3), '-': () => zoomAt(1.3), '_': () => zoomAt(1.3), '0': reset}[e.key];
    if (k) { e.preventDefault(); k(); }
  });
  canvas.style.touchAction = 'pan-y';

  // on-chart buttons
  let hint = null;
  const host = opts.host ?? canvas.parentElement;
  if (host) {
    injectStyle();
    if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
    host.classList.add('cz-host');
    const box = document.createElement('div'); box.className = 'cz-controls';
    box.innerHTML = '<span></span><button type="button" title="Zoom out (−)" aria-label="Zoom out">−</button><button type="button" title="Zoom in (+)" aria-label="Zoom in">+</button><button type="button" title="Reset zoom (double-click chart)" aria-label="Reset zoom">⟲</button>';
    const [s, out, inn, rst] = box.children; hint = s;
    out.onclick = () => zoomAt(1.4); inn.onclick = () => zoomAt(1 / 1.4); rst.onclick = reset;
    host.append(box);
  }
  function label() { if (hint) { const [f, t] = get(), n = total(); hint.textContent = (opts.getView ? get()[1] - get()[0] < total() : view) ? `${t - f} of ${n} bars` : 'Scroll to zoom · drag to pan'; } }
  label();

  return {
    view: get,
    reset: () => { view = null; label(); },   // call when new data loads (no redraw)
    zoomIn: () => zoomAt(1 / 1.4), zoomOut: () => zoomAt(1.4),
    set,
  };
}
