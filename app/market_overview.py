"""Benchmarks and official reference links for each workspace market."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
import math
from threading import Lock
from time import monotonic
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter
import requests
import yfinance as yf

from app.charts import MARKET_TIMEZONES, Market
from app.scanner import scan_session_movers


market_overview_router = APIRouter()
logger = logging.getLogger(__name__)
BENCHMARKS = {
    "crypto": (("BTCUSDT", "Bitcoin"), ("ETHUSDT", "Ether"), ("SOLUSDT", "Solana")),
    "indian_stocks": (("^NSEI", "Nifty 50"), ("^NSEBANK", "Nifty Bank")),
    "us_stocks": (("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq Composite"), ("^VIX", "VIX")),
}
FED_CALENDAR = ("Fed calendar", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
REFERENCE_LINKS = {
    "crypto": (
        ("Binance announcements", "https://www.binance.com/en/support/announcement"),
        FED_CALENDAR,
    ),
    "indian_stocks": (
        ("NSE filings", "https://www.nseindia.in/companies-listing/corporate-filings-announcements"),
        ("NSE hours and holidays", "https://www.nseindia.in/resources/exchange-communication-holidays"),
        ("RBI monetary policy", "https://www.rbi.org.in/Scripts/FS_Overview.aspx?fn=2752"),
    ),
    "us_stocks": (
        ("US trading halts", "https://www.nasdaqtrader.com/trader.aspx?id=tradehalts"),
        ("SEC filings", "https://www.sec.gov/edgar/search/"),
        FED_CALENDAR,
        ("BLS releases", "https://www.bls.gov/schedule/"),
        ("NYSE hours and holidays", "https://www.nyse.com/trade/hours-calendars"),
    ),
}

_locks = {market: Lock() for market in BENCHMARKS}
_cache: dict[str, tuple[float, dict]] = {}
MoverMode = Literal["gainers", "losers", "active"]
_mover_locks = {(market, mode): Lock() for market in BENCHMARKS for mode in ("gainers", "losers", "active")}
_mover_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _base(symbol, name, source, basis):
    return dict(symbol=symbol, name=name, source=source, basis=basis, status="unavailable",
                price=None, change_pct=None, session_date=None, as_of=None)


def _stock_benchmark(symbol, name, market):
    row = _base(symbol, name, "Yahoo Finance", "Daily candle, may be delayed or partial")
    try:
        ticker = yf.Ticker(symbol)
        daily = ticker.history(period="5d", interval="1d", auto_adjust=False, actions=False,
                               timeout=6, raise_errors=True)
        closes = [(stamp, close) for stamp, value in daily["Close"].items()
                  if (close := _number(value)) is not None and close > 0]
        if not closes:
            return row
        stamp, price = closes[-1]
        session_date = stamp.date()
        prior = closes[-2][1] if len(closes) > 1 else None
        # Yahoo daily indices are dated, but the date index is not a quote time.
        # Use the metadata's actual quote timestamp only when it matches this bar.
        raw_time = _number(ticker.history_metadata.get("regularMarketTime"))
        as_of = None
        if raw_time and 0 < raw_time <= datetime.now(timezone.utc).timestamp() + 60:
            observed = datetime.fromtimestamp(raw_time, timezone.utc)
            if observed.astimezone(ZoneInfo(MARKET_TIMEZONES[market])).date() == session_date:
                as_of = observed.isoformat()
        change = _number((price / prior - 1) * 100) if prior else None
        row.update(status="ok", price=price, change_pct=change, session_date=session_date.isoformat(), as_of=as_of)
    except Exception:
        logger.debug("Stock benchmark unavailable: %s", symbol, exc_info=True)
    return row


def _crypto_benchmarks():
    tracked = BENCHMARKS["crypto"]
    rows = [_base(symbol, name, "Binance Spot", "Rolling 24 hours") for symbol, name in tracked]
    try:
        result = requests.get(
            "https://api.binance.com/api/v3/ticker/24hr",
            params={"symbols": json.dumps([symbol for symbol, _ in tracked], separators=(",", ":"))},
            timeout=(4, 6),
        )
        result.raise_for_status()
        quotes = {q.get("symbol"): q for q in result.json() if isinstance(q, dict)}
    except (TypeError, ValueError, requests.RequestException):
        logger.debug("Crypto benchmarks unavailable", exc_info=True)
        return rows
    for row in rows:
        quote = quotes.get(row["symbol"], {})
        price = _number(quote.get("lastPrice"))
        if price is None or price <= 0:
            continue
        close_ms = _number(quote.get("closeTime"))
        try:
            as_of = datetime.fromtimestamp(close_ms / 1000, timezone.utc).isoformat() if close_ms and close_ms > 0 else None
        except (OverflowError, ValueError, OSError):
            as_of = None
        row.update(status="ok", price=price, change_pct=_number(quote.get("priceChangePercent")), as_of=as_of)
    return rows


@market_overview_router.get("/api/market-overview")
def market_overview(market: Market):
    with _locks[market]:
        cached = _cache.get(market)
        if cached and monotonic() < cached[0]:
            return cached[1]
        if market == "crypto":
            rows = _crypto_benchmarks()
        else:
            with ThreadPoolExecutor(max_workers=3) as executor:
                futures = [executor.submit(_stock_benchmark, symbol, name, market)
                           for symbol, name in BENCHMARKS[market]]
                rows = [future.result() for future in futures]
        data = dict(market=market, checked_at=datetime.now(timezone.utc).isoformat(), benchmarks=rows,
                    reference_links=[dict(label=label, url=url) for label, url in REFERENCE_LINKS[market]])
        complete = all(row["status"] == "ok" for row in rows)
        ttl = (45 if market == "crypto" else 90) if complete else 20
        _cache[market] = (monotonic() + ttl, data)
        return data


@market_overview_router.get("/api/session-movers")
def session_movers(market: Market, mode: MoverMode = "gainers"):
    key = (market, mode)
    with _mover_locks[key]:
        cached = _mover_cache.get(key)
        if cached and monotonic() < cached[0]:
            return cached[1]
        source = "Binance Spot" if market == "crypto" else "Yahoo Finance screener, may be delayed"
        if market == 'indian_stocks' and mode == 'gainers':
            source = 'NSE public website; validated main-board EQ, NIFTY 500 coverage'
        if market == "crypto":
            metric = "quote volume" if mode == "active" else "percentage price change"
            basis = f"Rolling 24h {metric} in USDT pairs with at least 1M USDT in quote volume"
        else:
            metric = "shares traded" if mode == "active" else "percentage price change"
            basis = f"Regular-session {metric} in provider coverage"
        try:
            rows = scan_session_movers(market, mode)
        except Exception:
            logger.warning("Session movers unavailable for %s/%s", market, mode, exc_info=True)
            rows, status = [], "unavailable"
        else:
            status = "ok"
        data = dict(market=market, mode=mode, checked_at=datetime.now(timezone.utc).isoformat(),
                    rows=rows, status=status, source=source, basis=basis)
        _mover_cache[key] = (monotonic() + (60 if status == "ok" else 20), data)
        return data
