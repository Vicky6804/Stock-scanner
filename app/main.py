"""
FastAPI server for the 2026 Ross Cameron Crypto, NSE & US Momentum Scanner.
Run: uvicorn app.main:app --reload
Then open: http://127.0.0.1:8000
"""
from pathlib import Path
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
import time
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import uvicorn

from app.scanner import run_full_scan

app = FastAPI(title="2026 Momentum Scanner (Crypto + NSE + US)")
BASE_DIR = Path(__file__).resolve().parent
SCAN_TTL_SECONDS = 60
_scan_lock = Lock()
_scan_executor = ThreadPoolExecutor(max_workers=1)
_scan_future: Future | None = None
_scan_result: dict | None = None
_scan_expires_at = 0.0


@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/scan")
def api_scan():
    global _scan_future, _scan_result, _scan_expires_at
    with _scan_lock:
        now = time.monotonic()
        if _scan_result is not None and now < _scan_expires_at:
            return {**_scan_result, "cached": True}
        if _scan_future is None:
            _scan_future = _scan_executor.submit(run_full_scan)
        future = _scan_future
    try:
        result = future.result()
    except Exception:
        with _scan_lock:
            if _scan_future is future:
                _scan_future = None
        raise
    with _scan_lock:
        if _scan_future is future:
            _scan_result = result
            _scan_expires_at = time.monotonic() + SCAN_TTL_SECONDS
            _scan_future = None
    return {**result, "cached": False}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)

