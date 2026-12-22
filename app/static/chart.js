import { attachZoom } from "./chart-zoom.js";
const byId = id => document.getElementById(id);
const colors = {
  grid: "#303640",
  label: "#a0abba",
  rising: "#51d2ae",
  falling: "#ff8295",
  cursor: "#9cafca",
  pinned: "#8fb5ff",
};
const intervalNames = {
  "30s": "30 seconds", "1m": "1 minute", "5m": "5 minutes", "15m": "15 minutes",
  "1h": "1 hour", "1d": "Daily", "1wk": "Weekly", "1mo": "Monthly",
};
const integer = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0, notation: "compact" });
const decimals = new Map();
function decimal(digits) {
  if (!decimals.has(digits)) {
    decimals.set(digits, new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }));
  }
  return decimals.get(digits);
}
const signed = new Intl.NumberFormat(undefined, {
  maximumFractionDigits: 2,
  minimumFractionDigits: 2,
  signDisplay: "exceptZero",
});

export function priceText(value, currency, signedValue = false) {
  if (!Number.isFinite(value)) return "—";
  const prefix = currency === "INR" ? "₹" : currency === "USD" ? "$" : "";
  const suffix = !prefix && currency ? " " + currency : "";
  const sign = value < 0 ? "−" : value > 0 && signedValue ? "+" : "";
  const digits = Math.abs(value) < 1 ? 8 : currency === "USDT" ? 6 : 2;
  return sign + prefix + decimal(digits).format(Math.abs(value)) + suffix;
}

export function percentText(value) {
  return Number.isFinite(value) ? signed.format(value) + "%" : "—";
}

export function sessionText(value) {
  if (!value) return "—";
  const date = new Date(value + "T00:00:00Z");
  if (!Number.isFinite(date.valueOf())) return "—";
  return date.toLocaleDateString(undefined, {
    timeZone: "UTC", month: "short", day: "numeric", year: "numeric",
  });
}

function tone(value) {
  if (value > 0) return "positive";
  if (value < 0) return "negative";
  return "";
}

function today() {
  const timeZone = { crypto: "UTC", indian_stocks: "Asia/Kolkata", us_stocks: "America/New_York" }[market];
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const piece = type => parts.find(part => part.type === type).value;
  return [piece("year"), piece("month"), piece("day")].join("-");
}

const canvas = byId("chart-canvas");
const plot = byId("chart-plot");
const rangeButtons = [...document.querySelectorAll("[data-range]")];
const dateForm = byId("custom-form");
const startInput = byId("chart-start");
const endInput = byId("chart-end");
const intervalInput = byId("chart-interval");
const symbolInput = byId("chart-symbol");
const chartTitle = byId("chart-title");
const chartMessage = byId("chart-error");
const chartSource = byId("chart-source");
const chartDetails = byId("chart-details");
const chartCursor = byId("chart-cursor");
const chartComparison = byId("chart-comparison");
const context = canvas.getContext("2d");

let market = "crypto";
let symbol = "BTCUSDT";
let activeRange = "1d";
let activeChart = null;
let request = null;
let loadedQuery = null;
let pointIndex = 0;
let selection = [];
let geometry = null;
let formatDateTime = null;
let formatAxisDate = null;
let sessionSnapshot = null;

function points() {
  return activeChart?.points ?? [];
}

function showMessage(message) {
  chartMessage.textContent = message;
  chartMessage.hidden = !message;
  plot.hidden = Boolean(message);
  chartDetails.hidden = Boolean(message);
  if (message) byId("chart-levels-legend").hidden = true;
}

function updateRangeControls() {
  for (const button of rangeButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.range === activeRange));
  }
  dateForm.hidden = activeRange !== "custom";
}

function setDateBounds(start, end) {
  const limit = today();
  startInput.max = limit;
  endInput.max = limit;
  startInput.value = start;
  endInput.value = end;
}

function suggestDates() {
  const first = points()[0];
  const last = points().at(-1);
  const prior = new Date(Date.now() - 60 * 86400_000).toISOString().slice(0, 10);
  setDateBounds(first?.session_date ?? prior, last?.session_date ?? today());
}

function timeFormatters(chart) {
  const intraday = ["30s", "1m", "5m", "15m", "1h"].includes(chart.interval);
  const timeZone = chart.timezone || "UTC";
  const dateOptions = { timeZone, month: "short", day: "numeric" };
  const cursorOptions = { ...dateOptions, year: "numeric" };
  if (intraday) {
    cursorOptions.hour = "numeric";
    cursorOptions.minute = "2-digit";
    cursorOptions.timeZoneName = "short";
  }
  formatDateTime = new Intl.DateTimeFormat(undefined, cursorOptions);
  const crossYears = chart.points[0].session_date?.slice(0, 4) !== chart.points.at(-1).session_date?.slice(0, 4);
  if (intraday) {
    dateOptions.hour = "numeric";
    dateOptions.minute = "2-digit";
  } else if (crossYears) {
    dateOptions.year = "2-digit";
  }
  formatAxisDate = new Intl.DateTimeFormat(undefined, dateOptions);
}

function pointTime(point) {
  if (!["30s", "1m", "5m", "15m", "1h"].includes(activeChart.interval) && point.session_date) {
    return sessionText(point.session_date);
  }
  return formatDateTime.format(new Date(point.time));
}

function writeSummary(chart) {
  byId("chart-price").textContent = chart ? priceText(chart.points.at(-1).close, chart.currency) : "—";
  const change = byId("chart-change");
  change.className = tone(chart?.change);
  change.textContent = chart && Number.isFinite(chart.change_pct)
    ? priceText(chart.change, chart.currency, true) + " (" + percentText(chart.change_pct) + ")"
    : "—";
  const first = chart?.points[0];
  const last = chart?.points.at(-1);
  const firstDay = first && sessionText(first.session_date ?? first.time.slice(0, 10));
  const lastDay = last && sessionText(last.session_date ?? last.time.slice(0, 10));
  byId("chart-dates").textContent = !chart ? "—" : firstDay === lastDay ? firstDay : firstDay + " – " + lastDay;
}

function apiError(body, status) {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (typeof detail?.message === "string") return detail.message;
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
  return "Price history is unavailable (HTTP " + status + ").";
}

function chartQuery() {
  const query = new URLSearchParams({ market, symbol, range: activeRange });
  if (activeRange === "custom") {
    if (!dateForm.reportValidity()) return;
    if (startInput.value > endInput.value) {
      endInput.setCustomValidity("End date must be on or after the start date.");
      endInput.reportValidity();
      return;
    }
    query.set("start", startInput.value);
    query.set("end", endInput.value);
  }
  if (intervalInput.value !== "auto") query.set("interval", intervalInput.value);
  return query.toString();
}

async function loadChart(refresh = false) {
  const query = refresh ? loadedQuery : chartQuery();
  if (!query) return;
  const previous = refresh ? activeChart : null;
  request?.abort();
  const controller = new AbortController();
  request = controller;
  if (!previous) {
    activeChart = null;
    loadedQuery = null;
    geometry = null;
    selection = [];
    chartComparison.hidden = true;
    chartTitle.textContent = market === "crypto" ? symbol.replace(/\/?USDT$/, "/USDT") : symbol;
    chartSource.textContent = "";
    writeSummary(null);
    showMessage("Loading price history…");
  }
  try {
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(25000)]);
    const response = await fetch("/api/chart?" + query, { signal, cache: "no-store" });
    const body = await response.json();
    if (request !== controller) return;
    if (!response.ok) throw new Error(apiError(body, response.status));
    if (!Array.isArray(body.points) || !body.points.length) {
      throw new Error("No trading bars for these dates. Try a wider range.");
    }
    timeFormatters(body);
    const pinnedTimes = previous ? selection.map(index => previous.points[index].time) : [];
    const cursorTime = previous && pointIndex !== previous.points.length - 1
      ? previous.points[pointIndex].time : null;
    if (!previous) zoom.reset();   // a new symbol or range starts fully zoomed out; refreshes keep the zoom
    activeChart = body;
    loadedQuery = query;
    const moved = body.points.findIndex(point => point.time === cursorTime);
    pointIndex = moved < 0 ? body.points.length - 1 : moved;
    selection = pinnedTimes.map(time => body.points.findIndex(point => point.time === time))
      .filter(index => index >= 0);
    chartTitle.textContent = market === "crypto"
      ? body.symbol.replace(/\/?USDT$/, "/USDT")
      : body.symbol;
    const source = body.source || (market === "crypto" ? "Binance Spot" : "Yahoo Finance (may be delayed)");
    const interval = intervalNames[body.interval] || body.interval;
    chartSource.textContent = [source, interval, body.timezone, body.price_basis]
      .filter(Boolean).join(" · ");
    writeSummary(body);
    showMessage("");
    showComparison();
    updateCursor();
  } catch (error) {
    if (request !== controller || controller.signal.aborted) return;
    const message = error.name === "TimeoutError" ? "The chart provider timed out. Try again." : error.message;
    if (previous) chartSource.textContent = "Chart refresh failed · " + message;
    else showMessage(message);
  } finally {
    if (request === controller) request = null;
  }
}

export function refreshChart() {
  if (!request) return loadChart(Boolean(activeChart));
}

export function setSessionLevels(snapshot) {
  sessionSnapshot = snapshot;
  drawChart();
}

export function openChart(nextMarket, nextSymbol, period = null) {
  market = nextMarket;
  symbol = nextSymbol.trim().toUpperCase();
  symbolInput.value = symbol;
  symbolInput.placeholder = {
    crypto: "e.g. BTC/USDT", indian_stocks: "e.g. RELIANCE.NS", us_stocks: "e.g. AAPL",
  }[market];
  if (period?.start && period?.end) {
    activeRange = "custom";
    setDateBounds(period.start, period.end);
    intervalInput.value = "1d";
  } else {
    if (activeRange === "custom") activeRange = "1d";
    intervalInput.value = "auto";
  }
  endInput.setCustomValidity("");
  updateRangeControls();
  return loadChart();
}

function readout(label, value, valueTone = "") {
  const span = document.createElement("span");
  const name = document.createElement("span");
  name.className = "muted";
  name.textContent = label ? label + " " : "";
  const amount = document.createElement("strong");
  amount.className = valueTone;
  amount.textContent = value;
  span.append(name, amount);
  return span;
}

function updateCursor() {
  const point = points()[pointIndex];
  if (!point) return;
  const { currency } = activeChart;
  chartCursor.replaceChildren(
    readout("", pointTime(point)),
    readout("Open", priceText(point.open, currency)),
    readout("High", priceText(point.high, currency)),
    readout("Low", priceText(point.low, currency)),
    readout("Close", priceText(point.close, currency)),
  );
  if (Number.isFinite(point.day_change_pct)) {
    chartCursor.append(readout("Day", priceText(point.day_change, currency, true)
      + " (" + percentText(point.day_change_pct) + ")", tone(point.day_change_pct)));
  }
  if (Number.isFinite(point.volume)) chartCursor.append(readout("Volume", integer.format(point.volume)));
  byId("chart-prev").disabled = pointIndex === 0;
  byId("chart-next").disabled = pointIndex === points().length - 1;
  byId("chart-pin").textContent = selection.length === 1 ? "Compare point" : "Pin point";
  byId("chart-clear").hidden = !selection.length;
  drawChart();
}

function choosePoint(index, announce = false) {
  const next = Math.min(points().length - 1, Math.max(0, index));
  if (next < 0 || next === pointIndex) return;
  chartCursor.setAttribute("aria-live", announce ? "polite" : "off");
  pointIndex = next;
  updateCursor();
}

function pinPoint() {
  if (!activeChart) return;
  if (selection.length === 2) selection = [];
  selection.push(pointIndex);
  showComparison();
  updateCursor();
}

function showComparison() {
  const [first, second] = selection.map(index => points()[index]);
  chartComparison.hidden = !first;
  if (!first) return;
  if (!second) {
    chartComparison.className = "comparison";
    chartComparison.textContent = "Pinned " + pointTime(first) + " at "
      + priceText(first.close, activeChart.currency) + ". Select another point to compare.";
  } else {
    const change = second.close - first.close;
    const percent = first.close ? change / first.close * 100 : null;
    chartComparison.className = "comparison " + tone(change);
    chartComparison.textContent = pointTime(first) + " → " + pointTime(second) + " · "
      + priceText(change, activeChart.currency, true) + " (" + percentText(percent) + ")";
  }
}

function resetComparison() {
  selection = [];
  chartComparison.hidden = true;
  updateCursor();
}

function axisValue(value) {
  if (Math.abs(value) >= 1000) return decimal(0).format(value);
  if (Math.abs(value) < 1) return decimal(7).format(value);
  return decimal(2).format(value);
}

function drawAxes(width, height, left, right, top, bottom, low, high, y) {
  context.font = "11px system-ui, sans-serif";
  context.textBaseline = "middle";
  context.strokeStyle = colors.grid;
  context.fillStyle = colors.label;
  for (let row = 0; row <= 4; row++) {
    const price = high - (high - low) * row / 4;
    const at = y(price);
    context.beginPath();
    context.moveTo(left, at);
    context.lineTo(right, at);
    context.stroke();
    context.fillText(axisValue(price), right + 6, at);
  }
  const bars = points();
  const [from, to] = zoom.view();
  const labelCount = Math.min(to - from, width < 400 ? 2 : width < 570 ? 3 : 6);
  for (let tick = 0; tick < labelCount; tick++) {
    const index = from + (labelCount === 1 ? 0 : Math.round(tick * (to - 1 - from) / (labelCount - 1)));
    const label = formatAxisDate.format(new Date(bars[index].time));
    const labelWidth = context.measureText(label).width;
    const x = Math.max(left, Math.min(right - labelWidth, geometry.x(index) - labelWidth / 2));
    context.fillText(label, x, height - 9);
  }
  context.beginPath();
  context.moveTo(left, top);
  context.lineTo(left, bottom);
  context.lineTo(right, bottom);
  context.stroke();
}

function drawSeries(bars, x, y, bottom, color, candles) {
  if (candles) {
    const bodyWidth = Math.max(1, Math.min(12, (geometry.right - geometry.left) / bars.length * 0.64));
    bars.forEach((point, index) => {
      const at = x(index);
      const barColor = point.close >= point.open ? colors.rising : colors.falling;
      context.strokeStyle = barColor;
      context.fillStyle = barColor;
      context.beginPath();
      context.moveTo(at, y(point.high));
      context.lineTo(at, y(point.low));
      context.stroke();
      context.fillRect(at - bodyWidth / 2, Math.min(y(point.open), y(point.close)), bodyWidth,
        Math.max(1, Math.abs(y(point.close) - y(point.open))));
    });
    return;
  }
  const gradient = context.createLinearGradient(0, 14, 0, bottom);
  const rgb = color === colors.falling ? "255, 130, 149" : "81, 210, 174";
  gradient.addColorStop(0, "rgba(" + rgb + ", .27)");
  gradient.addColorStop(1, "rgba(" + rgb + ", .015)");
  context.beginPath();
  bars.forEach((point, index) => context.lineTo(x(index), y(point.close)));
  context.lineTo(x(bars.length - 1), bottom);
  context.lineTo(x(0), bottom);
  context.closePath();
  context.fillStyle = gradient;
  context.fill();
  context.beginPath();
  bars.forEach((point, index) => context.lineTo(x(index), y(point.close)));
  context.lineWidth = 1.8;
  context.strokeStyle = color;
  context.stroke();
  context.lineWidth = 1;
}

function drawMarkers(x, y, top, bottom, left, right) {
  const current = points()[pointIndex];
  const currentX = x(pointIndex);
  const currentY = y(current.close);
  if (selection.length === 2) {
    const [a, b] = selection.map(x);
    context.fillStyle = "rgba(157, 187, 250, .09)";
    context.fillRect(Math.min(a, b), top, Math.abs(b - a), bottom - top);
  }
  context.setLineDash([4, 4]);
  for (const index of selection) {
    context.beginPath();
    context.moveTo(x(index), top);
    context.lineTo(x(index), bottom);
    context.strokeStyle = colors.pinned;
    context.stroke();
  }
  context.beginPath();
  context.moveTo(currentX, top);
  context.lineTo(currentX, bottom);
  context.moveTo(left, currentY);
  context.lineTo(right, currentY);
  context.strokeStyle = colors.cursor;
  context.stroke();
  context.setLineDash([]);
  context.beginPath();
  context.arc(currentX, currentY, 3.8, 0, 2 * Math.PI);
  context.fillStyle = "#ffffff";
  context.fill();
  drawSelectionOverlay(x, y, top, bottom, left, right);
}

function drawSelectionOverlay(x, y, top, bottom, left, right) {
  if (selection.length !== 2) return;
  const [start, end] = selection.map(index => points()[index]);
  const change = end.close - start.close;
  const percent = start.close ? change / start.close * 100 : null;
  const color = change < 0 ? colors.falling : change > 0 ? colors.rising : colors.label;
  const label = percentText(percent);
  const detail = priceText(change, activeChart.currency, true);
  context.save();
  // Connect the actual closing prices, preserving the user's selection order.
  context.strokeStyle = color;
  context.lineWidth = 2;
  context.beginPath();
  context.moveTo(x(selection[0]), y(start.close));
  context.lineTo(x(selection[1]), y(end.close));
  context.stroke();
  for (const index of selection) {
    context.beginPath();
    context.arc(x(index), y(points()[index].close), 4, 0, Math.PI * 2);
    context.fillStyle = color;
    context.fill();
  }
  context.font = "600 18px system-ui, sans-serif";
  const labelWidth = context.measureText(label).width;
  context.font = "12px system-ui, sans-serif";
  const badgeWidth = Math.min(right - left, Math.max(labelWidth, context.measureText(detail).width) + 28);
  const badgeHeight = 58;
  const center = (x(selection[0]) + x(selection[1])) / 2;
  const badgeLeft = Math.max(left, Math.min(right - badgeWidth, center - badgeWidth / 2));
  const badgeTop = Math.min(top + 10, bottom - badgeHeight);
  context.fillStyle = "rgba(25, 28, 34, .96)";
  context.strokeStyle = color;
  context.lineWidth = 1;
  context.beginPath();
  context.roundRect(badgeLeft, badgeTop, badgeWidth, badgeHeight, 8);
  context.fill();
  context.stroke();
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillStyle = color;
  context.font = "600 18px system-ui, sans-serif";
  context.fillText(label, badgeLeft + badgeWidth / 2, badgeTop + 21, badgeWidth - 16);
  context.fillStyle = "#a0abba";
  context.font = "12px system-ui, sans-serif";
  context.fillText(detail, badgeLeft + badgeWidth / 2, badgeTop + 43, badgeWidth - 16);
  context.restore();
}

function chartLevels() {
  if (!byId("chart-levels-toggle").checked || activeRange !== "1d") return [];
  const match = sessionSnapshot?.market === activeChart.market
    && sessionSnapshot?.symbol === activeChart.symbol
    && sessionSnapshot?.session?.date === points().at(-1)?.session_date;
  if (!match) return [];
  const { session, prior } = sessionSnapshot;
  return [
    ["Latest session VWAP", session.vwap, "#f4c481"],
    ["Prior close", prior?.close, "#a9ccff"],
    ["Prior high", prior?.high, "#a9ccff"],
    ["Prior low", prior?.low, "#a9ccff"],
    ["5m opening high", session.opening_range_5m?.high, "#5adbb5"],
    ["5m opening low", session.opening_range_5m?.low, "#5adbb5"],
    ["15m opening high", session.opening_range_15m?.high, "#c6a5f8"],
    ["15m opening low", session.opening_range_15m?.low, "#c6a5f8"],
  ].filter(([, value]) => Number.isFinite(value) && value > 0);
}

function drawLevels(levels, y, left, right) {
  const legend = byId("chart-levels-legend");
  legend.hidden = !byId("chart-levels-toggle").checked;
  if (!levels.length) {
    if (!legend.hidden) legend.textContent = "Session levels appear on the 1D chart when matching source data is available.";
    return;
  }
  const summary = levels.map(([label, value]) => label + " " + priceText(value, activeChart.currency)).join(" · ");
  if (legend.textContent !== summary) legend.textContent = summary;
  context.save();
  context.setLineDash([5, 5]);
  for (const [, value, color] of levels) {
    context.strokeStyle = color;
    context.beginPath();
    context.moveTo(left, y(value));
    context.lineTo(right, y(value));
    context.stroke();
  }
  context.restore();
}

function drawChart() {
  if (!context || !activeChart || plot.hidden) return;
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const scale = window.devicePixelRatio || 1;
  const pixelWidth = Math.round(width * scale);
  const pixelHeight = Math.round(height * scale);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }
  context.setTransform(scale, 0, 0, scale, 0, 0);
  context.clearRect(0, 0, width, height);
  const all = points();
  const [from, to] = zoom.view();
  const bars = all.slice(from, to);
  const levels = chartLevels();
  const candles = byId("chart-style").value === "candles";
  const volume = Math.max(0, ...bars.map(point => point.volume ?? 0));
  const levelValues = levels.map(([, value]) => value);
  const min = Math.min(...bars.map(point => candles ? point.low : point.close), ...levelValues);
  const max = Math.max(...bars.map(point => candles ? point.high : point.close), ...levelValues);
  const pad = Math.max((max - min) * .09, max * .0002, 1e-12);
  const low = Math.max(0, min - pad);
  const high = max + pad;
  const left = 8;
  const right = width - 65;
  const top = 12;
  const volumeBottom = height - 26;
  const priceBottom = volume ? volumeBottom - height * .16 : volumeBottom;
  const x = index => bars.length > 1     // index into all points; only [from, to) is on screen
    ? left + (right - left) * (index - from) / (bars.length - 1)
    : (left + right) / 2;
  const y = price => priceBottom - (price - low) * (priceBottom - top) / (high - low);
  geometry = { x, left, right };
  drawAxes(width, height, left, right, top, volumeBottom, low, high, y);
  if (volume) {
    const volumeWidth = Math.max(1, Math.min(13, (right - left) / bars.length * .75));
    bars.forEach((point, index) => {
      const barHeight = (point.volume ?? 0) / volume * (volumeBottom - priceBottom - 4);
      context.fillStyle = point.close >= point.open ? "rgba(81, 210, 174, .32)" : "rgba(255, 130, 149, .32)";
      context.fillRect(x(index + from) - volumeWidth / 2, volumeBottom - barHeight, volumeWidth, barHeight);
    });
  }
  drawSeries(bars, index => x(index + from), y, priceBottom, activeChart.change < 0 ? colors.falling : colors.rising, candles);
  drawLevels(levels, y, left, right);
  context.save();
  context.beginPath(); context.rect(left - 6, 0, right - left + 12, height); context.clip();  // markers outside the zoom stay hidden
  drawMarkers(x, y, top, volumeBottom, left, right);
  context.restore();
}

function pointAt(event) {
  if (!geometry) return pointIndex;
  const pos = event.clientX - canvas.getBoundingClientRect().left;
  const [from, to] = zoom.view();
  return from + Math.round((pos - geometry.left) * (to - from - 1) / (geometry.right - geometry.left));
}

for (const button of rangeButtons) {
  button.addEventListener("click", () => {
    activeRange = button.dataset.range;
    updateRangeControls();
    if (activeRange === "custom") {
      if (!startInput.value || !endInput.value) suggestDates();
      startInput.focus();
      return;
    }
    intervalInput.value = "auto";
    loadChart();
  });
}
dateForm.addEventListener("submit", event => {
  event.preventDefault();
  loadChart();
});
for (const input of [startInput, endInput]) {
  input.addEventListener("input", () => endInput.setCustomValidity(""));
}
intervalInput.addEventListener("change", () => loadChart());
byId("chart-style").addEventListener("change", drawChart);
byId("chart-levels-toggle").addEventListener("change", drawChart);
const zoom = attachZoom(canvas, {
  total: () => points().length,
  plotBounds: () => geometry ?? { left: 8, right: canvas.getBoundingClientRect().width - 65 },
  redraw: drawChart,
  host: plot,
  onDoubleClick: resetComparison,   // the double-click's two clicks would otherwise pin points
});
new ResizeObserver(drawChart).observe(plot);
canvas.addEventListener("pointermove", event => {
  if (event.pointerType !== "touch") choosePoint(pointAt(event));
});
canvas.addEventListener("click", event => {
  choosePoint(pointAt(event), true);
  pinPoint();
});
canvas.addEventListener("keydown", event => {
  const actions = {
    ArrowLeft: () => choosePoint(pointIndex - 1, true),
    ArrowRight: () => choosePoint(pointIndex + 1, true),
    Home: () => choosePoint(0, true),
    End: () => choosePoint(points().length - 1, true),
    Enter: pinPoint,
    " ": pinPoint,
    Escape: resetComparison,
  };
  if (!actions[event.key]) return;
  event.preventDefault();
  actions[event.key]();
});
byId("chart-prev").addEventListener("click", () => choosePoint(pointIndex - 1, true));
byId("chart-next").addEventListener("click", () => choosePoint(pointIndex + 1, true));
byId("chart-pin").addEventListener("click", pinPoint);
byId("chart-clear").addEventListener("click", resetComparison);
