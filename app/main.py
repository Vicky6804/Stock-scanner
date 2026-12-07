"""
FastAPI server for the 2026 Ross Cameron Crypto & NSE Momentum Scanner.
Run: uvicorn app.main:app --reload
Then open: http://127.0.0.1:8000
"""
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import uvicorn

from app.scanner import run_full_scan

app = FastAPI(title="2026 Momentum Scanner (Crypto + NSE)")
BASE_DIR = Path(__file__).resolve().parent


@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/scan")
def api_scan():
    return run_full_scan()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)

