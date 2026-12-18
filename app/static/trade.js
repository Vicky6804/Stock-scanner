import { setSessionLevels } from "./chart.js";

const byId = id => document.getElementById(id);
const markets = {
  crypto: { label: "Crypto", currency: "USDT", units: "base units" },
  indian_stocks: { label: "NSE", currency: "INR", units: "shares" },
  us_stocks: { label: "US", currency: "USD", units: "shares" },
};
const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 2 });
const precise = new Intl.NumberFormat(undefined, { maximumFractionDigits: 8 });
const states = {
  current: "Current session",
  last_completed: "Last completed session",
  intraday_uncertain: "Session completion unconfirmed",
};
const storageKey = "momentum-desk-watchlist-v1";
const jobs = new Map();
let selected = null;
let spotRules = null;
let overviewMarket = null;
let watchlist = readWatchlist();
let openSaved;

function node(tag, value = "", className) {
  const element = document.createElement(tag);
  if (value !== "") element.textContent = value;
  if (className) element.className = className;
  return element;
}

function valid(value) {
  return Number.isFinite(value);
}

function dateTime(value, timeZone) {
  if (!value) return null;
  const stamp = new Date(value);
  if (!valid(stamp.valueOf())) return null;
  return stamp.toLocaleString(undefined, {
    ...(timeZone ? { timeZone } : {}),
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
}

function basisDate(value) {
  if (typeof value !== "string") return null;
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : dateTime(value);
}

function price(value, currency) {
  return valid(value) ? precise.format(value) + (currency ? " " + currency : "") : null;
}

function percent(value) {
  if (!valid(value)) return null;
  return (value > 0 ? "+" : "") + value.toFixed(2) + "%";
}

function amount(value, units) {
  return valid(value) ? compact.format(value) + (units ? " " + units : "") : null;
}

function numberTone(value) {
  return value > 0 ? "positive" : value < 0 ? "negative" : "";
}

function metricList(metrics) {
  const list = node("dl", "", "trade-metrics");
  for (const [label, value, tone] of metrics) {
    const item = node("div", "", "trade-metric");
    const known = value !== null && value !== "" && value !== undefined;
    item.append(node("dt", label), node("dd", known ? value : "Unavailable", known ? tone : "muted"));
    list.append(item);
  }
  return list;
}

function block(container, heading, metrics, caption) {
  const section = node("section", "", "trade-block");
  section.append(node("h3", heading));
  if (caption) section.append(node("p", caption, "muted trade-caption"));
  section.append(metricList(metrics));
  container.append(section);
}

function passthroughLinks(links) {
  const list = node("div", "", "market-links");
  for (const { label, url } of links ?? []) {
    const link = externalLink(label, url);
    if (link) list.append(link);
  }
  return list;
}

function externalLink(label, rawUrl) {
  if (!label || typeof rawUrl !== "string") return null;
  try {
    const url = new URL(rawUrl);
    if (url.protocol !== "https:" || url.username || url.password) return null;
    const link = node("a", label);
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  } catch {
    return null;
  }
}

async function load(id, key, path, parameters, render, label) {
  const preceding = jobs.get(id);
  if (preceding?.key === key && preceding.pending) return;
  preceding?.controller.abort();
  const controller = new AbortController();
  const request = { controller, key, pending: true };
  jobs.set(id, request);
  const container = byId(id);
  if (preceding?.key !== key) {
    container.replaceChildren(node("p", "Checking " + label + "…", "muted panel-note"));
  }
  try {
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]);
    const response = await fetch(path + "?" + new URLSearchParams(parameters), { signal, cache: "no-store" });
    if (id === "market-overview" && response.status === 404 && jobs.get(id) === request) {
      container.replaceChildren(node("p", "This server is running an older version of Momentum Desk. Start the updated app to load the workspace.", "warning panel-note"));
      return;
    }
    if (!response.ok) throw new Error("HTTP " + response.status);
    const result = await response.json();
    if (jobs.get(id) === request) render(container, result);
  } catch {
    if (jobs.get(id) === request && !controller.signal.aborted) {
      if (id === "trade-snapshot") setSessionLevels(null);
      if (id === "trade-research") spotRules = null;
      container.replaceChildren(node("p", "Could not load " + label + ". Refresh to try again.", "warning panel-note"));
    }
  } finally {
    request.pending = false;
  }
}

function renderOverview(container, data) {
  const cards = node("div", "", "benchmark-strip");
  cards.tabIndex = 0;
  cards.setAttribute("role", "group");
  cards.setAttribute("aria-label", "Market benchmarks. Scroll for more on small screens.");
  for (const item of data.benchmarks ?? []) {
    const card = node("div", "", "benchmark");
    const indexed = item.status === "ok" && valid(item.price);
    const summary = node("div", "", "benchmark-values");
    summary.append(node("strong", indexed ? precise.format(item.price) : "Unavailable"));
    if (indexed && valid(item.change_pct)) {
      summary.append(node("span", percent(item.change_pct), numberTone(item.change_pct)));
    }
    card.append(node("h2", item.name || item.symbol), summary);
    const observed = dateTime(item.as_of);
    const subtitle = [item.basis, item.session_date, observed, item.source].filter(Boolean).join(" · ");
    if (subtitle) card.append(node("p", subtitle, "muted"));
    cards.append(card);
  }
  if (!cards.childElementCount) cards.append(node("p", "Benchmark data is unavailable.", "muted"));
  container.replaceChildren(cards, passthroughLinks(data.reference_links));
}

function rangeValue(range, currency) {
  if (!valid(range?.low) || !valid(range?.high)) return null;
  return price(range.low) + " – " + price(range.high, currency);
}

function renderSnapshot(container, data) {
  setSessionLevels(data);
  const { market, currency, timezone, session, last, prior, history, extended } = data;
  const units = data.volume_unit || markets[market]?.units;
  const lastAt = dateTime(last?.time, timezone);
  const sessionAt = dateTime(session?.as_of, timezone);
  const fetchedAt = dateTime(data.fetched_at, timezone);
  const method = market === "crypto" ? "Latest received Binance data" : "Stock data may be delayed";
  const label = [data.source, method].filter(Boolean).join(" · ");
  const timeLabel = last?.time_basis?.includes("bar start") ? "Last bar started " : "Price at ";
  const disclosure = [label, lastAt ? timeLabel + lastAt : "Trade time unavailable", last?.time_basis,
    fetchedAt ? "Fetched " + fetchedAt : null]
    .filter(Boolean).join(" · ");
  container.replaceChildren(node("p", disclosure, "muted trade-caption"));
  block(container, session?.kind === "utc_day" ? "UTC trading day" : "Trading session", [
    ["Last reported price", price(last?.price, currency)],
    ["Session change", percent(session?.change_pct), numberTone(session?.change_pct)],
    ["Open gap vs prior close", percent(session?.gap_pct), numberTone(session?.gap_pct)],
    ["Open", price(session?.open, currency)],
    ["High", price(session?.high, currency)],
    ["Low", price(session?.low, currency)],
    ["Session volume", amount(session?.volume, units)],
    ["Session VWAP", price(session?.vwap, currency)],
  ], [states[session?.state], session?.date, sessionAt ? "Bars through " + sessionAt : null]
    .filter(Boolean).join(" · "));

  block(container, "Levels and activity", [
    ["First 5 min low – high", rangeValue(session?.opening_range_5m, currency)],
    ["First 15 min low – high", rangeValue(session?.opening_range_15m, currency)],
    ["Prior high", price(prior?.high, currency)],
    ["Prior low", price(prior?.low, currency)],
    ["Prior close", price(prior?.close, currency)],
    ["Daily ATR (14)", price(history?.atr_14, currency)],
    ["Avg daily volume (20)", amount(history?.average_daily_volume_20, units)],
    ["Volume vs avg full day", valid(history?.volume_vs_full_day_avg) ? history.volume_vs_full_day_avg.toFixed(2) + "×" : null],
    ...(market === "crypto" ? [] : [[
      "Same-time relative volume",
      valid(history?.same_time_rvol) && valid(history?.same_time_sessions) && valid(history?.same_time_elapsed_minutes)
        ? history.same_time_rvol.toFixed(2) + "× over " + history.same_time_elapsed_minutes
          + " min vs " + history.same_time_sessions + " sessions"
        : null,
    ]]),
  ], prior?.date ? "Prior trading session " + prior.date : null);

  for (const [key, heading] of [["pre_market", "Premarket"], ["post_market", "After hours"]]) {
    const segment = extended?.[key];
    if (segment) {
      block(container, heading, [
        ["Last reported price", price(segment.last, currency)],
        [key === "pre_market" ? "Change vs prior close" : "Change vs regular close", percent(segment.change_pct), numberTone(segment.change_pct)],
        ["High", price(segment.high, currency)],
        ["Low", price(segment.low, currency)],
        ["Volume", amount(segment.volume, units)],
      ], dateTime(segment.as_of, timezone) || segment.date);
    } else if (market === "us_stocks") {
      container.append(node("p", heading + " bars unavailable from Yahoo Finance.", "muted panel-note"));
    }
  }
  const notes = [...new Set([session?.vwap_method, ...(data.notes ?? [])].filter(Boolean))];
  if (notes.length) {
    const details = node("details", "", "trade-notes");
    const list = node("ul");
    for (const note of notes) list.append(node("li", note));
    details.append(node("summary", "Methods and data coverage"), list);
    container.append(details);
  }
}

function researchCaption(part, suffix) {
  return [part?.source, suffix].filter(Boolean).join(" · ");
}

function emptySection(part, description) {
  if (part?.status === "not_supported") return description + " are not provided for this market.";
  if (part?.status === "ok") return "No " + description.toLowerCase() + " returned by the source.";
  return description + " unavailable.";
}

function researchList(container, part, title, emptyLabel, makeItem) {
  const section = node("section", "", "trade-block");
  section.append(node("h3", title));
  if (part?.source) section.append(node("p", part.source, "muted trade-caption"));
  const items = part?.items ?? [];
  if (items.length) {
    const list = node("ul", "", "research-items");
    for (const item of items) list.append(makeItem(item));
    section.append(list);
  } else {
    section.append(node("p", emptySection(part, emptyLabel), "muted panel-note"));
  }
  if (part?.note) section.append(node("p", part.note, "muted trade-caption"));
  container.append(section);
}

function renderResearch(container, data) {
  const { profile, quote, events, news, market } = data;
  spotRules = market === "crypto" && profile?.status === "ok" ? profile : null;
  const currency = profile?.currency || markets[market]?.currency;
  const checked = dateTime(data.checked_at);
  container.replaceChildren(node("p", checked ? "Provider checked " + checked : "Provider check time unavailable", "muted trade-caption"));
  if (market === "crypto") {
    block(container, "Spot instrument", [
      ["Base asset", profile?.base_asset],
      ["Quote asset", profile?.quote_asset],
      ["Pair status", profile?.trade_status],
      ["Spot trading allowed", typeof profile?.spot_trading_allowed === "boolean" ? (profile.spot_trading_allowed ? "Yes" : "No") : null],
      ["Price tick", price(profile?.tick_size, currency)],
      ["Quantity increment", price(profile?.quantity_step, profile?.base_asset)],
      ["Minimum notional", price(profile?.min_notional, currency)],
    ], researchCaption(profile, profile?.note));
  } else {
    block(container, profile?.company || "Instrument", [
      ["Exchange", profile?.exchange],
      ["Sector", profile?.sector],
      ["Industry", profile?.industry],
      ["Market cap", amount(profile?.market_cap, currency)],
      ["Shares outstanding", amount(profile?.shares_outstanding)],
      ["Provider-reported float", amount(profile?.float_shares)],
      ["52-week high", price(profile?.fifty_two_week_high, currency)],
      ["52-week low", price(profile?.fifty_two_week_low, currency)],
    ], researchCaption(profile, profile?.note));
  }

  const quoteAt = dateTime(quote?.as_of);
  const receipt = dateTime(quote?.received_at);
  const quoteTime = quoteAt ? "Quote at " + quoteAt : receipt ? "Received " + receipt + " · quote time unavailable" : "Quote time unavailable";
  const quoteDetails = [quoteTime, quote?.market_state, quote?.note].filter(Boolean).join(" · ");
  block(container, "Bid, ask and spread", [
    ["Bid", price(quote?.bid, quote?.currency || currency)],
    ["Ask", price(quote?.ask, quote?.currency || currency)],
    ["Reported bid size", amount(quote?.bid_size)],
    ["Reported ask size", amount(quote?.ask_size)],
    ["Spread", price(quote?.spread, quote?.currency || currency)],
    ["Spread vs midpoint", percent(quote?.spread_pct)],
  ], researchCaption(quote, quoteDetails));

  researchList(container, events, "Company events", "Event dates", item => {
    const result = node("li");
    const title = (item.type || "Event").replaceAll("_", " ");
    const eventDates = [basisDate(item.date), basisDate(item.end_date)].filter(Boolean).join(" to ");
    result.append(node("strong", title), node("span", [eventDates, item.note].filter(Boolean).join(" · "), "muted"));
    return result;
  });
  researchList(container, news, "Headlines", "Headlines", item => {
    const result = node("li");
    result.append(externalLink(item.title, item.url) || node("strong", item.title || "Untitled headline"));
    result.append(node("span", [item.publisher, dateTime(item.published_at) || "Publication time unavailable"].filter(Boolean).join(" · "), "muted"));
    return result;
  });
}

function readWatchlist() {
  try {
    const parsed = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(item => Object.hasOwn(markets, item?.market)
      && typeof item.symbol === "string" && item.symbol.length > 0 && item.symbol.length <= 40).slice(0, 60);
  } catch {
    return [];
  }
}

function saveWatchlist() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(watchlist));
    return true;
  } catch {
    byId("watch-message").textContent = "Your browser could not save the watchlist. Changes will last until you leave this page.";
    return false;
  }
}

function sameSelection(a, b) {
  return a?.market === b?.market && a?.symbol === b?.symbol;
}

function renderWatchlist() {
  const container = byId("watch-items");
  const add = byId("watch-add");
  const isSaved = watchlist.some(item => sameSelection(item, selected));
  add.textContent = isSaved ? "Symbol saved" : "Save current symbol";
  add.disabled = !selected || isSaved || watchlist.length === 60;
  container.replaceChildren();
  if (!watchlist.length) {
    container.append(node("li", "Save symbols to revisit them from this browser.", "muted watch-empty"));
  }
  for (const item of watchlist) {
    const chip = node("li", "", "watch-chip");
    const select = node("button", item.symbol + " · " + markets[item.market].label);
    select.type = "button";
    select.setAttribute("aria-pressed", String(sameSelection(item, selected)));
    select.addEventListener("click", () => openSaved(item));
    const remove = node("button", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", "Remove " + item.symbol + " from watchlist");
    remove.addEventListener("click", () => {
      watchlist = watchlist.filter(saved => !sameSelection(saved, item));
      if (saveWatchlist()) byId("watch-message").textContent = "Removed " + item.symbol + ".";
      renderWatchlist();
      byId("watch-add").focus();
    });
    chip.append(select, remove);
    container.append(chip);
  }
}

function inputValue(name, fallback = NaN) {
  const input = byId("plan-" + name);
  return input.value === "" ? fallback : input.valueAsNumber;
}

function calculate(event) {
  event.preventDefault();
  const result = byId("plan-result");
  const showError = message => result.replaceChildren(node("p", message, "warning panel-note"));
  if (!selected) return showError("Choose a symbol before calculating position size.");
  const { currency } = markets[selected.market];
  const long = byId("plan-side").value === "long";
  const sign = long ? 1 : -1;
  const entry = inputValue("entry"), stop = inputValue("stop"), target = inputValue("target");
  const budget = inputValue("risk"), cap = inputValue("cap", Infinity);
  const feeRate = inputValue("fee", 0) / 100, slippage = inputValue("slip", 0) / 100;
  if (![entry, stop, target, budget].every(value => valid(value) && value > 0) || !(cap > 0)) {
    return showError("Prices, loss budget and any position cap must be greater than zero.");
  }
  if ((entry - stop) * sign <= 0 || (target - entry) * sign <= 0) {
    return showError(long ? "For a long plan, set the stop below entry and target above entry."
      : "For a short plan, set the target below entry and stop above entry.");
  }

  const entryFill = entry * (1 + sign * slippage);
  const stopFill = stop * (1 - sign * slippage);
  const targetFill = target * (1 - sign * slippage);
  const riskPerUnit = (entryFill - stopFill) * sign + (entryFill + stopFill) * feeRate;
  const rewardPerUnit = (targetFill - entryFill) * sign - (entryFill + targetFill) * feeRate;
  const rawSize = Math.min(budget / riskPerUnit, cap / entryFill);
  const crypto = selected.market === "crypto";
  const reportedStep = long && valid(spotRules?.quantity_step) && spotRules.quantity_step > 0
    ? spotRules.quantity_step : null;
  const increment = crypto ? reportedStep ?? 0.00000001 : 1;
  const size = Math.floor(rawSize / increment) * increment;
  if (![riskPerUnit, rewardPerUnit, size].every(valid) || riskPerUnit <= 0) {
    return showError("These inputs exceed the calculator's supported range.");
  }
  const modeledRisk = size * riskPerUnit;
  const modeledReward = size * rewardPerUnit;
  if (![size * entryFill, modeledRisk, modeledReward, rewardPerUnit / riskPerUnit].every(valid)) {
    return showError("These inputs exceed the calculator's supported range.");
  }
  const units = crypto ? "units" : "shares";
  result.replaceChildren(metricList([
    ["Estimated size", precise.format(size) + " " + units],
    ["Position value at entry", price(size * entryFill, currency)],
    ["Loss at stop", price(modeledRisk, currency)],
    ["Net at target", price(modeledReward, currency), numberTone(modeledReward)],
    ["Risk per " + (crypto ? "unit" : "share"), price(riskPerUnit, currency)],
    ["Net reward ÷ risk", (rewardPerUnit / riskPerUnit).toFixed(2) + "×", numberTone(rewardPerUnit)],
  ]));
  if (size === 0) result.append(node("p", "No position fits these inputs after rounding down.", "warning panel-note"));
  if (rewardPerUnit <= 0) result.append(node("p", "The modeled result at the target is not profitable after the entered costs.", "warning panel-note"));
  if (crypto && reportedStep) {
    result.append(node("p", "Size rounded down to the reported Binance Spot quantity increment of "
      + precise.format(reportedStep) + ".", "muted panel-note"));
    if (size > 0 && valid(spotRules.min_notional) && size * entryFill < spotRules.min_notional) {
      result.append(node("p", "Modeled entry value is below the reported Binance Spot minimum of "
        + price(spotRules.min_notional, currency) + ".", "warning panel-note"));
    }
  } else if (crypto) {
    const note = long ? "Sizing uses up to eight decimal places. Verify the exchange increment and minimum."
      : "This models a hypothetical short. Binance Spot pair data does not verify short availability.";
    result.append(node("p", note, "muted panel-note"));
  }
  if (feeRate === 0 || slippage === 0) {
    const omitted = feeRate === 0 && slippage === 0 ? "Fees and slippage are" : feeRate === 0 ? "Fees are" : "Slippage is";
    result.append(node("p", omitted + " modeled as zero.", "muted panel-note"));
  }
}

export function initializeTrade(openSymbol) {
  openSaved = openSymbol;
  renderWatchlist();
  byId("watch-add").addEventListener("click", () => {
    if (!selected || watchlist.length >= 60 || watchlist.some(item => sameSelection(item, selected))) return;
    watchlist = [...watchlist, selected];
    if (saveWatchlist()) byId("watch-message").textContent = "Saved " + selected.symbol + ".";
    renderWatchlist();
  });
  byId("risk-plan").addEventListener("submit", calculate);
  byId("risk-plan").addEventListener("input", () => byId("plan-result").replaceChildren());
}

export function showTrade(market, symbol) {
  if (sameSelection(selected, { market, symbol })) return;
  if (selected) {
    for (const name of ["entry", "stop", "target"]) byId("plan-" + name).value = "";
    if (selected.market !== market) {
      for (const name of ["risk", "cap"]) byId("plan-" + name).value = "";
    }
    byId("plan-result").replaceChildren();
  }
  selected = { market, symbol };
  spotRules = null;
  byId("trade-symbol").textContent = symbol;
  byId("research-symbol").textContent = symbol;
  byId("plan-currency").textContent = symbol + " · " + markets[market].currency;
  byId("watch-message").textContent = "";
  renderWatchlist();
  refreshTrade();
}

export function refreshTrade() {
  if (!selected) return;
  const { market, symbol } = selected;
  const key = market + ":" + symbol;
  load("trade-snapshot", key, "/api/trade-context", selected, renderSnapshot, "the session snapshot");
  load("trade-research", key, "/api/research", selected, renderResearch, "symbol research");
}

export function showMarketOverview(market) {
  overviewMarket = market;
  refreshMarketOverview();
}

export function refreshMarketOverview() {
  if (overviewMarket) {
    load("market-overview", overviewMarket, "/api/market-overview", { market: overviewMarket }, renderOverview, "market benchmarks");
  }
}
