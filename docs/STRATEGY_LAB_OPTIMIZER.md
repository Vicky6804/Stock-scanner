# Audited parameter search

Open `/lab#optimizer`, load a registered study and inspect its immutable base strategy. Supply explicit JSON-pointer dimensions, a grid, seeded random or Bayesian method, a candidate budget and training selection gates. Run the search, inspect every configuration, export its complete record and replay completed executions against frozen data.

The search uses only the study's registered training segment. Tuning and final segments remain sealed. Historical data already inspected is labeled accordingly; sealing does not establish an untouched holdout. Generated strategies are saved as immutable versions before execution. Grid/random acceptance records all exact configurations; Bayesian acceptance records the space, fixed acquisition pool and policy, then commits each adaptive proposal before execution. Invalid combinations and normalized duplicates consume slots and remain visible rather than being silently replaced.

Grid search exhausts its declared Cartesian space within budget. Random search samples distinct ranks deterministically using its recorded seed. Current limits are six dimensions, fifty values per dimension and thirty-two planned candidates. Only allowed existing numeric/rule/risk/sizing/execution parameters may change; universe, product, timeframe, rule structure and execution cost assumptions stay fixed. Full strategy validation applies to each combination.

Selection uses the predeclared objective and eligibility gates shared with walk-forward research. Failed or ineligible results receive no fallback score. Marginal sensitivity and pair heatmaps describe observed training scores; missing cells remain unavailable. They do not certify a stable parameter region or correct for repeated testing.

Optional [tested local stability selection](STRATEGY_LAB_STABILITY.md) requires complete gate-eligible neighbor coverage and declared range/worst-score gates. It can return no selection despite an eligible isolated winner; temporal and out-of-sample robustness remain separate requirements.

[Per-fold parameter optimization](STRATEGY_LAB_PARAMETER_WALK_FORWARD.md) runs a fresh declared search on each earlier rolling/expanding window, commits its selected version, then evaluates the later fold. Its temporal diagnostics disclose missing coverage; independent fold returns are not a continuous portfolio.

The API accepts jobs at `POST /api/quant/validation/studies/{study}/optimizer`, retrieves them at `GET .../optimizer/{request_id}` and verifies them at `POST .../optimizer/{request_id}/replay`. Identical request retries reuse accepted evidence; conflicting reuse is rejected. Active parent jobs participate in study-wide busy guards. Replay regenerates candidates and recomputes completed ledgers from stored bars without provider calls or new strategy versions; engine mismatch or missing verifiable outcomes fails explicitly.

Acceptance evidence: seven generation tests, eight optimizer API tests, integrated regression and `tests/e2e/verify_strategy_optimizer.py`. The browser workflow checks real frozen BTC/ETH inputs, invalid combinations, immutable versions, sealed final data, seeded random execution, sensitivity gaps, exact export/replay, retry/reload, 320px layout and delayed-response rejection. See `PROGRESS.md` for the latest observed run.

See [Bayesian search formulas and causal auditing](STRATEGY_LAB_BAYESIAN.md) for fixed-pool Gaussian-process expected improvement. Continuous spaces, robust-region selection, statistical multiple-trial correction and interrupted-worker recovery remain open requirements. Optimizer results never deploy strategies or place exchange orders.
