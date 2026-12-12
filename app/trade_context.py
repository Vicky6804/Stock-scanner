"""Provider-backed session statistics for the selected instrument."""

from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import logging
from math import isclose, isfinite
from statistics import fmean
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
import yfinance as yf
from yfinance.exceptions import YFTickerMissingError

from app.charts import (
    MARKET_TIMEZONES,
    Market,
    NoChartData,
    _binance_batch,
    normalize_symbol,
)

trade_context_router = APIRouter()
logger = logging.getLogger(__name__)
BAR_INTERVAL = timedelta(minutes=5)
CACHE_SECONDS = 45
CACHE_LIMIT = 64
_cache: OrderedDict[tuple[str, str], tuple[float, dict]] = OrderedDict()
_cache_lock = Lock()
_capacity = BoundedSemaphore(4)


@dataclass(frozen=True)
class Bar:
    start: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None
    quote_volume: float | None = None


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime

    def includes(self, bar: Bar) -> bool:
        return self.start <= bar.start < self.end


def _number(value, *, zero_allowed=False) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and (number >= 0 if zero_allowed else number > 0) else None


def _time(value, tz: ZoneInfo) -> datetime | None:
    try:
        if hasattr(value, 'to_pydatetime'):
            value = value.to_pydatetime()
        if isinstance(value, datetime):
            if value != value:  # pandas NaT
                return None
            return value.astimezone(tz) if value.tzinfo else value.replace(tzinfo=tz)
        seconds = _number(value)
        if seconds is not None:
            return datetime.fromtimestamp(seconds, tz)
    except (TypeError, ValueError, OSError, OverflowError):
        return None
    return None


def _stamp(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value is not None else None


def _bar(stamp: datetime, values, quote_volume=None) -> Bar | None:
    op, high, low, close = (_number(value) for value in values[:4])
    if None in (op, high, low, close) or not low <= min(op, close) <= max(op, close) <= high:
        return None
    return Bar(stamp, op, high, low, close, _number(values[4], zero_allowed=True),
               _number(quote_volume, zero_allowed=True))


def _from_yahoo(frame, tz: ZoneInfo) -> list[Bar]:
    if frame.empty:
        return []
    bars = {}
    for stamp, *values in frame[['Open', 'High', 'Low', 'Close', 'Volume']].itertuples(name=None):
        parsed = _time(stamp, tz)
        if parsed is not None and (bar := _bar(parsed, values)) is not None:
            bars[parsed] = bar
    return sorted(bars.values(), key=lambda bar: bar.start)


def _from_binance(symbol: str, interval: str, limit: int, start: datetime | None = None) -> list[Bar]:
    params = dict(symbol=symbol, interval=interval, limit=limit)
    if start is not None:
        params['startTime'] = int(start.timestamp() * 1000)
    bars = {}
    for row in _binance_batch(params):
        try:
            stamp = datetime.fromtimestamp(row[0] / 1000, timezone.utc)
            parsed = _bar(stamp, row[1:6], row[7])
        except (TypeError, ValueError, IndexError, OSError, OverflowError):
            continue
        if parsed is not None:
            bars[stamp] = parsed
    return sorted(bars.values(), key=lambda bar: bar.start)


def _percent(price: float | None, baseline: float | None) -> float | None:
    if price is None or not baseline:
        return None
    change = (price / baseline - 1) * 100
    return change if isfinite(change) else None


def _levels(bar: Bar | None) -> dict | None:
    if bar is None:
        return None
    return dict(date=bar.start.date().isoformat(), high=bar.high, low=bar.low, close=bar.close)


def _atr_14(bars: list[Bar]) -> float | None:
    ranges = [
        max(current.high - current.low, abs(current.high - prev.close), abs(current.low - prev.close))
        for prev, current in zip(bars, bars[1:])
    ]
    if len(ranges) < 14:
        return None
    atr = fmean(ranges[:14])
    for value in ranges[14:]:
        atr += (value - atr) / 14
    return atr


def _historical_metrics(previous: list[Bar], current: Bar) -> dict:
    sample = previous[-20:]
    complete = len(sample) == 20 and all(bar.volume is not None and bar.volume > 0 for bar in sample)
    avg = fmean(bar.volume for bar in sample) if complete else None
    return dict(
        atr_14=_atr_14(previous),
        average_daily_volume_20=avg,
        volume_vs_full_day_avg=current.volume / avg if current.volume is not None and avg else None,
    )


def _opening_range(bars: list[Bar], period: Period, count: int, observed_until: datetime | None) -> dict | None:
    if observed_until is None or observed_until < period.start + BAR_INTERVAL * count:
        return None
    by_start = {bar.start: bar for bar in bars}
    initial = [by_start.get(period.start + BAR_INTERVAL * index) for index in range(count)]
    if any(bar is None or bar.volume is None or bar.volume <= 0 for bar in initial):
        return None
    return dict(high=max(bar.high for bar in initial), low=min(bar.low for bar in initial))


def _stock_vwap(bars: list[Bar], period: Period) -> float | None:
    # Without the opening bar or a continuous series, a session VWAP would be misleading.
    if not bars or any(
        bar.start != period.start + BAR_INTERVAL * index or bar.volume is None
        for index, bar in enumerate(bars)
    ):
        return None
    volume = sum(bar.volume for bar in bars)
    if not volume:
        return None
    return sum(((bar.high + bar.low + bar.close) / 3) * bar.volume for bar in bars) / volume


def _same_time_stock_rvol(bars: list[Bar], periods: dict[date, dict[str, Period]],
                          regular: Period | None, latest_bar: datetime | None,
                          observed_close: datetime | None) -> dict:
    result = dict(same_time_rvol=None, same_time_sessions=None, same_time_elapsed_minutes=None)
    if regular is None or latest_bar is None:
        return result
    # A later bar proves the preceding intervals have elapsed. Count the final bar only
    # when this same provider observation supplies a regular-session close timestamp.
    cutoff = latest_bar
    if observed_close is not None and observed_close >= regular.end:
        cutoff = min(regular.end, latest_bar + BAR_INTERVAL)
    count = (cutoff - regular.start) // BAR_INTERVAL
    if count < 1:
        return result

    by_start = {bar.start: bar for bar in bars}
    elapsed = BAR_INTERVAL * count

    def cumulative_volume(period: Period) -> float | None:
        if period.end - period.start < elapsed:
            return None
        matched = [by_start.get(period.start + BAR_INTERVAL * index) for index in range(count)]
        if any(bar is None or not bar.volume for bar in matched):
            return None
        return sum(bar.volume for bar in matched)

    current_volume = cumulative_volume(regular)
    previous_volumes = [
        volume for day, schedule in periods.items()
        if day < regular.start.date()
        and (prior := schedule.get('regular')) is not None
        and (volume := cumulative_volume(prior)) is not None
    ]
    if current_volume is not None and len(previous_volumes) >= 2:
        result.update(same_time_rvol=current_volume / fmean(previous_volumes),
                      same_time_sessions=len(previous_volumes),
                      same_time_elapsed_minutes=elapsed // timedelta(minutes=1))
    return result


def _period(start, end, tz: ZoneInfo) -> Period | None:
    start, end = _time(start, tz), _time(end, tz)
    return Period(start, end) if start is not None and end is not None and start < end else None


def _yahoo_periods(metadata: dict, tz: ZoneInfo) -> dict[date, dict[str, Period]]:
    periods: dict[date, dict[str, Period]] = {}
    trading_periods = metadata.get('tradingPeriods')
    if hasattr(trading_periods, 'iterrows'):
        for _, row in trading_periods.iterrows():
            for kind, start, end in (('regular', 'start', 'end'),
                                     ('pre', 'pre_start', 'pre_end'), ('post', 'post_start', 'post_end')):
                period = _period(row.get(start), row.get(end), tz)
                if period is not None:
                    periods.setdefault(period.start.date(), {})[kind] = period
    current = metadata.get('currentTradingPeriod')
    if isinstance(current, dict):
        for kind in ('regular', 'pre', 'post'):
            segment = current.get(kind)
            if isinstance(segment, dict) and (period := _period(segment.get('start'), segment.get('end'), tz)):
                periods.setdefault(period.start.date(), {}).setdefault(kind, period)
    return periods


def _extended_summary(bars: list[Bar], daily: list[Bar], day: date, segment: str) -> dict | None:
    if not bars:
        return None
    baseline = next((bar for bar in reversed(daily) if bar.start.date() < day
                     or (segment == 'post' and bar.start.date() == day)), None)
    latest = bars[-1]
    # Yahoo can report extended prices with no share volume. Preserve that distinction.
    volume = sum(bar.volume for bar in bars) if all(bar.volume for bar in bars) else None
    return dict(date=day.isoformat(), as_of=_stamp(latest.start), last=latest.close,
                high=max(bar.high for bar in bars), low=min(bar.low for bar in bars), volume=volume,
                change_pct=_percent(latest.close, baseline.close) if baseline else None)


def _us_extended(bars: list[Bar], daily: list[Bar], periods: dict, now: datetime) -> dict:
    result = dict(pre_market=None, post_market=None)
    for session_day in sorted(periods, reverse=True):
        if session_day > now.date():
            continue
        segments = periods[session_day]
        for key, kind in (('pre_market', 'pre'), ('post_market', 'post')):
            period = segments.get(kind)
            if period is not None and result[key] is None:
                relevant = [bar for bar in bars if period.includes(bar)]
                result[key] = _extended_summary(relevant, daily, session_day, kind)
    return result


def _session(bar: Bar, previous: Bar | None, kind: str, state: str,
             price: float, as_of: datetime | None, period: Period | None, bars: list[Bar],
             vwap: float | None, vwap_method: str, observed_until: datetime | None) -> dict:
    return dict(
        date=bar.start.date().isoformat(), kind=kind, state=state,
        open=bar.open, high=bar.high, low=bar.low, volume=bar.volume, as_of=_stamp(as_of),
        gap_pct=_percent(bar.open, previous.close) if previous else None,
        change_pct=_percent(price, previous.close) if previous else None,
        vwap=vwap, vwap_method=vwap_method if vwap is not None else None,
        intraday_as_of=_stamp(observed_until),
        opening_range_5m=_opening_range(bars, period, 1, observed_until) if period else None,
        opening_range_15m=_opening_range(bars, period, 3, observed_until) if period else None,
    )


def _stock_context(market: Market, symbol: str, now: datetime, tz: ZoneInfo) -> dict:
    ticker = yf.Ticker(symbol)
    history = _from_yahoo(ticker.history(
        period='3mo', interval='1d', auto_adjust=False, actions=False, timeout=8, raise_errors=True,
    ), tz)
    daily = [bar for bar in history if bar.volume and bar.start.date() <= now.date()]
    if not daily:
        raise NoChartData
    current = daily[-1]
    previous = daily[-2] if len(daily) > 1 else None
    session_day = current.start.date()
    intraday, metadata = [], {}
    notes = [
        'Yahoo Finance quotes may be delayed. Equity prices reflect regular-session data unless marked extended.',
        'Volume ratio compares available regular-session volume with the average of 20 completed full sessions.',
    ]
    try:
        intraday = _from_yahoo(ticker.history(
            period='5d', interval='5m', prepost=market == 'us_stocks', auto_adjust=False, actions=False,
            timeout=8, raise_errors=True,
        ), tz)
        metadata = ticker.get_history_metadata() or {}
    except Exception:
        logger.debug('Yahoo intraday session data unavailable for %s', symbol, exc_info=True)
        notes.append('Intraday history or session schedule unavailable. Daily values remain visible.')

    periods = _yahoo_periods(metadata, tz)
    regular = periods.get(session_day, {}).get('regular')
    bars = [bar for bar in intraday if regular is not None and regular.includes(bar)]
    quote_time = _time(metadata.get('regularMarketTime'), tz)
    market_price = _number(metadata.get('regularMarketPrice'))
    observed = bars[-1].start if bars else None
    price = current.close
    as_of, time_basis = None, 'Daily close observation; quote time unavailable'
    # History uses float32 values while the corresponding provider quote is usually decimal.
    if (quote_time is not None and quote_time.date() == session_day
            and market_price is not None and isclose(market_price, current.close, rel_tol=1e-7)):
        price, as_of, time_basis = market_price, quote_time, 'Yahoo regular-market quote time'
    elif observed is not None and isclose(bars[-1].close, current.close, rel_tol=1e-7):
        as_of, time_basis = observed, 'Yahoo five-minute bar start'

    if session_day < now.date() or regular is not None and as_of is not None and as_of >= regular.end:
        state = 'last_completed'
    else:
        state = 'current' if regular is not None and regular.start <= now < regular.end else 'intraday_uncertain'
    if regular is None:
        notes.append('Provider session boundaries were unavailable. Opening ranges and session VWAP are withheld.')
    if bars and as_of is not None and observed is not None and as_of > observed + BAR_INTERVAL:
        notes.append('Five-minute bars lag the latest daily observation.')
    vwap = _stock_vwap(bars, regular) if regular is not None else None
    if market != 'us_stocks':
        notes.append('Extended-session data is available for supported US symbols only.')
    historical = _historical_metrics(daily[:-1], current)
    confirmed_close = as_of if as_of == quote_time else None
    historical.update(_same_time_stock_rvol(intraday, periods, regular, observed, confirmed_close))
    return dict(
        currency=metadata.get('currency'), source='Yahoo Finance',
        last=dict(price=price, time=_stamp(as_of), time_basis=time_basis),
        session=_session(current, previous, 'regular', state, price, as_of, regular, bars, vwap,
                         'Typical price weighted by five-minute share volume', observed),
        prior=_levels(previous), history=historical,
        extended=_us_extended(intraday, daily, periods, now) if market == 'us_stocks' else None,
        notes=notes, volume_unit='shares',
    )


def _crypto_context(symbol: str, now: datetime) -> dict:
    daily = [bar for bar in _from_binance(symbol, '1d', 75) if bar.volume and bar.start <= now]
    if not daily:
        raise NoChartData
    current = daily[-1]
    previous = daily[-2] if len(daily) > 1 else None
    period = Period(current.start, current.start + timedelta(days=1))
    notes = [
        'Binance Spot session is a UTC calendar day.',
        'Volume ratio compares session-to-date base volume with the average of 20 completed UTC days.',
    ]
    try:
        bars = [bar for bar in _from_binance(symbol, '5m', 288, period.start) if period.includes(bar)]
    except Exception:
        logger.debug('Binance intraday session data unavailable for %s', symbol, exc_info=True)
        bars = []
        notes.append('Five-minute session history is unavailable.')
    vwap = None
    if current.volume and current.quote_volume is not None and current.quote_volume > 0:
        vwap = current.quote_volume / current.volume
    observed = bars[-1].start if bars else None
    state = 'last_completed' if period.end <= now else 'current'
    price = current.close
    if state == 'last_completed':
        as_of, time_basis = period.end, 'UTC daily candle close'
    elif observed is not None:
        price, as_of, time_basis = bars[-1].close, observed, 'Binance five-minute bar start'
    else:
        as_of, time_basis = None, 'Latest observed Binance daily candle; trade time unavailable'
    return dict(
        currency='USDT', source='Binance Spot',
        last=dict(price=price, time=_stamp(as_of), time_basis=time_basis),
        session=_session(current, previous, 'utc_day', state, price, as_of, period, bars, vwap,
                         'Binance quote volume divided by base volume', observed),
        prior=_levels(previous), history={
            **_historical_metrics(daily[:-1], current),
            'same_time_rvol': None, 'same_time_sessions': None, 'same_time_elapsed_minutes': None,
        },
        extended=None, notes=notes, volume_unit=symbol.removesuffix('USDT'), quote_volume=current.quote_volume,
    )


@trade_context_router.get('/api/trade-context')
def get_trade_context(market: Market, symbol: Annotated[str, Query(min_length=1, max_length=40)]) -> dict:
    """Show observed session prices, levels and volume without inferring missing data."""
    symbol = normalize_symbol(market, symbol)
    key = market, symbol
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None and monotonic() < cached[0]:
            _cache.move_to_end(key)
            return cached[1]
    tz = ZoneInfo(MARKET_TIMEZONES[market])
    now = datetime.now(tz)
    if not _capacity.acquire(blocking=False):
        raise HTTPException(503, 'The session provider is busy. Try again shortly.')
    try:
        context = _crypto_context(symbol, now) if market == 'crypto' else _stock_context(market, symbol, now, tz)
    except (NoChartData, YFTickerMissingError) as error:
        raise HTTPException(404, 'No session data for this symbol.') from error
    except Exception:
        logger.warning('Session data unavailable for %s / %s', market, symbol, exc_info=True)
        raise HTTPException(502, 'Session data provider unavailable. Try again shortly.') from None
    finally:
        _capacity.release()

    context.update(market=market, symbol=symbol, timezone=tz.key, fetched_at=_stamp(datetime.now(timezone.utc)))
    with _cache_lock:
        _cache[key] = monotonic() + CACHE_SECONDS, context
        _cache.move_to_end(key)
        while len(_cache) > CACHE_LIMIT:
            _cache.popitem(last=False)
    return context
