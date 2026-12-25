// Drawing tools. Points are stored as {t: bar time in ms, p: price}, so a drawing stays put on every timeframe.
export const TOOLS = {
  trend: { name: 'Trend line', n: 2, key: 'Alt+T' }, ray: { name: 'Ray', n: 2 }, hline: { name: 'Horizontal line', n: 1, key: 'Alt+H' }, hray: { name: 'Horizontal ray', n: 1, key: 'Alt+J' }, vline: { name: 'Vertical line', n: 1, key: 'Alt+V' },
  rect: { name: 'Rectangle', n: 2 }, fib: { name: 'Fib retracement', n: 2, key: 'Alt+F' }, long: { name: 'Long position', n: 1 }, short: { name: 'Short position', n: 1 }, brush: { name: 'Brush', free: true }, text: { name: 'Text', n: 1 }, change: { name: '% change between two points', n: 2, key: 'Alt+C' }, measure: { name: 'Measure', n: 2, once: true, key: 'Shift + click' },
};
const FIB = [[0, '#787b86'], [0.236, '#f23645'], [0.382, '#ff9800'], [0.5, '#4caf50'], [0.618, '#089981'], [0.786, '#00bcd4'], [1, '#787b86'], [1.618, '#2962ff']];
const rgba = (hex, a) => `rgba(${[1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(',')},${a})`;
const segDist = (x, y, a, b) => { const dx = b.x - a.x, dy = b.y - a.y, k = Math.max(0, Math.min(1, ((x - a.x) * dx + (y - a.y) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(x - a.x - k * dx, y - a.y - k * dy); };

// c: {x(t), y(p), w, h, price(p), bars(a, b), theme, selected, hidden}
export function draw(ctx, d, c) {
  const pts = d.pts.map(q => ({ x: c.x(q.t), y: c.y(q.p) })); if (pts.some(q => q.x == null || q.y == null)) return;
  const [a, b] = pts, col = d.color; ctx.save(); ctx.strokeStyle = ctx.fillStyle = col; ctx.lineWidth = d.width || 1; ctx.setLineDash(d.dash ? [6, 4] : []); ctx.font = c.font; ctx.textBaseline = 'middle';
  const line = (x1, y1, x2, y2) => { ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); };
  const pill = (text, x, y, bg, align = 'center') => { const lines = [].concat(text), w = Math.max(...lines.map(t => ctx.measureText(t).width)) + 16, h = lines.length * 16 + 8; x = align === 'center' ? x - w / 2 : x; ctx.fillStyle = bg; ctx.beginPath(); ctx.roundRect(x, y, w, h, 4); ctx.fill(); ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; lines.forEach((t, i) => ctx.fillText(t, x + w / 2, y + 12 + i * 16)); ctx.textAlign = 'left'; };
  if (d.type === 'trend') line(a.x, a.y, b.x, b.y);
  else if (d.type === 'ray') { const k = b.x === a.x && b.y === a.y ? 1 : 5000 / Math.hypot(b.x - a.x, b.y - a.y); line(a.x, a.y, a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k); }
  else if (d.type === 'hline') line(0, a.y, c.w, a.y); else if (d.type === 'hray') line(a.x, a.y, c.w, a.y); else if (d.type === 'vline') line(a.x, 0, a.x, c.h);
  else if (d.type === 'rect') { const r = [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y)]; ctx.fillStyle = rgba(col, .15); ctx.fillRect(...r); ctx.strokeRect(...r); }
  else if (d.type === 'fib') { ctx.setLineDash([4, 4]); ctx.strokeStyle = c.muted; line(a.x, a.y, b.x, b.y); ctx.setLineDash([]); const x1 = Math.min(a.x, b.x), x2 = Math.max(a.x, b.x); let prev = null;
    for (const [lv, k] of FIB) { const p = d.pts[1].p + (d.pts[0].p - d.pts[1].p) * lv, y = c.y(p); if (prev != null) { ctx.fillStyle = rgba(k, .08); ctx.fillRect(x1, Math.min(prev, y), x2 - x1, Math.abs(y - prev)); } ctx.strokeStyle = ctx.fillStyle = k; line(x1, y, x2, y); ctx.textAlign = 'right'; ctx.fillText(`${lv} (${c.price(p)})`, x1 - 6, y); ctx.textAlign = 'left'; prev = y; } }
  else if (d.type === 'long' || d.type === 'short') { const [e, t, s] = pts, x2 = t.x, w = x2 - e.x, E = d.pts[0].p, T = d.pts[1].p, S = d.pts[2].p, pc = v => (Math.abs(v - E) / E * 100).toFixed(2) + '%';
    ctx.fillStyle = 'rgba(8,153,129,.2)'; ctx.fillRect(e.x, Math.min(e.y, t.y), w, Math.abs(t.y - e.y)); ctx.fillStyle = 'rgba(242,54,69,.2)'; ctx.fillRect(e.x, Math.min(e.y, s.y), w, Math.abs(s.y - e.y)); ctx.strokeStyle = c.muted; line(e.x, e.y, x2, e.y);
    const mid = e.x + w / 2, up = t.y < e.y; pill(`Target ${c.price(T)} (${pc(T)})`, mid, up ? t.y - 28 : t.y + 4, '#089981'); pill(`Stop ${c.price(S)} (${pc(S)})`, mid, up ? s.y + 4 : s.y - 28, '#f23645'); if (Math.abs(t.y - e.y) > 34) pill(`Entry ${c.price(E)} · Risk/reward 1 : ${(Math.abs(T - E) / Math.abs(E - S) || 0).toFixed(2)}`, mid, e.y - 12, '#50535e'); }
  else if (d.type === 'measure') { const up = d.pts[1].p >= d.pts[0].p, k = up ? '#2962ff' : '#f23645', diff = d.pts[1].p - d.pts[0].p; ctx.fillStyle = rgba(k, .15); ctx.fillRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y)); ctx.strokeStyle = k; const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2; line(mx, a.y, mx, b.y); line(a.x, my, b.x, my);
    pill([`${diff > 0 ? '+' : ''}${c.price(diff)} (${(diff / d.pts[0].p * 100).toFixed(2)}%)`, c.span(d.pts[0].t, d.pts[1].t)], mx, up ? Math.min(a.y, b.y) - 46 : Math.max(a.y, b.y) + 6, k); }
  else if (d.type === 'change') { const diff = d.pts[1].p - d.pts[0].p, k = diff < 0 ? '#f23645' : '#089981', sign = diff < 0 ? '−' : '+'; ctx.strokeStyle = ctx.fillStyle = k; ctx.lineWidth = 2; line(a.x, a.y, b.x, b.y); for (const q of [a, b]) { ctx.beginPath(); ctx.arc(q.x, q.y, 4, 0, 7); ctx.fill(); }
    ctx.font = `600 13px ${c.family}`; const text = [`${sign}${Math.abs(diff / d.pts[0].p * 100).toFixed(2)}%`, `${sign}${c.price(Math.abs(diff))} points`], half = Math.max(...text.map(t => ctx.measureText(t).width)) / 2 + 12; pill(text, Math.max(half, Math.min(c.w - half, b.x)), Math.max(4, Math.min(c.h - 44, diff < 0 ? b.y + 10 : b.y - 50)), k); }
  else if (d.type === 'text') { ctx.font = `14px ${c.family}`; ctx.fillText(d.text, a.x, a.y); d._w = ctx.measureText(d.text).width; }
  else if (d.type === 'brush') { ctx.lineJoin = ctx.lineCap = 'round'; ctx.beginPath(); pts.forEach((q, i) => i ? ctx.lineTo(q.x, q.y) : ctx.moveTo(q.x, q.y)); ctx.stroke(); }
  if (c.selected) { ctx.setLineDash([]); ctx.lineWidth = 1.5; for (const q of handles(d, pts, c)) { ctx.beginPath(); ctx.arc(q.x, q.y, 5, 0, 7); ctx.fillStyle = c.bg; ctx.strokeStyle = '#2962ff'; ctx.fill(); ctx.stroke(); } }
  ctx.restore();
}
function handles(d, pts, c) { if (d.type === 'brush') return pts.length ? [pts[0], pts.at(-1)] : []; if (d.type === 'hline') return [{ x: c.w / 2, y: pts[0].y }]; if (d.type === 'vline') return [{ x: pts[0].x, y: c.h / 2 }]; return pts; }
// what is under the cursor: a point index, 'body' or null
export function hit(d, x, y, c, selected) {
  const pts = d.pts.map(q => ({ x: c.x(q.t), y: c.y(q.p) })); if (pts.some(q => q.x == null || q.y == null)) return null;
  if (selected && d.type !== 'brush') { const i = handles(d, pts, c).findIndex(q => Math.hypot(q.x - x, q.y - y) < 9); if (i >= 0) return i; }
  const [a, b] = pts, box = (p, q) => x >= Math.min(p.x, q.x) - 3 && x <= Math.max(p.x, q.x) + 3 && y >= Math.min(p.y, q.y) - 3 && y <= Math.max(p.y, q.y) + 3, near = 6; let on = false;
  if (d.type === 'trend' || d.type === 'change') on = segDist(x, y, a, b) < near; else if (d.type === 'ray') { const k = 5000 / (Math.hypot(b.x - a.x, b.y - a.y) || 1); on = segDist(x, y, a, { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k }) < near; }
  else if (d.type === 'hline') on = Math.abs(y - a.y) < near; else if (d.type === 'hray') on = Math.abs(y - a.y) < near && x > a.x - near; else if (d.type === 'vline') on = Math.abs(x - a.x) < near;
  else if (d.type === 'rect' || d.type === 'fib' || d.type === 'measure') on = box(a, b); else if (d.type === 'long' || d.type === 'short') on = box({ x: a.x, y: pts[1].y }, { x: pts[1].x, y: pts[2].y });
  else if (d.type === 'text') on = x > a.x - 4 && x < a.x + (d._w || 60) + 4 && Math.abs(y - a.y) < 12; else if (d.type === 'brush') on = pts.some((q, i) => i && segDist(x, y, pts[i - 1], q) < near);
  return on ? 'body' : null;
}
