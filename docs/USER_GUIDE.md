# Momentum Desk user guide

This guide explains the dashboard as implemented in this repository. All worked prices, capital amounts and strategy settings below are illustrative inputs. The dashboard loads market observations from its providers and labels their source and time.

## Contents

1. [Start the dashboard](#1-start-the-dashboard)
2. [Navigate the workspace](#2-navigate-the-workspace)
3. [Read market movers and the five pillars](#3-read-market-movers-and-the-five-pillars)
4. [Use the interactive chart](#4-use-the-interactive-chart)
5. [Understand symbol research](#5-understand-symbol-research)
6. [Calculate position size](#6-calculate-position-size)
7. [Configure and test a strategy](#7-configure-and-test-a-strategy)
8. [Run a forward paper session](#8-run-a-forward-paper-session)
9. [Use the daily archive](#9-use-the-daily-archive)
10. [Understand storage and refresh](#10-understand-storage-and-refresh)
11. [Troubleshoot common problems](#11-troubleshoot-common-problems)
12. [API and implementation reference](#12-api-and-implementation-reference)

## 1. Start the dashboard

In PowerShell, open the repository folder and run the following commands on first setup.

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
~~~

Open <http://127.0.0.1:8001>. On subsequent starts, activate the environment and run the last command. If a server is already using this port, open that instance or stop it before starting another.

The first scan can take time while the app contacts its providers. Charts, session research, regular movers and 60-day gainers load independently.

The README uses port 8000 in its basic example. Either port works when the server command and browser URL match.

## 2. Navigate the workspace

The bar at the top links the three workspaces: **Markets** (this page), **NSE** and **Strategy Lab**. The row below it opens the five Markets views and stays visible while you scroll. The round button at the top right switches between dark and light colours; the choice applies to every page.

Browser Back/Forward and direct links such as `#research`, `#risk` and `#history` restore the matching view. On small screens, benchmark cards and wide tables scroll sideways inside their own panels.

| View | Main purpose | Typical action |
| --- | --- | --- |
| Overview | Review benchmarks, charts, movers and the momentum shortlist | Choose a market, then select a symbol |
| Symbol research | Inspect session levels, activity, company information and headlines | Check source times and expand methods |
| Position sizing | Model quantity, stop loss and target return | Enter your own prices and loss budget |
| Strategy lab | Evaluate rules, simulate history and manage paper sessions | Review settings before evaluating |
| Daily archive | Revisit collected daily scans | Select a saved day |

**Crypto**, **India / NSE**, and **United States** select the market. Symbols selected from results tables update the chart and associated research. You can also search from the chart: select the symbol name at its top left, or click the chart and start typing.

| Market | Example input | Provider symbol |
| --- | --- | --- |
| Crypto | BTC or BTC/USDT | BTCUSDT |
| NSE | RELIANCE | RELIANCE.NS |
| US | AAPL | AAPL |

Choose **Save current symbol** to add it to the watchlist. Selecting a saved symbol reopens its market and chart. Watchlists belong to the current browser, so clearing browser storage removes them.

![Desktop overview](screenshots/dashboard-desktop.png)

![Position sizing workspace](screenshots/workspace-position-sizing.png)

The desktop Research view places the chart beside the session snapshot, with company research below. On smaller screens these sections stack vertically.

![Symbol research workspace](screenshots/workspace-research.png)

The screenshot is a captured example. Its displayed quotes and timestamps reflect when it was taken.

## 3. Read market movers and the five pillars

### Session movers

Use the selector above the session table to choose **Gainers**, **Losers**, or **Most active**.

| Market | Gainer/loser change | Most-active ranking |
| --- | --- | --- |
| Crypto | Rolling 24-hour percentage change | USDT quote volume |
| NSE and US | Regular-session percentage change versus prior close | Shares traded |

Crypto movers use Binance USDT pairs with at least 1 million USDT in rolling quote volume and exclude the app's known stablecoin list. Stock movers use Yahoo's exchange coverage. Closed markets can continue to show the last regular session.

The symbol search and price/move filters narrow the rows returned to the dashboard. A filter can therefore produce an empty table even when other qualifying securities exist outside the returned rows.

### The momentum shortlist

This shows up to five ranked candidates. Fewer rows means fewer candidates survived filtering or enough usable data was available.

| Market | Initial price filter | Minimum volume | Minimum positive change |
| --- | --- | --- | --- |
| Crypto | 0.05–20 USDT | 5 million USDT quote volume | 3% |
| NSE | INR 20–500 | 300,000 shares | Greater than 0.5% |
| US | USD 1–20 | 500,000 shares | 2% |

Stock candidates come from curated watchlists. Crypto ranking checks up to 25 prefiltered candidates for historical relative volume.

The five scoring pillars describe the app's momentum heuristic.

| Pillar | What it measures | Example interpretation |
| --- | --- | --- |
| Relative volume, or RVOL | Current volume relative to the previous 14 completed daily sessions | 2× means twice the baseline |
| Percentage momentum | Price change over the market's comparison window | A positive percentage describes observed appreciation |
| Liquidity | Quote volume or estimated stock turnover | Larger turnover raises the liquidity contribution |
| Price range | Whether the candidate lies within the market's preferred lower-price range | Candidates in the sweet spot receive a larger contribution |
| High hold | Close position within the high–low range | A higher value places price nearer the range high |

For example, a price of 105, low of 95 and high of 110 produces a high hold of approximately 66.7%.

~~~text
High hold = (105 − 95) ÷ (110 − 95) × 100 = 66.7%
~~~

The high-hold calculation describes the current range position. It does not measure how long price stayed there.

The score combines these inputs and is capped at 100. Its supply-bonus component currently receives no bonus from the scanner calls. Float and news appear separately in research where available. A score of 80 expresses a ranking under this heuristic, rather than an 80% win probability.

### NSE session gainers validation

The NSE Session gainers board uses NSE's public quote and index endpoints, rather than Yahoo screener percentages. Coverage is **NIFTY 500 constituents**, not every NSE listing. Each result must have exchange metadata identifying a listed, active, main-board equity in EQ series and the normal market. Other series (including BL, RE, SM/ST, BE and BZ), SME, suspended, non-equity and unverified instruments are withheld.

Defaults: minimum LTP ₹20, minimum gain 3%, minimum reported session turnover ₹10 crore, and minimum same-time RVOL 2× **when available**. Expand the NSE controls and press Apply to change filters, sort any listed numerical field, reverse sorting, exclude circuit locks, or require available RVOL. Filters run before final ranking. The board uses the dashboard's refresh interval and avoids duplicate symbols. A 15-second server snapshot cache and a one-minute RVOL cache limit repeated public-provider requests.

Session gain is `(LTP / reference − 1) × 100`. The reference is NSE's positive adjusted reference, or its session base price, validated against NSE's reported percentage. The previous official close is displayed separately; an asterisk marks an adjusted comparison. Split, bonus, rights and other adjustments are not guessed from free-text announcements. If the reference cannot reconcile with the reported change, the stock is withheld. For example, after a 1:1 bonus, a previous close of ₹100, adjusted reference of ₹50 and LTP of ₹52.50 gives **+5%**, rather than −47.5%. Listing-session IPOs encountered in coverage are identified separately and never ranked using issue-price returns.

Turnover is exchange-reported rupees divided by 10,000,000, rather than LTP multiplied by shares. ₹208,000,000 equals ₹20.8 crore. Shares and turnover must be positive and consistent with the exchange's session range. Spread is `(ask − bid) / midpoint × 100`, when valid two-sided prices exist.

NSE's holiday calendar, Capital Market status and current snapshot identify the session, including exceptional open sessions reported by the exchange. During an open session, quotes more than three minutes old are withheld. Earlier-session, future-dated and invalid timestamps are rejected. Closed-session quotes must belong to the latest eligible session and be within one hour of the exchange snapshot; results are labelled as the last completed session. These are quote-update timestamps: the public feed does not reliably expose a separate last-trade timestamp or a latency guarantee.

At least two prior sessions with matching, complete five-minute bars are required for RVOL. The numerator and denominator both use Yahoo's bar volumes through the same elapsed time; the current unfinished bar is omitted. Full-day average volume is never substituted. A missing or delayed history response displays **Unavailable**; it passes the filter only while Require available RVOL is off. Missing history is common on this free feed.

Circuit status uses NSE's reported absolute price band. An upper lock requires LTP at the upper band, a positive buy queue at that exact band and zero aggregate sell quantity; lower locks use the reverse conditions. A stock gaining 20% is not automatically locked. NSE's explicit “No Band” flag is shown as no fixed circuit band, even if an operating range is supplied; see [NSE's operating-range guidance](https://www.nseindia.in/static/trade/price-band-operating-range-flex-faqs). Missing depth cannot prove a lock, and an order-book snapshot can change immediately. Large moves of 20% or more must additionally reconcile with the separate index snapshot's price and percentage; unconfirmed moves are withheld with a reason.

NSE's unauthenticated website endpoints can block, throttle, change schema or return incomplete coverage. Metadata, holiday and reference failures produce an unavailable/withheld state, without substituting Yahoo quotes. Rejection counts are shown on the board. The read-only API is `/api/nse/session-gainers`; turnover inputs and outputs use ₹ crore. Losers, most active, historical archives, the five-pillar shortlist and other markets retain their existing methodologies.

### Distinguish volume comparisons

Several volume metrics appear in different parts of the app.

| Metric | Baseline |
| --- | --- |
| Shortlist stock RVOL | Previous 14 full daily sessions |
| Shortlist crypto RVOL | Previous 14 completed UTC daily candles, compared with rolling 24-hour quote volume |
| Session volume versus average full day | Previous 20 completed daily sessions |
| Same-time stock relative volume | Matching elapsed completed five-minute bars in at least two recent sessions |
| Strategy bar-volume ratio | Preceding bars at the selected candle interval |

If the first 60 completed minutes traded 200,000 shares and the matched prior-session average was 100,000, same-time relative volume is 2×. It can differ substantially from the full-day comparison.

Turnover units also differ. Session mover turnover is in millions of the market's quote currency. Momentum scan turnover uses INR crores for NSE and millions for US/crypto.

### The 60-day board

This ranks positive returns using a common completed session for each market.

~~~text
60-day return = (ending close ÷ baseline close − 1) × 100
~~~

A baseline close of 200 and ending close of 260 give a 30% return. The baseline is the last usable trading close on or before the date 60 calendar days earlier.

Read the board's **From close**, **To close**, dates, and coverage line. The universe includes up to 80 liquid Binance pairs, and up to 50 screened liquid stock names per stock market plus the watchlists. Symbols with inadequate comparable history are excluded. Selecting a row opens its exact comparison dates in the chart.

## 4. Use the interactive chart

The same chart is used on Markets, NSE and Strategy Lab.

| To | Do this |
| --- | --- |
| Change symbol | Select its name at the top left, or type the first letters |
| Change timeframe | Use the buttons, the arrow beside them, or type a number (`15`, `1h`, `30s`) and press Enter |
| Change candle style | Candles, hollow candles, bars, Heikin Ashi, line, area or baseline, from the icon beside the timeframes |
| Add an indicator | **Indicators**, or press `/`. Star the ones you use often |
| Change or remove an indicator | Point at its name on the chart: hide, settings, remove. Double-click opens its settings |
| Draw | Pick a tool on the left. Click a drawing to move it, recolour it or press Delete. Ctrl+Z undoes |
| See the % change between two points | **% Change** (or Alt+C), then click two points. The percent and points stay on the chart until you delete them |
| Measure a move | Hold Shift and click, then click the second point |
| Plan a trade | **Long position** or **Short position** shows entry, stop, target and risk/reward. Drag the dots |
| Zoom and move | Scroll to zoom, drag to move, drag the price scale to stretch it, Alt+R to reset |
| Go to a date | Alt+G, or the calendar icon at the bottom |
| Practise on old candles | **Replay**, then click a candle to start from. Play, or step one candle at a time |
| Change colours, scales and labels | The gear icon |
| Save a picture or use the full screen | The icons at the top right |

With the keyboard, the arrow keys move the chart, plus and minus zoom, and Shift with the arrow keys reads one candle at a time.

Drawings are kept per symbol, and indicators and settings per page, in this browser. Clearing browser storage removes them.

The buttons at the bottom left pick a date range together with a suitable timeframe. History depends on the free sources: 1-minute candles cover about a week for stocks and one day for crypto on Markets, 5- and 15-minute candles about two months for NSE, and daily candles several years.

**Session levels** (Markets, intraday timeframes) shows the session VWAP, the previous day's close, high and low, and the opening ranges.

Alerts, comparing two symbols on one chart, and several charts side by side are not included.

### NSE page

**Overview** shows NIFTY 50, BANK NIFTY, INDIA VIX, breadth and the market mood, then the chart with the watchlist beside it, and below them the top gainers, live setups and momentum shortlist. Select any symbol to open it on the chart. Choose a watchlist from its title, or search all NSE stocks. The other tabs open the intraday desk, stock screener, algos, strategy tester and paper trading. Choose an algo in the chart's toolbar to draw its lines, entries and exits; its trades are listed under the chart.

### Arm the trailing stop at a profit

In **Algos**, tick **Arm at profit** under **Trailing Stop** to start trailing only after a trade has moved that far in profit, for example 0.4%. The distance is the price move from your entry, before leverage and charges. Until then only the stop loss protects the trade. Arming is read from finished candles, so the trailing stop works from the candle after the one that reached the profit.

### Risk limits for several symbols

In **Algos**, **Limits apply to** decides how the capital and the daily limits work when an algo has more than one symbol:

- **Each symbol separately:** every symbol has its own full capital, trade count, and daily loss and profit limits.
- **All symbols together:** all symbols share one account. The capital, **Positions open at once**, trades per day, and daily loss and profit limits cover everything. When a daily loss or profit limit is reached, every position is closed and trading stops until the next day. An entry that does not fit in the money left is skipped, and the report counts the skipped entries. Signals at the same moment are taken in the order of the symbol list.

Daily loss and profit limits can be set in rupees or as a percentage of the capital, before leverage. They are checked when each candle closes. The momentum shortlist always uses one shared account.

### Practice a past day

Select the **Practice past day** tab on the NSE page, then choose a day, a start time and a practice balance. The scanner, session gainers, setups, index cards and charts show only what was known at the practice clock. **Play** runs the day at 1x to 30x; **+1 min**, **+5 min** and **Go to** move it by hand.

- **Algos** and **Strategy tester** stay in the tabs while you practice, and the clock keeps running when you switch. In the tester, **Test the practice day until** chooses the end of the day (the default) or your practice clock.
- A market order fills at the first price traded from the practice clock on, plus 0.02% slippage (or the slippage set on the paper admin page).
- Prices are known minute by minute. If one minute touches both your stop and your target, the stop counts. A limit or target fills only when price trades through it.
- Open positions are closed at 15:20. **My trades** shows each trade after charges.
- Going back in time starts the day again with a fresh balance. Your paper account is never touched.
- Past bid/ask prices and circuit locks are not published, so they are not shown, and the scanner's spread check is not applied. The NIFTY 500 list nearest to that day is used.
- A day opened for the first time may need to download prices. After that it opens in seconds.

## 5. Understand symbol research

### Session snapshot

| Field | Explanation |
| --- | --- |
| Last reported price | Latest supported observation, with a quote/bar time when available |
| Session change | Session price versus the previous close |
| Open gap | Opening price versus the previous close |
| Prior high, low, close | Levels from the preceding available session |
| Opening range | High and low of the first completed 5 or 15 minutes, where the required bars exist |
| ATR (14) | Smoothed average true range from daily history, expressed in price units |
| VWAP | Session volume-weighted price or the labeled bar-based estimate |

For stocks, VWAP uses typical price, calculated from high, low and close, weighted by five-minute share volume. It requires a continuous supported bar series. Binance session VWAP uses cumulative quote volume divided by base volume.

ATR measures historical movement size. For example, an ATR of USD 2 is a dollar amount. A stop-distance setting of 1.5× that ATR models a USD 3 distance.

US premarket and after-hours summaries appear separately when the provider supplies usable bars and session boundaries. Crypto sessions use UTC calendar days. Expand **Methods and data coverage** for the calculation notes.

### Company information, quotes, events and headlines

Research can include exchange, sector, market cap, shares outstanding, provider-reported float, 52-week levels, bid/ask and spread, company events and dated headlines.

Check the distinctions between quote time, bar start time, receipt time and provider-check time. A recent retrieval does not establish that every returned field is current.

Yahoo company figures can lag filings. Earnings windows may be estimates. News uses matched provider articles and links to their publisher pages. Bitcoin, Ether and Solana headlines use explicitly mapped underlying-asset feeds. Missing headlines appear as unavailable.

Binance research also shows pair status, tick size, quantity increment and minimum notional when supplied. Stock quotes can be indicative or delayed. The dashboard's official reference links let you inspect filings, economic releases, exchange holidays and US trading halts.

## 6. Calculate position size

Choose **Position sizing** after selecting the intended symbol.

### Example with zero modeled costs

Use these inputs for a simple USD long example.

| Input | Value |
| --- | --- |
| Entry | 100 |
| Stop | 98 |
| Target | 104 |
| Loss budget | 50 |
| Max position value | 10,000 |
| Fee per side | 0% |
| Slippage per side | 0% |

The calculation is as follows.

~~~text
Risk per share = 100 − 98 = 2
Quantity = floor(50 ÷ 2) = 25 shares
Position value = 25 × 100 = 2,500
Modeled loss at stop = 25 × 2 = 50
Modeled profit at target = 25 × 4 = 100
Reward/risk = 100 ÷ 50 = 2
~~~

### The same example with costs

Change fee and slippage to **0.05% per side** each. The modeled entry is 100.05, stop fill is 97.951, and target fill is 103.948.

| Result | Approximately |
| --- | --- |
| Risk per share, including fees | 2.1980005 |
| Net reward per share | 3.796001 |
| Quantity | 22 shares |
| Modeled loss | 48.36 |
| Net profit at target | 83.51 |
| Net reward/risk | 1.73 |

The gross price-distance target remains 2R, while modeled costs reduce the net ratio.

Stock quantities round down to whole shares. Supported Binance Spot longs use the reported quantity increment and can flag a minimum-notional violation. Prices, stop, target, fees, slippage and any capital cap must be supplied or reviewed by you. Stop execution can differ from the modeled price.

## 7. Configure and test a strategy

Open **Strategy lab** and expand its settings groups.

| Group | Controls |
| --- | --- |
| Data and entry rules | History, interval, trigger, direction, EMA/MACD periods, RSI, VWAP and volume filters |
| Capital, quantity and costs | Starting capital, risk %, exposure cap, increments, minimum value, fees and slippage |
| Stops, targets and exits | ATR or percentage stop, target R, minimum net ratio, break-even, trailing, time and session exits |
| Trading limits | Daily entries, daily loss %, maximum drawdown %, cooldown |

### A fully specified example to enter

This is an example configuration for learning the controls, with no assumed performance.

| Setting | Example |
| --- | --- |
| Market/symbol | United States / AAPL |
| History / interval | 5d / 15m |
| Entry trigger / direction | MACD cross / long |
| Fast / slow / signal periods | 12 / 26 / 9 |
| EMA trend filter | Enabled |
| RSI and VWAP filters | Disabled |
| Volume baseline / minimum ratio | 20 bars / 1× |
| Starting capital / risk per trade | 10,000 / 0.5% |
| Maximum exposure | 100% |
| Stop / target | 1.5× ATR(14) / 2R |
| Minimum net reward/risk | 1.5 |
| Fee / slippage per side | 5 basis points / 5 basis points |
| Daily entries / loss limit | 3 / 2% |
| Drawdown limit / cooldown | 10% / 3 bars |
| Maximum holding period | 30 bars |
| US entry window / session exit | 09:30–15:30 / 15:55, exchange local time |

One basis point is 0.01%. Thus 5 basis points in Strategy lab equals 0.05% in Position sizing.

Strategy indicators use the selected candle interval. An ATR(14) with 15-minute candles uses those intraday bars. The session research panel's daily ATR uses daily bars.

In this example, the long trigger requires MACD's histogram to cross from nonpositive to positive. Enabled filters must also pass. Different periods or enabled filters change the rules. Short RSI bands mirror the long bounds around 50.

Choose **Evaluate rules & backtest**. Review the rule checks and observed indicators, followed by the historical simulation.

| Output | How to read it |
| --- | --- |
| Rule match | Conditions passed on the indicated completed bar |
| Reference plan | Quantity and levels calculated from the last close and simulated ending equity, subject to guards and repricing |
| Net P&L and return | Modeled outcome including configured costs |
| Win rate | Percentage of closed trades with positive net P&L |
| Profit factor | Gross winning P&L divided by absolute losing P&L, unavailable when the denominator is absent |
| Maximum drawdown | Largest modeled peak-to-trough equity decline |
| Mean R | Average net trade P&L divided by each trade's initial modeled risk |
| Trade log | Signal, entry and exit times, quantities, fills, fees and exit reasons |

Zero trades is a valid result. Check warmup, trigger/filter results, costs, minimum reward/risk and risk-limit rejections before changing settings.

### Execution assumptions

Signals use completed bars, with modeled entry at the next bar's open. When a bar touches both stop and target, the model resolves the stop first. Stop gaps fill at the bar open. Trailing and break-even changes take effect on the next bar. Positions still open at the sample end receive a modeled closing fill.

Stock entry/exit clocks use the exchange timezone and your entered settings. Review early closes and missing bars. Daily candles require session exits and the VWAP rule to be disabled. Borrow, market impact, varying spreads and taxes need separate consideration.

Session exits are evaluated at bar resolution. With 15-minute candles, an exit threshold of 15:55 is applied to the candle ending at or after that time, ordinarily 16:00. Trade-log timestamps identify the associated candles. An exit inside a candle uses that candle's timestamp and a modeled fill, without a tick-level execution time.

**Save settings** stores them in the browser. **Export settings**, **Import settings**, and **Export run and trade log** allow you to retain and reproduce configurations. **Refresh analysis every minute** updates the analysis while the page is visible. A repeated historical match does not establish a current executable opportunity.

## 8. Run a forward paper session

1. Select and evaluate the intended symbol and rules.
2. Choose **Start paper session with evaluated rules**.
3. Check the saved rule name, status and last observed candle.
4. Use **Refresh paper log** to reload the session display.
5. Choose **Inspect paper ledger** to inspect trades and export its JSON.
6. Choose **Stop paper session** to stop processing and model a close at the last stored candle.

The runner checks for new completed candles every minute while the server runs. Historical candles supply warmup, and earlier entries are excluded. A prospective entry whose candle opened before the run's creation time is rejected.

For example, if a session starts at 10:01 and a candidate entry candle opened at 10:00, that earlier opening fill is excluded. A later valid signal can be processed using a future candle's observed open.

Realized equity reflects settled simulated trades. Marked equity also includes the modeled value of any open paper position.

| Status | Meaning |
| --- | --- |
| running | Waiting for or processing candles, including provider retries |
| halted | Drawdown circuit breaker stopped the run |
| needs_review | A history gap or capacity limit prevents reliable continuation |
| stopped | Processing ended, with any position modeled closed at the last stored observation |

One session runs at a time. Ledgers persist across restarts in the server's local database. After an interruption, subsequently received candles may be replayed at bar resolution. The capacity limit is 20,000 bars. Each replacement run has separate capital.

Paper fills are simulated. Real-account execution remains a separate broker integration.

## 9. Use the daily archive

Choose **Daily archive**, then select any of the rolling 30 dates through today. Each market shows reconstructed opening and completed closing rankings, followed by a separate recorded live scan if one was collected.

Archived scan data includes session gainers, top-five momentum candidates and their five pillar values, score, signals, risk flags, timestamps and provider/error status. Charts, symbol research and headlines are loaded on demand in their own views.

The retention window is today plus the preceding 29 days, using Asia/Kolkata calendar dates. For example, on 15 December 2026 the window begins on 16 November 2026.

New scans replace the earlier snapshot for the same day. If a provider fails, earlier available rows from that day are retained with stale/error status. The daily saved time and individual quote times can therefore differ.

History backfills on startup and refreshes every 30 minutes while the server runs. Opening means the first completed five-minute candle; closing means a completed regular session. Opening RVOL compares 14 preceding opening intervals, and closing RVOL compares 14 preceding full sessions. NSE opening bars and their preceding closes use Upstox; NSE closing bars use Yahoo daily data. Each phase identifies its source. Missing or zero baseline volume prevents five-pillar qualification. Dates follow each market's session timezone. Rankings cover the displayed current candidate universe rather than every historical listing. Coverage and provider failures are shown. Keep the server running for updates, including when the browser is closed.

## 10. Understand storage and refresh

| Information | Storage | Survives server restart? |
| --- | --- | --- |
| Watchlist | Current browser's local storage | Yes, in the same browser |
| Saved strategy settings | Current browser's local storage | Yes, in the same browser |
| Paper rules and ledgers | data/paper.sqlite3 | Yes |
| Daily scan archive | data/archive.sqlite3 | Yes, within retention |
| Current scan/chart caches | Server memory | Rebuilt after restart |
| Exported run/settings files | Download location chosen by your browser | Yes |

Browser auto-refresh controls how often the page requests updates. It does not turn off the server's scan scheduler or an active paper runner. Typical completed scan caching is 60 seconds, while 60-day boards cache for 30 minutes.

Current scan failures can show a last successful section for up to 15 minutes. Historical rankings have their own source, refresh state and stale policy. Always read the timestamp shown with the section.

SQLite databases are excluded from Git. Pushing code to GitHub does not back up collected records. For a simple file backup, stop the server cleanly and copy the database files.

Containers require persistent storage for these records. For example, mount a Docker volume at /app/data.

~~~bash
docker build -t momentum-desk .
docker run --rm -p 8001:8000 --mount type=volume,source=momentum-data,target=/app/data momentum-desk
~~~

## 11. Troubleshoot common problems

| Symptom | What to check |
| --- | --- |
| Browser cannot reach the page | Server process, port and browser URL |
| Loading on first open | Initial provider requests may still be running |
| Provider unavailable | Network access, provider outage, restrictions or rate limits |
| Blank shortlist | Filters or missing usable history can produce fewer than five rows |
| Empty search result | Filters operate on already returned rows |
| Intraday chart rejected | Choose a shorter history or a larger candle interval |
| No chart on a historical stock date | Check whether the exchange traded that day |
| No strategy trades | Warmup, filter checks, costs and rejection reasons |
| Paper start disabled | Evaluate the current rules first |
| Paper start conflicts | Inspect and stop the existing running session |
| No saved archive date | That day may not have been collected or may have expired |
| Float, quotes or headlines unavailable | The provider did not supply usable information |

## 12. API and implementation reference

The running application's interactive API reference is available at /docs, for example <http://127.0.0.1:8001/docs>.

| Endpoint | Purpose |
| --- | --- |
| GET /health | Web process health and snapshot availability |
| GET /api/scan | Current scan snapshot and section status |
| GET /api/session-movers | Gainers, losers or most active for a market |
| GET /api/gainers/60d | Historical ranking and coverage |
| GET /api/chart | OHLCV bars and range changes |
| GET /api/market-overview | Market benchmarks and official references |
| GET /api/trade-context | Session metrics and prior levels |
| GET /api/research | Company/pair data, quotes, events and headlines |
| POST /api/strategy/evaluate | Rule checks and historical simulation |
| GET /api/paper | Saved paper-session summaries |
| POST /api/paper/start | Create a forward paper session |
| GET /api/paper/{id} | Full paper ledger |
| POST /api/paper/{id}/stop | Stop a paper session |
| GET /api/archive | Retained daily dates |
| GET /api/archive/{day} | Saved scan for a date |

Examples of read-only data requests follow.

~~~text
/api/chart?market=us_stocks&symbol=AAPL&range=1mo&interval=1d
/api/chart?market=indian_stocks&symbol=RELIANCE&range=custom&start=2026-12-01&end=2026-12-10&interval=1d
/api/session-movers?market=crypto&mode=active
/api/archive/2026-12-15
~~~

Markets use crypto, indian_stocks or us_stocks. The archive example returns recorded scans and reconstructed history independently within the rolling 30-day window; missing history is explicitly unavailable.

Implementation details are in [README](../README.md), [scanner.py](../app/scanner.py), [strategy.py](../app/strategy.py), [paper.py](../app/paper.py), and [archive.py](../app/archive.py).
