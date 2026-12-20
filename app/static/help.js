// Platform-wide help: a "?" icon with a plain-language explanation next to every label, button and
// heading, plus a linked "points" box beside every price-distance input given in % or bps.
// Loaded by both the main dashboard and the Strategy Lab. Rules are checked in order; first match wins.

const H = [
  // ---------- Buttons: verbs ----------
  [/^(1D|5D|1M|3M|6M|YTD|1Y|5Y|60D|Max)$/, 'Change the chart to show this period of history.'],
  [/^custom$/i, 'Pick your own start and end dates for the chart.'],
  [/^apply range$/i, 'Redraw the chart for the dates you entered.'],
  [/^crypto$/i, 'Show results for crypto markets.'],
  [/^india \/ nse$/i, 'Show results for Indian stocks listed on NSE.'],
  [/^united states$/i, 'Show results for US stocks.'],
  [/^apply nse filters$/i, 'Re-run the NSE screener with the minimum price, gain, turnover and RVOL you entered.'],
  [/^clear filters$/i, 'Reset every filter to its default value.'],
  [/^view chart$/i, 'Open the price chart for this symbol.'],
  [/^save current symbol$/i, 'Add the symbol on screen to your watchlist.'],
  [/^refresh archive$/i, 'Reload the saved daily screener results for the last 30 days.'],
  [/^refresh/i, 'Reload this section with the latest saved or live data.'],
  [/^next|^previous/i, 'Page through the list.'],
  [/^export (definition|settings)/i, 'Download this as a JSON file you can keep or import later.'],
  [/^export/i, 'Download the exact inputs, data and results of this run as a file, so it can be checked or replayed.'],
  [/^import|validate and apply json/i, 'Load settings or a strategy from JSON you paste in; it is checked before being applied.'],
  [/^inspect/i, 'Open the stored record to see exactly what was saved, without changing it.'],
  [/^load template as draft/i, 'Copy a built-in strategy template into the editor so you can change it.'],
  [/^load/i, 'Open the selected saved item.'],
  [/^(verify|replay).*replay|^replay/i, 'Re-run from the frozen stored data and confirm the result matches the original exactly.'],
  [/^new \w+ id$/i, 'Generate a fresh ID so this run is recorded as a new, separate item.'],
  [/^register/i, 'Record the plan and its settings permanently first, then run it, so the result cannot be tuned after the fact.'],
  [/reveal locked final segment/i, 'Run once on the held-back final data. It can only be used one time, so do it last.'],
  [/^lock this immutable candidate/i, 'Freeze this strategy version as the one candidate to be tested on unseen data.'],
  [/^save immutable version/i, 'Save the strategy as a new numbered version. Saved versions never change.'],
  [/^clone as new draft/i, 'Copy this version into the editor as a new draft you can change.'],
  [/^save/i, 'Save what you entered.'],
  [/^add reusable block/i, 'Save this group of conditions under a name so you can reuse it in other rules.'],
  [/^show current draft json/i, 'Show the strategy you are editing as JSON text.'],
  [/^evaluate rules/i, 'Check the rules on real market data and run a backtest with them.'],
  [/^evaluate (training|tuning)/i, 'Score the candidate on the training part of the data only.'],
  [/^start paper session/i, 'Start simulated trading with this strategy on live data. No real orders are placed.'],
  [/^open session|^open portfolio/i, 'Show the details of the selected paper session or portfolio.'],
  [/^tick (now|all)/i, 'Process the newest completed candle now instead of waiting for the next automatic update.'],
  [/^create portfolio/i, 'Group the selected paper sessions into one portfolio with combined totals.'],
  [/^emergency stop|^engage: halt/i, 'Kill switch: stop every paper session immediately and block new trades.'],
  [/^release after review/i, 'Turn the kill switch off again after you have checked what went wrong.'],
  [/^calculate size/i, 'Work out how many units to buy so a stop-loss hit loses only your chosen risk amount.'],
  [/^check position/i, 'Check margin, leverage and liquidation distance for this position before opening it.'],
  [/^calculate/i, 'Run the calculation with the inputs above.'],
  [/^combine strategies/i, 'Combine the selected backtests into one portfolio and show its results.'],
  [/^compare|^reset comparison/i, 'Put the selected experiments side by side, or clear the comparison.'],
  [/^analyze experiment/i, 'Show detailed performance statistics for the selected experiment.'],
  [/^run (saved strategy|simulation|perpetual backtest)/i, 'Run a backtest of the strategy on historical data with the costs you set.'],
  [/^run research scan/i, 'Scan the universe now with your filters and list matching symbols.'],
  [/^run/i, 'Run this study on historical data with the settings above.'],
  [/^study momentum condition/i, 'Measure what happened after past times this momentum condition was true.'],
  [/^start public candle stream/i, 'Connect to the exchange live feed so candles update in real time.'],
  [/^use latest completed scan/i, 'Fill in symbols from the most recent finished scan.'],
  [/^apply to current overview/i, 'Use these categories to group the market overview.'],
  [/^load current spot filters/i, 'Copy the exchange price/quantity rules for these symbols into the assumptions.'],
  [/^probe exchange now/i, 'Ping the exchange to measure response time and clock difference.'],
  [/^send test alert/i, 'Send a test message to your configured Telegram/webhook to confirm alerts arrive.'],
  [/^pin point/i, 'Keep the tooltip fixed on this point of the chart.'],
  [/^save note/i, 'Add your note to the trade journal.'],
  [/^auto scan/i, 'Re-run the scan automatically at the chosen interval.'],

  [/^←$|^→$/, 'Move to the previous or next item.'],
  [/^\+ group$/i, 'Add a nested group of conditions (ALL / ANY / NOT).'],
  [/^×$/, 'Remove this item.'],
  [/^evaluate$/i, 'Check this condition on the latest data.'],

  // ---------- Indicators and scanner columns ----------
  [/^price$|closed price/i, 'Latest traded price / latest completed candle close.'],
  [/^return \d+[mhd]$/i, 'Percentage price change over this period.'],
  [/\brsi\b/i, 'Relative Strength Index (0–100): above 70 is often called overbought, below 30 oversold.'],
  [/\broc\b/i, 'Rate of change: % price change over the lookback.'],
  [/macd/i, 'MACD: gap between a fast and slow EMA; the histogram shows momentum speeding up or slowing.'],
  [/^adx$/i, 'ADX: trend strength (0–100) regardless of direction. Above ~25 is usually a trend.'],
  [/plus di|minus di/i, 'Directional indicators: +DI above −DI means upward pressure is stronger.'],
  [/ema.*slope/i, 'Slope of the EMA in % over the bars: positive means rising.'],
  [/ema alignment/i, 'Whether short, medium and long EMAs are stacked in trend order.'],
  [/^ema|fast ema|slow ema/i, 'Exponential moving average: smoothed price that reacts faster to recent bars.'],
  [/^vwap$|vwap alignment/i, 'Volume-weighted average price for the session; trading above it often means buyers are in control.'],
  [/bollinger/i, 'Bands two standard deviations around a moving average; show how stretched price is.'],
  [/normalized atr|^atr|atr period|× atr|atr distance/i, 'ATR (average true range) measures typical bar size; used to set stops relative to volatility.'],
  [/realized volatility|volatility (percentile|score)/i, 'How much price has been moving, compared with its own history.'],
  [/distance (vwap|high|low)/i, 'How far price is from this level, in %.'],
  [/new (high|low) 20/i, 'True when the latest close is the highest / lowest of the last 20 bars.'],
  [/volume ratio|bar-volume ratio/i, 'Current volume divided by average volume. 2 = twice normal.'],
  [/session levels/i, 'Show previous high/low and opening levels on the chart.'],
  [/reward \/ risk|risk units|\(r\)/i, 'Target size compared with stop size. 2R means the target is twice the stop distance.'],
  [/max entries|bars to wait|max bars in a trade/i, 'Limits on how often and how long to trade.'],
  [/opposite entry|session exit|close at/i, 'Exit rule: when it applies, the open position is closed.'],
  [/circuit-locked/i, 'Skip stocks stuck at upper/lower circuit, which cannot be traded freely.'],
  [/minimum order value/i, 'Smallest order allowed; smaller sizes are skipped.'],
  [/^feature$/i, 'The indicator or value the condition checks.'],
  [/^operator$/i, 'How the feature is compared: above, below, between, crosses and so on.'],
  [/^enable /i, 'Turn this rule section on or off.'],
    [/^risk policy/i, 'Limits on loss, exposure and position size, in % of equity, applied before any order.'],
  [/^(asset selection|confirmation|exit|invalidation exit)$/i, 'Rule section: conditions that decide this step of the trade.'],
  [/auto-tick/i, 'Process new candles automatically while this page is open.'],
  [/kill switch/i, 'Emergency stop for every paper session.'],
  [/limitations/i, 'What this study cannot tell you, and where the data is incomplete.'],
  [/sizing definitions|displayed columns|declare categories|data and entry rules|stops, targets/i, 'Click to expand these settings.'],
  [/spot instrument|company events|headlines|levels and activity|historical session|opening ·|closing ·|top five|^bitcoin$|^ether$|^solana$/i, 'Details for this symbol and session.'],

  // ---------- Field labels ----------
  [/stop loss|stop distance|protective stop|^stop$|stop \|z\|/i, 'Exit level that limits the loss on a trade. Enter it as % of price or in points.'],
  [/^target$|take profit/i, 'Exit level where profit is taken. Enter it as % of price or in points.'],
  [/^entry price$/i, 'The price you expect to buy or sell at.'],
  [/^entry \|z\||^exit \|z\|/i, 'How many standard deviations the spread must be from its mean to enter or exit.'],
  [/^entry$/i, 'The rule or journal entry this applies to.'],
  [/risk per trade/i, 'How much of your equity you are willing to lose if the stop is hit, in %.'],
  [/slippage/i, 'Expected price worse than planned on each order, as % / bps or points. Higher is more conservative.'],
  [/spread/i, 'Gap between best bid and ask. Half of it is charged on each order.'],
  [/fee|commission/i, 'Exchange and broker charge per order, as a share of the order value.'],
  [/round-trip cost/i, 'Total cost of buying and selling once, in basis points (1 bps = 0.01%).'],
  [/gap cap/i, 'Skip a market buy if the price has jumped more than this above the last close.'],
  [/min(imum)? (absolute )?move|minimum gain|exit below/i, 'Price move threshold, as % of price or in points.'],
  [/minimum price|min price|minimum ltp|max price/i, 'Only include stocks priced inside this range.'],
  [/minimum turnover/i, 'Only include stocks that traded at least this value today, in ₹ crore.'],
  [/rvol/i, 'Relative volume: today\'s volume versus the usual volume at the same time of day. 2 means twice normal.'],
  [/quote volume|notional|depth|capacity|participation/i, 'Liquidity limit: makes sure the order is small enough for the market to absorb.'],
  [/natr/i, 'Volatility as ATR divided by price, in %. Filters out very wild instruments.'],
  [/leverage/i, 'How many times your margin the position size is. Higher leverage multiplies both gains and losses.'],
  [/margin mode/i, 'Isolated: only this position\'s margin is at risk. Cross: the whole wallet backs it.'],
  [/maintenance|liquidation/i, 'Minimum margin the exchange requires; below it the position is force-closed.'],
  [/margin|wallet|cash|capital|equity|quantity|position value/i, 'Money or units used for this simulation.'],
  [/invested fraction/i, 'Share of capital put into positions; the rest stays as cash.'],
  [/drawdown/i, 'Largest fall from a previous equity high, in %.'],
  [/loss budget/i, 'Maximum loss allowed before trading is stopped.'],
  [/symbol|universe|pair|benchmark|market$|^product$/i, 'Which instruments to study or trade.'],
  [/interval|timeframe|bar interval/i, 'Candle size used, for example 5m or 1h.'],
  [/horizon/i, 'How many bars ahead the outcome is measured.'],
  [/lookback|window|skip recent/i, 'How many past bars are used to compute the value.'],
  [/completed (primary )?(bars|candles)|warm-up|post-lock bars/i, 'How many finished candles of history to load or require. More bars = more evidence but slower.'],
  [/spacing|event spacing/i, 'Minimum bars between two counted events, so overlapping signals are not double-counted.'],
  [/circular block/i, 'Length of the chunks of returns kept together when reshuffling, to preserve streaks.'],
  [/book-walk|quote age|acquisition pool/i, 'Data quality and liquidity limit; data or orders beyond it are excluded.'],
  [/step size/i, 'Smallest quantity increment the exchange allows.'],
  [/group size/i, 'How many top and bottom ranked assets form each group.'],
  [/member sessions/i, 'Pick the paper sessions to combine into one portfolio.'],
  [/^search$/i, 'Type to filter the list.'],
  [/^comparison$|declared case|confirmation metric/i, 'Which comparison or measure is shown.'],
  [/session movers view|session snapshot/i, 'Today\'s top movers and the time the data was taken.'],
  [/explain saved rules|both-leg simulation|entry-fill price excursions/i, 'Details and evidence for this study, calculated only from data available at the time.'],
  [/hold(ing)? bars|max(imum)? holding|hold top/i, 'Maximum time a position is kept, in bars (or how many top assets are held).'],
  [/rebalance/i, 'How often the portfolio is re-ranked and re-weighted, in bars.'],
  [/embargo/i, 'Bars skipped between training and testing so information cannot leak across.'],
  [/training|tuning|formation|estimation/i, 'Part of the data used to choose settings. Results are judged on later data only.'],
  [/test|holdout|final/i, 'Later data kept aside to check the strategy honestly.'],
  [/folds|blocks/i, 'Number of chronological slices the data is split into.'],
  [/seed/i, 'Number that makes random choices repeatable. The same seed gives the same result.'],
  [/bootstrap|replicates|simulated paths|block length/i, 'How many random reshuffles of returns to simulate to see the range of outcomes.'],
  [/objective|ranking score|decision metric|sort by/i, 'Which measure is used to rank or pick results.'],
  [/minimum .*score|minimum worst|minimum distinct|neighborhood/i, 'Quality gate: candidates below this are not selected.'],
  [/candidate|configurations|dimensions|parameter/i, 'The strategy settings being tried and compared.'],
  [/study|experiment|audit|evidence|plan|search request|registered|stored/i, 'Saved research run. Choose one to view or reuse it.'],
  [/strategy|version|template|block name/i, 'The saved strategy and its version.'],
  [/direction|side/i, 'Trade long (buy first), short (sell first) or both.'],
  [/threshold|trigger|condition|filter|cutoff|clip/i, 'Value a measure must cross for the condition to be true.'],
  [/method|normalization|model|mode|allocation/i, 'Calculation method used.'],
  [/weights|factors/i, 'Which factors are combined and how much each counts.'],
  [/hurdle|risk-free/i, 'Return you could get without risk; results are compared against it.'],
  [/alpha/i, 'Significance level: the chance of a false positive you accept, e.g. 0.05.'],
  [/hac lags/i, 'Lags used to correct for related (autocorrelated) returns in the statistics.'],
  [/trials assumption/i, 'How many independent ideas were tried; used to adjust for lucky results.'],
  [/time|date|from$|^to$|start|end/i, 'Date and time range. Times are in UTC unless stated.'],
  [/timezone/i, 'Time zone used to show all times on the platform.'],
  [/theme|chart style|density|refresh frequency|every \(seconds\)/i, 'Display preference.'],
  [/note|tags|reason|rationale|name|source|description|assumption|json|settings|configuration|scope/i, 'Free text or settings saved with this record for later reference.'],

  // ---------- Headings ----------
  [/session gainers|market movers|60-day gainers|momentum shortlist/i, 'Stocks moving most today, filtered by your price, turnover and volume rules.'],
  [/watchlist/i, 'Symbols you saved to follow.'],
  [/daily archive/i, 'Screener results saved each day for the last 30 days.'],
  [/position size calculator|risk-per-trade sizing/i, 'Works out position size from your capital, risk % and stop-loss distance.'],
  [/market overview|breadth|btc and eth|category performance|heatmap|market regime|market-wide/i, 'Overall market health: how many assets are rising, trend strength, volatility and leaders.'],
  [/scanner|research matches|research conditions/i, 'Filters the market for symbols matching your conditions.'],
  [/strategy builder|nested rules|entry and confirmation|exit and invalidation|saved versions|strategy$/i, 'Build trading rules (entry, exit, stops, sizing) and save them as versions.'],
  [/backtest|campaign|executed fills|equity and costs|portfolio outcome/i, 'Results of running the strategy on past data after costs.'],
  [/paper/i, 'Simulated trading on live data with no real money.'],
  [/walk-forward|holdout|chronological|training|candidate|fold/i, 'Checks the strategy on later, unseen data to avoid fooling yourself.'],
  [/optimi[sz]|parameter|sensitivity|stability|neighborhood|bayesian/i, 'Tries different settings and shows how sensitive results are to them.'],
  [/bootstrap|monte carlo|simulated|scenario|stress|path/i, 'Simulates many possible futures to show the range of outcomes and worst cases.'],
  [/repeated-experiment|cscv|multiple|statistic|mean evidence|excess mean|inference/i, 'Statistics that check whether results could be luck from trying many ideas.'],
  [/factor|decile|decay|ablation|redundancy|correlation/i, 'Measures whether a signal predicts later returns and how it overlaps with others.'],
  [/momentum|relative strength|rotation|cross-sectional/i, 'Measures how fast and how consistently prices are moving and ranks assets by it.'],
  [/funding|open interest|derivatives|perpetual|basis|liquidation|margin/i, 'Crypto futures data and leveraged-position checks.'],
  [/order-flow|order flow|cvd|aggressive|tick-level|bar-level flow/i, 'Buying versus selling pressure from actual trades.'],
  [/pair|statistical arbitrage|relationship/i, 'Trading two related assets against each other when their gap is unusual.'],
  [/pivot|structure|zone|support/i, 'Swing highs/lows and price zones confirmed only after the fact, with no look-ahead.'],
  [/liquidity|candle profile|exchange filters|execution/i, 'How easy it is to trade the size you want, and at what cost.'],
  [/regime|transition/i, 'Classifies the market (trending, ranging, volatile) and tracks changes.'],
  [/performance|drawdown|return distribution|breakdown|exposure|contribution/i, 'Detailed results: returns, risk, drawdowns and where profit/loss came from.'],
  [/portfolio|allocation/i, 'Combining several strategies and splitting capital between them.'],
  [/journal|note/i, 'Your record of trades, decisions and notes.'],
  [/health|monitoring|latency|providers|alert|gaps|system|live trading|risk controls|prerequisites/i, 'Status of data feeds, the app and safety controls.'],
  [/research|signal|outcome|evidence|coverage|dataset|time series|latest|summary|statistics|recorded|accepted|every|source|workspace|supporting|symbol research|trading|cross-asset|decision|selected|frozen|native|observed|temporal|tested|baseline|local|immutable|compare|add a note|subsequent|conditional|forward|rejected|order and|net exposure|balances|btc\/usdt|registered|untouched|chronology/i, 'Details and evidence for this study, calculated only from data available at the time.'],
];

// Inputs whose value is a distance in price, given in % or bps.
const PRICE_DISTANCE = /(stop|target|slippage|spread|gap|move|gain|exit below|distance|buffer|trail)/i;
const NOT_PRICE = /(exit below|minimum gain|min absolute move|drawdown|risk per trade|participation|natr|liquidation distance|equity|capital|funding|hurdle|risk-free|fraction|cost \(bps\)|round-trip)/i;

function explain(text, el) {
  if (el?.dataset.help) return el.dataset.help;
  const t = text.replace(/\s+/g, ' ').trim();
  if (!t || t.length > 160) return null;
  for (const [re, d] of H) if (re.test(t)) return d;
  return el?.title || null;
}

let tip;
function showTip(icon) {
  tip ??= Object.assign(document.createElement('div'), { className: 'help-tip', role: 'tooltip', id: 'help-tip' });
  if (!tip.isConnected) document.body.append(tip);
  tip.textContent = icon.dataset.tip;
  tip.hidden = false;
  const r = icon.getBoundingClientRect();
  const w = Math.min(280, innerWidth - 16);
  tip.style.maxWidth = w + 'px';
  tip.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + scrollX + 'px';
  tip.style.top = r.bottom + 6 + scrollY + 'px';
  icon.setAttribute('aria-describedby', 'help-tip');
}
function hideTip() { if (tip) tip.hidden = true; }

function icon(text) {
  const b = document.createElement('span');
  b.className = 'help-q'; b.textContent = '?'; b.tabIndex = 0;
  b.setAttribute('role', 'button'); b.setAttribute('aria-label', 'Help: ' + text);
  b.dataset.tip = text;
  b.addEventListener('mouseenter', () => showTip(b));
  b.addEventListener('mouseleave', hideTip);
  b.addEventListener('focus', () => showTip(b));
  b.addEventListener('blur', hideTip);
  b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); showTip(b); });
  return b;
}

function ownText(el) {
  // Label text without nested input/select values.
  let s = '';
  for (const n of el.childNodes) if (n.nodeType === 3 || (n.nodeType === 1 && !/INPUT|SELECT|TEXTAREA|BUTTON/.test(n.tagName) && !n.classList.contains('help-q'))) s += n.textContent;
  return s;
}

// ---------- Points <-> percentage twin ----------
const REF_KEY = 'help.refPrice';
const refPrice = () => parseFloat(localStorage.getItem(REF_KEY)) || 100;
function twin(input, label) {
  if (input.dataset.twin) return;
  const unitBps = /bps/i.test(label);
  input.dataset.twin = '1';
  const box = document.createElement('span'); box.className = 'help-twin';
  box.innerHTML = `<input type="number" step="any" min="0" class="help-pts" aria-label="Same value in points"> pts <span class="help-at">@ ₹/price <input type="number" step="any" min="0" class="help-ref" aria-label="Reference price for points"></span>`;
  box.append(icon(`Points = price distance. Linked to the ${unitBps ? 'bps' : '%'} box: change either one. Converted at the reference price (e.g. your entry price), shared across the platform.`));
  const pts = box.querySelector('.help-pts'), ref = box.querySelector('.help-ref');
  const scale = unitBps ? 10000 : 100;
  const sync = () => { ref.value = refPrice(); const v = parseFloat(input.value); pts.value = Number.isFinite(v) ? +(v / scale * refPrice()).toFixed(4) : ''; };
  pts.addEventListener('input', () => {
    const p = parseFloat(pts.value); if (!Number.isFinite(p)) return;
    input.value = +(p / refPrice() * scale).toFixed(6);
    input.dispatchEvent(new Event('input', { bubbles: true })); input.dispatchEvent(new Event('change', { bubbles: true }));
  });
  ref.addEventListener('input', () => { const r = parseFloat(ref.value); if (r > 0) { localStorage.setItem(REF_KEY, r); document.dispatchEvent(new Event('help-ref')); } });
  input.addEventListener('input', sync);
  document.addEventListener('help-ref', sync);
  input.after(box); sync();
}

function labelFor(input) {
  return input.closest('label') || (input.id && document.querySelector(`label[for="${CSS.escape(input.id)}"]`));
}

function scan(root) {
  root.querySelectorAll?.('label, button, h1, h2, h3, h4, legend, summary').forEach(el => {
    if (el.dataset.helped || el.closest('.help-twin') || el.closest('[data-no-help]')) return;
    el.dataset.helped = '1';
    const text = el.tagName === 'LABEL' ? ownText(el) : el.textContent;
    const d = explain(text, el);
    if (!d) { (window.__helpMissing ??= new Set()).add(el.tagName + ': ' + text.trim().slice(0, 60)); return; }
    const q = icon(d);
    if (el.tagName === 'BUTTON') { if (!el.title) el.title = d; el.after(q); }
    else if (el.tagName === 'LABEL') { const first = [...el.childNodes].find(n => n.nodeType === 3 && n.textContent.trim()); first ? first.after(q) : el.prepend(q); }
    else el.append(q);
  });
  root.querySelectorAll?.('input[type="number"]').forEach(input => {
    if (input.dataset.twin || input.closest('.help-twin')) return;
    const l = labelFor(input); if (!l) return;
    const t = ownText(l);
    if (/%|bps/i.test(t) && PRICE_DISTANCE.test(t) && !NOT_PRICE.test(t)) twin(input, t);
    else if (/^(stop|target|stop loss|protective stop)/i.test(t.trim()) && /%/.test(t)) twin(input, t);
  });
}

const css = document.createElement('style');
css.textContent = `
.help-q{display:inline-flex;align-items:center;justify-content:center;width:15px;height:15px;margin:0 4px;border-radius:50%;
 font:600 10px/1 system-ui,sans-serif;cursor:help;vertical-align:middle;border:1px solid currentColor;opacity:.6;flex:none;user-select:none}
.help-q:hover,.help-q:focus{opacity:1;outline:2px solid #4c8dff;outline-offset:1px}
.help-tip{position:absolute;z-index:10000;padding:8px 10px;border-radius:6px;background:#1d2330;color:#f2f4f8;
 font:13px/1.4 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.35);pointer-events:none}
.help-twin{display:inline-flex;align-items:center;gap:4px;margin-left:6px;font-size:12px;flex-wrap:wrap}
.help-twin input{width:84px}
.help-at{opacity:.8}`;
document.head.append(css);

const start = () => {
  scan(document);
  new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1) scan(n.parentElement || n); })
    .observe(document.body, { childList: true, subtree: true });
};
document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', start) : start();
document.addEventListener('keydown', e => { if (e.key === 'Escape') hideTip(); });
document.addEventListener('click', e => { if (!e.target.closest?.('.help-q')) hideTip(); });
