# Bayesian parameter search

The optimizer's Bayesian method performs sequential Gaussian-process expected-improvement search over explicit discrete choices. It shares strategy normalization, immutable saved versions, training execution, risk gates and complete experiment records with grid/random search. Financial accounting still uses the shared Decimal ledger; floating-point calculations here describe a surrogate model.

## Acceptance and causal proposals

Acceptance records the base definition, frozen training prefixes, engine identities, selection gates, dimensions, seed, attempt budget, acquisition policy and fixed pool of Cartesian ranks. Spaces of at most the pool size are covered entirely; larger spaces use a seeded sample without replacement. Pool size defaults to 512, is bounded to 32–2048, and is displayed alongside total space size. At most 32 attempts may execute. This is finite-domain optimization; it does not search continuous parameters or claim to cover an untested domain.

Each proposal is committed as an append-only event before its candidate trial is accepted. Its record includes all prior attempted ranks, earlier eligible score references and run hashes, an observation hash, phase and acquisition values. Candidate definitions are immutable. Invalid combinations, normalized duplicates, failures and gate-ineligible successes consume attempts. They do not create zero-valued training observations or get silently replaced.

Warm-up follows seeded pool order until the configured number of eligible observations (default three, range two–eight) exists. A small budget or consistently ineligible results can exhaust the entire job during warm-up; the audit reports that phase explicitly. Only earlier eligible scores from this job enter the model. Scores below gates are excluded, so the surrogate is conditional on the observed eligible sample; no feasibility-probability estimate is implied.

## Model and formulas

Numeric choices, including financial decimal strings and numeric pairs, use squared distances normalized by each coordinate's declared range. Numeric pairs average their coordinate distances. Categorical choices use zero distance for exact typed equality and one for mismatch. Mixed numeric/categorical dimensions use categorical distances. Numeric strings that normalize to the same strategy are recorded as duplicates and do not create another observation.

The kernel is `k(x,z) = exp(-sum(dimension squared distances)/(2 * 0.35²))`. Hyperparameters are fixed and recorded; they are not fitted to the research outcomes. Eligible objective scores are centered and divided by their population standard deviation, with scale floor `1e-12`. Decimal intermediate normalization avoids overflow for large finite scores.

For earlier points X and standardized scores y, `K = k(X,X) + 1e-6 I`. Cholesky solves give posterior mean `k(x,X) K⁻¹ y` and latent variance `max(0, 1 - k(x,X) K⁻¹ k(X,x))`. The diagonal term stabilizes repeated/nearby coordinates; it is an assumption rather than an estimated financial noise level.

With best earlier standardized score b, posterior standard deviation s and improvement margin 0.01, `EI = (mean-b-0.01) Phi(z) + s phi(z)`, where `z=(mean-b-0.01)/s`. Near-zero variance uses deterministic positive improvement. Proposals maximize EI over unattempted ranks in the fixed pool, breaking exact ties by ascending Cartesian rank. Posterior values and EI use standardized objective units; they are not probabilities of profitable trading or confidence intervals on future returns.

## Verification and limits

Stored-data replay regenerates the accepted pool, each causal proposal and each candidate from its earlier recorded outcomes. It checks event ordering, child trial evidence, summary/selection/sensitivity consistency and exact shared-ledger execution without provider calls or new strategy versions. Changed engines or proposal evidence fail explicitly. Failed execution environments remain recorded but are not certified reproduced. Numerical proposal comparisons are exact under the recorded engine; a different platform math implementation may require a new experiment if replay differs.

Core tests independently compare posterior predictions against NumPy matrix inversion and EI against SciPy normal CDF/PDF. API tests cover ordering, replay, tampering, failure/duplicate/invalid budgets, gate exclusions and sealed final data. The browser verifier exercises warm-up plus adaptive proposals, visible history, exact export/replay and persisted reload. Current run evidence belongs in `PROGRESS.md`.

Search does not access tuning/final outcomes, lock a final candidate or deploy orders. Repeated optimization is development, not independent validation. Robust-region selection, multiple-testing corrections, prospective holdout evidence and interrupted-worker recovery remain separate mandatory requirements.
