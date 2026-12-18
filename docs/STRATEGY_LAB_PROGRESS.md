# Strategy Lab implementation evidence

The full [master specification](STRATEGY_LAB_SPEC.md) remains active. Architecture, model/API contracts, methods, limitations, priorities and module acceptance criteria are in [the architecture document](STRATEGY_LAB_ARCHITECTURE.md). This record distinguishes usable increments from the still-unfinished full platform.

## Foundation increment

Implemented in `app/quant` and the independent `/lab` workspace:

- Product-separated Binance Spot and USD-M perpetual data keys, public GET adapters and exchange clock validation.
- All twelve requested native timeframes, bounded incremental collection, persistent decimal OHLC/base/quote/taker volumes and trade counts.
- Missing bars withheld, invalid bars rejected, duplicate detection and conflicting-duplicate quarantine; completed-source changes retain before/after revision evidence.
- Deterministic dataset hashes and exact JSON exports; temporal and source provenance in the interface.
- Shared causal EMA/RSI/ATR/MACD/ROC, Wilder ADX/DMI, Bollinger/Z-score and realized-volatility features. Gaps reset warm-up; truncated UTC sessions cannot claim full-session VWAP.
- Current depth, spread and notional level-walk costs, with insufficient returned depth explicitly unfilled. Mark/index price, current funding and open interest are perpetual-only. Fees and historical liquidations are unavailable rather than guessed.
- Optional public candle WebSocket, server-side REST reconciliation, ordered client sequence, gap/out-of-order detection, reconnect/backoff and client-disconnect cleanup.
- Monitoring of actual REST observations, host cooldowns, persisted coverage and disabled live execution.
- Current-universe scanner with at most 20 instruments/three feature timeframes, bounded asynchronous durable jobs, saved configurations, nested three-valued AND/OR/NOT, editable columns, numerical sorting and in-app new-match alerts. Instrument/data/liquidity/cost gates override research conditions. A historical universe is not inferred from today's catalog.

Observed verification:

- `python -m unittest discover -s tests -q`: **121 tests passed** after scanner implementation (includes legacy tests and new data/feature/stream/scanner cases).
- Direct real API checks: Spot and perpetual each returned 60 completed 1h candles, zero missing bars in those windows and different dataset hashes; both books available, derivatives present only for perpetuals.
- Real three-asset spot scan of BTCUSDT/ETHUSDT/SOLUSDT completed with all three passing the explicit existence filter and mandatory liquidity gates. The observed active-USDT catalog contained 542 instruments at that observation; this is not a permanent universe-size claim.
- Browser checks observed exact export, separate product switching without retained old metrics, candle keyboard inspection, liquidity/monitoring views, 320px page-width containment and successful public stream connection after reconciliation.
- Deterministic stream lifecycle tests observed reconciliation-before-candle, interrupted-source recovery states and gap withholding; these tests do not establish a production uptime guarantee.

## Still required

Phase 1 still needs the scoped market breadth/correlation overview and remaining scanner research measures. Later phases still require the complete lab indicator/event-study library, persistent regime engine, factor research, versioned nested strategy builder and templates, shared portfolio backtest/paper execution, optimizer and chronological validation, independent portfolio risk/capital ledger, journal and performance analytics, advanced order flow/derivatives/pairs simulation and optional controlled execution/monitoring gates.

The existing Momentum Desk UI redesign is retained in the worktree. No deployment, automatic live trading or claim of profitability has been performed. Do not mark the master objective complete from this foundation increment.
