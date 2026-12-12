"""Historical gainers from a defined, bounded universe in each market."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import logging
import math
from threading import Event, Lock
import time as clock
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Response
import requests
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app.scanner import NSE_UNIVERSE, STABLECOINS, US_UNIVERSE


logger = logging.getLogger(__name__)
gainers_router = APIRouter()
MARKETS = ('crypto', 'indian_stocks', 'us_stocks')
LOOKBACK_DAYS = 60
MAX_SESSION_GAP = timedelta(days=7)
MIN_COMPARISON_COVERAGE = 0.75
CACHE_SECONDS = 30 * 60
RETRY_SECONDS = 5 * 60
STALE_SECONDS = 2 * 60 * 60
HISTORY_BUDGET_SECONDS = 55
STOCK_SCREENER_LIMIT = 50
CRYPTO_LIMIT = 80
CRYPTO_MIN_QUOTE_VOLUME = 1_000_000
BINANCE_API = 'https://api.binance.com/api/v3'
US_EXCHANGES = ('NMS', 'NYQ', 'ASE', 'NGM', 'NCM')


@dataclass(frozen=True)
class Board:
    rows: list[dict]
    universe: str
    candidates: int
    compared: int
    session_date: date
    cutoff: date
    message: str | None = None


@dataclass
class CacheEntry:
    board: Board | None = None
    refreshed_at: datetime | None = None
    expires_at: float = 0.0
    refreshing: bool = False
    failed: bool = False


_lock = Lock()
_executor = ThreadPoolExecutor(max_workers=len(MARKETS), thread_name_prefix='gainers-board')
_entries = {market: CacheEntry() for market in MARKETS}


def _universe_label(market: str, expanded: bool = True) -> str:
    if market == 'crypto':
        return 'Up to 80 Binance Spot USDT pairs by 24h volume (minimum 1M USDT, known stablecoins excluded)'
    exchange = 'NSE' if market == 'indian_stocks' else 'Nasdaq, NYSE and NYSE American'
    if expanded:
        return f'Up to 50 Yahoo-listed {exchange} equities by average share volume, plus the app watchlist'
    return f'{exchange} app watchlist only (Yahoo candidate discovery unavailable)'


def _positive_number(value) -> float | None:
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _latest_eligible_day(market: str, now: datetime) -> date:
    if market == 'crypto':
        return now.astimezone(timezone.utc).date() - timedelta(days=1)
    zone, close = (
        ('Asia/Kolkata', time(15, 30)) if market == 'indian_stocks'
        else ('America/New_York', time(16))
    )
    local_time = now.astimezone(ZoneInfo(zone))
    return local_time.date() - timedelta(days=local_time.time() < close)


def _rank(
    histories: dict[str, dict[date, float]], market: str, latest_day: date,
    universe: str, candidates: int, message: str | None = None,
) -> Board:
    latest_dates = Counter(
        max(history) for history in histories.values()
        if history and latest_day - MAX_SESSION_GAP <= max(history) <= latest_day
    )
    if not latest_dates:
        raise ValueError('No recent completed sessions available')
    # A single stale or erroneously dated series must not determine the stock session.
    session_day = latest_day if market == 'crypto' else max(
        latest_dates, key=lambda day: (latest_dates[day], day)
    )
    cutoff = session_day - timedelta(days=LOOKBACK_DAYS)
    currency = {'crypto': 'USDT', 'indian_stocks': 'INR', 'us_stocks': 'USD'}[market]
    compared = 0
    rows = []
    for symbol, history in histories.items():
        price = history.get(session_day)
        if price is None:
            continue
        baseline_day = max((day for day in history if cutoff - MAX_SESSION_GAP <= day <= cutoff), default=None)
        if baseline_day is None:
            continue
        baseline = history[baseline_day]
        change = (price / baseline - 1) * 100
        if not math.isfinite(change):
            continue
        compared += 1
        if change > 0:
            rows.append(dict(symbol=symbol, price=price, change_pct=change, baseline_price=baseline,
                             baseline_date=baseline_day.isoformat(), as_of=session_day.isoformat(),
                             currency=currency))
    if not compared:
        raise ValueError('No symbols have enough history for the common 60-day comparison')
    if message is None and compared < candidates * MIN_COMPARISON_COVERAGE:
        message = f'Limited coverage. Only {compared} of {candidates} candidates had comparable prices.'
    rows.sort(key=lambda row: (-row['change_pct'], row['symbol']))
    return Board(rows[:10], universe, candidates, compared, session_day, cutoff, message)


def _stock_candidates(market: str) -> tuple[list[str], bool]:
    watchlist = NSE_UNIVERSE if market == 'indian_stocks' else US_UNIVERSE
    exchange = yf.EquityQuery('eq', ['exchange', 'NSI']) if market == 'indian_stocks' else yf.EquityQuery(
        'is-in', ['exchange', *US_EXCHANGES]
    )
    query = yf.EquityQuery('and', [exchange, yf.EquityQuery('gt', ['avgdailyvol3m', 0])])
    try:
        result = yf.screen(query, size=STOCK_SCREENER_LIMIT, sortField='avgdailyvol3m', sortAsc=False)
        quotes = result['quotes']
        if not isinstance(quotes, list) or not quotes:
            raise ValueError('Screener returned no candidates')
        symbols = []
        for quote in quotes[:STOCK_SCREENER_LIMIT]:
            symbol = quote.get('symbol') if isinstance(quote, dict) else None
            if isinstance(symbol, str) and symbol and (market != 'indian_stocks' or symbol.endswith('.NS')):
                symbols.append(symbol)
        if not symbols:
            raise ValueError('Screener returned no usable symbols')
        return list(dict.fromkeys([*symbols, *watchlist])), True
    except Exception:
        logger.warning('Historical gainer candidate discovery failed for %s', market, exc_info=True)
        return list(watchlist), False


def _crypto_candidates() -> list[str]:
    response = requests.get(f'{BINANCE_API}/ticker/24hr', timeout=(4, 8))
    response.raise_for_status()
    tickers = response.json()
    if not isinstance(tickers, list) or not tickers:
        raise ValueError('Invalid Binance ticker response')
    candidates = []
    for row in tickers:
        if not isinstance(row, dict):
            continue
        symbol = row.get('symbol')
        volume = _positive_number(row.get('quoteVolume'))
        if (isinstance(symbol, str) and symbol.endswith('USDT') and symbol not in STABLECOINS
                and volume is not None and volume >= CRYPTO_MIN_QUOTE_VOLUME):
            candidates.append((volume, symbol))
    candidates.sort(reverse=True)
    return [symbol for _, symbol in candidates[:CRYPTO_LIMIT]]


def _stock_history(symbol: str, latest_day: date) -> dict[date, float]:
    # Ticker.history avoids the process-wide dictionaries used by yf.download.
    earliest_day = latest_day - timedelta(days=LOOKBACK_DAYS) - 2 * MAX_SESSION_GAP
    history = yf.Ticker(symbol).history(
        start=earliest_day.isoformat(),
        end=(latest_day + timedelta(days=1)).isoformat(), interval='1d',
        auto_adjust=False, actions=False, timeout=8, raise_errors=True,
    )
    closes = {}
    for timestamp, close, volume in zip(history.index, history['Close'], history['Volume']):
        day = timestamp.date()
        price = _positive_number(close)
        if day <= latest_day and price is not None and _positive_number(volume) is not None:
            closes[day] = price
    return closes


def _crypto_history(symbol: str, latest_day: date) -> dict[date, float]:
    first_day = latest_day - timedelta(days=LOOKBACK_DAYS + MAX_SESSION_GAP.days)
    start_ms = int(datetime.combine(first_day, time.min, timezone.utc).timestamp() * 1000)
    end_ms = int(datetime.combine(latest_day + timedelta(days=1), time.min, timezone.utc).timestamp() * 1000) - 1
    response = requests.get(f'{BINANCE_API}/klines', params={
        'symbol': symbol, 'interval': '1d', 'startTime': start_ms, 'endTime': end_ms,
        'limit': LOOKBACK_DAYS + MAX_SESSION_GAP.days + 1,
    }, timeout=(4, 8))
    response.raise_for_status()
    candles = response.json()
    if not isinstance(candles, list):
        raise ValueError('Invalid Binance candle response')
    closes = {}
    for candle in candles:
        try:
            close_ms = int(candle[6])
            price = _positive_number(candle[4])
            day = datetime.fromtimestamp(close_ms / 1000, timezone.utc).date()
            if start_ms <= close_ms <= end_ms and price is not None and _positive_number(candle[5]) is not None:
                closes[day] = price
        except (TypeError, ValueError, IndexError, KeyError, OverflowError, OSError):
            continue
    return closes


def _scan_market(market: str, now: datetime) -> Board:
    latest_day = _latest_eligible_day(market, now)
    if market == 'crypto':
        symbols, expanded = _crypto_candidates(), True
        load_history, workers = _crypto_history, 8
    else:
        symbols, expanded = _stock_candidates(market)
        load_history, workers = _stock_history, 5

    stop = Event()
    deadline = clock.monotonic() + HISTORY_BUDGET_SECONDS

    def load(symbol):
        if stop.is_set() or clock.monotonic() >= deadline:
            return {}
        try:
            return load_history(symbol, latest_day)
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code in (418, 429):
                stop.set()
        except YFRateLimitError:
            stop.set()
        except Exception:
            logger.debug('History unavailable for %s', symbol, exc_info=True)
        return {}

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f'{market}-history') as executor:
        jobs = {executor.submit(load, symbol): symbol for symbol in symbols}
        histories = {jobs[future]: future.result() for future in as_completed(jobs)}

    message = None
    if stop.is_set() or clock.monotonic() >= deadline:
        message = 'Provider limit reached. Rankings use the available history.'
    elif not expanded:
        message = 'Market discovery unavailable. Rankings use the app watchlist.'
    return _rank(histories, market, latest_day, _universe_label(market, expanded), len(symbols), message)


def _refresh(market: str) -> None:
    try:
        board = _scan_market(market, datetime.now(timezone.utc))
    except Exception:
        logger.warning('Historical gainers unavailable for %s', market, exc_info=True)
        with _lock:
            entry = _entries[market]
            entry.failed = True
            entry.refreshing = False
            entry.expires_at = clock.monotonic() + RETRY_SECONDS
    else:
        with _lock:
            entry = _entries[market]
            entry.board = board
            entry.refreshed_at = datetime.now(timezone.utc)
            entry.failed = False
            entry.refreshing = False
            entry.expires_at = clock.monotonic() + (RETRY_SECONDS if board.message else CACHE_SECONDS)


@gainers_router.get('/api/gainers/60d')
def historical_gainers(response: Response) -> dict:
    response.headers['Cache-Control'] = 'no-store'
    now = datetime.now(timezone.utc)
    monotonic_now = clock.monotonic()
    markets = {}
    statuses = {}
    successful_times = []
    default_cutoff = now.date() - timedelta(days=LOOKBACK_DAYS)
    with _lock:
        for market, entry in _entries.items():
            if not entry.refreshing and monotonic_now >= entry.expires_at:
                entry.refreshing = True
                _executor.submit(_refresh, market)

            if entry.refreshed_at is not None and (now - entry.refreshed_at).total_seconds() > STALE_SECONDS:
                entry.board = None
                entry.refreshed_at = None
            board = entry.board
            if board is None:
                state = 'error' if entry.failed else 'loading'
            else:
                state = 'stale' if entry.failed or monotonic_now >= entry.expires_at else 'ok'
                successful_times.append(entry.refreshed_at)
            message = 'Historical data unavailable. Showing the last successful ranking.' if state == 'stale' and entry.failed else None
            if state == 'error':
                message = 'Historical data unavailable. The next request after the retry window will start a new scan.'
            elif board and not message:
                message = board.message

            markets[market] = board.rows if board else []
            statuses[market] = dict(
                state=state, message=message, refreshing=entry.refreshing,
                universe=board.universe if board else _universe_label(market),
                candidates=board.candidates if board else 0, compared=board.compared if board else 0,
                session_date=board.session_date.isoformat() if board else None,
                cutoff=(board.cutoff if board else default_cutoff).isoformat(),
                as_of=entry.refreshed_at.isoformat() if entry.refreshed_at else None,
                price_basis='Daily UTC spot close' if market == 'crypto' else 'Daily split-adjusted close, excluding dividends',
            )
    return dict(as_of=max(successful_times).isoformat() if successful_times else None,
                cutoff=default_cutoff.isoformat(), markets=markets, status=statuses,
                refreshing=any(status['refreshing'] for status in statuses.values()))
