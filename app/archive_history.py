"""Historical provider candles and point-in-time opening/closing rankings."""
import logging
import math
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import requests
import yfinance as yf
import pandas as pd
from app.scanner import _score_candidate

logger = logging.getLogger(__name__)


def rank_snapshot(market, observations, phase):
    """observations contain one symbol's bar and strictly preceding baselines.

    Opening liquidity uses the same five-minute fraction of the daily minimum;
    this is an explicit historical opening rule, not the live daily scanner.
    Missing RVOL history excludes a symbol from pillars, but not gainers.
    """
    gainers, pillars, metrics = [], [], []
    for item in observations:
        try:
            price, previous, volume, high, low = [float(item[k]) for k in
                ('close', 'previous_close', 'volume', 'high', 'low')]
            if not all(math.isfinite(x) for x in (price, previous, volume, high, low)):
                continue
            if min(price, previous, low) <= 0 or volume < 0 or not low <= price <= high:
                continue
            if phase == 'closing' and volume == 0:
                continue
            change = (price / previous - 1) * 100
            if not math.isfinite(change):
                continue
            quote_volume = float(item.get('quote_volume', price * volume))
            if not math.isfinite(quote_volume) or quote_volume < 0:
                continue
            baseline = item.get('baseline_volumes', [])
            baseline = [float(v) for v in baseline]
            valid_baseline = len(baseline) == 14 and all(math.isfinite(v) and v > 0 for v in baseline)
            observed_volume = quote_volume if market == 'crypto' else volume
            usable_volume = phase != 'opening' or volume > 0
            rvol = observed_volume / (sum(baseline) / 14) if valid_baseline and usable_volume else None
            if rvol is not None and not math.isfinite(rvol):
                rvol = None
            turnover = quote_volume / (1e7 if market == 'indian_stocks' else 1e6)
            hold = (price - low) / (high - low) * 100 if high > low else 50.0
            row = dict(symbol=item['symbol'], price=price, change_pct=round(change, 4),
                       total_volume=volume if usable_volume else None,
                       turnover=turnover if usable_volume else None, rvol=round(rvol, 4) if rvol is not None else None,
                       high_hold_pct=round(hold, 4), day_high=high, day_low=low,
                       as_of=item['as_of'], baseline_sessions=len(baseline), score=None,
                       volume_status='reported' if volume > 0 else 'zero_or_missing',
                       source=item.get('source', 'Provider candles'), previous_close=previous,
                       signals=[], risk_flag=None)
            price_min, price_max, min_volume, min_change, sweet_min, sweet_max = {
                'crypto': (.05, 20, 5_000_000, 3, .2, 15),
                'indian_stocks': (20, 500, 300_000, .5, 30, 350),
                'us_stocks': (1, 20, 500_000, 2, 2, 10),
            }[market]
            session_minutes = float(item.get('session_minutes',
                {'crypto': 1440, 'indian_stocks': 375, 'us_stocks': 390}[market]))
            if not math.isfinite(session_minutes) or session_minutes < 5:
                continue
            metrics.append(row)
            if change > 0:
                gainers.append(row)
            fraction = 5 / session_minutes if phase == 'opening' else 1
            eligible_change = change > min_change if market == 'indian_stocks' else change >= min_change
            if (rvol is not None and price_min <= price <= price_max
                    and observed_volume >= min_volume * fraction and eligible_change):
                row = dict(row)
                row['score'] = _score_candidate(round(rvol, 2), change, turnover,
                                                 sweet_min <= price <= sweet_max, hold)
                row['signals'] = [f'{rvol:.2f}x RVOL', f'{change:.2f}% change']
                pillars.append(row)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    gainers.sort(key=lambda r: (-r['change_pct'], r['symbol']))
    pillars.sort(key=lambda r: (-r['score'], r['symbol']))
    return dict(gainers=gainers[:10], pillars=pillars[:5], metrics=metrics)


ZONES = {'crypto': 'UTC', 'indian_stocks': 'Asia/Kolkata', 'us_stocks': 'America/New_York'}


def snapshot_state(market, phase, day, now, has_rows):
    if has_rows:
        return 'available'
    local = now.astimezone(ZoneInfo(ZONES[market]))
    if day > local.date():
        return 'pending'
    if market != 'crypto' and day.weekday() >= 5:
        return 'closed'
    boundary = {'crypto': time(0, 5), 'indian_stocks': time(9, 20), 'us_stocks': time(9, 35)}[market]
    if phase == 'closing':
        if market == 'crypto' and day == local.date():
            return 'pending'
        boundary = time(15, 30) if market == 'indian_stocks' else time(16)
    if day == local.date() and local.time().replace(tzinfo=None) < boundary:
        return 'pending'
    return 'unavailable'


def load_stock(symbol, market, now):
    zone = ZoneInfo(ZONES[market])
    start = (now.astimezone(zone).date() - timedelta(days=75)).isoformat()
    ticker = yf.Ticker(symbol)
    daily = ticker.history(start=start, interval='1d', auto_adjust=False, actions=False,
                           timeout=15, raise_errors=True)
    intraday_start = (now.astimezone(zone).date() - timedelta(days=59)).isoformat()
    warnings = []
    try:
        intraday = ticker.history(start=intraday_start, interval='5m', auto_adjust=False, actions=False,
                                  prepost=False, timeout=15, raise_errors=True)
    except Exception as error:
        intraday = pd.DataFrame()
        warnings.append(dict(symbol=symbol, source='Yahoo Finance',
            phase='session_schedule' if market == 'indian_stocks' else 'opening',
            error=f'{type(error).__name__}: {str(error)[:160]}'))
    daily_rows, opening_rows = {}, {}
    close_clock = time(15, 30) if market == 'indian_stocks' else time(16)
    open_clock = time(9, 15) if market == 'indian_stocks' else time(9, 30)
    # Yahoo supplies exchange-local session schedules with intraday history,
    # including US half days. Do not label their daily bars with a 16:00 close.
    try:
        periods = ticker.get_history_metadata().get('tradingPeriods')
    except Exception:
        logger.debug('Session schedule unavailable; using regular hours', exc_info=True)
        periods = None
    schedule = {}
    if isinstance(periods, pd.DataFrame):
        for _, session in periods.iterrows():
            first = session['start'].to_pydatetime().astimezone(zone)
            last = session['end'].to_pydatetime().astimezone(zone)
            if last > first:
                schedule[first.date()] = (first, last)
    for stamp, row in daily.iterrows():
        local = stamp.tz_convert(zone)
        first, end = schedule.get(local.date(), (datetime.combine(local.date(), open_clock, zone),
                                                datetime.combine(local.date(), close_clock, zone)))
        if end <= now:
            daily_rows[local.date()] = dict(close=float(row['Close']), high=float(row['High']),
                low=float(row['Low']), volume=float(row['Volume']), as_of=end.isoformat(),
                session_minutes=(end-first).total_seconds()/60, source='Yahoo Finance')
    for stamp, row in intraday.iterrows():
        local = stamp.tz_convert(zone)
        end = local.to_pydatetime() + timedelta(minutes=5)
        first, last = schedule.get(local.date(), (datetime.combine(local.date(), open_clock, zone),
                                                 datetime.combine(local.date(), close_clock, zone)))
        if local.to_pydatetime() == first and end <= now:
            opening_rows[local.date()] = dict(close=float(row['Close']), high=float(row['High']),
                low=float(row['Low']), volume=float(row['Volume']), as_of=end.isoformat(),
                session_minutes=(last-first).total_seconds()/60, source='Yahoo Finance')
    if market == 'indian_stocks':
        from app.archive_nse import load_openings
        try:
            opening_rows = load_openings(symbol, now, schedule)
        except Exception as error:
            warnings.append(dict(symbol=symbol, phase='opening', source='Upstox',
                error=f'{type(error).__name__}: {str(error)[:160]}'))
    return (daily_rows, opening_rows, warnings) if warnings else (daily_rows, opening_rows)


def load_crypto(symbol, market, now):
    with requests.Session() as session:
        return _load_crypto(symbol, now, session)


def _load_crypto(symbol, now, session):
    start = datetime.combine(now.date() - timedelta(days=50), time.min, timezone.utc)
    cache_path = Path(__file__).resolve().parent.parent / 'data' / 'archive-candles' / (symbol + '.json')
    try:
        cached = json.loads(cache_path.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        cached = {}
    def candles(interval, first, last, limit):
        response = session.get('https://api.binance.com/api/v3/klines', params=dict(
            symbol=symbol, interval=interval, startTime=int(first.timestamp()*1000),
            endTime=int(last.timestamp()*1000)-1, limit=limit), timeout=(5, 15))
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            raise ValueError('Invalid Binance candles')
        return data
    def convert(bar):
        end = datetime.fromtimestamp((int(bar[6])+1)/1000, timezone.utc)
        return dict(close=float(bar[4]), high=float(bar[2]), low=float(bar[3]),
                    volume=float(bar[5]), quote_volume=float(bar[7]), as_of=end.isoformat(), source='Binance')
    daily, opening = {}, {}
    for bar in candles('1d', start, now, 60):
        row = convert(bar)
        if datetime.fromisoformat(row['as_of']) <= now:
            daily[datetime.fromtimestamp(int(bar[0])/1000, timezone.utc).date()] = row
    # Only the first five minutes of each UTC day are needed; do not download
    # thousands of irrelevant intraday candles per symbol.
    for offset in range(51):
        first = start + timedelta(days=offset)
        if first + timedelta(minutes=5) > now:
            break
        saved = cached.get(first.date().isoformat())
        if saved:
            opening[first.date()] = saved
            continue
        bars = candles('5m', first, first + timedelta(minutes=5), 1)
        if bars and int(bars[0][0]) == int(first.timestamp()*1000):
            opening[first.date()] = convert(bars[0])
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache_path.with_suffix('.tmp')
    temporary.write_text(json.dumps({d.isoformat(): row for d, row in opening.items()}, allow_nan=False), encoding='utf-8')
    temporary.replace(cache_path)
    return daily, opening


def build_market(market, symbols, days, now, loader=None, progress=None):
    """Return both phases for every requested exchange-local session date."""
    loader = loader or (load_crypto if market == 'crypto' else load_stock)
    histories, failures = {}, []
    def load(symbol):
        try:
            history = loader(symbol, market, now)
            return symbol, history[:2], history[2] if len(history) > 2 else []
        except Exception as error:
            return symbol, None, [dict(symbol=symbol, error=f'{type(error).__name__}: {str(error)[:160]}')]
    with ThreadPoolExecutor(max_workers=3) as executor:
        for completed, (symbol, history, errors) in enumerate(executor.map(load, symbols), 1):
            failures.extend(errors)
            if history is not None:
                histories[symbol] = history
            if progress:
                progress(completed, len(symbols))
    result = {}
    session_dates = sorted({day for daily, _ in histories.values() for day in daily})
    for day in days:
        phases = {}
        for phase, index in [('opening', 1), ('closing', 0)]:
            observations = []
            for symbol, (daily, opening) in histories.items():
                bar = (daily if index == 0 else opening).get(day)
                prior = ([day-timedelta(days=n) for n in range(14, 0, -1)] if market == 'crypto'
                         else [d for d in session_dates if d < day][-14:])
                if bar is None or not prior or prior[-1] not in daily or (day-prior[-1]).days > 7:
                    continue
                if bar.get('previous_close_day') and bar['previous_close_day'] != prior[-1].isoformat():
                    continue
                # Opening baselines must correspond to preceding sessions, not
                # merely the last available bars (which can skip missing days).
                baseline_days = prior[-14:]
                source = daily if index == 0 else opening
                baseline = [source[d].get('quote_volume', source[d]['volume'])
                            for d in baseline_days if d in source]
                observations.append(dict(bar, symbol=symbol, previous_close=bar.get('previous_close', daily[prior[-1]]['close']),
                                         baseline_volumes=baseline))
            ranked = rank_snapshot(market, observations, phase)
            phases[phase] = dict(ranked, compared=len(ranked['metrics']), candidates=len(symbols),
                                status=snapshot_state(market, phase, day, now, bool(ranked['metrics'])),
                                rvol_available=sum(r.get('rvol') is not None for r in ranked['gainers']),
                                volume_coverage=sum(r['total_volume'] is not None and r['total_volume'] > 0 for r in ranked['metrics']),
                                sources=sorted({r['source'] for r in ranked['metrics']}),
                                note='Opening price ranks can exist without usable volume. Zero or missing baseline volumes prevent RVOL and five-pillar qualification.' if phase == 'opening' else
                                'Completed daily candles only. Missing sessions are not substituted.')
        result[day.isoformat()] = dict(phases=phases, provider_failures=failures,
            universe=symbols, source={'crypto': 'Binance', 'indian_stocks': 'Yahoo Finance daily / Upstox opening',
                                     'us_stocks': 'Yahoo Finance'}[market],
            reconstructed=True, session_timezone=ZONES[market], refreshed_at=now.isoformat())
    return result
