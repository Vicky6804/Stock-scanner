import { openChart, refreshChart, onPickSymbol, suggest, percentText, priceText, sessionText } from "./chart.js";
import { initializeTrade, showTrade, refreshTrade, showMarketOverview, refreshMarketOverview } from "./trade.js";
import { selectStrategySymbol } from "./strategy.js";

const byId = id => document.getElementById(id);
const symbols = {
  crypto: "BTCUSDT",
  indian_stocks: "RELIANCE.NS",
  us_stocks: "AAPL",
};
const marketSettings = {
  crypto: {
    source: "Binance Spot · USDT pairs",
    description: "Rolling 24-hour gains in Binance USDT pairs with at least 1 million USDT in quote volume.",
    currency: "USDT",
  },
  indian_stocks: {
    source: "NSE equities · NSE / Yahoo Finance",
    description: "Validated main-board EQ gainers in NIFTY 500 coverage.",
    currency: "INR",
  },
  us_stocks: {
    source: "Major US exchanges · Yahoo Finance",
    description: "Regular-session gains in US listed stocks covered by Yahoo. Quotes may be delayed.",
    currency: "USD",
  },
};
const quantity = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const daySnapshotLifetime = 15 * 60 * 1000;
const marketButtons = [...document.querySelectorAll("[data-market]")];
const dailyFeed = { url: "/api/scan", data: null, error: "", pending: false, poll: undefined };
const historicalFeed = { url: "/api/gainers/60d", data: null, error: "", pending: false, poll: undefined };
let market = "crypto";
let intervalTimer;
let moversRequest = null;
let moversData = null;
const modeInput = byId("mover-mode");
const modeTitles = { gainers: "Session gainers", losers: "Session losers", active: "Most active" };
const filterInputs = ["mover-min-price", "mover-max-price", "mover-min-move"].map(byId);

function dateTime(value) {
  if (!value) return "—";
  const instant = new Date(value);
  return Number.isFinite(instant.valueOf()) ? instant.toLocaleString() : "—";
}

function number(value) {
  return Number.isFinite(value) ? quantity.format(value) : "—";
}

function statusMessage(container, text, warning = false) {
  if (!text) return;
  const message = document.createElement("p");
  message.className = warning ? "warning empty" : "empty";
  message.textContent = text;
  container.append(message);
}

function filtered(rows) {
  const query = byId("search").value.toUpperCase().trim();
  const [minPrice, maxPrice, minMove] = filterInputs.map(input => input.valueAsNumber);
  return rows.filter(row => row.symbol.toUpperCase().includes(query)
    && (!Number.isFinite(minPrice) || row.price >= minPrice)
    && (!Number.isFinite(maxPrice) || row.price <= maxPrice)
    && (!Number.isFinite(minMove) || Math.abs(row.change_pct) >= minMove));
}

function cleanSymbol(activeMarket, value) {
  const symbol = value.trim().toUpperCase();
  if (activeMarket === "crypto" && /^[A-Z0-9]+[/\-]?USDT$/.test(symbol)) return symbol.replace(/[/\-]/, "");
  if (activeMarket === "crypto" && /^[A-Z0-9]+$/.test(symbol)) return symbol + "USDT";
  if (activeMarket === "indian_stocks" && /^[A-Z0-9&\-]+$/.test(symbol)) return symbol + ".NS";
  if (activeMarket === "us_stocks" && /^[A-Z0-9]+\.[A-Z]$/.test(symbol)) return symbol.replace(".", "-");
  return symbol;
}

function selectSymbol(nextMarket, rawSymbol, period = null) {
  const symbol = cleanSymbol(nextMarket, rawSymbol);
  if (!symbol) return;
  const changed = market !== nextMarket;
  market = nextMarket;
  symbols[market] = symbol;
  if (changed) {
    for (const input of filterInputs.slice(0, 2)) input.value = "";
    for (const item of marketButtons) item.setAttribute("aria-pressed", String(item.dataset.market === market));
    showMarketOverview(market);
    refreshOtherMovers();
    render();
  }
  showTrade(market, symbol);
  selectStrategySymbol(market, symbol);
  openChart(market, symbol, period);
  updateNseLink(market, symbol);
}

function updateNseLink(activeMarket, symbol) {
  const link = byId("nse-test");
  if (!link) return;
  const nse = activeMarket === "indian_stocks";
  byId("nse-practice").hidden = !nse;
  link.hidden = !nse;
  if (nse) {
    const plain = symbol.replace(/\.NS$/, "");
    link.href = "/nse?symbol=" + encodeURIComponent(plain) + "#chart";
    link.textContent = "Open " + plain + " on the NSE chart";
  }
}

function scrollToChart() {
  document.querySelector("#chart-host .tvc-stage").focus({ preventScroll: true });
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  byId("price-chart").scrollIntoView({ behavior: reduceMotion ? "instant" : "smooth", block: "start" });
}

function selectRow(row, historical = false) {
  const period = historical ? { start: row.baseline_date, end: row.as_of } : null;
  selectSymbol(market, row.symbol, period);
  scrollToChart();
}

function symbolButton(row, historical) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "symbol-button";
  button.textContent = row.symbol;
  button.title = "Open price chart for " + row.symbol;
  button.addEventListener("click", () => selectRow(row, historical));
  return button;
}

function textNode(text, className) {
  const element = document.createElement("span");
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function changeCell(value) {
  const className = value > 0 ? "positive" : value < 0 ? "negative" : "";
  return textNode(percentText(value), className);
}

function signalCell(row) {
  const content = document.createElement("div");
  content.className = "signals";
  content.append(textNode((row.signals ?? []).join(" · ")));
  if (row.risk_flag) {
    const warning = document.createElement("div");
    warning.className = "warning";
    warning.textContent = row.risk_flag;
    content.append(warning);
  }
  return content;
}

function momentumDescription(nse) {
  if (market !== "indian_stocks") return "Filtered candidates ranked by a momentum score. Daily stock RVOL may reflect a partial session.";
  if (!nse?.config) return "Liquid NSE stocks ranked on time-of-day RVOL, VWAP, 5-minute EMA 9/20 and volume-confirmed breakouts.";
  const c = nse.config;
  return [
    nse.session_state + " · NSE " + c.index + " snapshot " + dateTime(nse.snapshot_time) + ".",
    nse.universe + " stocks → " + nse.liquid + " with ADTV ≥ ₹" + c.min_avg_value_cr + " Cr → " + nse.checked
      + " checked on 5-minute bars → " + nse.qualifying + " qualify.",
    "Rules: TOD-RVOL ≥ " + c.tod_rvol_min + "× vs median of " + c.baseline_sessions + " sessions; above VWAP; EMA"
      + c.ema_fast + " > EMA" + c.ema_slow + "; breakout of opening-range or 30-min high with ≥ " + c.breakout_volume_mult
      + "× slot volume; excludes day change > " + c.max_day_change_pct + "% or > " + c.max_vwap_extension_pct
      + "% above VWAP; spread ≤ " + c.max_spread_pct + "% when live.",
    nse.message,
    nse.note,
  ].filter(Boolean).join(" ");
}

function statusCell(text, good, detail, title) {
  const content = document.createElement("div");
  content.className = "nse-status";
  content.append(textNode(text, good ? "positive" : "muted"));
  if (detail) content.append(textNode(detail, "muted nse-detail"));
  if (title) content.title = title;
  return content;
}

function breakoutCell(row) {
  const b = row.breakout;
  if (!b) return statusCell("None", false, "", row.breakout_status);
  const kind = b.kind.replace("Opening-range high", "ORH").replace(/(\d+)-min high/, "$1m high");
  const volume = b.volume_ratio == null ? "vol n/a" : number(b.volume_ratio) + "× vol";
  return statusCell(kind + " · " + b.bar_time, b.confirmed, (b.confirmed ? "" : "weak ") + volume + " · ₹" + number(b.level), row.breakout_status);
}

const conditionShortNames = [["TOD-RVOL", "RVOL"], ["VWAP", "VWAP"], ["EMA", "EMA"], ["Breakout", "BRK"]];

function conditionCell(row) {
  const met = row.conditions ?? [];
  const all = [...met, ...(row.missing ?? [])];
  const content = document.createElement("div");
  content.className = "nse-status";
  const tags = document.createElement("span");
  for (const [key, label] of conditionShortNames) {
    const name = all.find(item => item.includes(key));
    if (!name) continue;
    tags.append(textNode((met.includes(name) ? "✓" : "✗") + label + " ", met.includes(name) ? "positive" : "muted"));
  }
  content.append(tags, textNode(met.length + "/" + all.length + " · spread " + (row.spread_status ?? "n/a"), "muted nse-detail"));
  content.title = [...met.map(name => "✓ " + name), ...(row.missing ?? []).map(name => "✗ " + name),
    "Avg daily value ₹" + number(row.avg_value_cr) + " Cr", "TOD-RVOL as of " + (row.rvol_as_of ?? "–") + " vs " + (row.rvol_sessions ?? "–") + " sessions"].join("\n");
  return content;
}

function table(container, label, columns, rows, rowValues) {
  const element = document.createElement("table");
  element.setAttribute("aria-label", label);
  const heading = element.createTHead().insertRow();
  for (const label of columns) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    heading.append(cell);
  }
  const body = element.createTBody();
  rows.forEach((row, index) => {
    const line = body.insertRow();
    for (const value of rowValues(row, index)) {
      const cell = line.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  });
  container.append(element);
}

function renderDaily(kind) {
  const container = byId(kind);
  const gainers = kind === "gainers";
  const meta = byId(gainers ? "gainerMeta" : "momentumMeta");
  const data = dailyFeed.data;
  const state = data?.status?.[kind + ":" + market];
  const expired = data?.expired || (data?.timestamp && Date.now() - Date.parse(data.timestamp) > daySnapshotLifetime);
  const error = gainers ? data?.gainers?.errors?.[market] : data?.errors?.[market];
  const currency = marketSettings[market].currency;
  const rawRows = (gainers ? data?.gainers?.markets?.[market] : data?.[market]) ?? [];
  const rows = filtered(rawRows);
  container.replaceChildren();
  meta.textContent = gainers ? "Top 10" : "Top 5";
  if (!gainers) byId("momentum-description").textContent = momentumDescription(data?.indian_stocks_meta);

  if (expired) {
    meta.textContent = "Expired";
    statusMessage(container, "Snapshot expired. Refresh to reconnect.", true);
    return;
  }
  if (dailyFeed.error || error) {
    if (rawRows.length) {
      meta.textContent = "Stale";
      const lastSuccess = state?.last_success ?? data?.timestamp;
      statusMessage(container, "Showing the last available results from " + dateTime(lastSuccess) + ".", true);
    } else {
      meta.textContent = "Unavailable";
      statusMessage(container, dailyFeed.error || error, true);
      return;
    }
  }
  if (!rows.length) {
    const waiting = !data || data.loading;
    statusMessage(container, waiting ? "Scanning market data…" : rawRows.length
      ? "No displayed rows match your filters." : "No candidates matched the filters.");
    return;
  }

  if (gainers) {
    table(container, "Session gainers", ["Symbol", "Price", "Change", "Turnover (" + currency + " M)", "Quote time"], rows, row => [
      symbolButton(row, false),
      priceText(row.price, currency),
      changeCell(row.change_pct),
      number(row.turnover),
      textNode(dateTime(row.as_of), "muted"),
    ]);
    return;
  }

  if (market === "indian_stocks") {
    meta.textContent = "Top " + rows.length;
    table(container, "NSE intraday momentum shortlist",
      ["Symbol", "Price", "Change", "TOD-RVOL", "VWAP", "EMA 9/20", "Breakout", "Turnover ₹Cr", "Score", "Conditions"], rows, row => [
        symbolButton(row, false),
        priceText(row.price, currency),
        changeCell(row.change_pct),
        textNode(number(row.tod_rvol) + "×", row.tod_rvol >= (data?.indian_stocks_meta?.config?.tod_rvol_min ?? 1.5) ? "positive" : "muted"),
        statusCell(row.vwap_status === "Above VWAP" ? "Above" : "Below", row.vwap_status === "Above VWAP", "₹" + number(row.vwap) + " · " + percentText(row.vwap_gap_pct)),
        statusCell(row.ema_fast > row.ema_slow ? "9 > 20" : "9 ≤ 20", row.ema_fast > row.ema_slow, number(row.ema_fast) + " / " + number(row.ema_slow), row.ema_status),
        breakoutCell(row),
        number(row.turnover),
        textNode(number(row.score), "score"),
        conditionCell(row),
      ]);
    return;
  }

  table(container, "Momentum shortlist", ["Symbol", "Price", "Change", "RVOL", "High hold", "Score", "Signals"], rows, row => [
    symbolButton(row, false),
    priceText(row.price, currency),
    changeCell(row.change_pct),
    number(row.rvol) + "×",
    number(row.high_hold_pct) + "%",
    textNode(number(row.score), "score"),
    signalCell(row),
  ]);
}

function renderSessionMovers() {
  const mode = modeInput.value;
  byId("gainers-title").textContent = modeTitles[mode];
  const description = byId("daily-description");
  const nse = market === "indian_stocks" && mode === "gainers";
  byId("nse-filters").hidden = !nse;
  if (nse) {
    renderNseGainers();
    return;
  }
  if (mode === "gainers") {
    description.textContent = marketSettings[market].description;
    renderDaily("gainers");
    return;
  }
  const container = byId("gainers");
  const badge = byId("gainerMeta");
  container.replaceChildren();
  const data = moversData?.market === market && moversData?.mode === mode ? moversData : null;
  description.textContent = data ? [data.source, data.basis].filter(Boolean).join(" · ") : "Checking the selected market feed.";
  if (!data || data.status !== "ok") {
    badge.textContent = data ? "Unavailable" : "Loading";
    statusMessage(container, data ? "The market feed is unavailable. Refresh to try again." : "Loading session movers…", Boolean(data));
    return;
  }
  const rows = filtered(data.rows ?? []);
  badge.textContent = "Top 10";
  if (!rows.length) {
    statusMessage(container, data.rows?.length ? "No displayed rows match your filters." : "No results returned by the source.");
    return;
  }
  const currency = marketSettings[market].currency;
  const showShares = mode === "active" && market !== "crypto";
  const volumeColumns = showShares ? ["Shares traded", "Turnover (M)"] : ["Turnover (M)"];
  table(container, modeTitles[mode], ["Symbol", "Price", "Change", ...volumeColumns, "Quote time"], rows, row => [
    symbolButton(row, false), priceText(row.price, currency), changeCell(row.change_pct),
    ...(showShares ? [number(row.volume)] : []),
    validTurnover(row.turnover, currency), textNode(dateTime(row.as_of), "muted"),
  ]);
}

function validTurnover(value, currency) {
  return Number.isFinite(value) ? number(value) + " " + currency : "—";
}

function nseParams() {
  const params = new URLSearchParams();
  for (const [name, id, fallback] of [["min_price", "price", 20], ["min_gain", "gain", 3],
    ["min_turnover", "turnover", 10], ["min_rvol", "rvol", 2]]) {
    const value = byId("nse-min-" + id).valueAsNumber;
    params.set(name, Number.isFinite(value) && value >= 0 ? value : fallback);
  }
  params.set("require_rvol", byId("nse-require-rvol").checked);
  params.set("exclude_locked", byId("nse-exclude-locked").checked);
  params.set("sort", byId("nse-sort").value);
  params.set("descending", byId("nse-descending").checked);
  return params;
}

function renderNseGainers() {
  const container = byId("gainers");
  const data = moversData?.market === market && moversData?.mode === "gainers" ? moversData : null;
  container.replaceChildren();
  byId("gainerMeta").textContent = !data ? "Loading" : data.status !== "ok" ? "Unavailable" : data.session_state;
  byId("daily-description").textContent = data?.basis || "Validating NSE quotes and exchange instrument metadata…";
  if (!data || data.status !== "ok") {
    statusMessage(container, data?.message || (data ? "Validated NSE feed unavailable. No Yahoo substitute is displayed." : "Loading validated session gainers…"), Boolean(data));
    return;
  }
  statusMessage(container, `${data.coverage} constituents covered · ${data.rows.length} matches · ${data.unavailable_rvol} with unavailable RVOL · ${data.ipo_count} listing-session IPOs excluded. Checked ${dateTime(data.checked_at)}. Missing RVOL passes only when “Require available RVOL” is off.`);
  const reasons = Object.entries(data.rejected || {});
  if (reasons.length) statusMessage(container, "Withheld: " + reasons.map(([reason, count]) => `${reason.replaceAll("_", " ")}: ${count}`).join(" · "));
  if (data.ipos?.length) statusMessage(container, "Listing-session IPOs (separate from regular gainers): " + data.ipos.map(row => row.symbol + " · " + row.name).join("; "));
  const rows = filtered(data.rows || []).filter(row => row.quote_status !== "Current"
    || Date.now() - Date.parse(row.as_of) <= 180000);
  if (!rows.length) {
    statusMessage(container, "No validated stocks match these filters.");
    return;
  }
  table(container, "Validated NSE session gainers", ["Symbol", "Company", "LTP", "Previous close", "Session change (%)", "Volume", "Same-time RVOL", "Turnover (₹ crore)", "Spread (%)", "Circuit status", "Quote time"], rows, row => [
    symbolButton(row, false), row.name, priceText(row.price, "INR"), priceText(row.previous_close, "INR"),
    textNode(percentText(row.change_pct) + (row.reference_price !== row.previous_close ? " *" : ""), row.change_pct >= 0 ? "positive" : "negative"),
    number(row.volume), Number.isFinite(row.rvol) ? number(row.rvol) + "× (" + row.rvol_sessions + " sessions)" : "Unavailable",
    number(row.turnover), Number.isFinite(row.spread_pct) ? number(row.spread_pct) + "%" : "Unavailable",
    row.circuit_status, textNode(dateTime(row.as_of), "muted"),
  ]);
  statusMessage(container, "* Corporate-action sessions use the exchange-adjusted reference instead of the unadjusted previous close. Circuit lock requires the exchange band plus one-sided order-book quantities; unavailable depth cannot prove a lock.");
}

async function refreshOtherMovers() {
  const mode = modeInput.value;
  const requestedMarket = market;
  const nse = requestedMarket === "indian_stocks" && mode === "gainers";
  const params = nse ? nseParams() : new URLSearchParams({ market: requestedMarket, mode });
  const key = params.toString();
  if (moversRequest?.market === requestedMarket && moversRequest?.mode === mode && moversRequest.key === key) return;
  moversRequest?.controller.abort();
  moversRequest = null;
  if (mode === "gainers" && !nse) return;
  const controller = new AbortController();
  const request = { market: requestedMarket, mode, controller, key };
  moversRequest = request;
  try {
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(nse ? 120000 : 15000)]);
    const response = await fetch((nse ? "/api/nse/session-gainers?" : "/api/session-movers?") + params, { signal, cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    const data = await response.json();
    if (moversRequest === request) moversData = { ...data, market: requestedMarket, mode };
  } catch {
    if (moversRequest === request) moversData = { market: requestedMarket, mode, status: "unavailable" };
  } finally {
    if (moversRequest === request) {
      moversRequest = null;
      renderSessionMovers();
    }
  }
}

function renderHistory() {
  const container = byId("gainers-60d");
  const coverage = byId("gainers-60d-coverage");
  const meta = byId("gainer60Meta");
  const data = historicalFeed.data;
  const state = data?.status?.[market];
  const rawRows = data?.markets?.[market] ?? [];
  const rows = filtered(rawRows);
  const freshness = { loading: "Loading", stale: "Stale", error: "Unavailable", ok: "Top 10" };
  meta.textContent = historicalFeed.error ? "Unavailable" : freshness[state?.state] ?? "Loading";
  coverage.textContent = [
    state?.universe,
    state?.candidates ? state.compared + " of " + state.candidates + " symbols compared" : "",
    state?.session_date ? "Through " + sessionText(state.session_date) : "",
    state?.cutoff ? "Baseline target " + sessionText(state.cutoff) : "",
    state?.price_basis,
  ].filter(Boolean).join(" · ") || "Checking available market history.";
  container.replaceChildren();

  if (historicalFeed.error) {
    statusMessage(container, historicalFeed.error, true);
    return;
  }
  if (state?.message) statusMessage(container, state.message, true);
  if (!rows.length) {
    if (!state?.message) {
      const waiting = !state || state.state === "loading";
      statusMessage(container, waiting ? "Comparing daily closes…" : rawRows.length
        ? "No displayed rows match your filters." : "No positive 60-day returns in this scan.");
    }
    return;
  }
  table(container, "60-day gainers", ["Symbol", "Return", "From close", "To close"], rows, row => {
    const from = document.createElement("div");
    from.append(priceText(row.baseline_price, row.currency), document.createElement("br"), textNode(sessionText(row.baseline_date), "muted"));
    const to = document.createElement("div");
    to.append(priceText(row.price, row.currency), document.createElement("br"), textNode(sessionText(row.as_of), "muted"));
    return [symbolButton(row, true), changeCell(row.change_pct), from, to];
  });
}

function render() {
  for (const key of Object.keys(marketSettings)) suggest(key, [...(dailyFeed.data?.gainers?.markets?.[key] ?? []), ...(dailyFeed.data?.[key] ?? []), ...(historicalFeed.data?.markets?.[key] ?? [])]);
  byId("market-source").textContent = marketSettings[market].source;
  renderSessionMovers();
  renderDaily("momentum");
  renderHistory();
  const [minPrice, maxPrice] = filterInputs.map(input => input.valueAsNumber);
  const note = byId("mover-filter-note");
  const invalidRange = Number.isFinite(minPrice) && Number.isFinite(maxPrice) && minPrice > maxPrice;
  note.classList.toggle("warning", invalidRange);
  note.textContent = invalidRange ? "Minimum price is above maximum price."
    : "Filters narrow the rows already returned by each board. Prices use " + marketSettings[market].currency + ".";
}

function updateStatus() {
  const status = byId("status");
  const data = dailyFeed.data;
  if (dailyFeed.error) status.textContent = "Market feeds could not be reached";
  else if (data?.expired) status.textContent = "Snapshot expired";
  else if (!data || data.loading) status.textContent = "Scanning market feeds";
  else {
    const timestamp = new Date(data.timestamp);
    const label = Number.isFinite(timestamp.valueOf())
      ? timestamp.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
      : "—";
    status.textContent = "Scan " + label + (data.refreshing ? " · updating" : "");
  }
  byId("refresh").disabled = dailyFeed.pending || historicalFeed.pending;
}

async function refreshFeed(feed) {
  if (feed.pending) return;
  clearTimeout(feed.poll);
  feed.pending = true;
  updateStatus();
  try {
    const response = await fetch(feed.url, { signal: AbortSignal.timeout(15000), cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    feed.data = await response.json();
    feed.error = "";
    if (feed.data.loading || feed.data.refreshing) {
      feed.poll = setTimeout(() => refreshFeed(feed), 2300);
    }
  } catch (error) {
    feed.error = error.name === "TimeoutError" ? "Request timed out. Refresh to try again." : "Feed unavailable. Refresh to try again.";
  } finally {
    feed.pending = false;
    updateStatus();
    render();
  }
}

function refresh() {
  refreshFeed(dailyFeed);
  refreshFeed(historicalFeed);
  refreshOtherMovers();
  refreshTrade();
  refreshMarketOverview();
}

function schedule() {
  clearInterval(intervalTimer);
  const interval = Number(byId("interval").value);
  if (interval <= 0) return;
  intervalTimer = setInterval(() => {
    if (document.hidden) return;
    refresh();
    refreshChart(true);
  }, interval);
}

for (const button of marketButtons) {
  button.addEventListener("click", () => {
    if (market === button.dataset.market) return;
    selectSymbol(button.dataset.market, symbols[button.dataset.market]);
  });
}
onPickSymbol((nextMarket, symbol) => selectSymbol(nextMarket, symbol));
modeInput.addEventListener("change", () => {
  refreshOtherMovers();
  renderSessionMovers();
});
byId("search").addEventListener("input", render);
for (const input of filterInputs) input.addEventListener("input", render);
byId("mover-reset-filters").addEventListener("click", () => {
  for (const input of filterInputs) input.value = "";
  render();
});
byId("refresh").addEventListener("click", () => {
  refresh();
  refreshChart();
});
byId("interval").addEventListener("change", schedule);
byId("nse-apply").addEventListener("click", () => {
  moversData = null;
  refreshOtherMovers();
  renderSessionMovers();
});
setInterval(() => {
  if (market === "indian_stocks" && modeInput.value === "gainers") renderNseGainers();
  const data = dailyFeed.data;
  if (data?.timestamp && Date.now() - Date.parse(data.timestamp) > daySnapshotLifetime) render();
}, 10000);
initializeTrade(item => {
  selectSymbol(item.market, item.symbol);
  scrollToChart();
});
showMarketOverview(market);
selectSymbol(market, symbols[market]);
render();
schedule();
refresh();
