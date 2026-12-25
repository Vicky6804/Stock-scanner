import { TVChart } from "./tv/chart.js";
const $ = id => document.getElementById(id);
const state = { dataset: null, book: null, monitor: null, socket: null, generation: 0, controller: null };

function node(tag, text = "", className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}
function number(value, digits = 5) {
  if (value === null || value === undefined || value === "") return "Unavailable";
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toLocaleString(undefined, { maximumFractionDigits: digits }) : String(value);
}
function date(value) {
  if (!Number.isFinite(Number(value)) || value === null) return "Time unavailable";
  return new Intl.DateTimeFormat(undefined, { timeZone: $("q-timezone").value,
    year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "short" }).format(new Date(Number(value)));
}
function metrics(container, pairs) {
  const list = node("dl", "", "trade-metrics");
  for (const [label, value] of pairs) {
    const metric = node("div", "", "trade-metric");
    metric.append(node("dt", label), node("dd", String(value)));
    list.append(metric);
  }
  container.replaceChildren(...list.children);
}
function warnings(container, lines) {
  container.replaceChildren(...lines.filter(Boolean).map(line => node("p", line)));
}
function table(container, headers, rows) {
  const element = node("table");
  const head = element.createTHead().insertRow();
  for (const label of headers) { const cell = node("th", label); cell.scope = "col"; head.append(cell); }
  const body = element.createTBody();
  for (const values of rows) { const row = body.insertRow(); for (const value of values) row.insertCell().textContent = String(value); }
  container.replaceChildren(element);
}
function parameters() {
  return new URLSearchParams({ product: $("q-product").value, symbol: $("q-symbol").value.trim().toUpperCase(),
    interval: $("q-interval").value, limit: $("q-limit").value, refresh: $("q-refresh").checked });
}
async function get(path, signal) {
  const response = await fetch(path, { signal: AbortSignal.any([signal || new AbortController().signal, AbortSignal.timeout(90000)]), cache: "no-store" });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data));
  return data;
}

function renderDataset() {
  const data = state.dataset;
  if (!data) return;
  const quality = data.quality;
  $("q-provenance").textContent = `${data.product} · ${data.symbol} · ${data.interval} · ${data.source} · ${date(data.start)} to ${date(data.end)} (exclusive). Exchange clock ${date(data.exchange_time)}. Collected ${date(data.fetched_at)}.`;
  metrics($("q-quality"), [["Dataset state", data.status], ["Completed bars returned", quality.returned_bars],
    ["Expected completed bars", quality.expected_bars], ["Missing candles", quality.missing_count],
    ["Duplicate observations", quality.duplicate_count], ["Conflicting duplicates", quality.conflicting_duplicates],
    ["Source revisions recorded", quality.recorded_revisions], ["Incomplete bars withheld", quality.incomplete_withheld]]);
  $("q-fingerprint").textContent = "SHA-256 · " + data.dataset_hash;
  const lines = [data.methodology, ...(data.limitations || []), data.provider_error?.message];
  if (quality.missing_count) lines.push("Missing opens: " + quality.missing_open_times.slice(0, 8).map(date).join("; ") + (quality.missing_count > 8 ? "; more in export" : ""));
  if (quality.rejected.length) lines.push("Rejected source records: " + quality.rejected.map(item => item.reason).slice(0, 5).join("; "));
  warnings($("q-data-warnings"), lines);
  $("q-chart-title").textContent = data.symbol + " · " + data.product;
  const latest = data.features.at(-1);
  const fields = [["EMA 20", "ema_20"], ["EMA 50", "ema_50"], ["EMA 200", "ema_200"], ["RSI 14", "rsi"],
    ["MACD histogram", "macd_histogram"], ["ATR 14", "atr"], ["Normalized ATR (%)", "normalized_atr"],
    ["Bar relative volume", "volume_ratio"], ["ROC 10 bars (%)", "roc_10_pct"], ["Price Z-score (20)", "price_zscore"],
    ["Annualized realized vol (%)", "realized_volatility_20_pct"], ["This bar's taker delta (base)", "taker_delta_base"]];
  metrics($("q-features"), fields.map(([label, key]) => [label, number(latest?.[key])]));
  $("q-methods").replaceChildren(...Object.entries(data.feature_methodology).map(([key, value]) => node("p", key + ": " + value)));
  $("q-export").disabled = !data.bars.length;
  draw();
}

function renderBook() {
  const data = state.book;
  if (!data) return;
  $("q-book-source").textContent = `${data.product} · ${data.symbol} · ${data.source} · Receipt ${date(data.fetched_at)} · ${data.status}`;
  const book = data.book;
  if (book) {
    metrics($("q-book"), [["Best bid", number(book.best_bid)], ["Best ask", number(book.best_ask)],
      ["Spread (bps)", number(book.spread_bps)], ["Returned bid depth (quote)", number(book.bid_depth_quote)],
      ["Returned ask depth (quote)", number(book.ask_depth_quote)], ["Depth imbalance", number(book.imbalance)],
      ["Book exchange time", date(book.exchange_time)], ["Snapshot receipt", date(book.received_at)],
      ["Buy average / requested notional", book.execution_estimate.buy.covered ? number(book.execution_estimate.buy.estimated_average_price) : "Insufficient returned depth"],
      ["Buy cost vs midpoint (bps)", number(book.execution_estimate.buy.adverse_bps)],
      ["Sell average / requested notional", book.execution_estimate.sell.covered ? number(book.execution_estimate.sell.estimated_average_price) : "Insufficient returned depth"],
      ["Sell cost vs midpoint (bps)", number(book.execution_estimate.sell.adverse_bps)]]);
    table($("q-depth"), ["Bid price", "Bid quantity", "Ask price", "Ask quantity"],
      Array.from({ length: Math.max(book.levels.bids.length, book.levels.asks.length) }, (_, i) => [
        number(book.levels.bids[i]?.[0]), number(book.levels.bids[i]?.[1]), number(book.levels.asks[i]?.[0]), number(book.levels.asks[i]?.[1])]));
  } else { $("q-book").replaceChildren(node("p", "Order book unavailable.", "warning")); $("q-depth").replaceChildren(); }
  const d = data.derivatives;
  if (d) metrics($("q-derivatives"), [["Mark price", number(d.mark_price)], ["Index price", number(d.index_price)],
    ["Last funding rate (fraction)", number(d.last_funding_rate, 8)], ["Next funding timestamp", date(d.next_funding_time)],
    ["Mark / funding exchange time", date(d.mark_exchange_time)], ["Open interest (exchange units)", number(d.open_interest)],
    ["Open interest exchange time", date(d.open_interest_time)], ["Historical liquidations", "Unavailable"], ["Account fee tier", "Unavailable"]]);
  else $("q-derivatives").replaceChildren(node("p", "Not applicable to spot. Perpetual metrics are never copied into spot data.", "muted panel-note"));
  warnings($("q-book-warnings"), [book?.methodology, ...data.limitations, ...Object.entries(data.errors).map(([key, value]) => key + ": " + value)]);
}

function renderMonitor() {
  const data = state.monitor;
  if (!data) return;
  const pairs = [["Live execution", data.live_execution_enabled ? "Enabled" : "Disabled"], ["Monitoring checked", date(data.checked_at)], ["Recorded source revisions", data.storage.revisions]];
  for (const [product, observation] of Object.entries(data.providers)) {
    const old = Date.now() - observation.observed_at > 60000;
    pairs.push([product + " last REST result", observation.status + (old ? " · old observation" : "")], [product + " observed at", date(observation.observed_at)]);
  }
  for (const [root, seconds] of Object.entries(data.cooldown_seconds)) pairs.push([root + " cooldown", seconds + " seconds"]);
  metrics($("q-monitor"), pairs);
  table($("q-coverage"), ["Product", "Symbol", "Interval", "Stored candles", "First open", "Latest end", "Last collected"], data.storage.series.map(row => [row.product, row.symbol, row.interval, row.candles, date(row.first_open), date(row.last_end), date(row.collected_at)]));
}

async function load() {
  state.controller?.abort();
  state.controller = new AbortController();
  const generation = ++state.generation;
  const params = parameters();
  $("q-load").disabled = true;
  $("q-status").textContent = "Collecting genuine observations and checking dataset integrity…";
  const results = await Promise.allSettled([get("/api/quant/features?" + params, state.controller.signal),
    get("/api/quant/market?" + new URLSearchParams({ product: params.get("product"), symbol: params.get("symbol"), notional: $("q-notional").value }), state.controller.signal),
    get("/api/quant/monitoring", state.controller.signal)]);
  if (generation !== state.generation) return;
  if (results[0].status === "fulfilled") {
    state.dataset = results[0].value;
    if($("q-htf").value)loadHtf();
    $("q-status").textContent = `${state.dataset.status.toUpperCase()} · ${state.dataset.product} / ${state.dataset.symbol} · ${state.dataset.bars.length} completed bars · Data quality and limitations below.`;
    renderDataset();
  } else {
    $("q-status").textContent = "Dataset unavailable: " + results[0].reason.message;state.dataset = null;
    for(const id of ["q-quality","q-features","q-fingerprint","q-data-warnings","q-methods","q-cursor"])$(id).replaceChildren();
    $("q-provenance").textContent="No validated dataset returned by this request.";$("q-export").disabled=true;draw();
  }
  if (results[1].status === "fulfilled") { state.book = results[1].value; renderBook(); }
  else warnings($("q-book-warnings"), ["Snapshot unavailable: " + results[1].reason.message]);
  if (results[2].status === "fulfilled") { state.monitor = results[2].value; renderMonitor(); }
  else $("q-monitor").replaceChildren(node("p", "Monitoring unavailable: " + results[2].reason.message, "warning"));
  $("q-load").disabled = false;
}

// Candles come from the loaded dataset; the EMA, VWAP and Bollinger lines are the server's own research features.
const SECONDS = { s: 1, m: 60, h: 3600, d: 86400, w: 604800, M: 2592000 };
const seconds = interval => { const m = /^(\d+)([smhdwM])$/.exec(interval); return m ? m[1] * SECONDS[m[2]] : 86400; };
const labSource = { timeframes: [{ v: "1h", label: "1 hour", sec: 3600 }], label: symbol => symbol.split(".").pop() };
const chart = new TVChart($("q-chart"), { ns: "lab", source: labSource, symbol: "", fixed: true, indicators: [["volume"]], onRange: caption, onHover: cursor });
const OVERLAYS = { "q-overlays": [["ema_20", "EMA 20", "#2962ff"], ["ema_50", "EMA 50", "#ff9800"]], "q-ov-ema200": [["ema_200", "EMA 200", "#ab47bc"]], "q-ov-vwap": [["vwap", "VWAP", "#00bcd4"]], "q-ov-bb": [["bollinger_upper", "Bollinger upper", "#868993"], ["bollinger_lower", "Bollinger lower", "#868993"]] };
function overlays() {
  const out = {};
  for (const [id, lines] of Object.entries(OVERLAYS)) if ($(id).checked) for (const [key, name, color] of lines) out[name] = { color, quiet: true, values: state.dataset.bars.map((_, i) => state.dataset.features[i]?.[key] ?? null) };
  return out;
}
function draw() {
  const data = state.dataset;
  if (!data?.bars.length) { chart.set({ bars: [] }); chart.message("Load a dataset to see its candles."); drawHtf(); return; }
  labSource.timeframes = [{ v: data.interval, label: data.interval, sec: seconds(data.interval) }];
  const same = chart.dataset === data.dataset_hash; chart.dataset = data.dataset_hash; chart.symbol = data.product + "." + data.symbol; chart.tf = data.interval;
  const bars = data.bars.map(b => ({ t: b.open_time, o: +b.open, h: +b.high, l: +b.low, c: +b.close, v: +b.base_volume }));
  chart.message(""); chart.set({ bars, tz: $("q-timezone").value, exchange: data.product, overlays: overlays() }, same ? "keep" : "latest"); cursor(null, null); caption();
}
function caption() {
  const all = state.dataset?.bars, r = chart?.chart.timeScale().getVisibleLogicalRange(); if (!all?.length || !r) return;
  const from = Math.max(0, Math.ceil(r.from)), to = Math.min(all.length - 1, Math.floor(r.to)), names = Object.keys(overlays()); if (to < from) return;
  $("q-chart-caption").textContent = `Showing ${to - from + 1} of ${all.length} completed ${state.dataset.interval} bars. ${names.join(" · ") || "No overlays"}. Missing candles are listed under dataset integrity, not drawn as gaps.`;
  state.visibleRange = [all[from].open_time, all[to].end_time]; drawHtf();
}
function cursor(_, index) {
  const bar = state.dataset?.bars[index ?? state.dataset.bars.length - 1]; if (!bar) return;
  $("q-cursor").textContent = `${date(bar.open_time)} → ${date(bar.end_time)} · O ${bar.open} · H ${bar.high} · L ${bar.low} · C ${bar.close} · Base volume ${bar.base_volume}`;
}

function stopStream() {
  const socket = state.socket;state.socket = null;
  socket?.close(1000, "Research stream stopped");
  $("q-stream").textContent = "Start public candle stream";
  $("q-stream-status").textContent = "Stopped · forming candles are excluded from research features.";
  $("q-forming").textContent = "";
}
function startStream() {
  if (state.socket) {stopStream();return;}
  if (!state.dataset) {$("q-stream-status").textContent = "Load a validated dataset before starting its stream.";return;}
  const data = state.dataset;
  const params = new URLSearchParams({ product:data.product,symbol:data.symbol,interval:data.interval });
  const socket = new WebSocket(`${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api/quant/stream?${params}`);
  state.socket=socket;$("q-stream").textContent="Stop public candle stream";
  $("q-stream-status").textContent="Connecting; continuity is unverified until REST reconciliation completes.";
  socket.addEventListener("message",event=>{
    if(state.socket!==socket)return;
    try {
      const message=JSON.parse(event.data);
      if(message.type==="status")$("q-stream-status").textContent=`${message.status} · ${message.message || message.source || ""} · Sequence ${message.sequence}`;
      if(message.type==="quality")$("q-stream-status").textContent=`Data quality: ${message.status}. Continuous history is not assumed.`;
      if(message.type==="reconciled")$("q-stream-status").textContent=`REST reconciled · ${message.bars.length} completed bars · ${date(message.received_at)}`;
      if(message.type==="candle") {
        $("q-forming").textContent=`${message.candle.closed ? "Completed" : "Forming; excluded from research signals"} candle · Close ${message.candle.close} · Exchange event ${date(message.exchange_time)}`;
        if(message.candle.closed)load();
      }
    } catch {$("q-stream-status").textContent="Invalid stream message withheld.";}
  });
  socket.addEventListener("error",()=>{if(state.socket===socket)$("q-stream-status").textContent="Stream unavailable; retained REST data remains timestamped.";});
  socket.addEventListener("close",()=>{if(state.socket===socket){state.socket=null;$("q-stream").textContent="Start public candle stream";$("q-stream-status").textContent="Stream closed; continuous observation is not verified.";}});
}

function activate() {
  const selected = ["overview","data","scanner","momentum","trend","mean-reversion","breakout","volatility","volume","regime","structure","relative","pairs","derivatives","orderflow","factors","builder","backtest","performance","validation","optimizer","portfolio","risk","paper","live","journal","scenarios","stress","multiple-testing","mean-evidence","liquidity","monitor"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "data";
  const view = ["trend","mean-reversion","breakout","volatility","volume","regime","structure"].includes(selected) ? "research" : selected;
  for (const name of ["overview","data","scanner","momentum","research","relative","pairs","derivatives","orderflow","factors","builder","backtest","performance","validation","optimizer","portfolio","risk","paper","live","journal","scenarios","stress","multiple-testing","mean-evidence","liquidity","monitor"]) $("q-"+name+"-view").hidden=name!==view;
  $("q-request").hidden=['builder','backtest','performance','validation','optimizer','portfolio','risk','paper','live','journal','orderflow','scenarios','stress','multiple-testing','mean-evidence'].includes(view);
  $("q-load").hidden=["momentum","research","relative","pairs","derivatives","orderflow","factors"].includes(view);$("q-status").hidden=["momentum","research","relative","pairs","derivatives","orderflow","factors","builder","backtest","performance","validation","optimizer","portfolio","risk","paper","live","journal","scenarios","stress","multiple-testing","mean-evidence"].includes(view);
  for (const link of document.querySelectorAll("[data-module]")) {if(link.dataset.module===selected)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");}
  $("q-heading").textContent={overview:"Market overview",data:"Research data workspace",scanner:"Market scanner",momentum:"Momentum Lab",trend:"Trend Lab","mean-reversion":"Mean Reversion Lab",breakout:"Breakout Lab",volatility:"Volatility Lab",volume:"Volume and Liquidity Lab",regime:"Market Regime Engine",structure:"Market Structure Lab",liquidity:"Liquidity and execution evidence",monitor:"System monitoring"}[selected];
  if(selected==='relative')$("q-heading").textContent='Relative Strength Lab';
  if(selected==='pairs')$("q-heading").textContent='Statistical Arbitrage Lab';
  if(selected==='derivatives')$("q-heading").textContent='Derivatives Lab';
  if(selected==='orderflow')$("q-heading").textContent='Order Flow Lab';
  if(selected==='portfolio')$("q-heading").textContent='Portfolio Manager';
  if(selected==='paper')$("q-heading").textContent='Paper Trading';
  if(selected==='journal')$("q-heading").textContent='Trade Journal';
  if(selected==='risk')$("q-heading").textContent='Risk Management';
  if(selected==='live')$("q-heading").textContent='Live Trading';
  if(selected==='factors')$("q-heading").textContent='Factor Research Lab';
  if(selected==='builder')$("q-heading").textContent='Strategy Builder';
  if(selected==='backtest')$("q-heading").textContent='Backtesting Engine';
  if(selected==='performance')$("q-heading").textContent='Performance Analytics';
  if(selected==='validation')$("q-heading").textContent='Strategy Validation';
  if(selected==='optimizer')$("q-heading").textContent='Strategy Optimizer';
  if(selected==='scenarios')$("q-heading").textContent='Monte Carlo and Bootstrap';
  if(selected==='multiple-testing')$("q-heading").textContent='Repeated-experiment Audit';
  if(selected==='mean-evidence')$("q-heading").textContent='Conditional Mean Evidence';
  if(selected==='stress')$("q-heading").textContent='Execution Stress Testing';
  document.title="Strategy Lab · "+$("q-heading").textContent;
  window.scrollTo({top:0,behavior:"instant"});
}
$("q-request").addEventListener("submit",event=>{event.preventDefault();if(location.hash==='#factors')$("factor-form").requestSubmit();else if(location.hash==='#relative')$("relative-form").requestSubmit();else if(location.hash==='#pairs')$("pairs-form").requestSubmit();else if(location.hash==='#derivatives')$("deriv-form").requestSubmit();else if(location.hash==="#momentum")$("momentum-form").requestSubmit();else if(["#trend","#mean-reversion","#breakout","#volatility","#volume","#regime","#structure"].includes(location.hash))$("research-form").requestSubmit();else load();});
for(const id of ["q-product","q-symbol","q-interval","q-limit"])$(id).addEventListener("change",()=>{
  stopStream();state.controller?.abort();state.generation++;state.dataset=null;state.book=null;
  for(const name of ["q-quality","q-features","q-fingerprint","q-data-warnings","q-book","q-depth","q-derivatives","q-book-warnings","q-book-source","q-methods"])$(name).replaceChildren();
  $("q-provenance").textContent="Selection changed; load its own dataset. Prior product data is not reused.";
  $("q-chart-title").textContent="Native candle history";$("q-chart-caption").textContent="No dataset loaded.";$("q-cursor").textContent="";
  $("q-status").textContent="Selection changed. Load research data to validate this product and timeframe.";$("q-export").disabled=true;$("q-load").disabled=false;draw();
});
$("q-timezone").addEventListener("change",()=>{renderDataset();renderBook();renderMonitor();});
for(const id of Object.keys(OVERLAYS))$(id).addEventListener("change",()=>{if(state.dataset){chart.setOverlays(overlays());caption();}});
const htfCanvas=$("q-htf-canvas"),htfCtx=htfCanvas?.getContext("2d");
async function loadHtf(){const interval=$("q-htf").value;state.htf=null;
  if(!interval){$("q-htf-caption").textContent="Higher timeframe off.";drawHtf();return;}
  const params=parameters();params.set("interval",interval);params.set("limit","300");params.set("refresh","false");
  $("q-htf-caption").textContent=`Loading completed ${interval} bars…`;
  try{const data=await get("/api/quant/features?"+params);if($("q-htf").value!==interval)return;state.htf=data;
    $("q-htf-caption").textContent=`${data.bars.length} completed ${data.interval} bars from ${data.source||"exchange"} (dataset ${String(data.dataset_hash).slice(0,12)}…). Shaded: the lower-timeframe window shown above. Forming higher-timeframe bars are never shown.`;drawHtf();}
  catch(error){$("q-htf-caption").textContent="Higher timeframe unavailable: "+error.message;}}
function drawHtf(){if(!htfCtx)return;const box=htfCanvas.getBoundingClientRect();if(!box.width||!box.height)return;const dpr=window.devicePixelRatio||1;
  htfCanvas.width=Math.round(box.width*dpr);htfCanvas.height=Math.round(box.height*dpr);htfCtx.setTransform(dpr,0,0,dpr,0,0);htfCtx.clearRect(0,0,box.width,box.height);
  const bars=state.htf?.bars||[];if(!bars.length)return;const low=Math.min(...bars.map(b=>Number(b.low))),high=Math.max(...bars.map(b=>Number(b.high))),span=bars.at(-1).end_time-bars[0].open_time||1;
  const left=9,right=box.width-65,top=8,bottom=box.height-8,x=t=>left+(t-bars[0].open_time)/span*(right-left),y=p=>bottom-(Number(p)-low)/(high-low||1)*(bottom-top);
  if(state.visibleRange){const [a,b]=state.visibleRange;htfCtx.fillStyle="rgba(112,158,255,.14)";htfCtx.fillRect(x(Math.max(a,bars[0].open_time)),top,Math.max(2,x(Math.min(b,bars.at(-1).end_time))-x(Math.max(a,bars[0].open_time))),bottom-top);}
  const w=Math.max(1,Math.min(9,(right-left)/bars.length*.65));
  for(const bar of bars){const c=Number(bar.close)>=Number(bar.open)?"#089981":"#f23645",mid=x(bar.open_time+(bar.end_time-bar.open_time)/2);htfCtx.strokeStyle=c;htfCtx.fillStyle=c;htfCtx.beginPath();htfCtx.moveTo(mid,y(bar.high));htfCtx.lineTo(mid,y(bar.low));htfCtx.stroke();
    htfCtx.fillRect(mid-w/2,Math.min(y(bar.open),y(bar.close)),w,Math.max(1,Math.abs(y(bar.open)-y(bar.close))));}
  htfCtx.fillStyle="#868993";htfCtx.font="10px system-ui";htfCtx.fillText(number(high,2),right+5,top+8);htfCtx.fillText(number(low,2),right+5,bottom);}
$("q-htf").addEventListener("change",loadHtf);
$("q-stream").addEventListener("click",startStream);
$("q-export").addEventListener("click",()=>{
  if(!state.dataset)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(state.dataset,null,2)],{type:"application/json"}));
  const anchor=node("a");anchor.href=url;anchor.download=`strategy-lab-${state.dataset.product}-${state.dataset.symbol}-${state.dataset.interval}-${state.dataset.dataset_hash.slice(0,12)}.json`;anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
$("q-book-load").addEventListener("click",async()=>{
  const params=parameters();const generation=state.generation;
  $("q-book-load").disabled=true;
  try {const data=await get("/api/quant/market?"+new URLSearchParams({product:params.get("product"),symbol:params.get("symbol"),notional:$("q-notional").value}));if(generation===state.generation){state.book=data;renderBook();}}
  catch(error){warnings($("q-book-warnings"),["Snapshot unavailable: "+error.message]);}
  finally{$("q-book-load").disabled=false;}
});
$("q-monitor-load").addEventListener("click",async()=>{try{state.monitor=await get("/api/quant/monitoring");renderMonitor();}catch(error){$("q-monitor").replaceChildren(node("p",error.message,"warning"));}});
window.addEventListener("hashchange",activate);
document.addEventListener("visibilitychange",()=>{if(document.hidden)stopStream();});
window.addEventListener("pagehide",stopStream);
document.addEventListener("quant-open-dataset",event=>{
  $("q-product").value=event.detail.product;$("q-symbol").value=event.detail.symbol;$("q-interval").value=event.detail.interval;
  $("q-product").dispatchEvent(new Event("change"));location.hash="data";$("q-request").requestSubmit();
});
new ResizeObserver(drawHtf).observe(htfCanvas.parentElement);
activate();draw();
