"""Historical OHLCV for dashboard charts."""

from calendar import monthrange
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import logging
import math
import re
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
import requests
import yfinance as yf
from yfinance.exceptions import YFTickerMissingError


Market = Literal["crypto", "indian_stocks", "us_stocks"]
ChartRange = Literal["1d", "5d", "1mo", "60d", "3mo", "6mo", "ytd", "1y", "5y", "max", "custom"]
Interval = Literal["auto", "30s", "1m", "5m", "15m", "1h", "1d", "1wk", "1mo"]

chart_router = APIRouter()
logger = logging.getLogger(__name__)
EARLIEST_DATE = date(1900, 1, 1)
BINANCE_START = date(2017, 7, 1)
MAX_POINTS = 2200
CACHE_TTL = 60
CACHE_SIZE = 64
MARKET_TIMEZONES = {"crypto": "UTC", "indian_stocks": "Asia/Kolkata", "us_stocks": "America/New_York"}
MARKET_CURRENCIES = {"crypto": "USDT", "indian_stocks": "INR", "us_stocks": "USD"}
INTRADAY_MINUTES = {"30s": 0.5, "1m": 1, "5m": 5, "15m": 15, "1h": 60}
MONTHS = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "5y": 60}
_cache = OrderedDict()
_cache_lock = Lock()


class NoChartData(Exception):
    """The provider has no bars for the requested symbol and dates."""


@dataclass(frozen=True)
class Window:
    interval: str
    start: date
    end: date
    stock_sessions: int = 0
    max_range: bool = False


def normalize_symbol(market: Market, symbol: str) -> str:
    symbol = symbol.strip().upper()
    if market == "crypto":
        pair = re.fullmatch(r"([A-Z0-9]{1,24})[/\-]USDT", symbol)
        if pair:
            return pair[1] + "USDT"
        if re.fullmatch(r"[A-Z0-9]{1,28}", symbol) and symbol != "USDT":
            return symbol if symbol.endswith("USDT") else symbol + "USDT"
    elif market == "indian_stocks":
        base = symbol.removesuffix(".NS")
        if re.fullmatch(r"[A-Z0-9][A-Z0-9&\-]{0,24}", base):
            return base + ".NS"
    elif re.fullmatch(r"[A-Z0-9][A-Z0-9\-]{0,14}(?:\.[A-Z])?", symbol):
        return symbol.replace(".", "-")
    raise HTTPException(422, "Enter a symbol for the selected market (e.g. BTC/USDT, RELIANCE.NS, or AAPL).")


def _months_ago(today: date, months: int) -> date:
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    month += 1
    return date(year, month, min(today.day, monthrange(year, month)[1]))


def _window(market: Market, chart_range: ChartRange, requested_interval: Interval,
            start: date | None, end: date | None, today: date) -> Window:
    sessions = 0
    if chart_range == "custom":
        if start is None or end is None or not EARLIEST_DATE <= start <= end <= today:
            raise HTTPException(422, "Provide an inclusive start and end date up to today, with start on or before end.")
    else:
        if start is not None or end is not None:
            raise HTTPException(422, "Use range=custom when supplying start and end dates.")
        end = today
        if chart_range in ("1d", "5d"):
            days = int(chart_range[0])
            start = today - timedelta(days=days - 1)
            if market != "crypto":
                sessions = days
        elif chart_range == "60d":
            start = today - timedelta(days=60)
        elif chart_range == "ytd":
            start = date(today.year, 1, 1)
        elif chart_range == "max":
            start = BINANCE_START if market == "crypto" else EARLIEST_DATE
        else:
            start = _months_ago(today, MONTHS[chart_range])

    days = (end - start).days + 1
    is_recent = (today - start).days < 59
    interval = requested_interval
    if interval == "auto":
        if chart_range == "max":
            interval = "1wk" if market == "crypto" else "1mo"
        elif chart_range == "1d" or chart_range == "custom" and days <= 2 and (is_recent or market == "crypto"):
            interval = "5m"
        elif chart_range == "5d" or chart_range == "custom" and days <= 10 and (is_recent or market == "crypto"):
            interval = "15m"
        elif days > 2000:
            interval = "1wk" if days <= 14000 else "1mo"
        else:
            interval = "1d"

    if interval == "30s":
        if market != "crypto":
            raise HTTPException(422, "30-second candles are only available for crypto. Stock data providers start at 1 minute.")
        if chart_range != "1d":
            raise HTTPException(422, "30-second candles cover the last 8 hours. Choose the 1D range.")
        return Window(interval, today - timedelta(days=1), end)
    if chart_range == "max" and interval not in ("1wk", "1mo"):
        raise HTTPException(422, "Use weekly or monthly bars for the maximum chart range.")
    if interval in INTRADAY_MINUTES:
        if market != "crypto" and (not is_recent or interval == "1m" and (today - start).days >= 6):
            raise HTTPException(422, "Yahoo intraday history is limited to recent dates. Choose daily bars for earlier dates.")
        minutes_per_day = {"crypto": 1440, "indian_stocks": 375, "us_stocks": 390}[market]
        if days * minutes_per_day / INTRADAY_MINUTES[interval] > MAX_POINTS:
            raise HTTPException(422, "This time frame contains too many bars. Choose a shorter range or a larger interval.")
    elif sessions and interval in ("1wk", "1mo"):
        raise HTTPException(422, "Choose daily or intraday bars for a one or five day range.")
    elif not chart_range == "max" and days > {"1d": 2200, "1wk": 15400, "1mo": 61600}[interval]:
        raise HTTPException(422, "Choose a larger bar interval for this date range.")
    return Window(interval, start, end, sessions, chart_range == "max")


def _point(timestamp: datetime, values) -> dict | None:
    op, high, low, close, volume = (float(value) for value in values)
    if not all(math.isfinite(value) and value > 0 for value in (op, high, low, close)):
        return None
    return {
        "time": timestamp.astimezone(timezone.utc).isoformat(),
        "session_date": timestamp.date().isoformat(),
        "open": op,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume if math.isfinite(volume) and volume >= 0 else None,
    }


def _binance_batch(params: dict) -> list:
    response = requests.get("https://api.binance.com/api/v3/klines", params=params, timeout=(4, 8))
    if response.status_code == 400 and isinstance(response.json(), dict) and response.json().get("code") == -1121:
        raise NoChartData
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("Invalid Binance chart response")
    return rows


SUB_MINUTE_HOURS = 8


def _binance_30s_points(symbol: str) -> list[dict]:
    """Last SUB_MINUTE_HOURS of 30-second candles, aggregated from Binance 1-second klines.
    Seconds with no trades are absent from Binance; a 30-second bucket uses whatever seconds exist."""
    end = int(datetime.now(timezone.utc).timestamp() * 1000) // 30000 * 30000  # exclude the forming bucket
    begin = end - SUB_MINUTE_HOURS * 3600000
    pages = [(t, min(t + 1000000, end) - 1) for t in range(begin, end, 1000000)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        batches = list(pool.map(lambda w: _binance_batch(dict(symbol=symbol, interval="1s", startTime=w[0], endTime=w[1], limit=1000)), pages))
    buckets = {}
    for bar in (b for batch in batches for b in batch):
        key = bar[0] // 30000 * 30000
        o, h, l, c, v = (float(x) for x in bar[1:6])
        cur = buckets.get(key)
        buckets[key] = [o, h, l, c, v] if cur is None else [cur[0], max(cur[1], h), min(cur[2], l), c, cur[4] + v]
    points = []
    for key in sorted(buckets):
        point = _point(datetime.fromtimestamp(key / 1000, timezone.utc), buckets[key])
        if point is not None:
            points.append(point)
    return points


def _binance_points(symbol: str, window: Window) -> list[dict]:
    if window.interval == "30s":
        return _binance_30s_points(symbol)
    interval = {"1wk": "1w", "1mo": "1M"}.get(window.interval, window.interval)
    start = window.start if interval in ("1w", "1M") else window.start - timedelta(days=1)
    start = max(start, BINANCE_START)
    cursor = int(datetime.combine(start, time.min, timezone.utc).timestamp() * 1000)
    stop = int(datetime.combine(window.end + timedelta(days=1), time.min, timezone.utc).timestamp() * 1000) - 1
    points = []
    # Each page is ordered by open time; advance by a millisecond to skip its last bar.
    for _ in range(5):
        if cursor > stop:
            break
        bars = _binance_batch(dict(symbol=symbol, interval=interval, startTime=cursor, endTime=stop, limit=1000))
        for bar in bars:
            timestamp = datetime.fromtimestamp(bar[0] / 1000, timezone.utc)
            point = _point(timestamp, bar[1:6])
            if point is not None:
                points.append(point)
        if len(bars) < 1000:
            break
        next_cursor = bars[-1][0] + 1
        if next_cursor <= cursor:
            raise ValueError("Binance chart cursor did not advance")
        cursor = next_cursor
    else:
        raise HTTPException(422, "Choose a larger bar interval for this date range.")
    return points


def _yahoo_points(symbol: str, window: Window, tz: ZoneInfo, today: date) -> list[dict]:
    if window.stock_sessions:
        # Include at least one earlier session to calculate each displayed day's change.
        opts = {"period": "5d" if window.interval == "1m" else "1mo"}
    elif window.max_range:
        opts = {"period": "max"}
    else:
        start = window.start
        if window.interval not in ("1wk", "1mo"):
            start = max(EARLIEST_DATE, start - timedelta(days=10))
            if window.interval in INTRADAY_MINUTES:
                retention = 6 if window.interval == "1m" else 59
                start = max(start, today - timedelta(days=retention))
        opts = {"start": start.isoformat(), "end": (window.end + timedelta(days=1)).isoformat()}
    history = yf.Ticker(symbol).history(interval=window.interval, auto_adjust=False, actions=False,
                                        timeout=8, raise_errors=True, **opts)
    points = []
    if history.empty:
        return points
    for stamp, *values in history[["Open", "High", "Low", "Close", "Volume"]].itertuples(name=None):
        timestamp = stamp.to_pydatetime()
        local_time = timestamp.astimezone(tz) if timestamp.tzinfo else timestamp.replace(tzinfo=tz)
        point = _point(local_time, values)
        if point is not None:
            points.append(point)
    return points


def _visible_points(points: list[dict], window: Window) -> list[dict]:
    points = sorted({point["time"]: point for point in points}.values(), key=lambda point: point["time"])
    if window.stock_sessions:
        days = list(dict.fromkeys(point["session_date"] for point in points))
        start = days[-window.stock_sessions] if len(days) >= window.stock_sessions else ""
    else:
        start = window.start.isoformat()
    end = window.end.isoformat()
    result = []
    day, previous_close, last_close = None, None, None
    for point in points:
        stamp = point["session_date"]
        if stamp != day:
            previous_close = last_close
            day = stamp
        last_close = point["close"]
        if start <= stamp <= end:
            baseline = previous_close if window.interval not in ("1wk", "1mo") else None
            point["previous_close"] = baseline
            point["day_change"] = last_close - baseline if baseline is not None else None
            point["day_change_pct"] = (last_close / baseline - 1) * 100 if baseline is not None else None
            result.append(point)
    if len(result) > MAX_POINTS:
        raise HTTPException(422, "Choose a larger bar interval for this date range.")
    return result


@chart_router.get("/api/chart")
def get_chart(market: Market, symbol: Annotated[str, Query(min_length=1, max_length=40)],
              chart_range: Annotated[ChartRange, Query(alias="range")] = "1mo",
              interval: Interval = "auto", start: date | None = None, end: date | None = None):
    """Return bars and close-to-close changes for a single symbol and range."""
    symbol = normalize_symbol(market, symbol)
    tz = ZoneInfo(MARKET_TIMEZONES[market])
    today = datetime.now(tz).date()
    window = _window(market, chart_range, interval, start, end, today)
    key = (market, symbol, chart_range, window)
    with _cache_lock:
        cache_value = _cache.get(key)
        if cache_value and monotonic() < cache_value[0]:
            _cache.move_to_end(key)
            return cache_value[1]
    try:
        raw = _binance_points(symbol, window) if market == "crypto" else _yahoo_points(symbol, window, tz, today)
        points = _visible_points(raw, window)
    except (NoChartData, YFTickerMissingError):
        points = []
    except HTTPException:
        raise
    except Exception:
        logger.exception("Chart data unavailable for %s / %s", market, symbol)
        raise HTTPException(502, "Chart provider unavailable. Try again shortly.") from None
    if not points:
        raise HTTPException(404, "No prices found. Check the symbol and dates. Stock charts omit days when the exchange is closed.")

    first, last = points[0], points[-1]
    result = {
        "market": market,
        "symbol": symbol,
        "range": chart_range,
        "interval": window.interval,
        "currency": MARKET_CURRENCIES[market],
        "timezone": tz.key,
        "source": "Binance Spot" if market == "crypto" else "Yahoo Finance (may be delayed)",
        "price_basis": "Spot price" if market == "crypto" else "Yahoo historical close (split adjusted, excluding dividends)",
        "as_of": last["time"],
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "previous_close": first["previous_close"],
        "points": points,
        "change": last["close"] - first["close"],
        "change_pct": (last["close"] / first["close"] - 1) * 100,
    }
    with _cache_lock:
        _cache[key] = (monotonic() + CACHE_TTL, result)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return result
