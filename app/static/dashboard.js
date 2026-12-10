import { openChart, refreshChart, percentText, priceText, sessionText } from "./chart.js";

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
    source: "NSE equities · Yahoo Finance",
    description: "Regular-session gains in NSE stocks covered by Yahoo. Quotes may be delayed.",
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
  return rows.filter(row => row.symbol.toUpperCase().includes(query));
}

function selectRow(row, historical = false) {
  symbols[market] = row.symbol;
  const period = historical ? { start: row.baseline_date, end: row.as_of } : null;
  openChart(market, row.symbol, period);
  byId("chart-title").focus({ preventScroll: true });
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  byId("price-chart").scrollIntoView({ behavior: reduceMotion ? "instant" : "smooth", block: "start" });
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
      ? "No displayed symbols match your search." : "No candidates matched the filters.");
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
        ? "No displayed symbols match your search." : "No positive 60-day returns in this scan.");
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
  byId("market-source").textContent = marketSettings[market].source;
  byId("daily-description").textContent = marketSettings[market].description;
  renderDaily("gainers");
  renderDaily("momentum");
  renderHistory();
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
}

function schedule() {
  clearInterval(intervalTimer);
  const interval = Number(byId("interval").value);
  if (interval > 0) intervalTimer = setInterval(refresh, interval);
}

for (const button of marketButtons) {
  button.addEventListener("click", () => {
    if (market === button.dataset.market) return;
    market = button.dataset.market;
    for (const item of marketButtons) item.setAttribute("aria-pressed", String(item === button));
    render();
    openChart(market, symbols[market]);
  });
}
byId("search").addEventListener("input", render);
byId("refresh").addEventListener("click", () => {
  refresh();
  refreshChart();
});
byId("interval").addEventListener("change", schedule);
setInterval(() => {
  const data = dailyFeed.data;
  if (data?.timestamp && Date.now() - Date.parse(data.timestamp) > daySnapshotLifetime) render();
}, 10000);
render();
schedule();
refresh();
openChart(market, symbols[market]);
