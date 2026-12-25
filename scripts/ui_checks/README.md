# One-off browser checks

Small scripts used on 20–24 December 2026 to check the pages in a real browser while building them. They are kept as a record. Some expect the page as it looked then and may need changes to run today.

- They need `playwright` and a running dashboard, on port 8010 or 8011 depending on the script. Screenshots go to `artifacts/ui_checks/`, which is outside git.
- `up_check.py` only looks: it opens the four main pages and reports whether they fill and whether any script fails.
- `e2e_algo.py`, `algo_charges.py`, `admin_ui.py`, `paper_ui.py` and `ns2.py` to `ns7.py` click through the forms and can save or delete algos, reports or paper orders. Run them against a test copy, not the dashboard with your own data. Two scripts start one on port 8011: `paper_server.py` has its own paper account, and `research/nse_shortlist/try/serve.py` has its own algos and reports. Neither separates both.

The automatic tests are in `tests/` and do not need any of this.
