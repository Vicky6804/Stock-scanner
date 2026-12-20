const byId = id => document.getElementById(id);
const storageKey = "momentum-strategy-v1";
const groups = [
  ["Data and entry rules", [
    ["range", "History window", "select", "5d", ["5d", "1mo", "60d", "3mo", "6mo", "1y", "custom"]],
    ["interval", "Candle interval", "select", "15m", ["1m", "5m", "15m", "1h", "1d"]],
    ["start", "Custom start", "date", ""], ["end", "Custom end", "date", ""],
    ["name", "Strategy name", "text", "My momentum rules"],
    ["trigger", "Entry trigger", "select", "macd_cross", ["macd_cross", "ema_cross", "breakout"]],
    ["ma_type", "Moving average type (cross + trend)", "select", "ema", ["ema", "sma"]],
    ["direction", "Direction (shorts hypothetical)", "select", "long", ["long", "short", "both"]],
    ["fast", "Fast MA / MACD", "number", 12, 2, 100],
    ["slow", "Slow MA / MACD", "number", 26, 3, 200],
    ["signal", "MACD signal EMA", "number", 9, 2, 100],
    ["breakout_period", "Breakout lookback bars", "number", 20, 2, 100],
    ["trend_filter", "Require moving-average trend alignment", "checkbox", true],
    ["vwap_filter", "Require session VWAP alignment", "checkbox", false],
    ["rsi_filter", "Require RSI range", "checkbox", false],
    ["rsi_period", "RSI period", "number", 14, 2, 100],
    ["rsi_low", "Long RSI lower bound", "number", 40, 0, 100],
    ["rsi_high", "Long RSI upper bound", "number", 70, 0, 100],
    ["volume_period", "Volume baseline bars", "number", 20, 2, 100],
    ["min_volume_ratio", "Min bar-volume ratio (0 disables)", "number", 1, 0, 100],
  ]],
  ["Capital, quantity and costs", [
    ["initial_equity", "Starting capital (quote currency)", "number", 10000, 1, 1e12],
    ["risk_pct", "Risk per trade (% equity)", "number", .5, .001, 10],
    ["max_exposure_pct", "Max capital exposure (%)", "number", 100, .001, 100],
    ["quantity_step", "Quantity increment (blank = shares / 1e-8 crypto)", "number", "", .00000001, 1e9],
    ["min_notional", "Minimum order value", "number", 0, 0, 1e12],
    ["fee_bps", "Fee per side (basis points)", "number", 5, 0, 100],
    ["slippage_bps", "Slippage per side (basis points)", "number", 5, 0, 100],
  ]],
  ["Stops, targets and exits", [
    ["stop_mode", "Initial stop method", "select", "atr", ["atr", "percent"]],
    ["atr_period", "ATR period", "number", 14, 2, 100],
    ["stop_atr", "Stop distance × ATR", "number", 1.5, .01, 20],
    ["stop_pct", "Fixed stop distance (%)", "number", 1, .01, 50],
    ["target_r", "Gross target in risk units (R)", "number", 2, .01, 30],
    ["min_net_rr", "Minimum reward / risk after costs", "number", 1.5, .01, 30],
    ["break_even_r", "Break-even trigger in R (0 off)", "number", 0, 0, 30],
    ["trailing_atr", "Trailing ATR distance (0 off)", "number", 0, 0, 20],
    ["max_holding_bars", "Max bars in a trade", "number", 30, 1, 2000],
    ["exit_on_opposite", "Exit on opposite entry rule", "checkbox", true],
    ["session_exit", "Close at session exit / UTC day boundary", "checkbox", true],
    ["entry_start", "Stocks: entry start (exchange time)", "time", "09:30"],
    ["entry_end", "Stocks: last entry (exchange time)", "time", "15:00"],
    ["exit_time", "Stocks: exit at bar end (exchange time)", "time", "15:55"],
  ]],
  ["Trading limits", [
    ["max_trades_per_day", "Max entries per session", "number", 3, 1, 100],
    ["daily_loss_pct", "Daily equity loss limit (%)", "number", 2, .01, 100],
    ["max_drawdown_pct", "Drawdown circuit breaker (%)", "number", 10, .01, 100],
    ["cooldown_bars", "Bars to wait after an exit", "number", 3, 0, 200],
  ]],
];

let selection = null;
let controller = null;
let savedRequest = null;
let timer = null;
let lastAlert = "";
let lastResult = null;
const inputs = new Map();
const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 });
const format = value => Number.isFinite(value) ? numberFormat.format(value) : "Unavailable";

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

for (const [heading, fields] of groups) {
  const details = element("details");
  details.open = heading === "Data and entry rules";
  details.append(element("summary", heading));
  const grid = element("div", "", "risk-form");
  for (const [key, title, type, defaultValue, min, max] of fields) {
    const label = element("label", title);
    const input = document.createElement(type === "select" ? "select" : "input");
    input.id = "strategy-" + key;
    if (type === "select") {
      for (const value of min) {
        const option = element("option", value.replaceAll("_", " "));
        option.value = value;
        input.append(option);
      }
    } else {
      input.type = type;
      if (type === "number") {
        input.min = min;
        input.max = max;
        input.step = ["fast", "slow", "signal", "breakout_period", "rsi_period", "volume_period",
          "atr_period", "max_holding_bars", "max_trades_per_day", "cooldown_bars"].includes(key) ? "1" : "any";
      }
    }
    if (type === "checkbox") input.checked = defaultValue;
    else input.value = defaultValue;
    input.required = !["start", "end", "quantity_step"].includes(key) && type !== "checkbox";
    inputs.set(key, input);
    label.append(input);
    grid.append(label);
  }
  details.append(grid);
  byId("strategy-fields").append(details);
}

function readConfiguration() {
  const settings = {};
  const query = {};
  for (const [key, input] of inputs) {
    let value = input.type === "checkbox" ? input.checked
      : input.type === "number" ? input.value === "" ? null : input.valueAsNumber : input.value;
    if (["range", "interval", "start", "end"].includes(key)) query[key] = value;
    else settings[key] = value;
  }
  if (query.range !== "custom") {
    query.start = null;
    query.end = null;
  }
  return { ...query, settings };
}

function fillConfiguration(config) {
  for (const [key, input] of inputs) {
    const value = Object.hasOwn(config.settings ?? {}, key) ? config.settings[key] : config[key];
    if (value === undefined) continue;
    if (input.type === "checkbox") input.checked = Boolean(value);
    else input.value = value ?? "";
  }
}

function invalidate(message = "Settings changed. Evaluate again to apply them.") {
  byId("strategy-monitor").checked = false;
  clearInterval(timer);
  savedRequest = null;
  byId("paper-start").disabled = true;
  controller?.abort();
  byId("strategy-run").disabled = false;
  byId("strategy-results").replaceChildren();
  byId("strategy-status").textContent = message;
  byId("strategy-start").required = byId("strategy-range").value === "custom";
  byId("strategy-end").required = byId("strategy-range").value === "custom";
}

export function selectStrategySymbol(market, symbol) {
  if (selection?.market === market && selection?.symbol === symbol) return;
  const changedMarket = selection?.market !== market;
  selection = { market, symbol };
  if (changedMarket && market !== "crypto") {
    inputs.get("entry_start").value = market === "indian_stocks" ? "09:15" : "09:30";
    inputs.get("entry_end").value = market === "indian_stocks" ? "15:00" : "15:30";
    inputs.get("exit_time").value = market === "indian_stocks" ? "15:25" : "15:55";
  }
  lastAlert = "";
  invalidate("Evaluate the selected symbol with your strategy rules.");
  byId("strategy-symbol").textContent = symbol + " · " + market.replaceAll("_", " ");
}

function table(headers, rows) {
  const wrapper = element("div", "", "scroll");
  const node = document.createElement("table");
  const head = node.createTHead().insertRow();
  headers.forEach(title => head.append(element("th", title)));
  const body = node.createTBody();
  rows.forEach(values => {
    const row = body.insertRow();
    values.forEach(value => row.append(element("td", String(value ?? "Unavailable"))));
  });
  wrapper.append(node);
  return wrapper;
}

function download(name, content, mime) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const link = element("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function drawEquity(canvas, data) {
  const width = Math.max(250, canvas.clientWidth);
  canvas.width = width * devicePixelRatio;
  canvas.height = 180 * devicePixelRatio;
  const context = canvas.getContext("2d");
  context.scale(devicePixelRatio, devicePixelRatio);
  const values = data.map(point => point.equity);
  const low = Math.min(...values), high = Math.max(...values);
  const span = high - low || 1;
  context.strokeStyle = "#5adbb5";
  context.lineWidth = 2;
  context.beginPath();
  values.forEach((value, index) => {
    const x = 8 + index / Math.max(1, values.length - 1) * (width - 16);
    const y = 160 - (value - low) / span * 135;
    if (index) context.lineTo(x, y);
    else context.moveTo(x, y);
  });
  context.stroke();
  context.fillStyle = "#9aadc2";
  context.font = "12px system-ui";
  context.fillText("Equity · " + format(low) + " – " + format(high), 10, 178);
}

function render(result) {
  lastResult = result;
  const container = byId("strategy-results");
  container.replaceChildren();
  container.append(element("h3", "Latest completed-bar rules"));
  container.append(element("p", [result.symbol, result.interval, result.currency, result.source,
    "Last bar " + new Date(result.last_bar).toLocaleString(),
    result.completed_bars + " completed bars"].join(" · "), "muted"));
  container.append(element("p", result.observation_status === "recent_bar"
    ? "Recent completed bar. Verify the provider timestamp before acting."
    : "Historical or delayed observation. A rule match describes the displayed bar.",
  result.observation_status === "recent_bar" ? "muted" : "warning"));
  const alertKey = result.symbol + result.last_bar + JSON.stringify(result.settings);
  const matches = result.latest.filter(side => side.matched);
  if (matches.length && alertKey !== lastAlert) {
    lastAlert = alertKey;
    byId("strategy-status").textContent = matches.map(item => item.side.toUpperCase()).join("/") + " rule match on "
      + new Date(result.last_bar).toLocaleString() + ". Check freshness and the entry plan.";
  } else {
    byId("strategy-status").textContent = matches.length ? "Rule match unchanged on the last observed closed bar."
      : "No entry rule match on the latest observed closed bar.";
  }
  for (const item of result.latest) {
    container.append(element("h4", item.side.toUpperCase() + (item.matched ? " · Rules matched" : " · Waiting")));
    container.append(table(["Rule", "Result", "Observed value"], item.checks.map(check => [
      check.rule, check.passed ? "Pass" : "Fail / unavailable", format(check.value),
    ])));
    if (item.matched && item.plan.eligible) {
      const plan = item.plan;
      container.append(element("p", "Reference plan at last close using simulated ending equity, subject to next-open repricing", "muted"));
      container.append(table(["Quantity", "Entry reference", "Stop", "Target", "Modeled loss", "Net reward/risk"], [[
        format(plan.quantity), format(plan.entry), format(plan.stop), format(plan.target),
        format(plan.modeled_risk), format(plan.net_rr),
      ]]));
    } else if (item.matched) container.append(element("p", item.plan.reason, "warning"));
  }
  const latestValues = result.indicators.at(-1);
  container.append(table(["Fast MA", "Slow MA", "MACD", "MACD signal", "Histogram", "RSI", "ATR", "Bar-volume ratio", "Session bar VWAP"], [[
    format(latestValues.ema_fast), format(latestValues.ema_slow), format(latestValues.macd),
    format(latestValues.macd_signal), format(latestValues.macd_histogram), format(latestValues.rsi),
    format(latestValues.atr), format(latestValues.volume_ratio), format(latestValues.vwap),
  ]]));
  const signalLog = element("details");
  signalLog.append(element("summary", "Entry rule matches · " + result.signals.length));
  signalLog.append(table(["Bar time", "Direction"], result.signals.map(signal => [signal.time, signal.side])));
  container.append(signalLog);
  const metrics = result.metrics;
  container.append(element("h3", "Historical simulation"));
  container.append(table(["Trades", "Net P&L", "Return %", "Win %", "Profit factor", "Max drawdown %", "Mean R"], [[
    metrics.trades, format(metrics.net_pnl), format(metrics.return_pct), format(metrics.win_rate),
    format(metrics.profit_factor), format(metrics.max_drawdown_pct), format(metrics.average_r),
  ]]));
  if (result.halted) container.append(element("p", "Drawdown circuit breaker stopped new entries in this sample.", "warning"));
  container.append(element("p", "Entry rejections · " + (Object.entries(result.blocked).map(([key, count]) => key + " (" + count + ")").join(" · ") || "None"), "muted"));
  const canvas = document.createElement("canvas");
  canvas.className = "strategy-equity";
  canvas.setAttribute("aria-label", "Hypothetical equity curve");
  container.append(canvas);
  requestAnimationFrame(() => drawEquity(canvas, result.equity_curve));
  const details = element("details");
  details.append(element("summary", "Trade log · " + result.trades.length + " trades"));
  details.append(table(["Signal time", "Entry time", "Side", "Quantity", "Entry fill", "Stop", "Target",
    "Exit time", "Exit fill", "Exit reason", "Fees", "Net P&L", "R"],
  result.trades.map(trade => [
    trade.signal_time, trade.entry_time, trade.side, format(trade.quantity), format(trade.entry_fill),
    format(trade.stop), format(trade.target), trade.exit_time, format(trade.exit_fill), trade.reason,
    format(trade.fees), format(trade.pnl), format(trade.r_multiple),
  ])));
  const exportButton = element("button", "Export run and trade log");
  exportButton.type = "button";
  exportButton.onclick = () => download("strategy-run.json", JSON.stringify(lastResult, null, 2), "application/json");
  details.append(exportButton);
  container.append(details);
  const assumptions = element("details");
  assumptions.append(element("summary", "Calculation and execution assumptions"));
  const list = element("ul");
  result.assumptions.forEach(value => list.append(element("li", value)));
  assumptions.append(list);
  container.append(assumptions);
}

async function evaluate(request) {
  controller?.abort();
  const active = new AbortController();
  controller = active;
  byId("strategy-run").disabled = true;
  byId("strategy-status").textContent = "Loading provider bars and evaluating your rules…";
  try {
    const response = await fetch("/api/strategy/evaluate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request), signal: AbortSignal.any([active.signal, AbortSignal.timeout(45000)]),
    });
    const result = await response.json();
    if (controller !== active) return;
    if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail
      : result.detail?.map(item => item.loc.join(".") + " " + item.msg).join("; ") || "Evaluation failed");
    savedRequest = request;
    byId("paper-start").disabled = false;
    render(result);
  } catch (error) {
    if (controller === active && !active.signal.aborted) {
      byId("strategy-results").replaceChildren();
      byId("strategy-status").textContent = error.message;
    }
  } finally {
    if (controller === active) {
      controller = null;
      byId("strategy-run").disabled = false;
    }
  }
}

byId("strategy-form").addEventListener("submit", event => {
  event.preventDefault();
  if (!selection) return;
  evaluate({ ...selection, ...readConfiguration() });
});
byId("strategy-form").addEventListener("invalid", event => {
  const details = event.target.closest("details");
  if (details) details.open = true;
}, true);
byId("strategy-save").onclick = () => {
  try {
    localStorage.setItem(storageKey, JSON.stringify(readConfiguration()));
    byId("strategy-status").textContent = "Strategy settings saved in this browser.";
  } catch {
    byId("strategy-status").textContent = "Browser storage is unavailable. Export settings instead.";
  }
};
byId("strategy-export").onclick = () => download("strategy-settings.json", JSON.stringify(readConfiguration(), null, 2), "application/json");
byId("strategy-import").onchange = async event => {
  try {
    const file = event.target.files[0];
    if (!file || file.size > 50000) throw new Error("Choose a settings JSON file under 50 KB.");
    const config = JSON.parse(await file.text());
    if (!config || typeof config.settings !== "object") throw new Error("No strategy settings found.");
    fillConfiguration(config);
    invalidate("Imported settings. Review and evaluate them.");
  } catch (error) {
    byId("strategy-status").textContent = error.message;
  }
};
byId("strategy-fields").addEventListener("input", () => invalidate());
byId("strategy-monitor").onchange = event => {
  clearInterval(timer);
  if (!event.target.checked) return;
  if (!savedRequest) {
    event.target.checked = false;
    byId("strategy-status").textContent = "Evaluate your settings before enabling monitoring.";
    return;
  }
  timer = setInterval(() => {
    if (!document.hidden && !controller && savedRequest) evaluate(savedRequest);
  }, 60000);
};
try {
  const config = JSON.parse(localStorage.getItem(storageKey));
  if (config) fillConfiguration(config);
} catch {
  // Keep the visible example when stored settings cannot be read.
}

async function paperRequest(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    cache: "no-store",
    signal: AbortSignal.timeout(45000),
  });
  const result = await response.json();
  if (!response.ok) {
    const message = typeof result.detail === "string" ? result.detail : "Paper request failed";
    throw new Error(message);
  }
  return result;
}

let paperLoading = false;

async function refreshPaper() {
  if (paperLoading) return;
  paperLoading = true;
  try {
    const data = await paperRequest("/api/paper");
    const container = byId("paper-runs");
    container.replaceChildren();
    if (!data.runs.length) {
      container.append(element("p", "No paper sessions yet. Evaluate your rules before starting a session.", "muted"));
    }
    for (const run of data.runs) {
      const section = element("section");
      section.append(element("h4", run.symbol + " · " + run.name + " · " + run.status));
      section.append(element("p", [run.interval, run.source, run.last_bar ? "Last bar " + new Date(run.last_bar).toLocaleString() : "",
        "Checked " + new Date(run.updated_at).toLocaleString(), run.message].filter(Boolean).join(" · "), "muted"));
      section.append(table(["Realized net P&L", "Realized equity", "Marked equity", "Closed trades", "Open paper position"], [[
        format(run.metrics.net_pnl), format(run.metrics.ending_equity), format(run.metrics.marked_equity),
        run.trades, run.open_position ? run.open_position.side + " · " + format(run.open_position.quantity)
          + " units at " + format(run.open_position.entry_fill) : "None",
      ]]));
      const actions = element("div", "", "strategy-actions");
      const inspect = element("button", "Inspect paper ledger");
      inspect.type = "button";
      inspect.onclick = () => inspectPaper(run.id);
      actions.append(inspect);
      if (run.status !== "stopped") {
        const stop = element("button", "Stop paper session");
        stop.type = "button";
        stop.onclick = async () => {
          stop.disabled = true;
          try {
            await paperRequest("/api/paper/" + run.id + "/stop", { method: "POST" });
            byId("paper-status").textContent = "Paper session stopped at its last observed candle.";
            await refreshPaper();
          } catch (error) {
            byId("paper-status").textContent = error.message;
          } finally {
            stop.disabled = false;
          }
        };
        actions.append(stop);
      }
      section.append(actions);
      container.append(section);
    }
  } catch (error) {
    byId("paper-status").textContent = error.message;
  } finally {
    paperLoading = false;
  }
}

async function inspectPaper(identifier) {
  try {
    const run = await paperRequest("/api/paper/" + identifier);
    const container = byId("paper-detail");
    container.replaceChildren(element("h4", "Paper ledger · " + run.symbol));
    container.append(table(["Entry time", "Side", "Quantity", "Entry fill", "Exit time", "Exit fill", "Exit reason", "Net P&L", "R"],
      run.result.trades.map(trade => [
        trade.entry_time, trade.side, format(trade.quantity), format(trade.entry_fill), trade.exit_time,
        format(trade.exit_fill), trade.reason, format(trade.pnl), format(trade.r_multiple),
      ])));
    const pending = run.result.pending_signal;
    if (pending) container.append(element("p", "Pending paper signal · " + pending.side + " from " + pending.time, "muted"));
    if (run.open_position) {
      container.append(element("p", "Active stop " + format(run.open_position.active_stop)
        + " · Target " + format(run.open_position.target), "muted"));
    }
    const exportButton = element("button", "Export paper ledger");
    exportButton.type = "button";
    exportButton.onclick = () => download("paper-" + run.id + ".json", JSON.stringify(run, null, 2), "application/json");
    container.append(exportButton);
  } catch (error) {
    byId("paper-status").textContent = error.message;
  }
}

byId("paper-start").onclick = async () => {
  if (!savedRequest) return;
  const button = byId("paper-start");
  button.disabled = true;
  byId("paper-status").textContent = "Loading current candles for the forward paper session…";
  try {
    await paperRequest("/api/paper/start", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(savedRequest),
    });
    byId("paper-status").textContent = "Paper session started. Waiting for future completed candles.";
    await refreshPaper();
  } catch (error) {
    byId("paper-status").textContent = error.message;
  } finally {
    button.disabled = !savedRequest;
  }
};
byId("paper-refresh").onclick = refreshPaper;
setInterval(() => { if (!document.hidden) refreshPaper(); }, 60000);
refreshPaper();
