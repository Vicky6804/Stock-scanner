"""NSE opening candles from Upstox's read-only historical data endpoints."""
from datetime import datetime, time, timedelta
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from uuid import uuid4
from zoneinfo import ZoneInfo

import requests

ROOT = 'https://api.upstox.com/v3/historical-candle'
CATALOG_URL = 'https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz'
CACHE_DIR = Path(__file__).resolve().parent.parent / 'data' / 'archive-nse'
ZONE = ZoneInfo('Asia/Kolkata')
_catalog_lock = Lock()
_catalog = None
_catalog_day = None
CATALOG_VERSION = 2


def instrument_keys(now):
    global _catalog, _catalog_day
    day = now.astimezone(ZONE).date()
    with _catalog_lock:
        if _catalog is not None and _catalog_day == day:
            return _catalog
        cache = CACHE_DIR / 'catalog.json'
        try:
            saved = json.loads(cache.read_text(encoding='utf-8'))
        except (FileNotFoundError, ValueError):
            saved = {}
        if saved.get('day') == day.isoformat() and saved.get('version') == CATALOG_VERSION:
            mapping = saved['symbols']
        else:
            response = requests.get(CATALOG_URL, timeout=(5, 25))
            response.raise_for_status()
            entries = json.loads(gzip.decompress(response.content))
            mapping, duplicates = {}, set()
            for entry in entries:
                if entry.get('segment') != 'NSE_EQ' or entry.get('instrument_type') not in ('EQ', 'BE'):
                    continue
                symbol, key = entry.get('trading_symbol'), entry.get('instrument_key')
                if not isinstance(symbol, str) or not isinstance(key, str) or not key.startswith('NSE_EQ|'):
                    continue
                if symbol in mapping and mapping[symbol] != key:
                    duplicates.add(symbol)
                mapping[symbol] = key
            for symbol in duplicates:
                mapping.pop(symbol, None)  # Never choose an ambiguous instrument.
            if not mapping:
                raise ValueError('NSE instrument catalog is empty')
            _write(cache, dict(day=day.isoformat(), version=CATALOG_VERSION, symbols=mapping))
        _catalog, _catalog_day = mapping, day
        return mapping


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.' + uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(payload, allow_nan=False), encoding='utf-8')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _candles(session, path):
    response = session.get(ROOT + path, timeout=(5, 20))
    response.raise_for_status()
    body = response.json()
    if body.get('status') != 'success' or not isinstance(body.get('data', {}).get('candles'), list):
        raise ValueError('Invalid Upstox candle response')
    return body['data']['candles']


def load_openings(symbol, now, schedule):
    """Return first five-minute bars with same-provider prior daily closes.

    Cached completed opening bars are reused; only missing date ranges and the
    current session are fetched. Missing volume is never borrowed from Yahoo.
    """
    key = instrument_keys(now).get(symbol.removesuffix('.NS'))
    if key is None:
        raise ValueError(f'No unambiguous NSE equity instrument for {symbol}')
    local = now.astimezone(ZONE)
    today = local.date()
    first_day = today - timedelta(days=59)
    path = CACHE_DIR / (hashlib.sha256(key.encode()).hexdigest() + '.json')
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        saved = {}
    if saved.get('instrument_key') != key:
        saved = {}
    opening = saved.get('opening', {})
    encoded = quote(key, safe='')
    with requests.Session() as session:
        session.headers['Accept'] = 'application/json'
        token = os.environ.get('UPSTOX_ACCESS_TOKEN')
        if token:
            session.headers['Authorization'] = 'Bearer ' + token
        daily = _candles(session, f'/{encoded}/days/1/{today}/{today-timedelta(days=75)}')
        closes = {}
        for bar in daily:
            stamp = datetime.fromisoformat(bar[0]).astimezone(ZONE)
            close = float(bar[4])
            if math.isfinite(close) and close > 0 and stamp.date() < today:
                closes[stamp.date()] = close

        def collect(bars):
            for bar in bars:
                stamp = datetime.fromisoformat(bar[0]).astimezone(ZONE)
                expected = schedule.get(stamp.date(), (datetime.combine(stamp.date(), time(9, 15), ZONE), None))[0]
                end = stamp + timedelta(minutes=5)
                if stamp != expected or end > now:
                    continue
                previous = max((d for d in closes if d < stamp.date()), default=None)
                if previous is None:
                    continue
                last = schedule.get(stamp.date(), (None, datetime.combine(stamp.date(), time(15, 30), ZONE)))[1]
                opening[stamp.date().isoformat()] = dict(close=float(bar[4]), high=float(bar[2]),
                    low=float(bar[3]), volume=float(bar[5]), as_of=end.isoformat(),
                    previous_close=closes[previous], previous_close_day=previous.isoformat(),
                    session_minutes=(last-stamp).total_seconds()/60, source='Upstox')

        # Five-minute requests support at most one month. 28 calendar dates per
        # request stay within that constraint, including month boundaries.
        covered_from = saved.get('covered_from')
        start = (datetime.fromisoformat(saved['covered_through']).date()+timedelta(days=1)
                 if covered_from and covered_from <= first_day.isoformat() and saved.get('covered_through')
                 else first_day)
        start = max(start, first_day)
        through = saved.get('covered_through')
        while start < today:
            last = min(start+timedelta(days=27), today-timedelta(days=1))
            collect(_candles(session, f'/{encoded}/minutes/5/{last}/{start}'))
            through = last.isoformat()
            start = last+timedelta(days=1)
        first, _ = schedule.get(today, (datetime.combine(today, time(9, 15), ZONE), None))
        if today.isoformat() not in opening and first+timedelta(minutes=5) <= now and today.weekday() < 5:
            collect(_candles(session, f'/intraday/{encoded}/minutes/5'))
    opening = {d: row for d, row in opening.items() if first_day.isoformat() <= d <= today.isoformat()}
    _write(path, dict(instrument_key=key, covered_from=first_day.isoformat(),
                     covered_through=through, opening=opening))
    return {datetime.fromisoformat(day).date(): row for day, row in opening.items()}
