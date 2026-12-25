# Plan: finishing S1–S10 with 5x leverage

Written 25 Dec 2026, 11:39 IST, before any candidate trade or result existed.

- **What runs:** the 10 strategies and 187 settings in `engine.py`, unchanged. No new settings will be added after seeing results.
- **Data:** 5-minute candles, 3 Jan 2022 to 23 Dec 2025. The locked year (from 24 Dec 2025) stays closed.
- **Two accounts, both Rs 1,00,000, after charges and 0.04% slippage a side:**
  - *brief*: no leverage, Rs 500 risk per trade, position up to 33% of capital, 3 open, day stop −1.5%.
  - *5x* (the owner's request, same as the /nse shortlist account): 5x leverage, Rs 1,000 risk per trade, position up to 125% of capital, 4 open, at most 4 trades a day, day stop −2%.
- **How it is judged:** for each quarter from 2023 Q1 to 2025 Q4, settings are chosen on the 12 months before it and judged only on that quarter. The 12 quarters are joined.
- **Main number:** average profit per trading day in % of capital, counting days without trades, with its 95% range.
- **Team:** each quarter, the strategies that made money in the 12 months before it, at most the 5 best, trade together in one 5x account. One trade per stock per day, same limits. This is the fair answer to "how much per day".
- **What counts as real:** with 10 strategies tried, a single one counts only if its 99.5% range is above zero. The team is one test, so 95%.
- **Then the brief's attacks** on anything that is positive: double slippage, entry one candle later, ±20% settings, without the best 5 days, random entries.
- **One engine fix before the first run:** a trade closed by its stop or target inside a candle now frees its place from the next candle, not from that candle's open. The old version could reuse the place up to 5 minutes too early.
