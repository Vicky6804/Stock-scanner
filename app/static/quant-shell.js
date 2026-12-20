// App shell: breadcrumb, per-module description and the small-screen navigation drawer.
// Routing and headings stay owned by quant.js; this only reflects the active module.
const $ = id => document.getElementById(id);

const ABOUT = {
  overview: 'Breadth, regimes, heatmaps and leaders across the scoped market.',
  data: 'Load completed candles and inspect integrity before testing a hypothesis. Spot and perpetual data stay separate.',
  scanner: 'Filter the universe with saved multi-timeframe rules, quality gates and opportunity scores.',
  liquidity: 'Current spread, depth and level-walk impact for an intended order size.',
  momentum: 'Momentum indicators, phases and causal forward-outcome event studies.',
  trend: 'Trend direction, strength, maturity and pullback states.',
  'mean-reversion': 'Deviation, half-life and stationarity evidence with strong-trend safeguards.',
  breakout: 'Causal breakout levels, squeezes, retests and failed breakouts.',
  volatility: 'Realized and range-based volatility, percentiles and regime classification.',
  volume: 'Relative volume, money flow, VWAP and participation.',
  regime: 'Independent direction, trend, volatility and liquidity regimes with persistence.',
  structure: 'Confirmed swings, support and resistance zones, BOS and CHoCH events.',
  relative: 'Benchmark-relative strength and fixed-universe cross-sectional rankings.',
  pairs: 'Pair selection, hedge ratios, cointegration and spread behaviour.',
  derivatives: 'Funding, open interest, basis and positioning for perpetual markets.',
  orderflow: 'Taker classification, cumulative volume delta and aggressive flow.',
  factors: 'Normalized multi-factor scores, IC, deciles, decay and ablation.',
  builder: 'Compose versioned strategies: entries, confirmations, exits, sizing and risk.',
  backtest: 'Run saved strategy versions over frozen data with realistic fills and costs.',
  optimizer: 'Grid, random and Bayesian searches with full attempt registries.',
  validation: 'Chronological splits, walk-forward folds and untouched holdouts.',
  performance: 'Equity, drawdown, risk-adjusted returns and cost attribution.',
  scenarios: 'Block bootstrap and Monte Carlo resampling of recorded returns.',
  stress: 'Adverse costs, regime-conditioned entries and isolated-symbol stress cases.',
  'multiple-testing': 'Deflated Sharpe and overfitting probability across repeated experiments.',
  'mean-evidence': 'Dependence-aware inference on conditional mean returns.',
  paper: 'Run saved strategies forward on live data with simulated fills.',
  portfolio: 'Shared-capital allocation, exposure and risk contribution across strategies.',
  risk: 'Per-trade, daily and portfolio limits, margin checks and circuit breakers.',
  journal: 'Decision-time evidence, fills, notes and tags for every signal.',
  live: 'Disabled by default. Requires credentials, paper history and manual approval.',
  monitor: 'Data freshness, provider health, latency, workers and alerts.',
};

function sync() {
  const active = document.querySelector('.sidebar [data-module][aria-current="page"]');
  if (!active) return;
  const group = active.closest('.side-group')?.getAttribute('aria-label') || '';
  $('q-crumb-group').textContent = group;
  $('q-crumb-page').textContent = $('q-heading')?.textContent || active.textContent;
  $('q-overline').textContent = group;
  $('q-subtitle').textContent = ABOUT[active.dataset.module] || '';
  active.scrollIntoView({ block: 'nearest' });
}

const sidebar = $('q-sidebar'), menu = $('q-menu'), scrim = $('q-scrim');
function drawer(open) {
  document.body.classList.toggle('drawer-open', open);
  menu.setAttribute('aria-expanded', String(open));
  scrim.hidden = !open;
  if (open) sidebar.querySelector('[aria-current="page"], a')?.focus();
}
menu.addEventListener('click', () => drawer(!document.body.classList.contains('drawer-open')));
scrim.addEventListener('click', () => drawer(false));
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (document.body.classList.contains('drawer-open')) { drawer(false); menu.focus(); }
  const settings = document.querySelector('.q-settings[open]');
  if (settings) { settings.open = false; settings.querySelector('summary').focus(); }
});
document.addEventListener('click', e => {
  const settings = document.querySelector('.q-settings[open]');
  if (settings && !settings.contains(e.target)) settings.open = false;
});
window.addEventListener('hashchange', () => { drawer(false); queueMicrotask(sync); document.querySelector('.shell-main')?.scrollTo?.(0, 0); });
// quant.js sets aria-current and the heading; observe instead of duplicating its routing table.
new MutationObserver(sync).observe($('q-heading'), { childList: true, characterData: true, subtree: true });
sync();
