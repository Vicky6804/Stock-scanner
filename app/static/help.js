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
  [/moving average type/i, 'EMA reacts faster to recent prices; SMA weights every bar in the period equally. Used by the crossover trigger and trend filter.'],
  [/\bsma\b/i, 'Simple moving average: the plain average of the last N closes.'],
  [/fast ma|slow ma/i, 'Periods of the fast and slow moving averages (also used for MACD).'],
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

// ---------- Strategy Lab: 2-3 sentence explanations (checked first on /lab) ----------
const LAB = [
  // Sections
  [/^scoped market overview|^breadth and activity|^market-wide momentum/i, 'A health check of the whole market before you pick trades. It shows how many assets are rising, how many sit above their 20/50/200 averages, and how volatile the market is. Use it to decide whether conditions suit trend-following or mean reversion.'],
  [/^market regime/i, 'Labels the current market as trending up, trending down, ranging or volatile using only completed candles. Many strategies only work in one regime, so this tells you whether yours should be active right now.'],
  [/24h return heatmap|hourly return correlation|category performance/i, 'Shows which assets and groups moved the most and how closely they move together. Highly correlated assets behave like one bet, so holding several of them does not spread risk.'],
  [/^multi-timeframe research scanner|^research matches|^research conditions/i, 'Scans many symbols at once with your conditions (for example RSI below 30 and price above EMA 200) across several timeframes. Matching symbols are listed with liquidity and spread checks, ready for deeper research.'],
  [/^research alerts/i, 'Notifies you when a saved scan finds new matches. Alerts are for research only; they never place orders.'],
  [/^momentum hypothesis|^signal research|^cross-sectional momentum and relative strength/i, 'Tests an idea such as "strong 1-hour momentum continues" on past data. It records every time the condition was true and measures what price did afterwards, so you see real follow-through instead of guessing.'],
  [/^conditional versus|^subsequent outcome|^forward outcomes by label/i, 'Compares returns after your condition was true against returns at all other times. If both look the same, the condition has no edge.'],
  [/^pairs and statistical arbitrage|^pair screening|^selected relationship/i, 'Finds two assets whose prices move together, then trades the gap between them when it becomes unusually wide. Pairs are chosen on early data and tested on later data, so the relationship is not chosen with hindsight.'],
  [/^both-leg simulation/i, 'Simulates buying one asset and selling the other with real costs on both legs. It shows whether the spread trade still pays after fees, slippage and partial fills.'],
  [/^funding, open interest|^exchange-specific derivatives|^funding and open interest heatmaps/i, 'Crypto futures data: funding (what longs pay shorts), open interest (how many contracts are open) and basis (futures minus spot). Extreme readings often show crowded positioning that can unwind sharply.'],
  [/^funding carry simulation/i, 'Simulates buying spot and shorting the perpetual to collect funding payments. It shows whether the funding earned beats the trading costs and the risk of the basis moving against you.'],
  [/^perpetual futures engine|^perpetual margin and liquidation/i, 'Backtests leveraged futures trades with margin, funding payments and liquidation. If price hits the liquidation level the margin is lost, which is what really happens on an exchange.'],
  [/^aggressive flow|^price and cvd|^order-flow imbalance/i, 'Uses individual trades to measure whether buyers or sellers are more aggressive. Cumulative volume delta (CVD) rising while price falls can signal hidden buying.'],
  [/^approximate trailing candle profile|^liquidity and execution evidence/i, 'Estimates where volume traded and how much it would cost to trade your size. It is built from candles, so it is an approximation, and the page says so.'],
  [/^confirmed structure evidence/i, 'Finds swing highs and lows, higher highs and lower lows, only after they are confirmed by later candles. This avoids the common mistake of drawing levels that could not have been known at the time.'],
  [/^regime evidence and transitions/i, 'History of regime changes and how long each lasted. Use it to see whether a regime is likely to persist or flip soon.'],
  [/^factor research lab|^frozen model and coverage|^correlation and redundancy|^forward diagnostics|^signal decay/i, 'Combines several signals (momentum, trend, volatility, funding) into one score per asset and checks whether high scores really led to better returns. It also shows which factors duplicate each other and how fast each signal stops working.'],
  [/^versioned strategy builder|^saved versions/i, 'Build a strategy from rules (entry, exit, stops, position size) without code. Every save creates a numbered version that never changes, so any backtest can be traced to exact rules.'],
  [/^explain saved rules/i, 'Runs your rules on real data and shows, candle by candle, which conditions passed or failed. Use it to check that the rules do what you think before backtesting.'],
  [/^saved-strategy portfolio backtest|^closed-campaign results|^executed fills|^equity and costs/i, 'Runs a saved strategy version on historical data with fees, spread and slippage. Orders fill at the next candle open, stops are checked conservatively, and every fill is listed so results can be audited.'],
  [/^walk-forward candidate research|^every training search and later fold/i, 'Picks settings on one period, then tests them on the next unseen period, and repeats. This shows whether the strategy keeps working on new data instead of only fitting the past.'],
  [/^registered training parameter search|^chronological parameter optimization|^bayesian proposal/i, 'Tries many settings on training data only and ranks them. The search is registered before running, so it is clear how many combinations were tried and results cannot be cherry-picked.'],
  [/^tested parameter stability|^observed parameter sensitivity|^temporal parameter evidence/i, 'Shows how results change when settings change slightly. A good strategy works across a range of nearby settings, not only at one lucky value.'],
  [/^evaluate and lock one saved candidate|^frozen protocol and final-segment access/i, 'Freezes one final strategy version and tests it once on the last block of data that was never used. This single test is the most honest estimate of real performance.'],
  [/^untouched prospective holdouts/i, 'Reserves future data that does not exist yet and tests the frozen strategy on it when it arrives. It is the strictest check against overfitting.'],
  [/^bootstrap sampling audit|^every simulated path|^conditional normalized equity/i, 'Reshuffles the strategy\'s historical returns thousands of times to show the range of possible results. It tells you how bad a drawdown could reasonably get, not just the one that happened.'],
  [/^conditional training-equity scenarios|^original baseline performance/i, 'Splits past results by market condition (for example high versus low volatility). It shows where the strategy made and lost money so you can decide when to switch it off.'],
  [/^frozen training execution stress/i, 'Re-runs the strategy with higher fees, wider spreads and worse fills. If small cost increases erase the profit, the edge is too thin to trade.'],
  [/^repeated-experiment audit|^cscv split audit|^native excess mean/i, 'Corrects for the number of ideas you have tested. Testing many strategies makes some look good by luck; this estimates how likely your best result is just that.'],
  [/^conditional mean evidence/i, 'A statistical test of whether average returns are really above zero, accounting for related (autocorrelated) returns. The test design is locked before the data is seen.'],
  [/^risk controls in force|^spot risk-per-trade sizing/i, 'Limits that apply before any order: risk per trade, daily loss, drawdown, exposure and position count. When a limit is hit, new trades are blocked automatically.'],
  [/^multi-strategy allocation|^allocation, capital and risk contribution|^correlation between strategy returns/i, 'Combines several backtested strategies and splits capital between them (equal, inverse volatility or risk budget). It shows how much each one adds to total risk and how correlated they are.'],
  [/^paper trading with the backtest engine|^balances, positions and fills/i, 'Runs a saved strategy on live market data with simulated money, using the same engine as the backtest. Results can be compared directly with the backtest to spot differences.'],
  [/^paper portfolio/i, 'Runs several paper sessions together as one portfolio, each with its own capital. Totals add up exactly, and you can see net exposure where strategies hold the same symbol.'],
  [/^live trading status/i, 'Live trading is switched off by default. It only becomes possible after paper trading, risk limits and manual approval are all in place.'],
  [/^trade journal/i, 'Every trade with the rules, data and risk checks at decision time, plus your notes and tags. Use it to review mistakes and compare experiments.'],
  [/^performance from executed evidence|^drawdown and risk-adjusted returns|^performance breakdowns|^native return distribution|^exposure, turnover/i, 'Detailed statistics rebuilt from the actual fills: returns, drawdowns, Sharpe, win rate, costs and exposure. Breakdowns by symbol, direction and regime show where profit really came from.'],
  [/^health, alerts and latency|^collection and system monitoring/i, 'Status of data feeds, API response times and background jobs. Warnings appear when data is stale or a provider is failing, so you do not trade on bad data.'],
  [/^alert delivery/i, 'Sends important events (fills, halts, kill switch, health problems) to Telegram or a webhook. Channels are configured on the server, never in the browser.'],
  // Indicators and scanner columns
  [/^rsi$|^rsi period/i, 'Relative Strength Index on a 0–100 scale, measuring how strong recent gains are versus losses. Above 70 is often called overbought and below 30 oversold, but in strong trends RSI can stay extreme for a long time.'],
  [/^adx$|trend adx threshold/i, 'ADX measures trend strength from 0 to 100, regardless of direction. Values above about 25 usually mean a real trend; below 20 the market is mostly moving sideways.'],
  [/^(plus|minus) di$/i, 'Directional indicators: +DI tracks upward pressure and −DI downward pressure. When +DI is above −DI buyers are stronger, and the gap widening confirms the move.'],
  [/^macd histogram$/i, 'Difference between the MACD line and its signal line. Bars growing above zero mean upward momentum is accelerating; shrinking bars mean it is fading.'],
  [/^atr$|^atr period|^normalized atr/i, 'Average true range: the typical size of one candle, including gaps. Stops and position sizes based on ATR adapt automatically to how volatile the asset is right now.'],
  [/^ema (20|50|200)$|^ema 20 \/ 50$|^ema 200$/i, 'Exponential moving average of closing prices over that many bars, weighting recent bars more. Price above a rising EMA is a common sign of an uptrend; EMA 200 is the usual long-term trend line.'],
  [/ema 50 slope/i, 'How much EMA 50 changed over the last 5 bars, in %. Positive means the medium-term trend is rising; near zero means it is flat.'],
  [/^ema alignment$/i, 'Whether EMA 20, 50 and 200 are stacked in trend order (20 above 50 above 200 for an uptrend). Full alignment means short, medium and long trends all agree.'],
  [/^vwap$|distance vwap/i, 'Volume-weighted average price: the average price paid, weighted by volume. Price above VWAP means buyers have been paying up; the distance shows how stretched price is from it.'],
  [/^bollinger|bollinger sigma/i, 'Bands set a number of standard deviations (sigma) around a moving average. Price at the outer band is statistically stretched; tight bands often come before a big move.'],
  [/keltner/i, 'Bands set at a multiple of ATR around an EMA. When Bollinger bands move inside Keltner bands the market is in a squeeze, which often comes before a breakout.'],
  [/^roc 10/i, 'Rate of change: % price move over the last 10 bars. A simple, direct measure of short-term momentum.'],
  [/realized volatility|volatility percentile|volatility window|percentile lookback/i, 'How much price has been moving, compared with its own recent history. A high percentile means unusually volatile conditions, which usually call for smaller positions and wider stops.'],
  [/^(momentum|liquidity|volatility) score$/i, 'A 0–100 rank of this symbol against the others in the same scan. It combines several measures, so a high score means strong on all of them, not just one.'],
  [/distance (high|low) 20/i, 'How far price is from the highest high or lowest low of the last 20 bars, in %. Near zero means price is testing that level.'],
  [/^new (high|low) 20$/i, 'True when the latest close is the highest (or lowest) of the last 20 completed bars. A basic breakout signal.'],
  [/relative strength \d/i, 'This symbol\'s return minus the benchmark\'s over the same period. Positive means it outperformed, which momentum strategies look for.'],
  [/^funding rate$|enter at annualized funding|exit below \(%\)/i, 'Funding is paid between perpetual-futures longs and shorts every few hours; positive means longs pay shorts. Shown annualised here so you can compare it with other returns.'],
  [/^open interest/i, 'Number of futures contracts still open on this exchange. Rising open interest with rising price means new money is entering; falling open interest means positions are being closed.'],
  [/quote volume|depth (each side|quote)|^(bid|ask) depth/i, 'Liquidity measures: how much was traded, or how much is waiting on the order book near the price. Low values mean your order could move the price and cost more than expected.'],
  // Regime engine thresholds
  [/regime (adx|slope|distance|range|motion) (enter|exit)/i, 'Thresholds for switching the regime label on and off. Using a higher level to enter than to exit (hysteresis) stops the label flickering when the value hovers near one level.'],
  [/regime vol hysteresis|regime persistence/i, 'How many confirming bars are needed, or how far a value must move, before the regime label changes. Larger values give steadier labels but react later.'],
  [/regime liquidity (deteriorate|recover)/i, 'Levels at which liquidity is marked as poor and later as normal again. Strategies can be told to stand aside while liquidity is poor.'],
  [/confirmed regime dimension/i, 'Which regime measure (trend, volatility, liquidity…) results are grouped by. Use it to see how the strategy behaves in each condition.'],
  // Strategy and research settings
  [/^feature$/i, 'The value this rule checks, for example RSI, EMA 50 or the close. Only values known when the candle closes are available, so rules cannot see the future.'],
  [/^operator$/i, 'How the feature is compared: above, below, between, crosses above, crosses below and so on. "Crosses" is true only on the bar where the crossing happens.'],
  [/^threshold$|^trigger$|decision trigger|absolute filter/i, 'The level or event that makes the condition true. Changing it trades off how many signals you get against how strong each one is.'],
  [/fee|commission/i, 'Exchange and broker charge on each order, in basis points (1 bps = 0.01%). It is charged on both the buy and the sell, so round-trip cost is about double.'],
  [/round-trip cost|book-walk cost/i, 'Upper limit on total trading cost. Symbols or trades that would cost more are excluded, because thin edges disappear under costs.'],
  [/notional|leg a|minimum notional|step size/i, 'Order size in quote currency (for example USDT) and the exchange\'s minimum sizes. Orders below the exchange minimum would be rejected in real trading, so they are rejected here too.'],
  [/minimum liquidation distance/i, 'How far the liquidation price must be from the entry, in %. Trades with liquidation too close are blocked, since a normal wiggle could wipe out the margin.'],
  [/max gross exposure|maximum training drawdown|max drawdown pct/i, 'Risk caps as % of equity: total position value allowed, or the deepest drawdown a candidate may have. Anything beyond the cap is blocked or ruled out.'],
  [/drawdown penalty/i, 'How strongly drawdowns reduce a candidate\'s score. Higher values favour smoother strategies over ones with bigger returns but deeper losses.'],
  [/risk-free|hurdle/i, 'A return you could earn without risk, such as a deposit rate. A strategy must beat it to be worth the risk.'],
  [/^lookback|momentum lookback|^mr window|volume (profile )?window|correlation\/beta trailing|delta z(-score)? window|trailing percentile/i, 'Number of past bars used to calculate the value. Short windows react fast but are noisy; long windows are steadier but slower to change.'],
  [/hold bars|max(imum)? holding|max holding bars/i, 'The longest a position may stay open, in bars. The trade is closed at the next open after this, even without an exit signal.'],
  [/hold top k|top\/bottom group size|high\/low cutoff/i, 'How many of the highest- or lowest-ranked assets are held or compared. Smaller groups are more concentrated; larger ones are more diversified but weaker.'],
  [/rebalance every/i, 'How often the ranking is redone and positions adjusted, in bars. Frequent rebalancing follows signals closely but costs more in fees.'],
  [/skip recent bars/i, 'Ignore the most recent bars when measuring momentum. Very short-term moves often reverse, so skipping them can give a cleaner signal.'],
  [/event spacing|spacing between events|retest bars/i, 'Minimum bars between counted events, or the bars allowed for a retest. This stops one long move being counted as many separate signals.'],
  [/structure zone atr/i, 'Width of support and resistance zones as a multiple of ATR. Wider zones catch more touches but are less precise.'],
  [/redundancy absolute-correlation/i, 'Two factors correlated above this level are flagged as measuring the same thing. Keeping both would double-count one idea.'],
  [/maximum candidate configurations|maximum acquisition pool/i, 'The most setting combinations the search may try. A cap keeps the run fast and limits how much luck can creep into the best result.'],
  [/training window mode/i, 'Rolling uses a fixed-length window that moves forward; expanding keeps all earlier data. Rolling adapts faster; expanding uses more history.'],
  [/final holdout candles/i, 'Candles at the end of the data that are locked away until one final test. They give the most honest performance estimate because nothing was tuned on them.'],
  [/central scenario mass/i, 'Share of simulated outcomes counted as the "central" range, for example 0.9 for the middle 90%. Outcomes outside it are the tails you should plan for.'],
  [/retrain parameter search/i, 'Re-run the settings search on each new training window before its test. This mimics re-tuning in real life, where you only know the past.'],
  [/require a tested stable parameter/i, 'Only accept settings whose neighbouring values also performed well. This guards against a single lucky setting that will not hold up.'],
  [/predeclare conditional mean/i, 'Lock the statistical test design before seeing results. Deciding the test afterwards makes it easy to fool yourself.'],
  [/re-execute every declared regime/i, 'Re-run the strategy separately in each regime instead of reusing one run. This shows how it really behaves when started in each condition.'],
  [/enforce a portfolio risk budget/i, 'Apply portfolio-wide limits (loss, exposure, concentration) to every order inside the simulation. Orders that would breach a limit are rejected.'],
  [/leg execution/i, 'How the two legs of a pair are filled: together or one after the other. Filling one leg without the other leaves you exposed to price moves.'],
  [/tick-level window/i, 'Hours of individual trades loaded to check the candle data. More hours give a stronger check but take longer to download.'],
  [/maximum quote age/i, 'Prices older than this are treated as stale and not used. Trading on stale prices gives fills that would not happen in reality.'],
  [/auto-tick|auto scan/i, 'Repeat automatically while this page stays open. Close the page or switch it off to stop.'],
  [/failure scenarios/i, 'Market conditions where this strategy idea is expected to lose. Know them before trading so a losing streak does not surprise you.'],
  // Fields
  [/embargo/i, 'Candles skipped between the training and test periods. Without this gap, signals near the boundary can leak future information into the test and make results look better than they are.'],
  [/^seed|random seed|inference seed/i, 'A number that fixes the random choices. The same seed always reproduces the same result, so anyone can verify the run.'],
  [/block length|circular block/i, 'Returns are reshuffled in blocks of this many bars instead of one at a time. Blocks keep winning and losing streaks together, which gives more realistic drawdowns.'],
  [/bootstrap replicates|simulated paths/i, 'How many random reshuffles to run. More paths give a smoother, more reliable range of outcomes but take longer.'],
  [/hac lags/i, 'Corrects the statistics when returns are related to the previous ones. Without it, results look more certain than they are.'],
  [/^alpha/i, 'The false-positive rate you accept. 0.05 means a 5% chance of calling a strategy good when it has no real edge.'],
  [/independent trials/i, 'How many truly different ideas you have tested. More trials mean a higher bar for calling the best one genuine.'],
  [/folds|later test bars|following test candles/i, 'How the data is cut into training and test periods. Each fold picks settings on its training part and is judged only on the period after it.'],
  [/training objective|training selection objective|decision metric|ranking score/i, 'The measure used to pick the best settings, for example net return or return per unit of drawdown. Choose what you actually care about, since the optimizer will maximize exactly this.'],
  [/minimum (training|worst|score)|minimum distinct|neighborhood score/i, 'A quality gate. Settings scoring below this, or with unstable neighbours, are not eligible, which protects you from picking a lucky outlier.'],
  [/robust z clip|normalization/i, 'How factor values are put on a common scale. Clipping limits extreme values so one outlier cannot dominate the score.'],
  [/formation fraction|estimation fraction/i, 'Share of the data used to choose pairs or weights. The rest is used to judge them, so selection and evaluation never overlap.'],
  [/entry \|z\||exit \|z\||stop \|z\|/i, 'How far the spread must be from its average, in standard deviations, to enter, exit or stop out. Wider entry levels mean fewer but stronger signals.'],
  [/maintenance margin|maintenance amount/i, 'The minimum margin the exchange requires. If your margin falls below it, the position is liquidated.'],
  [/margin mode/i, 'Isolated risks only this position\'s margin. Cross uses your whole wallet as backup, which delays liquidation but can lose everything.'],
  [/leverage/i, 'Position size as a multiple of your margin. 5x means a 1% price move changes your margin by 5%, in either direction.'],
  [/risk per trade/i, 'The share of equity you lose if the stop is hit. Position size is worked out from this and the stop distance, so every trade risks the same amount.'],
  [/prior data exposure/i, 'Declare whether you have already looked at this data. Results on data you have seen are less trustworthy, and the label makes that visible.'],
  [/participation/i, 'The most your order may be as a share of the candle\'s volume. Larger orders would move the price, so they are reduced or skipped.'],
  [/horizon/i, 'How many bars after the signal the outcome is measured. Short horizons test quick moves; long ones test lasting trends.'],
];

// Inputs whose value is a distance in price, given in % or bps.
const PRICE_DISTANCE = /(stop|target|slippage|spread|gap|move|gain|exit below|distance|buffer|trail)/i;
const NOT_PRICE = /(exit below|minimum gain|min absolute move|drawdown|risk per trade|participation|natr|liquidation distance|equity|capital|funding|hurdle|risk-free|fraction|cost \(bps\)|round-trip)/i;

const IN_LAB = location.pathname.startsWith('/lab');
// Filler that adds nothing over the label itself: never worth a "?".
const GENERIC = new Set(['Money or units used for this simulation.', 'Display preference.', 'Free text or settings saved with this record for later reference.',
  'Details and evidence for this study, calculated only from data available at the time.', 'Saved research run. Choose one to view or reuse it.',
  'The saved strategy and its version.', 'Which instruments to study or trade.', 'Date and time range. Times are in UTC unless stated.',
  'Calculation method used.', 'Page through the list.', 'Reload this section with the latest saved or live data.', 'Save what you entered.',
  'Open the selected saved item.', 'Type to filter the list.', 'Move to the previous or next item.', 'Remove this item.', 'Click to expand these settings.',
  'Details for this symbol and session.', 'Change the chart to show this period of history.', 'Show results for crypto markets.',
  'Show results for Indian stocks listed on NSE.', 'Show results for US stocks.', 'Open the price chart for this symbol.', 'Latest traded price / latest completed candle close.',
  'Percentage price change over this period.', 'Which comparison or measure is shown.', 'Turn this rule section on or off.', 'Candle size used, for example 5m or 1h.',
  'Pick the paper sessions to combine into one portfolio.', 'Time zone used to show all times on the platform.', 'Add your note to the trade journal.',
  "Today's top movers and the time the data was taken.", 'Download this as a JSON file you can keep or import later.', 'Your record of trades, decisions and notes.']);
// Plain labels anyone understands.
const OBVIOUS = /^(symbol|search|name|note|tags|reason|theme|timezone|from|to|quantity|interval|market|product|side|direction|portfolio|portfolio name|study name|model name|configuration name|strategy|version|equity|chart style|density|session date|display timeframe|bar interval|chart symbol)\b/i;

function lookup(list, t) { for (const [re, d] of list) if (re.test(t)) return d; return null; }
function explain(text, el, kind) {
  if (el?.dataset.help) return el.dataset.help;
  const t = text.replace(/\s+/g, ' ').trim();
  if (!t || t.length > 160) return null;
  if (kind === 'label' && (OBVIOUS.test(t) || /\(json|json\)|\bid$|\bv\d+ ·|^(candidate|registered|completed|immutable|paper session|compare with|filter by tag|import)/i.test(t))) return null;
  const d = IN_LAB ? lookup(LAB, t) : lookup(H, t);
  return d && !GENERIC.has(d) ? d : null;
}

let tip;
function showTip(icon) {
  tip ??= Object.assign(document.createElement('div'), { className: 'help-tip', role: 'tooltip', id: 'help-tip' });
  if (!tip.isConnected) document.body.append(tip);
  tip.textContent = icon.dataset.tip;
  tip.hidden = false;
  const r = icon.getBoundingClientRect();
  const w = Math.min(340, innerWidth - 16);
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
  box.innerHTML = `<span class="help-eq">=</span><input type="number" step="any" min="0" class="help-pts" aria-label="Same value in points"><span>pts at price</span><input type="number" step="any" min="0" class="help-ref" aria-label="Reference price for points">`;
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
    if (el.dataset.helped || el.closest('.help-twin, [data-no-help], nav, aside, header')) return;  // navigation and top bars stay clean
    el.dataset.helped = '1';
    if (/displayed columns/i.test(el.closest('details')?.querySelector('summary')?.textContent || '')) return;  // column pickers: table headers already explain
    const tag = el.tagName;
    if (tag === 'BUTTON') {  // Buttons say what they do; non-obvious ones get a hover tooltip, never a "?".
      const d = explain(el.textContent, el, 'button');
      if (d && !el.title) el.title = d;
      return;
    }
    const label = tag === 'LABEL';
    // Headings: only top-level sections, plus Lab sub-sections that have a real explanation.
    if (!label && !/H1|H2/.test(tag) && !(IN_LAB && lookup(LAB, el.textContent.trim()))) return;
    const text = label ? ownText(el) : el.textContent;
    const d = explain(text, el, label ? 'label' : 'heading');
    if (!d) return;
    const q = icon(d);
    if (label) {
      const first = [...el.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
      const line = Object.assign(document.createElement('span'), { className: 'help-label' });
      if (first) { first.replaceWith(line); line.append(first.textContent.trimEnd(), q); } else { el.prepend(line); line.append(q); }
    }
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
.help-label{display:inline-flex;align-items:center;gap:2px}
.help-label .help-q{margin-left:4px}
.help-twin{display:flex;align-items:center;gap:6px;margin-top:4px;font-size:12px;opacity:.85;white-space:nowrap}
.help-twin input{width:72px!important;min-width:0;padding:2px 6px!important;height:26px!important;font-size:12px!important}
.help-twin .help-q{margin:0}`;
document.head.append(css);

const start = () => {
  scan(document);
  new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1) scan(n.parentElement || n); })
    .observe(document.body, { childList: true, subtree: true });
};
document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', start) : start();
document.addEventListener('keydown', e => { if (e.key === 'Escape') hideTip(); });
document.addEventListener('click', e => { if (!e.target.closest?.('.help-q')) hideTip(); });
