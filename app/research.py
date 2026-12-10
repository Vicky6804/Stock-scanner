"""Provider-reported symbol details, calendar events, headlines, and spot quotes."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta, timezone
import logging
import math
from threading import Lock
from time import monotonic
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, Response
import requests
import yfinance as yf

from app.charts import MARKET_CURRENCIES, Market, normalize_symbol


research_router = APIRouter()
logger = logging.getLogger(__name__)
YAHOO = "Yahoo Finance"
BINANCE = "Binance Spot"
BINANCE_ROOT = "https://api.binance.com/api/v3"
CRYPTO_NEWS_SYMBOLS = {"BTCUSDT": "BTC-USD", "ETHUSDT": "ETH-USD", "SOLUSDT": "SOL-USD"}
_executor = ThreadPoolExecutor(max_workers=6, thread_name_prefix="symbol-research")
_lock = Lock()
_cache = OrderedDict()
_pending = {}


def _now():
    return datetime.now(timezone.utc)


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _time(value):
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return datetime.fromtimestamp(value, timezone.utc)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        pass
    return None


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    timestamp = _time(value)
    return timestamp.date() if timestamp else None


def _url(value):
    if not isinstance(value, str) or "\\" in value or any(ord(ch) < 32 for ch in value):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme == "https" and parsed.hostname and not (parsed.username or parsed.password):
        return value
    return None


def _section(status, source, **values):
    return dict(status=status, source=source, **values)


def _profile(status, source, currency=None, **values):
    fields = dict(
        company=None, sector=None, industry=None, exchange=None, currency=currency,
        market_cap=None, shares_outstanding=None, float_shares=None, quote_type=None,
    )
    fields.update(values)
    return _section(status, source, **fields)


def _quote(status, source, currency, **values):
    fields = dict(
        bid=None, ask=None, spread=None, spread_pct=None, as_of=None, currency=currency,
        bid_size=None, ask_size=None, market_state=None, delayed_by_minutes=None,
    )
    fields.update(values)
    return _section(status, source, **fields)


def _market_quote(source, currency, bid, ask, **values):
    bid, ask = _number(bid), _number(ask)
    if bid is None and ask is None or bid is not None and ask is not None and ask < bid:
        return _quote("unavailable", source, currency, **values)
    spread = ask - bid if bid is not None and ask is not None else None
    spread_pct = spread / (bid + spread / 2) * 100 if spread is not None else None
    return _quote(
        "ok", source, currency, bid=bid, ask=ask, spread=spread, spread_pct=spread_pct, **values,
    )


def _stock_events(info):
    items = []
    today = _now().date()
    earliest = _date(info.get("earningsTimestampStart")) or _date(info.get("earningsTimestamp"))
    latest = _date(info.get("earningsTimestampEnd")) or earliest
    if earliest and latest and earliest <= latest and latest >= today:
        estimate = info.get("isEarningsDateEstimate")
        estimated = estimate is not False or earliest != latest
        note = "Yahoo calendar date may change."
        if estimated:
            note = "Yahoo estimate; confirm with the company before trading."
        items.append(dict(
            type="Earnings window" if earliest != latest else "Earnings",
            date=earliest.isoformat(), end_date=latest.isoformat() if earliest != latest else None,
            estimated=estimated, note=note,
        ))
    for label, field in (("Ex-dividend", "exDividendDate"), ("Dividend payment", "dividendDate")):
        day = _date(info.get(field))
        if day and today <= day <= today + timedelta(days=365):
            items.append(dict(type=label, date=day.isoformat(), note="Yahoo calendar date."))
    split_day = _date(info.get("lastSplitDate"))
    if split_day and today - timedelta(days=180) <= split_day <= today:
        factor = _text(info.get("lastSplitFactor"))
        note = f"Yahoo-reported split, {factor}." if factor else "Yahoo-reported split."
        items.append(dict(type="Past split", date=split_day.isoformat(), note=note))
    items.sort(key=lambda item: item["date"])
    return _section(
        "ok" if items else "unavailable", YAHOO, items=items,
        note="No usable dates supplied by the provider." if not items else None,
    )


def _stock_details(symbol):
    info = yf.Ticker(symbol).get_info()
    if not isinstance(info, dict) or info.get("symbol") != symbol:
        raise ValueError("Yahoo did not return matching symbol details")
    currency = _text(info.get("currency"))
    profile = _profile(
        "ok", YAHOO, currency, company=_text(info.get("longName")) or _text(info.get("shortName")),
        sector=_text(info.get("sector")), industry=_text(info.get("industry")),
        exchange=_text(info.get("fullExchangeName")) or _text(info.get("exchange")),
        market_cap=_number(info.get("marketCap")), shares_outstanding=_number(info.get("sharesOutstanding")),
        float_shares=_number(info.get("floatShares")), quote_type=_text(info.get("quoteType")),
        fifty_two_week_high=_number(info.get("fiftyTwoWeekHigh")),
        fifty_two_week_low=_number(info.get("fiftyTwoWeekLow")),
        note="Yahoo-reported company data. The figures may lag filings.",
    )
    delay = info.get("exchangeDataDelayedBy")
    quote = _market_quote(
        YAHOO, currency, info.get("bid"), info.get("ask"),
        bid_size=_number(info.get("bidSize")), ask_size=_number(info.get("askSize")),
        market_state=_text(info.get("marketState")), delayed_by_minutes=0 if delay == 0 else _number(delay),
        received_at=_now().isoformat(),
        note="Indicative Yahoo quote without a bid/ask timestamp. May be delayed or outdated.",
    )
    return dict(profile=profile, quote=quote, events=_stock_events(info))


def _link(article):
    for key in ("canonicalUrl", "clickThroughUrl"):
        target = article.get(key)
        if isinstance(target, dict) and (url := _url(target.get("url"))):
            return url
    return _url(article.get("link"))


def _news_items(payload, now):
    items, seen = [], set()
    for article in payload:
        if not isinstance(article, dict):
            continue
        content = article.get("content")
        if not isinstance(content, dict):
            content = article
        title = _text(content.get("title"))
        url = _link(content)
        published = _time(content.get("pubDate") or content.get("providerPublishTime"))
        if not title or not url or not published or published > now + timedelta(minutes=5) or url in seen:
            continue
        provider = content.get("provider")
        publisher = _text(provider.get("displayName")) if isinstance(provider, dict) else _text(content.get("publisher"))
        seen.add(url)
        items.append(dict(title=title, publisher=publisher, published_at=published.isoformat(), url=url))
    return sorted(items, key=lambda item: item["published_at"], reverse=True)[:10]


def _symbol_news(symbol, pair=None):
    payload = yf.Search(
        symbol, max_results=1, news_count=15, lists_count=0, recommended=0, timeout=5,
    ).news
    if not isinstance(payload, list):
        raise ValueError("Invalid Yahoo news response")
    matching = [
        article for article in payload if isinstance(article, dict)
        and isinstance(article.get("relatedTickers"), list)
        and symbol in article["relatedTickers"]
    ]
    items = _news_items(matching, _now())
    note = "Publisher headlines tagged with this symbol by Yahoo Finance."
    if pair:
        note = f"Yahoo asset headlines for {symbol}, used as the underlying asset news for {pair}."
    if not items:
        note = "Yahoo supplied no dated headlines tagged with this symbol."
    return dict(news=_section(
        "ok" if items else "unavailable", "Yahoo Finance Search", items=items,
        note=note, feed_symbol=symbol,
    ))


def _binance(endpoint, symbol):
    response = requests.get(f"{BINANCE_ROOT}/{endpoint}", params={"symbol": symbol}, timeout=(4, 6))
    response.raise_for_status()
    return response.json()


def _crypto_quote(symbol):
    data = _binance("ticker/bookTicker", symbol)
    if not isinstance(data, dict) or data.get("symbol") != symbol:
        raise ValueError("Binance did not return a matching book ticker")
    quote = _market_quote(
        BINANCE, "USDT", data.get("bidPrice"), data.get("askPrice"),
        bid_size=_number(data.get("bidQty")), ask_size=_number(data.get("askQty")),
        received_at=_now().isoformat(),
        note="Best bid and ask on Binance Spot. Receipt time shown; the provider omits a quote timestamp.",
    )
    return dict(quote=quote)


def _crypto_profile(symbol):
    data = _binance("exchangeInfo", symbol)
    entries = data.get("symbols") if isinstance(data, dict) else None
    entry = next((item for item in entries or [] if isinstance(item, dict) and item.get("symbol") == symbol), None)
    if entry is None:
        raise ValueError("Binance did not return a matching spot pair")
    filters = {row.get("filterType"): row for row in entry.get("filters", []) if isinstance(row, dict)}
    minimum = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
    return dict(profile=_profile(
        "ok", BINANCE, _text(entry.get("quoteAsset")), exchange=BINANCE,
        quote_type="Spot", base_asset=_text(entry.get("baseAsset")), quote_asset=_text(entry.get("quoteAsset")),
        trade_status=_text(entry.get("status")), spot_trading_allowed=entry.get("isSpotTradingAllowed"),
        tick_size=_number(filters.get("PRICE_FILTER", {}).get("tickSize")),
        quantity_step=_number(filters.get("LOT_SIZE", {}).get("stepSize")),
        min_notional=_number(minimum.get("minNotional")),
        note="Binance Spot pair configuration.",
    ))


def _run(key, loader, fallback, ttl):
    try:
        value = loader()
    except Exception:
        logger.warning("Research source unavailable for %s", key, exc_info=True)
        value, ttl = fallback, min(ttl, 30)
    if all(part["status"] == "unavailable" for part in value.values()):
        ttl = min(ttl, 30)
    with _lock:
        _cache[key] = (monotonic() + ttl, value)
        _cache.move_to_end(key)
        while len(_cache) > 192:
            _cache.popitem(last=False)
        _pending.pop(key, None)
    return value


def _research(market, symbol, loaders, defaults):
    result = dict(defaults)
    jobs = []
    now = monotonic()
    with _lock:
        for name, load, fallback, ttl in loaders:
            key = (market, symbol, name)
            cached = _cache.get(key)
            if cached and cached[0] > now:
                _cache.move_to_end(key)
                result.update(cached[1])
                continue
            future = _pending.get(key)
            if future is None and len(_pending) < 12:
                future = _executor.submit(_run, key, load, fallback, ttl)
                _pending[key] = future
            if future is not None:
                jobs.append(future)
    if jobs:
        done, _ = wait(jobs, timeout=8)
        for future in done:
            result.update(future.result())
    return result


@research_router.get("/api/research")
def get_research(response: Response, market: Market, symbol: Annotated[str, Query(min_length=1, max_length=40)]):
    """Return independent symbol context sections with provider attribution."""
    normalized = normalize_symbol(market, symbol)
    currency = MARKET_CURRENCIES[market]
    source = BINANCE if market == "crypto" else YAHOO
    defaults = dict(
        profile=_profile("unavailable", source, currency),
        quote=_quote("unavailable", source, currency),
        events=_section("unavailable", source, items=[]),
        news=_section("unavailable", source, items=[]),
    )
    if market == "crypto":
        defaults["events"] = _section("not_supported", None, items=[])
        defaults["news"] = _section("not_supported", None, items=[])
        loaders = [
            ("quote", lambda: _crypto_quote(normalized), {"quote": defaults["quote"]}, 15),
            ("profile", lambda: _crypto_profile(normalized), {"profile": defaults["profile"]}, 1800),
        ]
        if mapped_symbol := CRYPTO_NEWS_SYMBOLS.get(normalized):
            defaults["news"] = _section(
                "unavailable", "Yahoo Finance Search", items=[], feed_symbol=mapped_symbol,
            )
            loaders.append(("news", lambda: _symbol_news(mapped_symbol, normalized), {"news": defaults["news"]}, 180))
    else:
        loaders = [
            ("details", lambda: _stock_details(normalized), {k: defaults[k] for k in ("profile", "quote", "events")}, 120),
            ("news", lambda: _symbol_news(normalized), {"news": defaults["news"]}, 180),
        ]
    response.headers["Cache-Control"] = "no-store"
    sections = _research(market, normalized, loaders, defaults)
    return dict(symbol=normalized, market=market, checked_at=_now().isoformat(), **sections)
