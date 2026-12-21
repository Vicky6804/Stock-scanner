"""Canonical, decimal-preserving, reproducible Binance research datasets."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
from threading import BoundedSemaphore, Lock
from time import monotonic, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
import requests

Product = Literal['spot', 'perpetual', 'nse']
Interval = Literal['15s', '30s', '45s', '1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1d', '1w']
SECOND_INTERVALS = ('15s', '30s', '45s')  # Binance Spot only, aggregated from 1-second klines
INTERVAL_MS = {**{f'{n}s': n * 1000 for n in (15, 30, 45)}, **{f'{n}m': n * 60000 for n in (1, 3, 5, 15, 30)},
               **{f'{n}h': n * 3600000 for n in (1, 2, 4, 6, 12)}, '1d': 86400000, '1w': 604800000}
ROOTS = {'spot': ('https://api.binance.com', '/api/v3'), 'perpetual': ('https://fapi.binance.com', '/fapi/v1')}
DB_PATH = Path(__file__).resolve().parents[2] / 'data' / 'quant.sqlite3'
MAX_BARS = 5000


# Session calendar for the data being processed in this request. Crypto trades 24/7, so any break between
# candles is a data gap. NSE trades 09:15-15:30 IST on trading days, so nights, weekends and holidays are not.
SESSION_CALENDAR = ContextVar('session_calendar', default=None)
_DURATION_NAMES = {}


def use_calendar(product):
    SESSION_CALENDAR.set('nse' if product == 'nse' else None)


def adjacent(previous, candle):
    """True when ``candle`` directly follows ``previous`` with no missing trading period in between."""
    return follows(previous.end_time, candle.open_time, candle.end_time - candle.open_time)


def _interval_name(duration):
    interval = _DURATION_NAMES.get(duration) or next((k for k, v in INTERVAL_MS.items() if v == duration), None)
    if interval is not None:
        _DURATION_NAMES[duration] = interval
    return interval


def follows(previous_end, open_time, duration):
    """True when a candle opening at ``open_time`` is the next trading candle after ``previous_end``."""
    if open_time == previous_end:
        return True
    if SESSION_CALENDAR.get() != 'nse' or open_time < previous_end:
        return False
    return next_open(previous_end, duration) == open_time


def expected_bars(product, interval, start, end):
    """Candles a complete source returns in [start, end): every bucket for crypto, trading-session buckets for NSE."""
    duration = INTERVAL_MS[interval]
    clock = max(0, (end - start + duration - 1) // duration)
    if product != 'nse':
        return clock
    from app.quant.nse_data import in_session
    return sum(in_session(t, interval) for t in range(bucket_start(start, interval), end, duration))


def next_open(previous_end, duration):
    """Open time of the first trading candle at or after ``previous_end``: itself for crypto, the next session bucket for NSE."""
    interval = _interval_name(duration)
    if SESSION_CALENDAR.get() != 'nse' or interval is None:
        return previous_end
    from app.quant.nse_data import in_session
    for cursor in range(previous_end, previous_end + 40 * 86400000, duration):  # no market is closed for 40 days
        if in_session(cursor, interval):
            return cursor
    return previous_end


def advance(previous_end, bars, duration):
    """End time of the ``bars``-th trading candle after ``previous_end`` (clock arithmetic for crypto)."""
    if SESSION_CALENDAR.get() != 'nse':
        return previous_end + bars * duration
    for _ in range(bars):
        previous_end = next_open(previous_end, duration) + duration
    return previous_end


def utc_ms():
    return int(time() * 1000)


def bucket_start(timestamp, interval):
    duration = INTERVAL_MS[interval]
    offset = 4 * 86400000 if interval == '1w' else 0  # Monday, 1970-01-05.
    return (timestamp - offset) // duration * duration + offset


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class Candle(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, allow_inf_nan=False)
    open_time: int = Field(ge=0)
    end_time: int = Field(gt=0)
    open: Decimal = Field(gt=0)
    high: Decimal = Field(gt=0)
    low: Decimal = Field(gt=0)
    close: Decimal = Field(gt=0)
    base_volume: Decimal = Field(ge=0)
    quote_volume: Decimal = Field(ge=0)
    trades: int = Field(ge=0, strict=True)
    taker_buy_base: Decimal = Field(ge=0)
    taker_buy_quote: Decimal = Field(ge=0)
    closed: bool

    @model_validator(mode='after')
    def consistent(self):
        if self.end_time <= self.open_time:
            raise ValueError('Candle end must follow open')
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError('Inconsistent candle OHLC')
        if self.taker_buy_base > self.base_volume or self.taker_buy_quote > self.quote_volume:
            raise ValueError('Taker volume exceeds total volume')
        if (self.base_volume == 0) != (self.quote_volume == 0):
            raise ValueError('Base and quote volume disagree on zero activity')
        tolerance = Decimal('0.00000001')
        if self.base_volume and not self.low * self.base_volume - tolerance <= self.quote_volume <= self.high * self.base_volume + tolerance:
            raise ValueError('Quote volume is outside the traded price range')
        return self

    @classmethod
    def from_kline(cls, values, observed_time, interval):
        if not isinstance(values, list) or len(values) < 11:
            raise ValueError('Invalid Binance candle shape')
        if not isinstance(values[0], int) or not isinstance(values[6], int):
            raise ValueError('Exchange candle timestamps must be integer milliseconds')
        opened, ended = int(values[0]), int(values[6]) + 1
        if bucket_start(opened, interval) != opened or ended - opened != INTERVAL_MS[interval]:
            raise ValueError('Candle has incorrect interval alignment')
        return cls(open_time=opened, end_time=ended, open=values[1], high=values[2], low=values[3],
                   close=values[4], base_volume=values[5], quote_volume=values[7], trades=values[8],
                   taker_buy_base=values[9], taker_buy_quote=values[10], closed=ended <= observed_time)


class CandleQuery(BaseModel):
    model_config = ConfigDict(extra='forbid')
    product: Product = 'spot'
    symbol: str = Field(default='BTCUSDT', pattern=r'^[A-Z0-9]{2,30}$')
    interval: Interval = '1h'
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, gt=0)
    limit: int = Field(default=250, ge=2, le=MAX_BARS)
    closed_only: bool = True
    refresh: bool = False

    @model_validator(mode='after')
    def supported_interval(self):
        if self.interval in SECOND_INTERVALS and self.product != 'spot':
            raise ValueError('15s, 30s and 45s candles are available for Binance Spot only')
        return self

    def bounds(self, now):
        end = self.end if self.end is not None else now
        if end > now + 1000:
            raise ValueError('Research end cannot be in the future')
        if self.product == 'nse' and self.start is None:
            # NSE: "limit" counts trading-session candles, not clock time that is mostly nights and weekends.
            from app.quant.nse_data import SUPPORTED, in_session
            duration, cursor, found = INTERVAL_MS[self.interval], bucket_start(end, self.interval), 0
            retention = SUPPORTED.get(self.interval)
            floor = bucket_start(now - retention * 86400000, self.interval) + duration if retention else 0
            while found < self.limit and cursor - duration >= floor:
                cursor -= duration
                found += in_session(cursor, self.interval)
            return cursor, end
        start = self.start if self.start is not None else bucket_start(end, self.interval) - self.limit * INTERVAL_MS[self.interval]
        if start < 0 or start >= end or bucket_start(start, self.interval) != start:
            raise ValueError('Start must precede end and align to the UTC interval')
        if expected_bars(self.product, self.interval, start, end) > MAX_BARS + 1:
            raise ValueError(f'Request exceeds {MAX_BARS} research bars; collect bounded windows')
        return start, end


class ProviderError(Exception):
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class BinancePublic:
    """Only public GET endpoints; rate-limit state is shared by host/product."""
    _lock = Lock()
    _capacity = BoundedSemaphore(4)
    _cooldowns = {}
    _observations = {}
    _stats = {}

    @classmethod
    def _track(cls, product, ok):
        """Caller holds _lock. Counts requests and failure streaks for prolonged-failure alerts."""
        now = utc_ms(); s = cls._stats.setdefault(product, dict(requests=0, failures=0, consecutive_failures=0, last_success=None, failing_since=None))
        s['requests'] += 1
        if ok:
            s.update(consecutive_failures=0, last_success=now, failing_since=None)
        else:
            s['failures'] += 1; s['consecutive_failures'] += 1; s['failing_since'] = s['failing_since'] or now

    def __init__(self, product: Product):
        if product not in ROOTS:
            raise ProviderError(f'{product} data is not available from Binance')
        self.product = product
        self.root, self.prefix = ROOTS[product]

    def get(self, path, **params):
        with self._lock:
            wait = self._cooldowns.get(self.root, 0) - monotonic()
        if wait > 0:
            raise ProviderError('Provider rate-limit cooldown is active', max(1, int(wait + 1)))
        try:
            with self._capacity:
                response = requests.get(self.root + self.prefix + path, params=params, timeout=(4, 12))
            if response.status_code in (418, 429):
                try:
                    delay = max(1, min(86400, int(response.headers.get('Retry-After', 60))))
                except ValueError:
                    delay = 60
                with self._lock:
                    self._cooldowns[self.root] = monotonic() + delay
                raise ProviderError('Binance request limited; retry after cooldown', delay)
            response.raise_for_status()
            result = response.json()
            if isinstance(result, dict) and isinstance(result.get('code'), int) and result['code'] < 0:
                raise ProviderError('Binance rejected the market-data request')
        except ProviderError as error:
            with self._lock:
                self._observations[self.product] = dict(status='unavailable', observed_at=utc_ms(), message=str(error), retry_after=error.retry_after)
                self._track(self.product, False)
            raise
        except (requests.RequestException, ValueError) as error:
            with self._lock:
                self._observations[self.product] = dict(status='unavailable', observed_at=utc_ms(), message=type(error).__name__)
                self._track(self.product, False)
            raise ProviderError('Binance public data unavailable: ' + type(error).__name__) from None
        with self._lock:
            self._observations[self.product] = dict(status='connected', observed_at=utc_ms(), request_weight=response.headers.get('X-MBX-USED-WEIGHT-1M'))
            self._track(self.product, True)
        return result

    def server_time(self):
        result = self.get('/time')
        value = result.get('serverTime') if isinstance(result, dict) else None
        if not isinstance(value, int) or value <= 0:
            raise ProviderError('Exchange clock unavailable')
        return value

    def klines(self, symbol, interval, start, end):
        if interval in SECOND_INTERVALS:
            return self.second_klines(symbol, interval, start, end)
        return self.get('/klines', symbol=symbol, interval=interval, startTime=start, endTime=end - 1, limit=1000)

    def second_klines(self, symbol, interval, start, end):
        """15s/30s/45s candles built from Binance Spot 1-second klines, in Binance kline shape.

        Binance omits seconds without trades, so a bucket combines the seconds that traded (its open is the
        first traded price). A bucket with no trades at all is absent and reported missing, never padded.
        Only whole buckets inside [start, end) are returned; the forming bucket is left out."""
        if self.product != 'spot':
            raise ProviderError('Sub-minute candles are available for Binance Spot only')
        duration = INTERVAL_MS[interval]
        start, last = bucket_start(start + duration - 1, interval), bucket_start(end, interval)
        if last <= start:
            return []
        pages = range(start, last, 1000 * 1000)
        with ThreadPoolExecutor(max_workers=4) as pool:
            batches = list(pool.map(lambda t: self.get('/klines', symbol=symbol, interval='1s', startTime=t,
                                                       endTime=min(t + 1000 * 1000, last) - 1, limit=1000), pages))
        buckets = {}
        for row in sorted((r for batch in batches for r in batch), key=lambda r: r[0] if isinstance(r, list) and r else 0):
            if not isinstance(row, list) or len(row) < 11 or not isinstance(row[0], int) or not isinstance(row[8], int):
                raise ProviderError('Invalid Binance 1-second candle response')
            key = bucket_start(row[0], interval)
            o, h, l, c, v, q, tb, tq = (Decimal(row[i]) for i in (1, 2, 3, 4, 5, 7, 9, 10))
            b = buckets.get(key)
            if b is None:
                buckets[key] = [o, h, l, c, v, q, row[8], tb, tq]
            else:
                b[1], b[2], b[3] = max(b[1], h), min(b[2], l), c
                b[4] += v; b[5] += q; b[6] += row[8]; b[7] += tb; b[8] += tq
        return [[key, *(str(x) for x in b[:5]), key + duration - 1, str(b[5]), b[6], str(b[7]), str(b[8]), '0']
                for key, b in sorted(buckets.items())]


class CandleStore:
    def __init__(self, path=None):
        self.path = Path(path or DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS research_candles (
                product TEXT, symbol TEXT, interval TEXT, opened INTEGER, ended INTEGER,
                closed INTEGER, payload TEXT, observed INTEGER,
                PRIMARY KEY(product,symbol,interval,opened));
              CREATE TABLE IF NOT EXISTS research_revisions (
                id INTEGER PRIMARY KEY, product TEXT, symbol TEXT, interval TEXT,
                opened INTEGER, before_payload TEXT, after_payload TEXT, observed INTEGER);
              CREATE TABLE IF NOT EXISTS instrument_observations (
                product TEXT, symbol TEXT, observed INTEGER, payload TEXT,
                PRIMARY KEY(product,symbol,observed));
              CREATE TABLE IF NOT EXISTS research_issues (
                product TEXT, symbol TEXT, interval TEXT, opened INTEGER, reason TEXT, observed INTEGER,
                PRIMARY KEY(product,symbol,interval,opened));
            ''')
            db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute('PRAGMA busy_timeout=10000')
        db.execute('PRAGMA journal_mode=WAL')
        return db

    def write(self, product, symbol, interval, candles, observed):
        with closing(self.connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            for candle in candles:
                key = (product, symbol, interval, candle.open_time)
                payload = encoded(candle.model_dump(mode='json'))
                previous = db.execute('SELECT payload,closed FROM research_candles WHERE product=? AND symbol=? AND interval=? AND opened=?', key).fetchone()
                if previous and previous[0] != payload and previous[1]:
                    if not candle.closed:
                        continue  # A delayed stream update cannot reopen a completed candle.
                    db.execute('INSERT INTO research_revisions(product,symbol,interval,opened,before_payload,after_payload,observed) VALUES(?,?,?,?,?,?,?)', (*key, previous[0], payload, observed))
                db.execute('INSERT INTO research_candles VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(product,symbol,interval,opened) DO UPDATE SET ended=excluded.ended,closed=excluded.closed,payload=excluded.payload,observed=excluded.observed',
                           (product, symbol, interval, candle.open_time, candle.end_time, int(candle.closed), payload, observed))
                db.execute('DELETE FROM research_issues WHERE product=? AND symbol=? AND interval=? AND opened=?', key)
            db.commit()

    def read(self, product, symbol, interval, start, end):
        with closing(self.connect()) as db:
            result = db.execute('SELECT c.payload FROM research_candles c WHERE c.product=? AND c.symbol=? AND c.interval=? AND c.opened>=? AND c.opened<? AND NOT EXISTS (SELECT 1 FROM research_issues i WHERE i.product=c.product AND i.symbol=c.symbol AND i.interval=c.interval AND i.opened=c.opened) ORDER BY c.opened', (product, symbol, interval, start, end)).fetchall()
        return [Candle.model_validate_json(row[0]) for row in result]

    def quarantine(self, product, symbol, interval, times, observed):
        with closing(self.connect()) as db:
            db.executemany('INSERT OR REPLACE INTO research_issues VALUES(?,?,?,?,?,?)',
                           [(product, symbol, interval, t, 'conflicting source duplicate', observed) for t in times])
            db.commit()

    def revision_count(self, product, symbol, interval, start, end):
        with closing(self.connect()) as db:
            return db.execute('SELECT count(*) FROM research_revisions WHERE product=? AND symbol=? AND interval=? AND opened>=? AND opened<?', (product, symbol, interval, start, end)).fetchone()[0]

    def observe_instruments(self, product, instruments, observed):
        with closing(self.connect()) as db:
            db.executemany('INSERT OR IGNORE INTO instrument_observations VALUES(?,?,?,?)',
                           [(product, item['symbol'], observed, encoded(item)) for item in instruments])
            db.commit()

    def coverage(self):
        with closing(self.connect()) as db:
            rows = db.execute('SELECT product,symbol,interval,count(*),min(opened),max(ended),max(observed) FROM research_candles GROUP BY product,symbol,interval').fetchall()
            revisions = db.execute('SELECT count(*) FROM research_revisions').fetchone()[0]
        series = []
        for r in rows:
            expected = (r[5]-r[4])//INTERVAL_MS[r[2]] if r[2] in INTERVAL_MS and r[5] and r[4] is not None else None
            series.append(dict(product=r[0], symbol=r[1], interval=r[2], candles=r[3], first_open=r[4], last_end=r[5], collected_at=r[6],
                               expected_span_candles=expected, missing_inside_span=max(0, expected-r[3]) if expected is not None else None))
        return dict(series=series, revisions=revisions)


def aggregate(candles, source_interval, target_interval):
    """No padding: incomplete or missing constituent buckets never become signals."""
    source, target = INTERVAL_MS[source_interval], INTERVAL_MS[target_interval]
    if target <= source or target % source:
        raise ValueError('Target interval must be a larger integer multiple of the source')
    groups = {}
    for candle in sorted(candles, key=lambda c: c.open_time):
        groups.setdefault(bucket_start(candle.open_time, target_interval), []).append(candle)
    output, rejected = [], []
    for opened, group in sorted(groups.items()):
        expected = list(range(opened, opened + target, source))
        if [c.open_time for c in group] != expected or any(not c.closed or c.end_time - c.open_time != source for c in group):
            rejected.append(opened)
            continue
        output.append(Candle(open_time=opened, end_time=opened + target, open=group[0].open,
                             high=max(c.high for c in group), low=min(c.low for c in group), close=group[-1].close,
                             base_volume=sum(c.base_volume for c in group), quote_volume=sum(c.quote_volume for c in group),
                             trades=sum(c.trades for c in group), taker_buy_base=sum(c.taker_buy_base for c in group),
                             taker_buy_quote=sum(c.taker_buy_quote for c in group), closed=True))
    return output, rejected


def provider_for(product):
    if product == 'nse':
        from app.quant.nse_data import YahooNSE
        return YahooNSE(product)
    return BinancePublic(product)


class ResearchData:
    def __init__(self, store=None, provider_factory=provider_for):
        self.store = store or CandleStore()
        self.provider_factory = provider_factory

    def history(self, query: CandleQuery):
        use_calendar(query.product)
        provider = self.provider_factory(query.product)
        observed = provider.server_time()
        start, end = query.bounds(observed)
        duration = INTERVAL_MS[query.interval]
        expected = [t for t in range(start, end, duration) if not query.closed_only or t + duration <= min(end, observed)]
        if query.product == 'nse':  # only regular NSE sessions can have candles
            from app.quant.nse_data import in_session
            expected = [t for t in expected if in_session(t, query.interval)]
        cached = self.store.read(query.product, query.symbol, query.interval, start, end)
        known = {c.open_time for c in cached if c.closed}
        missing = [t for t in expected if t not in known]
        fetch_start = start if query.refresh else max(start, min(missing) - duration) if missing else None
        if not query.closed_only:
            fetch_start = min(fetch_start if fetch_start is not None else end, bucket_start(min(end - 1, observed), query.interval))
        seen, duplicates, conflict_times, rejected, error = {}, 0, set(), [], None
        if fetch_start is not None:
            cursor = fetch_start
            for _ in range(7):
                try:
                    batch = provider.klines(query.symbol, query.interval, cursor, end)
                    if not isinstance(batch, list):
                        raise ProviderError('Invalid candle response')
                    if not batch:
                        break
                    latest = cursor - 1
                    for raw in batch:
                        try:
                            candle = Candle.from_kline(raw, observed, query.interval)
                            latest = max(latest, candle.open_time)
                            if not start <= candle.open_time < end:
                                rejected.append(dict(open_time=candle.open_time, reason='outside requested window'))
                                continue
                            if candle.open_time in conflict_times:
                                duplicates += 1
                                continue
                            previous = seen.get(candle.open_time)
                            if previous is not None:
                                duplicates += 1
                                if previous != candle:
                                    conflict_times.add(candle.open_time)
                                    rejected.append(dict(open_time=candle.open_time, reason='conflicting duplicate'))
                                    seen[candle.open_time] = None
                                    continue
                            seen[candle.open_time] = candle
                        except (ValueError, TypeError, IndexError) as exc:
                            rejected.append(dict(reason=str(exc)[:180]))
                    if latest < cursor:
                        break
                    cursor = latest + duration
                    if cursor >= end or len(batch) < 1000:
                        break
                except ProviderError as exc:
                    error = dict(message=str(exc), retry_after=exc.retry_after)
                    break
            valid = [c for c in seen.values() if c is not None]
            self.store.write(query.product, query.symbol, query.interval, valid, utc_ms())
            self.store.quarantine(query.product, query.symbol, query.interval, conflict_times, utc_ms())
        stored = self.store.read(query.product, query.symbol, query.interval, start, end)
        bars = [c for c in stored if not query.closed_only or c.closed and c.end_time <= min(end, observed)]
        available = {c.open_time for c in bars}
        missing = [t for t in expected if t not in available]
        serialized = [c.model_dump(mode='json') for c in bars]
        identity = dict(schema=1, venue='yahoo-nse' if query.product == 'nse' else 'binance', product=query.product, symbol=query.symbol,
                        interval=query.interval, start=start, end=end, bars=serialized)
        fingerprint = hashlib.sha256(encoded(identity).encode()).hexdigest()
        revisions = self.store.revision_count(query.product, query.symbol, query.interval, start, end)
        return dict(status='unavailable' if not bars else 'partial' if missing or rejected or error else 'ok',
                    **identity, dataset_hash=fingerprint, source=provider.root, exchange_time=observed, fetched_at=utc_ms(),
                    cache_used=fetch_start is None, provider_error=error,
                    quality=dict(expected_bars=len(expected), returned_bars=len(bars), missing_count=len(missing),
                                 missing_open_times=missing, duplicate_count=duplicates, conflicting_duplicates=len(conflict_times),
                                 rejected=rejected, recorded_revisions=revisions,
                                 incomplete_withheld=sum(not c.closed for c in stored) if query.closed_only else 0),
                    methodology=('NSE cash equities from Yahoo Finance (may be delayed; split-adjusted). Regular 09:15-15:30 IST sessions only; daily candles labelled at 00:00 UTC of the IST trading date. No trade counts or taker volume. ' if query.product == 'nse' else '') + ('15s/30s/45s candles are aggregated from Binance Spot 1-second klines; seconds without trades are absent at the source. ' if query.interval in SECOND_INTERVALS else '') + 'UTC native intervals; completed candles only by default; decimal strings; gaps are never padded.',
                    limitations=['Current exchange availability is not a historical point-in-time universe.',
                                 'Source updates are recorded as revisions. Save this dataset export to retain its exact experiment inputs.'])
