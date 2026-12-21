"""Validated NSE cash-equity session scanner. No Yahoo quote fallback."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
import logging
import math
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
import requests
import yfinance as yf

ZONE = ZoneInfo('Asia/Kolkata')
ROOT = 'https://www.nseindia.in'
router = APIRouter()
logger = logging.getLogger(__name__)
_lock = Lock()
_cache = {}
_history_cache = {}


def number(value):
    try:
        value = float(str(value).replace(',', ''))
        return value if math.isfinite(value) else None
    except (TypeError, ValueError, OverflowError):
        return None


def stamp(value):
    if isinstance(value, datetime):
        return value.astimezone(ZONE)
    for fmt in ('%d-%b-%Y %H:%M:%S', '%d-%b-%Y %H:%M', '%d-%b-%Y', '%d-%m-%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(str(value), fmt).replace(tzinfo=ZONE)
        except ValueError:
            pass
    return None


def session_day(now, holidays, market_status):
    """Calendar fallback plus exchange status for exceptional live sessions."""
    for entry in market_status.get('marketState', []):
        observed = stamp(entry.get('tradeDate'))
        if entry.get('market') == 'Capital Market' and observed and observed.date() == now.date():
            if entry.get('marketStatus') == 'Open' and observed <= now + timedelta(seconds=60):
                return now.date(), True
            if now.time() >= time(9, 15) and entry.get('marketStatus') == 'Closed':
                return now.date(), False
    day = now.date()
    if now.time() < time(9, 15):
        day -= timedelta(days=1)
    for _ in range(370):
        if day.weekday() < 5 and day not in holidays:
            break
        day -= timedelta(days=1)
    else:
        raise ValueError('No trading session in exchange calendar')
    return day, day == now.date() and time(9, 15) <= now.time() < time(15, 30)


def validate_quote(raw, expected_day, now, live, snapshot_time):
    """Normalize current NextApi getSymbolData fields; reject unverifiable rows."""
    meta, trade, price, security = (raw.get(k, {}) for k in ('metaData', 'tradeInfo', 'priceInfo', 'secInfo'))
    book = raw.get('orderBook', {})
    symbol = meta.get('symbol')
    if not isinstance(symbol, str) or not symbol:
        return None, 'missing_symbol'
    if (meta.get('series') != 'EQ' or trade.get('series') != 'EQ'
            or meta.get('marketType') != 'N' or security.get('boardStatus') != 'Main'
            or security.get('classShare') != 'Equity'
            or security.get('tradingSegment') != 'Normal Market'
            or security.get('isSuspended') != 'Active'
            or security.get('secStatus') != 'Listed'):
        return None, 'ineligible_or_unverified_instrument'
    observed = stamp(raw.get('lastUpdateTime'))
    if not observed or observed.date() != expected_day:
        return None, 'stale_session'
    if observed > now + timedelta(seconds=60):
        return None, 'future_quote'
    if (live and (now - observed).total_seconds() > 180
            or snapshot_time and (snapshot_time - observed).total_seconds() > 3600):
        return None, 'delayed_quote'
    listing = stamp(security.get('listingDate'))
    if listing is None:
        return None, 'listing_date_unavailable'
    if listing.date() == expected_day:
        return None, 'ipo_listing_session'
    if listing.date() > expected_day:
        return None, 'invalid_listing_date'
    values = [number(v) for v in (trade.get('lastPrice'), meta.get('previousClose'),
                                  trade.get('totalTradedVolume'), trade.get('totalTradedValue'))]
    ltp, previous, volume, turnover = values
    if any(v is None or v <= 0 for v in values) or volume != int(volume):
        return None, 'invalid_price_volume_or_turnover'
    low, high = number(meta.get('dayLow')), number(meta.get('dayHigh'))
    if low is None or high is None or not 0 < low <= ltp <= high:
        return None, 'invalid_session_range'
    # An exchange reference is preferable to manually guessing split/bonus ratios.
    adjusted = number(meta.get('adjPrice'))
    base = number(meta.get('basePrice'))
    reference = adjusted if adjusted is not None and adjusted > 0 else base
    if reference is None or reference <= 0:
        return None, 'reference_unavailable'
    change = round((ltp / reference - 1) * 100, 8)
    reported = number(meta.get('pChange'))
    if reported is None or abs(reported - change) > .06:
        return None, 'reference_change_mismatch'
    # Notional must be exchange reported, and consistent with traded price range.
    if not low * volume * .99 <= turnover <= high * volume * 1.01:
        return None, 'turnover_range_mismatch'
    lower = upper = None
    band = str(price.get('priceBand', '')).split('-')
    if len(band) == 2:
        lower, upper = map(number, band)
        if lower is None or upper is None or not 0 < lower < upper:
            lower = upper = None
    tick = number(price.get('tickSize'))
    tolerance = (tick / 2) if tick and tick > 0 else .000001
    if lower and (ltp < lower - tolerance or ltp > upper + tolerance):
        return None, 'outside_exchange_band'
    bid, ask = number(book.get('buyPrice1')), number(book.get('sellPrice1'))
    buys, sells = number(book.get('totalBuyQuantity')), number(book.get('totalSellQuantity'))
    no_fixed_band = str(price.get('ppriceBand', '')).strip().lower() == 'no band'
    at_upper = upper is not None and abs(ltp - upper) <= tolerance
    at_lower = lower is not None and abs(ltp - lower) <= tolerance
    buy_quantity, sell_quantity = number(book.get('buyQuantity1')), number(book.get('sellQuantity1'))
    locked = (not no_fixed_band and at_upper and sells == 0 and buys is not None and buys > 0
              and bid is not None and abs(bid - upper) <= tolerance
              and buy_quantity is not None and buy_quantity > 0)
    lower_locked = (not no_fixed_band and at_lower and buys == 0 and sells is not None and sells > 0
                    and ask is not None and abs(ask - lower) <= tolerance
                    and sell_quantity is not None and sell_quantity > 0)
    circuit = ('No fixed circuit band' if no_fixed_band else 'Upper locked' if locked else 'Lower locked' if lower_locked else
               'At upper band' if at_upper else 'At lower band' if at_lower else
               'Within band' if upper else 'Band unavailable')
    spread = (ask - bid) / ((ask + bid) / 2) * 100 if bid and ask and 0 < bid <= ask else None
    return dict(symbol=symbol + '.NS', name=meta.get('companyName') or symbol,
                price=ltp, previous_close=previous, reference_price=reference,
                reference_basis='Exchange adjusted reference' if reference != previous else 'Previous official close',
                change_pct=change, volume=volume, turnover=turnover / 1e7,
                rvol=None, rvol_sessions=None, spread_pct=spread, circuit_status=circuit,
                upper_locked=locked, lower_locked=lower_locked, upper_band=upper, lower_band=lower,
                as_of=observed.isoformat(), session_date=expected_day.isoformat(),
                quote_status='Current' if live else 'Last completed session',
                validation='Large move verified against exchange reference and range' if abs(change) >= 20 else 'Validated'), None


def same_time_rvol(symbol, observed):
    """Compare only complete, aligned five-minute bars, never full-day averages."""
    key = (symbol, observed.date(), observed.hour, observed.minute // 5)
    saved = _history_cache.get(key)
    if saved and monotonic() < saved[0]:
        return saved[1]
    result = (None, None)
    try:
        from app.trade_context import _from_yahoo, _yahoo_periods, _same_time_stock_rvol
        ticker = yf.Ticker(symbol)
        history = ticker.history(period='5d', interval='5m', auto_adjust=False, actions=False,
                                 timeout=6, raise_errors=True)
        bars = _from_yahoo(history, ZONE)
        periods = _yahoo_periods(ticker.get_history_metadata() or {}, ZONE)
        regular = periods.get(observed.date(), {}).get('regular')
        current = [b for b in bars if regular and regular.includes(b) and b.start + timedelta(minutes=5) <= observed]
        if current:
            last = current[-1]
            cutoff = min(observed, regular.end)
            if cutoff - (last.start + timedelta(minutes=5)) <= timedelta(minutes=10):
                metrics = _same_time_stock_rvol(bars, periods, regular,
                                               last.start + timedelta(minutes=5), None)
                result = (metrics['same_time_rvol'], metrics['same_time_sessions'])
    except Exception:  # Missing history is explicitly unavailable, never synthesized.
        logger.debug('NSE same-time RVOL history unavailable', exc_info=True)
    if len(_history_cache) > 1024:
        _history_cache.clear()
    _history_cache[key] = (monotonic() + 60, result)
    return result


class NSEClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json', 'Referer': ROOT + '/'})

    def get(self, path, **params):
        response = self.session.get(ROOT + '/api/' + path, params=params, timeout=(4, 8))
        response.raise_for_status()
        return response.json()

    def quote(self, symbol):
        body = self.get('NextApi/apiClient/GetQuoteApi', functionName='getSymbolData',
                        symbol=symbol, series='EQ', marketType='N')
        return body['equityResponse'][0]


def load_snapshot(min_price=20, min_gain=3, min_turnover=10):
    key = (min_price, min_gain, min_turnover)
    with _lock:
        saved = _cache.get(key)
        if saved and monotonic() < saved[0]:
            return saved[1]
        now = datetime.now(ZONE)
        client = NSEClient()
        try:
            with client.session:
                warm = client.session.get(ROOT, timeout=(4, 8))
                warm.raise_for_status()
                holidays = client.get('holiday-master', type='trading')
                if not isinstance(holidays.get('CM'), list):
                    raise ValueError('NSE capital-market calendar unavailable')
                dates = {s.date() for item in holidays['CM'] if (s := stamp(item.get('tradingDate')))}
                if not dates or now.year not in {day.year for day in dates}:
                    raise ValueError('NSE holiday calendar does not cover the current year')
                status = client.get('marketStatus')
                day, live = session_day(now, dates, status)
                snapshot = client.get('equity-stock-indices', index='NIFTY 500')
                snapshot_time = stamp(snapshot.get('timestamp'))
                if not snapshot_time or snapshot_time.date() != day:
                    raise ValueError('NSE snapshot is from an earlier session')
                universe = [q for q in snapshot.get('data', [])
                            if isinstance(q.get('symbol'), str) and q['symbol'] != 'NIFTY 500']
                if not universe:
                    raise ValueError('NSE coverage unavailable')
                # Bulk snapshot is only a prefilter; every displayed row needs its full quote.
                candidates = {q['symbol'] for q in universe if q.get('series') == 'EQ'
                              and (number(q.get('lastPrice')) or 0) >= min_price
                              and (number(q.get('pChange')) or 0) >= min_gain - .06
                              and (number(q.get('totalTradedValue')) or 0) >= min_turnover * 1e7}
                rows, rejected, ipos = [], Counter(), []
                by_symbol = {q['symbol']: q for q in universe}
                def fetch(symbol):
                    try:
                        raw = client.quote(symbol)
                        if raw.get('metaData', {}).get('symbol') != symbol:
                            return None, 'symbol_mismatch'
                        row, reason = validate_quote(raw, day, now, live, snapshot_time)
                        if row and abs(row['change_pct']) >= 20:
                            bulk = by_symbol[symbol]
                            bulk_change, bulk_price = number(bulk.get('pChange')), number(bulk.get('lastPrice'))
                            if (bulk_change is None or bulk_price is None or abs(bulk_change - row['change_pct']) > 1
                                    or abs(bulk_price / row['price'] - 1) > .02):
                                return None, 'abnormal_move_unconfirmed'
                        if reason == 'ipo_listing_session':
                            return dict(symbol=symbol + '.NS', name=raw['metaData'].get('companyName'),
                                        price=number(raw['tradeInfo'].get('lastPrice')), as_of=raw.get('lastUpdateTime')), reason
                        return row, reason
                    except Exception:
                        logger.debug('NSE quote unavailable', exc_info=True)
                        return None, 'quote_unavailable'
                with ThreadPoolExecutor(max_workers=4) as pool:
                    for row, reason in pool.map(fetch, sorted(candidates)):
                        if reason == 'ipo_listing_session':
                            ipos.append(row)
                            rejected[reason] += 1
                        elif row:
                            rows.append(row)
                        else:
                            rejected[reason] += 1
                data = dict(status='ok' if rows or ipos or not candidates else 'unavailable', rows=rows, ipos=ipos, rejected=dict(rejected),
                            session_date=day.isoformat(), session_state='Open' if live else 'Last completed session',
                            coverage=len(universe), validated_candidates=len(candidates), message='')
        except Exception as exc:
            data = dict(status='unavailable', rows=[], rejected={}, message='NSE validation feed unavailable: ' + str(exc), coverage=0)
        data.update(source='NSE public website', checked_at=now.isoformat(),
                    basis='NIFTY 500 constituents only; main-board EQ, exchange-reported INR turnover. RVOL: complete same-time Yahoo 5m bars; unavailable history is labelled.')
        if len(_cache) > 32:
            _cache.clear()
        _cache[key] = (monotonic() + (15 if data['status'] == 'ok' else 10), data)
        return data


@router.get('/api/nse/session-gainers')
def nse_gainers(min_price: float = Query(20, ge=0, le=1e9),
                min_gain: float = Query(3, ge=0, le=1e6),
                min_turnover: float = Query(10, ge=0, le=1e9),
                min_rvol: float = Query(2, ge=0, le=1e6),
                require_rvol: bool = False, exclude_locked: bool = False,
                sort: str = Query('change_pct', pattern='^(change_pct|price|previous_close|volume|turnover|rvol|spread_pct)$'),
                descending: bool = True):
    snapshot = load_snapshot(min_price, min_gain, min_turnover)
    rows = [dict(row) for row in snapshot['rows'] if row['price'] >= min_price
            and row['change_pct'] >= min_gain and row['turnover'] >= min_turnover
            and (not exclude_locked or not (row['upper_locked'] or row['lower_locked']))]
    def enrich(row):
        row['rvol'], row['rvol_sessions'] = same_time_rvol(row['symbol'], datetime.fromisoformat(row['as_of']))
        return row
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(enrich, rows))
    now = datetime.now(ZONE)
    rows = [r for r in rows if r['quote_status'] != 'Current'
            or (now - datetime.fromisoformat(r['as_of'])).total_seconds() <= 180]
    rows = [r for r in rows if (r['rvol'] is None and not require_rvol) or
            (r['rvol'] is not None and r['rvol'] >= min_rvol)]
    rows.sort(key=lambda r: (r[sort] is None, -(r[sort] or 0) if descending else (r[sort] or 0), r['symbol']))
    return dict(snapshot, rows=rows, unavailable_rvol=sum(r['rvol'] is None for r in rows),
                ipo_count=snapshot.get('rejected', {}).get('ipo_listing_session', 0))
