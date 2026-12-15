"""Daily saved scans, retained for 30 calendar days in the dashboard timezone."""
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
import asyncio
import logging
from threading import Lock
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

archive_router = APIRouter()
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "archive.sqlite3"
ZONE = ZoneInfo("Asia/Kolkata")
_history_lock = Lock()
_history_status = {'running': False, 'last_completed': None, 'error': None, 'market': None,
                   'symbols_done': 0, 'symbols_total': 0}


def _connect():
    DB_PATH.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, saved TEXT NOT NULL, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS historical (day TEXT NOT NULL, market TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(day,market))")
    db.commit()
    return db


def save_scan(payload, now=None):
    now = now or datetime.now(ZONE)
    day = now.astimezone(ZONE).date()
    payload = json.loads(json.dumps(payload, allow_nan=False))
    with closing(_connect()) as db:
        previous = db.execute("SELECT payload FROM daily WHERE day=?", (day.isoformat(),)).fetchone()
        if previous:
            old = json.loads(previous[0])
            for market in ("crypto", "indian_stocks", "us_stocks"):
                for kind in ("momentum", "gainers"):
                    errors = payload.get("errors", {}) if kind == "momentum" else payload.get("gainers", {}).get("errors", {})
                    if market not in errors:
                        continue
                    prior_rows = old.get(market) if kind == "momentum" else old.get("gainers", {}).get("markets", {}).get(market)
                    if prior_rows:
                        if kind == "momentum":
                            payload[market] = prior_rows
                        else:
                            payload["gainers"]["markets"][market] = prior_rows
                        prior_status = old.get("status", {}).get(kind + ":" + market, {})
                        payload.setdefault("status", {})[kind + ":" + market] = dict(
                            state="stale", last_success=prior_status.get("last_success") or old.get("timestamp"),
                            message="Provider failed; retained earlier saved results from this day")
        db.execute("DELETE FROM daily WHERE day < ?", ((day - timedelta(days=29)).isoformat(),))
        db.execute("INSERT INTO daily VALUES (?,?,?) ON CONFLICT(day) DO UPDATE SET saved=excluded.saved,payload=excluded.payload",
                   (day.isoformat(), now.isoformat(), json.dumps(payload, allow_nan=False)))
        db.commit()


@archive_router.get("/api/archive")
def archive_dates():
    cutoff = (datetime.now(ZONE).date() - timedelta(days=29)).isoformat()
    with closing(_connect()) as db:
        db.execute("DELETE FROM daily WHERE day < ?", (cutoff,))
        db.execute("DELETE FROM historical WHERE day < ?", (cutoff,))
        db.commit()
        rows = db.execute("SELECT day,saved FROM daily ORDER BY day DESC").fetchall()
    saved = dict(rows)
    today = datetime.now(ZONE).date()
    return dict(timezone=ZONE.key, retention_days=30, history_status=dict(_history_status),
                days=[dict(day=(today-timedelta(days=age)).isoformat(),
                           saved_at=saved.get((today-timedelta(days=age)).isoformat())) for age in range(30)])


@archive_router.get("/api/archive/{day}")
def archive_day(day: date):
    today = datetime.now(ZONE).date()
    if not today - timedelta(days=29) <= day <= today:
        raise HTTPException(404, "Date outside the retained 30-day window")
    with closing(_connect()) as db:
        row = db.execute("SELECT saved,payload FROM daily WHERE day=?", (day.isoformat(),)).fetchone()
    with closing(_connect()) as db:
        history = db.execute('SELECT market,payload FROM historical WHERE day=?', (day.isoformat(),)).fetchall()
    return dict(day=day.isoformat(), saved_at=row[0] if row else None, timezone=ZONE.key,
                scan=json.loads(row[1]) if row else None,
                historical={market: json.loads(payload) for market, payload in history},
                history_status=dict(_history_status))


def refresh_history():
    """One bounded-universe backfill at a time; publish each market atomically."""
    if not _history_lock.acquire(blocking=False):
        return
    from app.archive_history import build_market
    from app.gainers import _stock_candidates, _crypto_candidates
    try:
        _history_status.update(running=True, error=None)
        now = datetime.now(ZoneInfo('UTC'))
        today = now.astimezone(ZONE).date()
        days = [today-timedelta(days=age) for age in range(30)]
        for market in ('indian_stocks', 'us_stocks', 'crypto'):
            _history_status.update(market=market, symbols_done=0, symbols_total=0)
            try:
                symbols = _crypto_candidates() if market == 'crypto' else _stock_candidates(market)[0]
                if not symbols:
                    raise ValueError('Provider returned no candidates')
                data = build_market(market, symbols, days, now,
                    progress=lambda done, total: _history_status.update(symbols_done=done, symbols_total=total))
                with closing(_connect()) as db:
                    for day, payload in data.items():
                        # A provider outage must not erase an earlier successful reconstruction.
                        prior = db.execute('SELECT payload FROM historical WHERE day=? AND market=?', (day,market)).fetchone()
                        if prior:
                            old = json.loads(prior[0])
                            for phase in ('opening', 'closing'):
                                if payload['phases'][phase]['status'] == 'unavailable' and old['phases'][phase]['status'] == 'available':
                                    payload['phases'][phase] = dict(old['phases'][phase], stale=True)
                        db.execute('INSERT OR REPLACE INTO historical VALUES (?,?,?)',
                                   (day, market, json.dumps(payload, allow_nan=False)))
                    db.execute('DELETE FROM historical WHERE day < ?', (min(days).isoformat(),))
                    db.commit()
            except Exception as error:
                logging.getLogger(__name__).exception('Historical archive failed: %s', market)
                _history_status['error'] = f'{market}: {type(error).__name__}: {error}'
        _history_status['last_completed'] = datetime.now(ZoneInfo('UTC')).isoformat()
    finally:
        _history_status.update(running=False, market=None)
        _history_lock.release()


async def history_loop():
    while True:
        await asyncio.to_thread(refresh_history)
        await asyncio.sleep(1800)
