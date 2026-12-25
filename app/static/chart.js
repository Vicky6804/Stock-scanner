// The Markets page chart: free Binance and Yahoo history shown in the shared chart component.
import { TVChart, store } from "./tv/chart.js";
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


const DAY = 86400000;
const EXCHANGE = { crypto: "Binance", indian_stocks: "NSE", us_stocks: "US" };
const POPULAR = {
  crypto: ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "LTC"].map(x => ({ symbol: x + "USDT", name: x + " / Tether" })),
  us_stocks: [["AAPL", "Apple"], ["MSFT", "Microsoft"], ["NVDA", "Nvidia"], ["AMZN", "Amazon"], ["GOOGL", "Alphabet"], ["META", "Meta Platforms"], ["TSLA", "Tesla"], ["AMD", "Advanced Micro Devices"], ["SPY", "S&P 500 ETF"], ["QQQ", "Nasdaq 100 ETF"]].map(([symbol, name]) => ({ symbol, name })),
  indian_stocks: ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "TATASTEEL", "AXISBANK", "BHARTIARTL", "ITC"].map(x => ({ symbol: x + ".NS" })),
};
// [timeframe, short label, label, seconds, days of history the free sources give: crypto, stocks]
const FRAMES = [
  ["30s", "30s", "30 seconds", 30, "1d", null], ["1m", "1m", "1 minute", 60, "1d", "5d"], ["5m", "5m", "5 minutes", 300, 6, 27], ["15m", "15m", "15 minutes", 900, 21, 57],
  ["1h", "1h", "1 hour", 3600, 89, 57], ["1d", "D", "1 day", 86400, "5y", "5y"], ["1wk", "W", "1 week", 604800, "max", 15000], ["1mo", "M", "1 month", 2592000, "max", "max"],
];
const suggested = { crypto: [], indian_stocks: [], us_stocks: [] };
let market = "crypto", nseList = null, snapshot = null, pickSymbol = () => {};
const dateIn = (time, timeZone) => new Date(time).toLocaleDateString("en-CA", { timeZone });
const ZONE = { crypto: "UTC", indian_stocks: "Asia/Kolkata", us_stocks: "America/New_York" };

function apiError(body, status) {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  return detail?.message || detail?.[0]?.msg || "Price history is unavailable (HTTP " + status + ").";
}

let request = null;
const source = {
  get timeframes() {
    return FRAMES.filter(f => market === "crypto" || f[5]).map(([v, s, label, sec]) => ({ v, s, label, sec, fav: ["1m", "5m", "15m", "1h", "1d"].includes(v) }));
  },
  ranges: [
    { label: "1D", tf: "5m", sessions: 1, title: "1 day, 5-minute candles" }, { label: "5D", tf: "15m", sessions: 5, title: "5 days, 15-minute candles" },
    { label: "1M", tf: "1h", days: 30, title: "1 month, hourly candles" }, { label: "3M", tf: "1d", days: 91, title: "3 months, daily candles" }, { label: "6M", tf: "1d", days: 182, title: "6 months, daily candles" },
    { label: "YTD", tf: "1d", ytd: true, title: "This year" }, { label: "1Y", tf: "1d", days: 365, title: "1 year" }, { label: "5Y", tf: "1d", days: 1826, title: "5 years" }, { label: "All", tf: "1wk", all: true, title: "Everything, weekly candles" },
  ],
  categories: [{ v: "crypto", label: "Crypto" }, { v: "indian_stocks", label: "India / NSE" }, { v: "us_stocks", label: "United States" }],
  category: () => market,
  label: symbol => symbol.replace(/\/?USDT$/, "/USDT").replace(/\.NS$/, ""),
  pick: (row, category) => pickSymbol(category, row.symbol),
  async search(text, category) {
    const query = text.toUpperCase(), known = new Map();
    if (category === "indian_stocks") {
      nseList ??= await fetch("/api/nse/paper/symbols").then(r => r.json()).then(d => d.symbols.map(x => ({ symbol: x.symbol + ".NS", name: x.name }))).catch(() => null);
    }
    for (const row of [...suggested[category], ...POPULAR[category], ...(query && category === "indian_stocks" ? nseList ?? [] : [])]) known.set(row.symbol, { ...known.get(row.symbol), ...row });
    const rank = r => r.symbol.startsWith(query) ? 0 : (r.name ?? "").toUpperCase().startsWith(query) ? 1 : r.symbol.includes(query) ? 2 : (r.name ?? "").toUpperCase().includes(query) ? 3 : 9;
    const rows = [...known.values()].map(r => [rank(r), r]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0]).slice(0, 60).map(([, r]) => ({ ...r, exchange: EXCHANGE[category] }));
    // the free sources have no full crypto or US list here, so any typed symbol can be opened as it is
    if (/^[A-Z0-9&./-]{1,30}$/.test(query) && !rows.some(r => source.label(r.symbol).split("/")[0] === query || r.symbol === query)) rows[category === "indian_stocks" ? "push" : "unshift"]({ symbol: query, name: "Open this symbol", exchange: EXCHANGE[category] });
    return rows;
  },
  async load({ symbol, tf }) {
    request?.abort();
    const controller = request = new AbortController(), frame = FRAMES.find(f => f[0] === tf), span = frame[market === "crypto" ? 4 : 5];
    const query = new URLSearchParams({ market, symbol, interval: tf });
    if (typeof span === "number") {
      const now = Date.now();
      query.set("range", "custom"); query.set("start", dateIn(now - span * DAY, ZONE[market])); query.set("end", dateIn(now, ZONE[market]));
    } else query.set("range", span);
    let response;
    try { response = await fetch("/api/chart?" + query, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(25000)]), cache: "no-store" }); }
    catch (error) { if (controller.signal.aborted) throw new DOMException("Replaced by a newer request", "AbortError"); throw new Error(error.name === "TimeoutError" ? "The price source took too long. Try again." : "The price source could not be reached."); }
    const body = await response.json();
    if (!response.ok) throw new Error(apiError(body, response.status));
    if (!body.points?.length) throw new Error("No candles for this symbol. Check the spelling or try another timeframe.");
    const intraday = frame[3] < 86400;
    return {
      bars: body.points.map(x => ({ t: intraday || !x.session_date ? Date.parse(x.time) : Date.parse(x.session_date + "T00:00:00Z"), o: x.open, h: x.high, l: x.low, c: x.close, v: x.volume ?? 0 })),
      intraday, tz: intraday ? body.timezone || "UTC" : "UTC", clock: ZONE[market], exchange: EXCHANGE[market], fine: market === "crypto", levels: levels(symbol, intraday),
    };
  },
};

const chart = new TVChart(document.getElementById("chart-host"), { ns: "markets", source, symbol: "BTCUSDT", tf: store.get("markets.tf", "5m"), indicators: [["volume"], ["ema", { period: 20 }]], onSymbol: symbol => pickSymbol(market, symbol) });
const levelButton = Object.assign(document.createElement("button"), { type: "button", id: "chart-levels-toggle", className: "tvc-b", textContent: "Session levels", title: "Show today's VWAP, yesterday's close, high and low, and the opening ranges" });
chart.slot.append(levelButton);
let showLevels = store.get("markets.levels", false);
const markLevels = () => { levelButton.classList.toggle("on", showLevels); levelButton.setAttribute("aria-pressed", showLevels); };
levelButton.onclick = () => { showLevels = !showLevels; store.set("markets.levels", showLevels); markLevels(); chart.setLevels(levels(chart.symbol, chart.intraday)); };
markLevels();

function levels(symbol, intraday) {
  if (!showLevels || !intraday || snapshot?.market !== market || snapshot?.symbol !== symbol || !snapshot.session) return [];
  const { session, prior } = snapshot;
  return [
    ["VWAP", session.vwap, "#ff9800"], ["Prior close", prior?.close, "#5b9cf6"], ["Prior high", prior?.high, "#5b9cf6"], ["Prior low", prior?.low, "#5b9cf6"],
    ["5m high", session.opening_range_5m?.high, "#089981"], ["5m low", session.opening_range_5m?.low, "#089981"], ["15m high", session.opening_range_15m?.high, "#ab47bc"], ["15m low", session.opening_range_15m?.low, "#ab47bc"],
  ].filter(([, value]) => Number.isFinite(value) && value > 0).map(([title, value, color]) => ({ title, value, color }));
}

export function setSessionLevels(data) { snapshot = data; chart.setLevels(levels(chart.symbol, chart.intraday)); }
export function onPickSymbol(run) { pickSymbol = run; }
export function suggest(category, rows) { for (const { symbol, name } of rows ?? []) if (!suggested[category].some(r => r.symbol === symbol)) suggested[category].push({ symbol, name }); }
export function openChart(nextMarket, nextSymbol, period = null) {
  market = nextMarket;
  let tf = period ? "1d" : chart.tf;
  if (!source.timeframes.some(x => x.v === tf)) tf = "1m";
  const view = period && { from: Date.parse(period.start + "T00:00:00Z"), to: Date.parse(period.end + "T00:00:00Z") };
  return chart.load({ symbol: nextSymbol.trim().toUpperCase(), tf, view });
}
export function refreshChart(automatic = false) {
  if (chart.replay || automatic && !chart.intraday) return;
  return chart.load({ quiet: true });
}
