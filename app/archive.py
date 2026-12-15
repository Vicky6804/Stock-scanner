"""Daily saved scans, retained for 30 calendar days in the dashboard timezone."""
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

archive_router = APIRouter()
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "archive.sqlite3"
ZONE = ZoneInfo("Asia/Kolkata")


def _connect():
    DB_PATH.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, saved TEXT NOT NULL, payload TEXT NOT NULL)")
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
        db.commit()
        rows = db.execute("SELECT day,saved FROM daily ORDER BY day DESC").fetchall()
    return dict(timezone=ZONE.key, retention_days=30, days=[dict(day=day, saved_at=saved) for day, saved in rows])


@archive_router.get("/api/archive/{day}")
def archive_day(day: date):
    today = datetime.now(ZONE).date()
    if not today - timedelta(days=29) <= day <= today:
        raise HTTPException(404, "Date outside the retained 30-day window")
    with closing(_connect()) as db:
        row = db.execute("SELECT saved,payload FROM daily WHERE day=?", (day.isoformat(),)).fetchone()
    if row is None:
        raise HTTPException(404, "No scan was collected on this day")
    return dict(day=day.isoformat(), saved_at=row[0], timezone=ZONE.key, scan=json.loads(row[1]))
