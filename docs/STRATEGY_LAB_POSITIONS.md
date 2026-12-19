# Strategy position lifecycle and sizing foundation

`position_lifecycle.py` connects immutable strategy settings to actual ledger fill receipts. `position_sizing.py` computes bounded decimal entry plans. These remain internal components; a complete backtest runner must still wire them to rule evaluation, broker phases, independent risk and experiment persistence. They are not a dashboard backtester, derivatives account or multi-strategy attributed portfolio yet.

## Ownership and accounting

One lifecycle belongs to one saved strategy hash in one unlevered spot run. Each open symbol has a campaign with trigger tranches created from individual entry fills. Tranches preserve their entry time/phase and their own stop/target levels so an intrabar addition cannot earn a profit from an earlier high. They are **not tax-cost lots**. Financial remaining cost and realized PnL follow the portfolio ledger's average-cost convention; the campaign reconciles to those receipts. Mixing another strategy's inventory causes a quantity/cost mismatch instead of silently claiming ownership.

Entry fill price, rather than the signal close, establishes the initial percentage stop and target. Long stops round down to a tick; targets round up. A zero/non-executable stop is rejected. Each partial fill becomes a distinct trigger tranche; all partial fills from one order count as one entry order, not multiple pyramiding additions or daily trades. A distinct later entry order in an open campaign consumes one configured addition slot. A pending addition retains its campaign identity and cannot reopen a campaign that closed before it filled.

Entry/exit intents have IDs and explicit remaining quantities. Exit intents reserve trigger-tranche quantities separately from the ledger's actual base reservations. Concurrent exit intents cannot overallocate a tranche. Actual exit fills decrement the registered tranche allocations in entry-time/ID order while reconciling the ledger's average-cost realized result. Closing a campaign records all receipts, aggregate net realized PnL/fees and exposure duration; no entry/exit fee is subtracted twice.

Exact duplicate receipts, intents, terminal events and completed bars are idempotent. Conflicting receipts or revised completed candles fail. Position clocks cannot run backward. A next-bar entry cannot age or use a high inside its preceding candle. Reconciliation independently compares tranche quantities, campaign quantities/cost, realized PnL and fees against the portfolio ledger, with the same 1e−24 quote rounding tolerance used for fractional average cost.

## Timing and lifecycle decisions

The event runner must check `entry_fill_permission` **before** committing each financial entry fill, then immediately apply its receipt. That check includes the actual daily first-filled-entry-order count, strategy position count, pyramiding, cooldown, re-entry and unfinished exits. Multiple planned entries must not all be pre-approved and then committed without updating counts between fills. A mismatch discovered after a financial commit must fail the run for reconciliation; it is not permission to erase valid ledger evidence.

First-filled entry orders, including additions, count toward the UTC-day trade limit. Partial continuation of an already-counted order does not count again on later bars/days. Proposed new entries also account for pending unfilled slots, but fill-time checks remain necessary for overnight limits. The full independent portfolio risk engine remains additional work.

Exit reasons latch per affected tranche. A partial/cancelled stop or rule exit does not silently abandon the remaining risk: after its base reservation is released, the remainder stays eligible for another exit attempt. While an exit is unfinished, new exposure is blocked. The runner must release intent state when the broker confirms cancellation/rejection/expiry. A leftover buy remainder from a fully closed campaign cannot accidentally re-enter it.

At a completed candle, time exits and true exit/invalidation rules take precedence over a new entry. Unknown entry truth cannot enter; unknown exit truth blocks exposure increases rather than pretending risk data is valid. A pending entry prevents duplicate submissions. Re-entry can be disabled for the remainder of the run after a symbol's first filled campaign.

Holding-bar limits count completed exposure bars, including an intrabar entry's first bar. A signal at that close queues an exit for an eligible subsequent event; it is not a same-close fill. Cooldown requires complete post-exit bars: an opening exit can count that full bar, while a final-millisecond intrabar exit must wait for subsequent full bars. Zero cooldown still does not create intrabar rule decisions.

Bracket candidates must be resolved before `complete_bar` applies next-bar trailing updates. The lifecycle refuses to recompute an already completed candle using a newly raised trail. Trailing stops only rise. An intrabar entry cannot use that candle's pre-entry high for a target or trail, so its initial trail update is deferred until the next full bar. Missing bars are not compressed into contiguous holding history.

## Decimal sizing

Inputs include equity, unreserved cash, remaining gross headroom, a finite buy cap, stop, current mark, exchange filters and explicit execution costs. The caller must derive gross headroom from actual held/pending exposure; it cannot pass total equity as a substitute. The function also bounds it by the strategy's maximum gross fraction. Ledger admission/fill checks remain authoritative.

- Fixed quote: requested notional is the configured quote amount.
- Equity percent: equity times configured percentage.
- Risk percent: equity risk budget divided by modeled per-base loss, then converted to notional.
- Volatility target: equity times target annualized volatility divided by a positive causal annualized volatility measurement. Missing/zero volatility cannot silently fall back to fixed size.

Modeled per-base loss is `entry_cap*(1+entry_fee) − adverse_stop_fill*(1−exit_fee)`. The stop reference applies declared spread/slippage and adverse sell-tick rounding. This accounts for both fees but does not guarantee losses are bounded during a gap. Sizing/execution slippage assumptions must agree.

Final notional is capped by configured maximum quote, cash including entry fee and gross headroom including this order's modeled fee/cap-versus-mark loss. Quantity is floored at the exchange step; unsupported range or inadequate minimum quantity/notional rejects the plan. Internal high-precision ratios are rounded only at that boundary rather than incorrectly treated as external 18-decimal inputs. Pending costs, mark changes, actual fill prices and full risk limits must still be rechecked.

Worked checks include 1% risk of 10,000 with a 100 entry/98 stop giving 50 base units with zero fees; at 10 bps each side it gives 45.49 units and modeled risk 99.98702. A 1,000 cash cap with fees sizes to 9.99 at price 100, reserving 999.999. A fine-step 50%-gross example leaves post-fee headroom and passes the actual portfolio ledger rather than an implementation-mirroring assertion.

The optional broker/lifecycle connection now checks admission before each financial fill, applies receipts immediately, synchronizes terminal states, automatically resolves protective exits and completes bars after protection. Fourteen integration cases cover actual rule/sizing-to-next-open execution, daily counts between fills, partial IOC cleanup, owned exits, callback failure, independent stop/gap PnL, unavailable capacity, latched residual retries and closed-campaign remainder cancellation. These components submit simulated ledger orders only.

The [saved-rule historical runner](STRATEGY_LAB_BACKTESTS.md) now connects this lifecycle and sizing to shared capital, protective execution, daily-loss/drawdown circuits, immutable experiments and a dashboard. Multi-version lot ownership, correlated exposure, full risk controls, actual historical liquidity and margin/funding/liquidation remain incomplete.
