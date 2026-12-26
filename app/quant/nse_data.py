"""NSE cash-equity candles for the Strategy Lab, from Yahoo Finance (symbol + '.NS').

The provider mimics BinancePublic (``root``, ``server_time``, ``klines``) and returns Binance-shaped
kline rows, so the shared ResearchData pipeline (storage, revisions, gap checks, dataset hashes)
works unchanged.

Supported intervals and their limits (Yahoo retention):
  1m  - last 7 days;  5m / 15m - last 60 days;  1d - full history.
NSE opens 09:15 IST (03:45 UTC), so 1m/5m/15m candles align to UTC buckets. 30m and hourly
candles would start at 09:15 and do not, so they are not offered. A daily candle is labelled at
00:00 UTC of its IST trading date.

Yahoo candles have no trade counts or taker-side volume: ``trades`` and taker fields are 0, so
order-flow measures are unavailable for NSE. Quote volume is volume x close (an approximation of
traded value). Prices may be delayed and are split-adjusted only.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

import yfinance as yf

from app.quant.market_data import INTERVAL_MS, ProviderError, utc_ms

IST = ZoneInfo('Asia/Kolkata')
SUPPORTED = {'1m': 7, '5m': 59, '15m': 59, '1d': None}  # interval -> retention days
SESSION_OPEN_MIN, SESSION_CLOSE_MIN = 9 * 60 + 15, 15 * 60 + 30


INDICES = {'NIFTY50': '^NSEI', 'BANKNIFTY': '^NSEBANK'}  # usable as benchmarks


def yahoo_symbol(symbol):
    return INDICES.get(symbol) or (symbol if symbol.endswith('.NS') else symbol + '.NS')


_calendar = dict(days=frozenset(), last=None, expires=0.0)
_calendar_lock = Lock()


def trading_days():
    """Observed NSE trading dates, taken from the NIFTY 50 index (^NSEI) daily history.
    Returns (dates, last_known_date); empty if the index history is unavailable."""
    if monotonic() < _calendar['expires']:            # called once per candle: a loaded calendar is read without queueing for the lock
        return _calendar['days'], _calendar['last']
    with _calendar_lock:
        if monotonic() < _calendar['expires']:
            return _calendar['days'], _calendar['last']
        try:
            frame = yf.Ticker('^NSEI').history(period='5y', interval='1d', auto_adjust=False, actions=False, timeout=10)
            days = frozenset(stamp.to_pydatetime().astimezone(IST).date() for stamp in frame.index)
            _calendar.update(days=days, last=max(days) if days else None, expires=monotonic() + 6 * 3600)
        except Exception:
            logging.getLogger(__name__).warning('NSE trading calendar unavailable; using weekdays', exc_info=True)
            _calendar.update(expires=monotonic() + 300)  # retry soon; fall back to weekdays meanwhile
        return _calendar['days'], _calendar['last']


def in_session(open_ms, interval):
    """True for buckets inside NSE regular hours on a trading day. Holidays come from the observed
    index calendar; dates after its last observation fall back to Monday-Friday."""
    t = datetime.fromtimestamp(open_ms / 1000, timezone.utc)
    day = t.date() if interval == '1d' else t.astimezone(IST).date()
    days, last = trading_days()
    trading = day in days if last and day <= last else day.weekday() < 5
    if interval == '1d':
        return trading
    local = t.astimezone(IST)
    minute = local.hour * 60 + local.minute
    return trading and SESSION_OPEN_MIN <= minute < SESSION_CLOSE_MIN


def has_gaps(times, interval, product):
    """Contiguity check for sorted candle open times. For NSE, a gap is an expected trading session with no
    candle; nights, weekends and calendar holidays are not gaps, and extra sessions (for example a special
    trading day missing from the index calendar) are allowed."""
    duration = INTERVAL_MS[interval]
    if product != 'nse':
        return any(b - a != duration for a, b in zip(times, times[1:]))
    present = set(times)
    return any(t not in present for t in range(times[0], times[-1] + 1, duration) if in_session(t, interval)) if times else False


def _dec(value):
    return format(Decimal(str(float(value))).quantize(Decimal('0.0001')), 'f')


class YahooNSE:
    root = 'Yahoo Finance (NSE, may be delayed)'
    _lock = Lock()
    _observations = {}

    def __init__(self, product='nse'):
        self.product = product

    def server_time(self):
        return utc_ms()

    def klines(self, symbol, interval, start, end):
        if interval not in SUPPORTED:
            raise ProviderError(f'NSE candles support {", ".join(SUPPORTED)} only (Yahoo Finance); {interval} is not available')
        retention = SUPPORTED[interval]
        if retention:
            start = max(start, utc_ms() - retention * 86400000)
            if start >= end:
                return []
        begin = datetime.fromtimestamp(start / 1000, timezone.utc) - (timedelta(days=1) if interval == '1d' else timedelta(0))
        finish = datetime.fromtimestamp(end / 1000, timezone.utc) + (timedelta(days=1) if interval == '1d' else timedelta(0))
        try:
            frame = yf.Ticker(yahoo_symbol(symbol)).history(start=begin, end=finish, interval=interval,
                                                           auto_adjust=False, actions=False, raise_errors=True, timeout=10)
        except Exception as exc:  # yfinance raises many types; surface one provider error
            if 'PricesMissing' in type(exc).__name__ and start > utc_ms() - 10 * 86400000:
                return []  # a recent window with no candles (weekend, holiday, after the last bar) is empty, not an error
            with self._lock:
                self._observations['nse'] = dict(status='unavailable', observed_at=utc_ms(), message=type(exc).__name__)
            raise ProviderError(f'Yahoo NSE data unavailable for {symbol}: {type(exc).__name__}') from None
        with self._lock:
            self._observations['nse'] = dict(status='connected', observed_at=utc_ms())
        rows, duration = [], INTERVAL_MS[interval]
        for stamp, o, h, l, c, v in frame[['Open', 'High', 'Low', 'Close', 'Volume']].itertuples(name=None):
            if not all(x == x and x > 0 for x in (o, h, l, c)):
                continue
            moment = stamp.to_pydatetime()
            if interval == '1d':
                day = moment.astimezone(IST).date() if moment.tzinfo else moment.date()
                opened = int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp() * 1000)
            else:
                opened = int(moment.timestamp() * 1000)
            if opened % duration or not start <= opened < end:
                continue
            po, pc = _dec(o), _dec(c)
            ph, pl = _dec(max(h, o, c)), _dec(min(l, o, c))
            volume = Decimal(int(max(float(v or 0), 0.0)))
            quote = format(volume * Decimal(pc), 'f') if volume else '0'  # from the rounded close, so it stays inside the range
            rows.append([opened, po, ph, pl, pc, format(volume, 'f'), opened + duration - 1, quote, 0, '0', '0'])
        return rows


# Large, liquid NSE stocks offered as a starting universe. This is the current list as known when it was
# written, not a point-in-time index history; symbols containing '-' or '&' (e.g. BAJAJ-AUTO, M&M) are
# outside the Lab's symbol format and are omitted.
LARGE_CAPS = ('ADANIENT', 'ADANIPORTS', 'APOLLOHOSP', 'ASIANPAINT', 'AXISBANK', 'BAJFINANCE', 'BAJAJFINSV', 'BEL',
              'BHARTIARTL', 'CIPLA', 'COALINDIA', 'DRREDDY', 'EICHERMOT', 'ETERNAL', 'GRASIM', 'HCLTECH', 'HDFCBANK',
              'HDFCLIFE', 'HINDALCO', 'HINDUNILVR', 'ICICIBANK', 'INDIGO', 'INFY', 'ITC', 'JIOFIN', 'JSWSTEEL',
              'KOTAKBANK', 'LT', 'MARUTI', 'NESTLEIND', 'NTPC', 'ONGC', 'POWERGRID', 'RELIANCE', 'SBILIFE', 'SBIN',
              'SHRIRAMFIN', 'SUNPHARMA', 'TATACONSUM', 'TATASTEEL', 'TCS', 'TECHM', 'TITAN', 'TRENT', 'ULTRACEMCO', 'WIPRO')


def nse_instruments():
    observed = utc_ms()
    rows = [dict(symbol=s, product='nse', status='TRADING', base_asset=s, quote_asset='INR', margin_asset=None,
                 listing_time=None, observed_at=observed, trading_allowed=True, account_fees=None,
                 filters=[dict(filterType='PRICE_FILTER', tickSize='0.05'), dict(filterType='LOT_SIZE', stepSize='1', minQty='1'),
                          dict(filterType='MIN_NOTIONAL', minNotional='1')],
                 fee_status='Use the NSE cost model (brokerage, STT, stamp duty, exchange, SEBI, GST)') for s in LARGE_CAPS]
    return dict(venue='yahoo-nse', product='nse', source=YahooNSE.root, observed_at=observed, instruments=rows,
                cache_used=False, historical_universe_available=False,
                methodology='Fixed list of large NSE stocks (Yahoo symbol + .NS). Not a point-in-time index membership; '
                            'tick 0.05 and lot 1 are conservative exchange assumptions.')
