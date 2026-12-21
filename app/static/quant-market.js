// Market switch for the Strategy Lab: Binance crypto <-> NSE stocks.
// Choosing NSE swaps symbols, universes and benchmarks to NSE equivalents, limits timeframes to what
// the NSE source provides, and marks crypto-only modules (order book, funding, order flow) as unavailable.
const $ = id => document.getElementById(id);
const NSE_INTERVALS = ['1m', '5m', '15m', '1d'];
// 15s/30s/45s are built from Binance Spot 1-second klines; perpetuals and NSE have no sub-minute source.
const MINUTE_INTERVALS = ['1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1d', '1w'];
const NSE = {
  'q-symbol': 'RELIANCE',
  'scan-symbols': 'RELIANCE,TCS,HDFCBANK,ICICIBANK,INFY',
  'scan-benchmark': 'NIFTY50',
  'factor-symbols': 'TCS,INFY,HDFCBANK,ICICIBANK,SBIN,ITC',
  'factor-benchmark': 'NIFTY50',
  'pairs-symbols': 'HDFCBANK,ICICIBANK,KOTAKBANK,AXISBANK,SBIN',
  'relative-symbols': 'TCS,INFY,HCLTECH,WIPRO,TECHM',
  'relative-benchmark': 'NIFTY50',
  'rot-symbols': 'RELIANCE,TCS,HDFCBANK,ICICIBANK,INFY,ITC,LT,SBIN',
  'rot-benchmark': 'NIFTY50',
};
const CRYPTO_ONLY = ['#derivatives', '#orderflow', '#liquidity'];
const crypto = {};

function setOptions(select, allowed, fallback) {
  if (!select) return;
  for (const o of select.options) o.disabled = allowed ? !allowed.includes(o.value || o.textContent) : false;
  if (allowed && !allowed.includes(select.value)) select.value = fallback;
}

function apply(product, user) {
  const nse = product === 'nse';
  for (const [id, value] of Object.entries(NSE)) {
    const el = $(id); if (!el) continue;
    crypto[id] ??= el.value;
    // Only swap values the user has not customised for the other market.
    if (nse && (user || el.value === crypto[id])) el.value = value;
    if (!nse && el.value === value) el.value = crypto[id];
  }
  setOptions($('q-interval'), nse ? NSE_INTERVALS : product === 'perpetual' ? MINUTE_INTERVALS : null, '15m');
  setOptions($('rot-interval'), nse ? ['1d'] : null, '1d');
  document.body.dataset.market = nse ? 'nse' : 'crypto';
  const note = $('q-market-note');
  if (note) note.textContent = nse
    ? 'NSE stocks via Yahoo Finance (may be delayed): 1m (last 7 days), 5m and 15m (last 60 days), 1d (full history). Regular 09:15–15:30 IST sessions; holidays come from the NIFTY 50 calendar. Order book, funding and order-flow modules need crypto data.'
    : '';
  for (const link of document.querySelectorAll('a[href]')) {
    if (!CRYPTO_ONLY.includes(link.getAttribute('href'))) continue;
    link.classList.toggle('q-crypto-only', nse);
    link.title = nse ? 'Crypto only: switch Market to Binance to use this module' : '';
  }
}

const select = $('q-product');
if (select) {
  const note = document.createElement('p');
  note.id = 'q-market-note'; note.className = 'muted q-market-note';
  $('q-request')?.after(note);
  select.addEventListener('change', () => apply(select.value, true));
  apply(select.value, false);
}
