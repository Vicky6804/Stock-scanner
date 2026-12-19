# Conditional mean evidence workflow

The optimizer accepts an optional `inference_protocol` before executing child trials. The saved plan fixes `alpha`, `annual_cash_return_pct`, `hac_lags`, `block_bars`, `replicates` and `seed`. It embeds the current synthetic validation certificate and its hash, the numerical engine and Python/NumPy/PCG64 environment. Omitting this option preserves legacy optimizer and parameter walk-forward request identities. Every chronological training fold inherits the parent procedure and retains its own execution window.

In `/lab#optimizer`, enable **Predeclare conditional mean inference before trial results** and inspect the settings before submitting the search. In `/lab#mean-evidence`, select the study, inspect the source's accepted protocol and calculate evidence. A source created without this protocol cannot acquire one retroactively. The evidence view has no editable statistical settings.

## API contract

Under `/api/quant/validation/studies/{study_id}`:

- `POST /mean-evidence`: JSON contains only `request_id` and `source_optimizer_id`. The endpoint accepts only completed source optimizers with a verifiable pre-outcome protocol. It reconciles candidate ownership, source equity and independent performance reports against immutable training results.
- `GET /mean-evidence/{request_id}`: returns the accepted source snapshot, all attempt slots, embedded protocol, historical exposure cutoff, terminal status and complete numerical arrays. Public study summaries omit large arrays.
- `POST /mean-evidence/{request_id}/replay`: reconstructs the original source and exposure cutoff, verifies the protocol/environment, and compares the complete recalculated diagnostic. It performs no provider calls, strategy executions, new strategy versions or orders. It does not verify prospective market assumptions.

Identical retries return accepted work, including running and failed states. An ID with a different source conflicts with HTTP 409. New diagnostics are prohibited after final selection locks, while accepted evidence remains readable and replayable. Study research operations share busy-state checks and two global execution slots. A study allows ten evidence jobs; failures retain their slots. Work must fit the predeclared observation-lag budget.

## Interpretation and limitations

The procedure is the independently verified [ARCH-recipe studentized bootstrap](STRATEGY_LAB_STUDENTIZED_MEAN.md), using native net equity returns and the compounded annual cash hurdle. It reports candidate mean intervals, standard errors, centered null-tail estimates and Holm decisions over the recorded family. Short or degenerate sources, incomplete families, adaptive Bayesian proposals, insufficient sampling resolution and failed resamples remain explicitly unavailable. Failed, invalid and duplicate configuration attempts are never silently removed to make a family appear complete.

This covers one recorded optimizer family. Other local trials and search metadata through acceptance remain listed, but external research and unseen hypotheses are unknown. A fixed search within a previously inspected dataset is not a prospective experiment. Forward fold outcomes cannot be pooled into this training-family hypothesis by this endpoint. The whole-study census separately includes the existence and status of these evidence jobs.

`production_eligible` remains false. The limited synthetic certificate is not proof that a market series follows a tested generator, that confidence coverage is exact for arbitrary parameters, or that a strategy has a particular probability of future profitability. The original failed Normal/percentile calibration remains documented and preserved.

The dashboard shows all candidate decisions and attempts, resamples in pages of 25, full JSON export, stored-data diagnostic replay and saved-job reload. Undefined values remain unavailable. Study/source/input changes invalidate displayed results; generation checks prevent late responses from restoring an older selection. Aborting a browser request does not mean accepted server work has stopped: reload accepted work using the original request ID.

## Verification

`tests/test_quant_inference_protocol.py` covers immutable policy/certificate/environment identity, legacy hashes, work limits, event ordering, chronological fold inheritance, conflicting retries and provider-free optimizer replay.

`tests/test_quant_mean_evidence_api.py` covers source authorization, no retroactive/overridden settings, historical replay after later exposure and selection lock, concurrent operations, terminal failures, attempt retention, global/study budgets, source/result/environment tampering and synthetic positive inference. Its positive path executes three actual saved strategies on 480 synthetic daily returns through the financial ledger and independent performance reconciliation, retains all 999 resamples per candidate, persists the result and verifies exact replay. Synthetic fixture prices are not market evidence.

`tests/e2e/verify_mean_evidence.py` exercises a real frozen BTC/ETH family, including predeclaring the protocol in the optimizer UI. That short market source correctly produces unavailable inference. Available-result UI checks use a separately labeled synthetic numerical-core fixture. Its route interception is UI verification, not end-to-end market calibration.
