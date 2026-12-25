// Chart indicators. Formulas match app/nse_algo.py, so a line on the chart is the line a backtest trades on.
// Bars are {t (ms), o, h, l, c, v}. A calc returns one array per plot, null where there is no value yet.
const nul = n => new Array(n).fill(null);
export const sma = (xs, n) => { const out = nul(xs.length); let sum = 0, seen = 0;
  xs.forEach((x, i) => { if (x == null) return; sum += x; seen++; if (seen > n) sum -= xs[i - n]; if (seen >= n) out[i] = sum / n; }); return out; };
export const ema = (xs, n) => { const out = nul(xs.length), k = 2 / (n + 1), seed = []; let prev = null;
  xs.forEach((x, i) => { if (x == null) return; if (prev == null) { seed.push(x); if (seed.length === n) out[i] = prev = seed.reduce((a, b) => a + b, 0) / n; } else out[i] = prev += k * (x - prev); }); return out; };
const wma = (xs, n) => xs.map((_, i) => { if (i < n - 1 || xs[i - n + 1] == null) return null; let s = 0; for (let j = 0; j < n; j++) s += xs[i - j] * (n - j); return s / (n * (n + 1) / 2); });
export const wilder = (xs, n) => { const out = nul(xs.length); let prev = null;
  for (let i = n - 1; i < xs.length; i++) out[i] = prev = prev == null ? xs.slice(0, n).reduce((a, b) => a + b, 0) / n : (prev * (n - 1) + xs[i]) / n; return out; };
export const rsi = (xs, n) => { const out = nul(xs.length); let g = 0, l = 0;
  for (let i = 1; i < xs.length; i++) { const d = xs[i] - xs[i - 1], up = Math.max(d, 0), dn = Math.max(-d, 0);
    if (i <= n) { g += up / n; l += dn / n; if (i < n) continue; } else { g = (g * (n - 1) + up) / n; l = (l * (n - 1) + dn) / n; }
    out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l); } return out; };
const tr = b => b.map((x, i) => i ? Math.max(x.h - x.l, Math.abs(x.h - b[i - 1].c), Math.abs(x.l - b[i - 1].c)) : x.h - x.l);
const roll = (b, n, f) => b.map((_, i) => i < n - 1 ? null : f(b, i - n + 1, i));
const hiOf = (b, a, z) => { let m = -Infinity; for (let i = a; i <= z; i++) if (b[i].h > m) m = b[i].h; return m; };
const loOf = (b, a, z) => { let m = Infinity; for (let i = a; i <= z; i++) if (b[i].l < m) m = b[i].l; return m; };
const zip = (a, b, f) => a.map((x, i) => x == null || b[i] == null ? null : f(x, b[i]));
const hlc3 = x => (x.h + x.l + x.c) / 3;
const SRC = { close: x => x.c, open: x => x.o, high: x => x.h, low: x => x.l, hl2: x => (x.h + x.l) / 2, hlc3, ohlc4: x => (x.o + x.h + x.l + x.c) / 4 };
const src = (b, p) => b.map(SRC[p.source] || SRC.close);
const stdev = (xs, mid, n) => mid.map((m, i) => { if (m == null) return null; let s = 0; for (let j = i - n + 1; j <= i; j++) s += (xs[j] - m) ** 2; return Math.sqrt(s / n); });
const band = (mid, w, k) => [zip(mid, w, (m, x) => m + k * x), zip(mid, w, (m, x) => m - k * x)];

function supertrend(b, n, mult) {
  const a = wilder(tr(b), n), up = nul(b.length), dn = nul(b.length); let ub = null, lb = null, d = 1;
  b.forEach((x, i) => { if (a[i] == null) return; const mid = (x.h + x.l) / 2, u = mid + mult * a[i], l = mid - mult * a[i], pc = i ? b[i - 1].c : x.c;
    ub = ub == null || u < ub || pc > ub ? u : ub; lb = lb == null || l > lb || pc < lb ? l : lb;
    if (d === 1 && x.c < lb) d = -1; else if (d === -1 && x.c > ub) d = 1;
    (d === 1 ? up : dn)[i] = d === 1 ? lb : ub; });
  return { up, dn };
}
function adx(b, n) {
  const p = [0], m = [0];
  for (let i = 1; i < b.length; i++) { const u = b[i].h - b[i - 1].h, d = b[i - 1].l - b[i].l; p.push(u > d && u > 0 ? u : 0); m.push(d > u && d > 0 ? d : 0); }
  const t = wilder(tr(b), n), pdi = zip(wilder(p, n), t, (a, x) => x ? 100 * a / x : null), mdi = zip(wilder(m, n), t, (a, x) => x ? 100 * a / x : null);
  const dx = zip(pdi, mdi, (a, x) => a + x ? 100 * Math.abs(a - x) / (a + x) : null), first = dx.findIndex(x => x != null);
  return { adx: first < 0 ? nul(b.length) : [...nul(first), ...wilder(dx.slice(first).map(x => x ?? 0), n)], pdi, mdi };
}
function vwap(b, ctx, k) {
  const mid = [], up = [], lo = []; let day = null, pv = 0, pv2 = 0, vol = 0;
  b.forEach((x, i) => { const d = ctx.day[i]; if (d !== day || !ctx.intraday) { day = d; pv = pv2 = vol = 0; } const tp = hlc3(x); pv += tp * x.v; pv2 += tp * tp * x.v; vol += x.v;
    const v = vol ? pv / vol : tp, sd = vol ? Math.sqrt(Math.max(pv2 / vol - v * v, 0)) : null; mid.push(v); up.push(sd == null ? null : v + k * sd); lo.push(sd == null ? null : v - k * sd); });
  return { mid, up, lo };
}
// previous day's high, low and close, one value per bar
function prevDay(b, ctx) {
  const out = []; let day = null, cur = null, prev = null;
  b.forEach((x, i) => { if (ctx.day[i] !== day) { prev = cur; cur = { h: x.h, l: x.l, c: x.c }; day = ctx.day[i]; } else { cur.h = Math.max(cur.h, x.h); cur.l = Math.min(cur.l, x.l); cur.c = x.c; } out.push(prev); });
  return out;
}
function orb(b, ctx, minutes) {
  const hi = [], lo = []; let day = null, start = 0, h, l;
  b.forEach((x, i) => { if (ctx.day[i] !== day) { day = ctx.day[i]; start = x.t; h = -Infinity; l = Infinity; }
    const inside = x.t < start + minutes * 60000; if (inside) { h = Math.max(h, x.h); l = Math.min(l, x.l); }
    const done = ctx.intraday && !inside; hi.push(done ? h : null); lo.push(done ? l : null); });
  return { hi, lo };
}
function psar(b, step, max) {
  const out = nul(b.length); if (b.length < 2) return out;
  let up = b[1].c >= b[0].c, af = step, ep = up ? b[0].h : b[0].l, s = up ? b[0].l : b[0].h;
  for (let i = 1; i < b.length; i++) { s += af * (ep - s);
    if (up) { s = Math.min(s, b[i - 1].l, b[Math.max(0, i - 2)].l); if (b[i].l < s) { up = false; s = ep; ep = b[i].l; af = step; } else if (b[i].h > ep) { ep = b[i].h; af = Math.min(max, af + step); } }
    else { s = Math.max(s, b[i - 1].h, b[Math.max(0, i - 2)].h); if (b[i].h > s) { up = true; s = ep; ep = b[i].h; af = step; } else if (b[i].l < ep) { ep = b[i].l; af = Math.min(max, af + step); } }
    out[i] = s; } return out;
}
const shift = (xs, n) => xs.map((_, i) => xs[i - n] ?? null);
const N = (label, v, min = 1, step = 1) => ({ label, v, min, step }), SOURCE = { label: 'Source', v: 'close', options: Object.keys(SRC) };
const L = (label, color, width = 1, more = {}) => ({ label, color, width, ...more });
const C = { blue: '#2962ff', orange: '#ff6d00', red: '#f23645', green: '#089981', purple: '#7e57c2', yellow: '#fbc02d', teal: '#00bcd4', pink: '#e91e63', grey: '#787b86' };

// overlay: drawn on the price. levels: guide lines. fill: shaded area between two plots (or two numbers).
export const INDICATORS = {
  volume: { name: 'Volume', group: 'Volume', about: 'Shares traded in each candle, with its average.', overlay: true, volume: true, inputs: { period: N('MA length', 20) }, plots: { vol: L('Volume', C.grey, 1, { hist: true, updown: true }), ma: L('Volume MA', C.orange, 1, { off: true }) },
    calc: (b, p) => ({ vol: b.map(x => x.v), ma: sma(b.map(x => x.v), p.period) }) },
  ema: { name: 'Moving Average Exponential', short: 'EMA', group: 'Trend', about: 'Average price that reacts faster to recent candles.', overlay: true, inputs: { period: N('Length', 20), source: SOURCE }, plots: { ma: L('EMA', C.blue) }, calc: (b, p) => ({ ma: ema(src(b, p), p.period) }) },
  sma: { name: 'Moving Average Simple', short: 'SMA', group: 'Trend', about: 'Plain average price of the last candles.', overlay: true, inputs: { period: N('Length', 50), source: SOURCE }, plots: { ma: L('SMA', C.orange) }, calc: (b, p) => ({ ma: sma(src(b, p), p.period) }) },
  wma: { name: 'Moving Average Weighted', short: 'WMA', group: 'Trend', about: 'Average that gives the newest candles more weight.', overlay: true, inputs: { period: N('Length', 9), source: SOURCE }, plots: { ma: L('WMA', C.teal) }, calc: (b, p) => ({ ma: wma(src(b, p), p.period) }) },
  hma: { name: 'Hull Moving Average', short: 'HMA', group: 'Trend', about: 'Very smooth average with little delay.', overlay: true, inputs: { period: N('Length', 9, 2), source: SOURCE }, plots: { ma: L('HMA', C.purple) },
    calc: (b, p) => { const x = src(b, p); return { ma: wma(zip(wma(x, Math.max(1, Math.floor(p.period / 2))), wma(x, p.period), (a, c) => 2 * a - c), Math.max(1, Math.round(Math.sqrt(p.period)))) }; } },
  vwap: { name: 'VWAP', group: 'Volume', about: 'Average price paid today, weighted by volume. Restarts every day.', overlay: true, intraday: true, inputs: { mult: N('Band width (σ)', 1, 0.1, 0.1) }, plots: { mid: L('VWAP', C.blue, 2), up: L('Upper band', C.green, 1, { off: true }), lo: L('Lower band', C.green, 1, { off: true }) }, fill: ['up', 'lo', C.green],
    calc: (b, p, ctx) => vwap(b, ctx, p.mult) },
  bb: { name: 'Bollinger Bands', short: 'BB', group: 'Volatility', about: 'Average with bands that widen when price moves more.', overlay: true, inputs: { period: N('Length', 20, 2), mult: N('StdDev', 2, 0.1, 0.1), source: SOURCE }, plots: { mid: L('Basis', C.orange), up: L('Upper', C.blue), lo: L('Lower', C.blue) }, fill: ['up', 'lo', C.blue],
    calc: (b, p) => { const x = src(b, p), mid = sma(x, p.period), [up, lo] = band(mid, stdev(x, mid, p.period), p.mult); return { mid, up, lo }; } },
  supertrend: { name: 'Supertrend', group: 'Trend', about: 'Trailing line: green below price in an uptrend, red above in a downtrend.', overlay: true, inputs: { period: N('ATR length', 10, 2), mult: N('Factor', 3, 0.1, 0.1) }, plots: { up: L('Up trend', C.green, 2, { gaps: true }), dn: L('Down trend', C.red, 2, { gaps: true }) }, calc: (b, p) => supertrend(b, p.period, p.mult) },
  kc: { name: 'Keltner Channels', short: 'KC', group: 'Volatility', about: 'EMA with bands set by the average candle range.', overlay: true, inputs: { period: N('Length', 20, 2), mult: N('Multiplier', 2, 0.1, 0.1), atr: N('ATR length', 10) }, plots: { mid: L('Basis', C.blue), up: L('Upper', C.blue), lo: L('Lower', C.blue) }, fill: ['up', 'lo', C.blue],
    calc: (b, p) => { const mid = ema(b.map(x => x.c), p.period), [up, lo] = band(mid, wilder(tr(b), p.atr), p.mult); return { mid, up, lo }; } },
  dc: { name: 'Donchian Channels', short: 'DC', group: 'Volatility', about: 'Highest high and lowest low of the last candles.', overlay: true, inputs: { period: N('Length', 20) }, plots: { mid: L('Basis', C.orange), up: L('Upper', C.blue), lo: L('Lower', C.blue) }, fill: ['up', 'lo', C.blue],
    calc: (b, p) => { const up = roll(b, p.period, hiOf), lo = roll(b, p.period, loOf); return { up, lo, mid: zip(up, lo, (a, x) => (a + x) / 2) }; } },
  psar: { name: 'Parabolic SAR', short: 'SAR', group: 'Trend', about: 'Dots that trail the price and flip side when the trend turns.', overlay: true, inputs: { step: N('Increment', 0.02, 0.001, 0.01), max: N('Maximum', 0.2, 0.01, 0.01) }, plots: { sar: L('SAR', C.blue, 1, { dots: true }) }, calc: (b, p) => ({ sar: psar(b, p.step, p.max) }) },
  ichimoku: { name: 'Ichimoku Cloud', short: 'Ichimoku', group: 'Trend', about: 'Trend lines and a cloud of support and resistance.', overlay: true, inputs: { a: N('Conversion', 9), b: N('Base', 26), c: N('Span B', 52) }, plots: { conv: L('Conversion', C.blue), base: L('Base', '#b71c1c'), spanA: L('Lead 1', '#a5d6a7'), spanB: L('Lead 2', '#ef9a9a') }, fill: ['spanA', 'spanB', C.green, C.red],
    calc: (b, p) => { const m = n => roll(b, n, (x, i, j) => (hiOf(x, i, j) + loOf(x, i, j)) / 2), conv = m(p.a), base = m(p.b); return { conv, base, spanA: shift(zip(conv, base, (x, y) => (x + y) / 2), p.b - 1), spanB: shift(m(p.c), p.b - 1) }; } },
  prevday: { name: 'Previous Day High / Low / Close', short: 'Prev day', group: 'Levels', about: "Yesterday's high, low and close as lines on today's candles.", overlay: true, intraday: true, inputs: {}, plots: { h: L('High', C.green, 1, { step: true }), l: L('Low', C.red, 1, { step: true }), c: L('Close', C.grey, 1, { step: true }) },
    calc: (b, p, ctx) => { const d = ctx.intraday ? prevDay(b, ctx) : nul(b.length); return { h: d.map(x => x?.h ?? null), l: d.map(x => x?.l ?? null), c: d.map(x => x?.c ?? null) }; } },
  orb: { name: 'Opening Range', short: 'ORB', group: 'Levels', about: 'High and low of the first minutes of the day.', overlay: true, intraday: true, inputs: { minutes: N('Minutes', 15, 1, 5) }, plots: { hi: L('High', C.green, 2, { step: true }), lo: L('Low', C.red, 2, { step: true }) }, calc: (b, p, ctx) => orb(b, ctx, p.minutes) },
  pivots: { name: 'CPR and Pivot Points', short: 'CPR', group: 'Levels', about: "Support and resistance worked out from yesterday's high, low and close.", overlay: true, intraday: true, inputs: {}, plots: { top: L('CPR top', C.blue, 1, { step: true }), p: L('Pivot', C.orange, 1, { step: true }), bot: L('CPR bottom', C.blue, 1, { step: true }), r1: L('R1', C.red, 1, { step: true }), s1: L('S1', C.green, 1, { step: true }), r2: L('R2', C.red, 1, { step: true, off: true }), s2: L('S2', C.green, 1, { step: true, off: true }) },
    calc: (b, _, ctx) => { const out = { top: [], p: [], bot: [], r1: [], s1: [], r2: [], s2: [] }; (ctx.intraday ? prevDay(b, ctx) : nul(b.length)).forEach(d => { if (!d) return Object.values(out).forEach(x => x.push(null));
      const p = (d.h + d.l + d.c) / 3, bc = (d.h + d.l) / 2, tc = 2 * p - bc; out.p.push(p); out.top.push(Math.max(bc, tc)); out.bot.push(Math.min(bc, tc)); out.r1.push(2 * p - d.l); out.s1.push(2 * p - d.h); out.r2.push(p + d.h - d.l); out.s2.push(p - d.h + d.l); }); return out; } },
  macd: { name: 'MACD', group: 'Momentum', about: 'Gap between a fast and a slow average, with its signal line.', inputs: { fast: N('Fast length', 12), slow: N('Slow length', 26), signal: N('Signal', 9), source: SOURCE }, plots: { hist: L('Histogram', C.green, 1, { hist: true, momentum: true }), macd: L('MACD', C.blue), sig: L('Signal', C.orange) }, levels: [0],
    calc: (b, p) => { const x = src(b, p), macd = zip(ema(x, p.fast), ema(x, p.slow), (a, c) => a - c), sig = ema(macd, p.signal); return { macd, sig, hist: zip(macd, sig, (a, c) => a - c) }; } },
  rsi: { name: 'Relative Strength Index', short: 'RSI', group: 'Momentum', about: 'Above 70 is overbought, below 30 is oversold.', inputs: { period: N('Length', 14, 2), source: SOURCE }, plots: { rsi: L('RSI', C.purple) }, levels: [70, 50, 30], shade: [30, 70, C.purple], range: [0, 100], calc: (b, p) => ({ rsi: rsi(src(b, p), p.period) }) },
  stoch: { name: 'Stochastic', short: 'Stoch', group: 'Momentum', about: 'Where the close sits inside the recent range, 0 to 100.', inputs: { k: N('%K length', 14), smooth: N('%K smoothing', 1), d: N('%D smoothing', 3) }, plots: { k: L('%K', C.blue), d: L('%D', C.orange) }, levels: [80, 20], shade: [20, 80, C.blue], range: [0, 100],
    calc: (b, p) => { const raw = roll(b, p.k, (x, i, j) => { const h = hiOf(x, i, j), l = loOf(x, i, j); return h === l ? 50 : (x[j].c - l) / (h - l) * 100; }), k = sma(raw, p.smooth); return { k, d: sma(k, p.d) }; } },
  adx: { name: 'Average Directional Index', short: 'ADX', group: 'Trend', about: 'Trend strength. Above 20 to 25 the market is trending.', inputs: { period: N('Length', 14, 2) }, plots: { adx: L('ADX', C.pink, 2), pdi: L('+DI', C.green), mdi: L('−DI', C.red) }, levels: [20], calc: (b, p) => adx(b, p.period) },
  cci: { name: 'Commodity Channel Index', short: 'CCI', group: 'Momentum', about: 'Distance from the average price. Beyond ±100 is stretched.', inputs: { period: N('Length', 20, 2) }, plots: { cci: L('CCI', C.blue) }, levels: [100, 0, -100], shade: [-100, 100, C.blue],
    calc: (b, p) => { const x = b.map(hlc3), m = sma(x, p.period); return { cci: m.map((a, i) => { if (a == null) return null; let d = 0; for (let j = i - p.period + 1; j <= i; j++) d += Math.abs(x[j] - a); d /= p.period; return d ? (x[i] - a) / (0.015 * d) : 0; }) }; } },
  mfi: { name: 'Money Flow Index', short: 'MFI', group: 'Volume', about: 'RSI that also uses volume.', inputs: { period: N('Length', 14, 2) }, plots: { mfi: L('MFI', C.purple) }, levels: [80, 20], shade: [20, 80, C.purple], range: [0, 100],
    calc: (b, p) => { const x = b.map(hlc3), f = b.map((q, i) => i ? x[i] > x[i - 1] ? x[i] * q.v : x[i] < x[i - 1] ? -x[i] * q.v : 0 : 0); return { mfi: b.map((_, i) => { if (i < p.period) return null; let u = 0, d = 0; for (let j = i - p.period + 1; j <= i; j++) f[j] > 0 ? u += f[j] : d -= f[j]; return d ? 100 - 100 / (1 + u / d) : 100; }) }; } },
  obv: { name: 'On Balance Volume', short: 'OBV', group: 'Volume', about: 'Adds volume on up candles and subtracts it on down candles.', inputs: {}, plots: { obv: L('OBV', C.blue) }, calc: b => { let s = 0; return { obv: b.map((x, i) => i ? s += Math.sign(x.c - b[i - 1].c) * x.v : 0) }; } },
  atr: { name: 'Average True Range', short: 'ATR', group: 'Volatility', about: 'Average candle size in price. Useful for stops.', inputs: { period: N('Length', 14) }, plots: { atr: L('ATR', '#b71c1c') }, calc: (b, p) => ({ atr: wilder(tr(b), p.period) }) },
  roc: { name: 'Rate Of Change', short: 'ROC', group: 'Momentum', about: 'Percent change over the last candles.', inputs: { period: N('Length', 9) }, plots: { roc: L('ROC', C.blue) }, levels: [0], calc: (b, p) => ({ roc: b.map((x, i) => i < p.period ? null : (x.c / b[i - p.period].c - 1) * 100) }) },
  willr: { name: 'Williams %R', short: '%R', group: 'Momentum', about: 'Like Stochastic, from −100 to 0.', inputs: { period: N('Length', 14) }, plots: { r: L('%R', C.purple) }, levels: [-20, -80], shade: [-80, -20, C.purple], range: [-100, 0], calc: (b, p) => ({ r: roll(b, p.period, (x, i, j) => { const h = hiOf(x, i, j), l = loOf(x, i, j); return h === l ? -50 : (x[j].c - h) / (h - l) * 100; }) }) },
  bbw: { name: 'Bollinger BandWidth', short: 'BBW', group: 'Volatility', about: 'How wide the Bollinger Bands are. Low values mean a squeeze.', inputs: { period: N('Length', 20, 2), mult: N('StdDev', 2, 0.1, 0.1) }, plots: { w: L('BandWidth %', C.blue) }, calc: (b, p) => { const x = b.map(q => q.c), m = sma(x, p.period); return { w: zip(m, stdev(x, m, p.period), (a, s) => 2 * p.mult * s / a * 100) }; } },
  rvol: { name: 'Relative Volume', short: 'RVOL', group: 'Volume', about: 'This candle\'s volume against the average of the last candles.', inputs: { period: N('Length', 20) }, plots: { r: L('RVOL', C.teal, 1, { hist: true }) }, levels: [1], calc: (b, p) => { const v = b.map(x => x.v), m = shift(sma(v, p.period), 1); return { r: zip(v, m, (a, x) => x ? a / x : null) }; } },
  cmf: { name: 'Chaikin Money Flow', short: 'CMF', group: 'Volume', about: 'Buying pressure above 0, selling pressure below.', inputs: { period: N('Length', 20) }, plots: { cmf: L('CMF', C.green) }, levels: [0], calc: (b, p) => ({ cmf: roll(b, p.period, (x, i, j) => { let m = 0, v = 0; for (let k = i; k <= j; k++) { const q = x[k]; if (q.h > q.l) m += ((q.c - q.l) - (q.h - q.c)) / (q.h - q.l) * q.v; v += q.v; } return v ? m / v : 0; }) }) },
  ao: { name: 'Awesome Oscillator', short: 'AO', group: 'Momentum', about: 'Short-term momentum against longer-term momentum.', inputs: { fast: N('Fast', 5), slow: N('Slow', 34) }, plots: { ao: L('AO', C.green, 1, { hist: true, momentum: true }) }, levels: [0], calc: (b, p) => { const x = b.map(SRC.hl2); return { ao: zip(sma(x, p.fast), sma(x, p.slow), (a, c) => a - c) }; } },
};
export const defaults = type => Object.fromEntries(Object.entries(INDICATORS[type].inputs).map(([k, i]) => [k, i.v]));
