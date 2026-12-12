"""Durable forward paper sessions. Fills are simulated from appended provider bars."""

import asyncio
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
from threading import Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.charts import get_chart
from app.strategy import StrategyRequest, closed_bars, simulate


paper_router = APIRouter()
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "paper.sqlite3"
logger = logging.getLogger(__name__)
_lock = Lock()
MAX_BARS = 20000


def _now():
    return datetime.now(timezone.utc)


def _db():
    DB_PATH.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS paper_runs (
        id TEXT PRIMARY KEY, status TEXT NOT NULL, created TEXT NOT NULL,
        updated TEXT NOT NULL, config TEXT NOT NULL, bars TEXT NOT NULL,
        metadata TEXT NOT NULL, result TEXT NOT NULL, message TEXT
    )""")
    db.commit()
    return db


def _provider(request):
    interval = request.interval
    history_range = "3mo" if interval == "1d" else "1d" if request.market == "crypto" and interval == "1m" else "5d"
    chart = get_chart(request.market, request.symbol, history_range, interval, None, None)
    now = _now()
    bars = closed_bars(chart["points"], chart["interval"], now, chart["timezone"])
    if not bars:
        raise HTTPException(422, "No completed provider candles are available")
    return chart, bars


def _summary(row, detail=False):
    config, metadata, result = (json.loads(row[key]) for key in ("config", "metadata", "result"))
    data = dict(id=row["id"], status=row["status"], created_at=row["created"], updated_at=row["updated"],
                market=config["market"], symbol=metadata["symbol"], interval=config["interval"],
                name=config["settings"]["name"], currency=metadata["currency"], source=metadata["source"],
                message=row["message"], last_bar=metadata.get("last_bar"), metrics=result["metrics"],
                open_position=result["open_position"], pending_signal=result["pending_signal"],
                guard_state=result["guard_state"], trades=len(result["trades"]))
    if detail:
        data.update(config=config, result=result)
    return data


def _compute(request, bars, metadata, created, finalize=False):
    result = simulate(bars, request.settings, request.market, request.interval, metadata["timezone"],
                      trading_start=metadata["trading_start"], finalize=finalize,
                      earliest_entry=datetime.fromisoformat(created))
    result["equity_curve"] = result["equity_curve"][metadata["trading_start"]:]
    result["metrics"]["marked_equity"] = result["equity_curve"][-1]["equity"]
    return result


@paper_router.post("/api/paper/start")
def start_paper(request: StrategyRequest):
    if request.range == "custom":
        raise HTTPException(422, "Forward paper runs use current provider bars. Choose a preset range.")
    if request.interval == "1d" and (request.settings.session_exit or request.settings.vwap_filter):
        raise HTTPException(422, "Daily paper runs require session exit and VWAP rules to be disabled.")
    with _lock, closing(_db()) as db:
        if db.execute("SELECT id FROM paper_runs WHERE status='running'").fetchone():
            raise HTTPException(409, "Stop the active paper session before starting another.")
    chart, bars = _provider(request)
    warmup = max(request.settings.slow + request.settings.signal,
                 request.settings.atr_period, request.settings.volume_period + 1,
                 request.settings.rsi_period + 1, request.settings.breakout_period + 1)
    if len(bars) < warmup:
        raise HTTPException(422, f"Paper run needs at least {warmup} completed bars for these indicator settings.")
    created = _now().isoformat()
    identifier = uuid4().hex
    metadata = {key: chart[key] for key in ("symbol", "timezone", "currency", "source")}
    metadata.update(trading_start=len(bars) - 1, last_bar=bars[-1]["time"])
    result = _compute(request, bars, metadata, created)
    with _lock, closing(_db()) as db:
        if db.execute("SELECT id FROM paper_runs WHERE status='running'").fetchone():
            raise HTTPException(409, "Another paper session was started.")
        db.execute("INSERT INTO paper_runs VALUES (?,?,?,?,?,?,?,?,?)",
                   (identifier, "running", created, created, request.model_dump_json(), json.dumps(bars),
                    json.dumps(metadata), json.dumps(result), "Waiting for future completed bars."))
        db.commit()
        row = db.execute("SELECT * FROM paper_runs WHERE id=?", (identifier,)).fetchone()
    return _summary(row)


def _refresh_one(identifier):
    # Source requests stay outside the lock so pages and stop controls remain responsive.
    with _lock, closing(_db()) as db:
        row = db.execute("SELECT * FROM paper_runs WHERE id=?", (identifier,)).fetchone()
    if row is None or row["status"] != "running":
        return
    request = StrategyRequest.model_validate_json(row["config"])
    stored = json.loads(row["bars"])
    metadata = json.loads(row["metadata"])
    try:
        _, fetched = _provider(request)
        if fetched[0]["time"] > stored[-1]["time"]:
            raise ValueError("Provider history no longer overlaps the stored session. Start a new paper run after reviewing the gap.")
        existing = {bar["time"] for bar in stored}
        appended = [bar for bar in fetched if bar["time"] not in existing and bar["time"] > stored[-1]["time"]]
        bars = stored + appended
        if len(bars) > MAX_BARS:
            raise ValueError("Paper run reached its 20,000-bar capacity. Stop and export it before starting a new run.")
        result = _compute(request, bars, metadata, row["created"])
        metadata["last_bar"] = bars[-1]["time"]
        status = "halted" if result["halted"] else "running"
        message = "Drawdown circuit breaker stopped this paper run." if result["halted"] else (
            f"Processed {len(appended)} new completed bars." if appended else "No new completed bars. Last observed time is shown.")
    except ValueError as error:
        status, message = "needs_review", str(error)
        result, bars = json.loads(row["result"]), stored
    except Exception:
        logger.warning("Paper provider unavailable for %s", identifier, exc_info=True)
        status, message = "running", "Provider unavailable. Stored paper history retained. Retrying in one minute."
        result, bars = json.loads(row["result"]), stored
    with _lock, closing(_db()) as db:
        # A stop made during a slow provider call always wins.
        db.execute("""UPDATE paper_runs SET status=?, updated=?, bars=?, metadata=?, result=?, message=?
                      WHERE id=? AND status='running'""",
                   (status, _now().isoformat(), json.dumps(bars), json.dumps(metadata),
                    json.dumps(result), message, identifier))
        db.commit()


def refresh_paper_runs():
    with _lock, closing(_db()) as db:
        identifiers = [row["id"] for row in db.execute("SELECT id FROM paper_runs WHERE status='running'")]
    for identifier in identifiers:
        _refresh_one(identifier)


async def paper_loop():
    while True:
        try:
            await asyncio.to_thread(refresh_paper_runs)
        except Exception:
            logger.exception("Paper scheduler failed")
        await asyncio.sleep(60)


@paper_router.get("/api/paper")
def list_paper():
    with _lock, closing(_db()) as db:
        rows = db.execute("SELECT * FROM paper_runs ORDER BY created DESC LIMIT 20").fetchall()
    return dict(runs=[_summary(row) for row in rows],
                execution="Paper fills modeled after each completed candle. Runs have separate capital.",
                cadence_seconds=60)


@paper_router.get("/api/paper/{identifier}")
def get_paper(identifier: str):
    with _lock, closing(_db()) as db:
        row = db.execute("SELECT * FROM paper_runs WHERE id=?", (identifier,)).fetchone()
    if row is None:
        raise HTTPException(404, "Paper session not found")
    return _summary(row, detail=True)


@paper_router.post("/api/paper/{identifier}/stop")
def stop_paper(identifier: str):
    with _lock, closing(_db()) as db:
        row = db.execute("SELECT * FROM paper_runs WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise HTTPException(404, "Paper session not found")
        if row["status"] != "stopped":
            request = StrategyRequest.model_validate_json(row["config"])
            result = _compute(request, json.loads(row["bars"]), json.loads(row["metadata"]), row["created"], finalize=True)
            for trade in result["trades"]:
                if trade["reason"] == "End of sample":
                    trade["reason"] = "Paper stop at last observed close"
            db.execute("UPDATE paper_runs SET status='stopped', result=?, updated=?, message=? WHERE id=?",
                       (json.dumps(result), _now().isoformat(),
                        "Stopped. Any open paper position was closed at the last stored candle close.", identifier))
            db.commit()
            row = db.execute("SELECT * FROM paper_runs WHERE id=?", (identifier,)).fetchone()
    return _summary(row, detail=True)
