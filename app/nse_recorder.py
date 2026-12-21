"""Free live recorder for second-level NSE candles (15s, 30s, 45s).

No free source offers NSE history below one minute, so this records it going forward: while the
market is open (09:15-15:30 IST, Monday-Friday) it reads Yahoo Finance's latest price and cumulative
day volume for each watched symbol every few seconds and stores one sample per new quote.

Candles are built from the samples: open/high/low/close are the first/highest/lowest/last sampled
prices in each bucket (aligned to 09:15:00 IST), volume is the rise in cumulative day volume. Moves
between two samples are not seen, so true highs and lows can be missed; history starts on the day
recording started. Nothing here places orders.
"""
import sqlite3
import threading
from contextlib import contextmanager
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

IST = ZoneInfo('Asia/Kolkata')
DB = Path(__file__).resolve().parent.parent / 'data' / 'nse_ticks.sqlite3'
SECONDS = {'15s': 15, '30s': 30, '45s': 45}
POLL_SECONDS = 4          # one round over every watched symbol about this often
MAX_SYMBOLS = 40          # keeps the request rate polite for a free source
URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=1m&range=1d'
_state = dict(running=False, last_poll=None, last_error=None, symbols=[], samples_today=0, polls=0)
_lock = threading.Lock()
_session = requests.Session()
_session.headers['User-Agent'] = 'Mozilla/5.0'


@contextmanager
def _db():
    """Connection that commits on success and is always closed."""
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    try:
        con.execute('CREATE TABLE IF NOT EXISTS ticks(symbol TEXT, ts INTEGER, price REAL, volume REAL, PRIMARY KEY(symbol, ts))')
        yield con
        con.commit()
    finally:
        con.close()


def market_open(now=None):
    now = now or datetime.now(IST)
    minutes = now.hour * 60 + now.minute
    return now.weekday() < 5 and 9 * 60 + 15 <= minutes < 15 * 60 + 30


def _quote(symbol):
    r = _session.get(URL.format(requests.utils.quote(symbol + '.NS')), timeout=6)
    r.raise_for_status()
    meta = r.json()['chart']['result'][0]['meta']
    return symbol, int(meta['regularMarketTime']) * 1000, float(meta['regularMarketPrice']), float(meta.get('regularMarketVolume') or 0)


def watched_symbols():
    """Symbols used by saved algos first, then the dashboard's NSE picks, then a few large caps."""
    from app import nse_algo
    out = []
    try:
        data = nse_algo.db()
        for a in data['algos']:
            if a.get('symbol_source') == 'manual':
                out += a.get('symbols', [])
        out += [r['symbol'] for r in nse_algo.dashboard_lists()[0]['dash-all']]
    except Exception:
        pass
    out += ['RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN']
    seen = []
    for s in out:
        s = s.upper()
        if s not in seen:
            seen.append(s)
    return seen[:MAX_SYMBOLS]


def poll_once(symbols):
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda s: _safe(_quote, s), symbols))
    rows = [r for r in results if isinstance(r, tuple)]
    errors = [r for r in results if isinstance(r, str)]
    if rows:
        with _db() as con:
            before = con.total_changes
            con.executemany('INSERT OR IGNORE INTO ticks VALUES (?,?,?,?)', rows)
            added = con.total_changes - before
    else:
        added = 0
    return added, errors


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:
        return f'{args[0]}: {type(exc).__name__}'


def _loop():
    symbols, refreshed = [], 0
    while True:
        try:
            if market_open():
                if time.monotonic() - refreshed > 300:
                    symbols, refreshed = watched_symbols(), time.monotonic()
                added, errors = poll_once(symbols)
                with _lock:
                    _state.update(last_poll=datetime.now(IST).isoformat(timespec='seconds'), symbols=symbols,
                                  last_error=errors[0] if errors else None, polls=_state['polls'] + 1,
                                  samples_today=_state['samples_today'] + added)
                time.sleep(POLL_SECONDS)
            else:
                with _lock:
                    _state['samples_today'] = 0 if datetime.now(IST).hour < 9 else _state['samples_today']
                time.sleep(30)
        except Exception as exc:  # keep recording through any single failure
            with _lock:
                _state['last_error'] = str(exc)[:160]
            time.sleep(10)


def start():
    with _lock:
        if _state['running']:
            return
        _state['running'] = True
    threading.Thread(target=_loop, name='nse-recorder', daemon=True).start()


def status():
    with _db() as con:
        days = con.execute("SELECT COUNT(DISTINCT date(ts/1000, 'unixepoch', '+5 hours', '+30 minutes')), MIN(ts), COUNT(*) FROM ticks").fetchone()
    with _lock:
        return dict(**_state, market_open=market_open(), days_recorded=days[0], first_sample=days[1], total_samples=days[2],
                    poll_seconds=POLL_SECONDS)


def candles(symbol, interval, start_ms, end_ms):
    """N-second candles from recorded samples, aligned to 09:15:00 IST, in-progress bucket dropped."""
    size = SECONDS[interval] * 1000
    with _db() as con:
        rows = con.execute('SELECT ts, price, volume FROM ticks WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts',
                           (symbol.upper(), start_ms, end_ms)).fetchall()
    out, prev_vol, day = [], None, None
    for ts, price, vol in rows:
        local = datetime.fromtimestamp(ts / 1000, IST)
        open_ms = int(local.replace(hour=9, minute=15, second=0, microsecond=0).timestamp() * 1000)
        if ts < open_ms or local.hour * 60 + local.minute >= 15 * 60 + 30:
            continue
        if local.date() != day:
            day, prev_vol = local.date(), None
        bucket = open_ms + (ts - open_ms) // size * size
        dv = max(vol - prev_vol, 0.0) if prev_vol is not None else 0.0
        prev_vol = vol
        if out and out[-1]['t'] == bucket:
            b = out[-1]; b['h'] = max(b['h'], price); b['l'] = min(b['l'], price); b['c'] = price; b['v'] += dv; b['n'] += 1
        else:
            out.append(dict(t=bucket, end=bucket + size - 1, o=price, h=price, l=price, c=price, v=dv, n=1))
    now = int(time.time() * 1000)
    if out and out[-1]['end'] >= now:
        out.pop()
    return out
