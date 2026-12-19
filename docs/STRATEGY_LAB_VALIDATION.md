# Chronological validation and sealed final segments

`/lab#validation` provides pre-registered chronological studies over frozen market data and immutable strategy versions. It reuses the actual spot portfolio runner, causal rule features, protective execution, independent loss circuits and independently reconstructed performance reports. It is not an optimizer, a statistical significance test, a certificate of untouched public history or completion of all master validation requirements.

## Registration and data exposure

Registration fixes the product, universe, primary timeframe, available confirmation frames, market data, execution assumptions and split counts before candidate trials. Current scope is unlevered spot long. Every primary symbol must have the same complete contiguous native panel. Total primary count is:

`train_bars + validation_bars + holdout_bars + 2*embargo_bars`

Training needs at least 30 bars; tuning and final segments at least 20 each. The existing collection limits apply: at most 1,000 primary candles and 4,000 symbol-candles. Missing or differing panels reject registration. Confirmation data is collected for frames required by the registered version; later candidates cannot introduce uncollected frames or change product/universe/primary timeframe. Changed indicator parameters may have longer warm-ups; unavailable features remain unknown rather than receiving fabricated values.

The public study contains protocol, boundaries, source/collection timestamps, dataset hashes, assumptions, exposure declarations, accepted-attempt summaries and selection state. Raw sealed data is kept in a separate private study payload and is not returned by study/list/export routes. Ordinary trial requests accept only `train` or `validation`; they cannot request the holdout by changing a string. This is a research workflow boundary, not encryption or an access-control guarantee against the local workspace/database owner.

Historical crypto prices are public and may already have appeared in charts, backtests or external tools. The application therefore never certifies a historical segment as unseen. Registration records declared prior exposure and known overlapping evaluated outcomes from up to 500 matching backtests and 500 stored validation results with the same product/frame and overlapping symbols/window. This bounded audit is repeated when final evaluation is accepted, so later evaluated outcomes can be flagged. It does not audit all charts, other frames, external viewing or every older result. Known reuse makes the segment diagnostic retrospective evidence. Zero detected overlaps does not prove an untouched test. Truly prospective/unexposed data controls remain additional work.

## Causal partition execution

Partitions follow time order: training, optional untraded embargo, tuning validation, optional embargo, final holdout. No observations are randomly shuffled. Before preparing features for a partition, every timeframe is truncated to candles whose **end time is at or before the partition end**. A higher-frame candle crossing that boundary is withheld, as are future diagnostics. Prefix dataset hashes and coverage are recomputed from the retained observations. Changing later holdout candles cannot alter earlier feature observations, decisions, fills or financial state; this is tested on complete execution groups.

Earlier training/embargo candles may warm features for later segments. This uses known historical context, not future outcomes. The runner executes only primary bars inside the selected partition. Each segment starts flat with fresh configured cash and its own independent loss-circuit state. Its first rule decision follows its first completed execution candle. Open positions remain marked at segment end and do not carry into the next segment. Embargo bars are not executed. This is an independent-segment comparison, **not** a continuous walk-forward portfolio: do not chain segment returns, omit losing open positions or treat an artificial reset as an executable liquidation.

Tuning validation is a development sample. Repeated candidate use is recorded and does not become an independent final test merely because its timestamps follow training. Candidate versions are immutable saved definitions; this workflow evaluates them rather than silently fitting or rewriting their parameters.

## Accepted attempts, selection and final reveal

The registry uses append-only study, event and result tables with update/delete guards. Large results are separate from the compact event journal. SQLite `BEGIN IMMEDIATE` serializes acceptance and selection decisions across callers. One accepted trial may run per study at a time; the process-wide two-study semaphore also bounds research computation.

Each ordinary trial has a client-generated idempotency request ID, immutable strategy reference/hash and partition. Acceptance is committed before execution. Normal success or failure is committed as a terminal event, with exact evidence or an error. A matching retry returns the original running/completed/failed state and never recomputes it. Conflicting reuse of an ID fails. Failed accepted trials count toward the 100-attempt study budget and remain visible, reducing unrecorded selection opportunities. Input/contract failures and busy responses before acceptance are not completed research experiments.

Selection requires successful training and tuning trials for the **same saved strategy ID, version and content hash**. It records an explicit rationale. Selection is immutable; after it commits, new tuning attempts are prohibited. A concurrent active trial prevents locking, and a concurrent trial cannot sneak through a committed selection lock.

The dedicated final route can evaluate only that locked candidate. Its accepted start irreversibly marks the final segment exposed before computation. Concurrent/repeated reveal requests return the existing running or terminal outcome; they do not create another final experiment. A normal failed final attempt stays exposed and cannot be silently retried with another version. Inspecting final results and then making a new study over the same data is not a new untouched test; prior evaluated overlap is recorded where the bounded audit can detect it.

Research engine/backend identities are fixed at study registration. A changed engine prevents new computation under the old study; existing evidence stays readable. Study creation itself is idempotent by its stable ID and registered request, retaining the original frozen window even if a retry's relative end would now resolve differently.

## Failure and operational limits

Every result includes runner evidence, exact prefix data and performance definitions. A successful computation must pass the ledger audit, position reconciliation and independent performance accounting reconstruction. Failures are explicit and never represented as verified trades or a profitable strategy.

Computation is currently synchronous and process-local research capacity is bounded. Closing or aborting a browser request can leave accepted server work running; refresh the study rather than inventing a terminal outcome. A worker/storage interruption before terminal persistence leaves an unresolved running event. The app does not assume that a timeout or restart proves completion or automatically rerun the same final segment. Persistent worker supervision, explicit interrupted-job reconciliation and multi-worker capacity coordination remain required work. The current UI labels unresolved state honestly.

Execution filters, per-side base capacities, spread, slippage and commissions retain the same explicit research assumptions as backtests. No exchange order is submitted. Historical membership, books, shorts, derivatives, funding/margin and complete risk controls remain outside this spot execution increment.

## API

- `POST /api/quant/validation/studies`: register a frozen, sealed study with saved version, execution assumptions, split counts and prior-exposure declaration.
- `GET /api/quant/validation/studies`: latest 50 public manifests; no sealed candles.
- `GET /api/quant/validation/studies/{id}`: public manifest, accepted-attempt summaries, selected candidate and final exposure state.
- `POST /api/quant/validation/studies/{id}/trials`: evaluate an immutable candidate on training or tuning with an idempotency request ID.
- `GET /api/quant/validation/studies/{id}/trials/{request_id}`: accepted state and exact evidence if completed. Before reveal, only already permitted train/tuning prefixes are available.
- `POST /api/quant/validation/studies/{id}/selection`: lock one successfully evaluated immutable candidate and rationale.
- `POST /api/quant/validation/studies/{id}/holdout`: consume/retrieve the single final evaluation for that candidate.

## Verification and remaining master scope

Deterministic/API tests cover hidden final prices and diagnostics, causal warm-up prefixes, complete panels, embargo execution boundaries, future-holdout invariance, immutable/idempotent registration/results/events, candidate compatibility, active-trial versus selection races, engine changes, reserved IDs, accepted failure tracking, locked-candidate reveal, failed final exposure, concurrent reveal and prior outcome overlap both at registration and later reveal. Higher-frame prefix tests explicitly withhold a candle crossing a partition cutoff and verify that later revisions cannot alter the prefix hash.

The real browser workflow uses frozen Binance BTC/ETH hourly data with a 30/20/20 split, explicit current-filter/capacity assumptions, registered prior inspection, actual train/tuning/final fills and marked open positions. It verifies no later candles/features in earlier outputs, candidate lock, one-use reveal, exact exports, retained state after reload, desktop/320px layout and delayed-response guards. It is protocol/accounting QA, not a claim of independent strategy validation. Artifacts are under ignored `artifacts/strategy-validation/`.

[Saved-cohort rolling/expanding walk-forward](STRATEGY_LAB_WALK_FORWARD.md) is now implemented and tested inside the registered training segment. Remaining requirements include automated parameter generation/optimization and sensitivity, continuous portfolio handling, untouched prospective final-holdout controls, cross-symbol/regime/cost stress, bootstrap/Monte Carlo, multiple-testing controls, deflated Sharpe/PBO adequacy gates and robust worker recovery. The full master objective remains active.
