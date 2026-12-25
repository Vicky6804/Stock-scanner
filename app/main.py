"""HTTP dashboard and nonblocking, single-process snapshot cache."""
from contextlib import asynccontextmanager
import asyncio
from contextlib import closing, suppress
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
import logging
import time
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from app.charts import chart_router
from app.gainers import gainers_router
from app.market_overview import market_overview_router
from app.research import research_router
from app.scanner import run_full_scan
from app.trade_context import trade_context_router
from app.strategy import strategy_router
from app.paper import paper_router, paper_loop
from app.archive import archive_router, save_scan, history_loop
from app.nse_session import router as nse_session_router
from app.nse_algo import router as nse_algo_router
from app.nse_desk import router as nse_desk_router
from app.nse_paper import router as nse_paper_router
from app.nse_practice import router as nse_practice_router
from app.quant.api import quant_router
from app.quant import stream as quant_stream  # Register read-only stream before including its router.
from app.quant import scanner as quant_scanner
from app.quant import validation_registry as quant_validation_registry
from app.quant import overview as quant_overview
from app.quant import labs_api as quant_labs
from app.quant import cross_section as quant_cross_section
from app.quant import stat_arb as quant_stat_arb
from app.quant import derivatives as quant_derivatives
from app.quant import portfolio_manager as quant_portfolio_manager
from app.quant import paper_trading as quant_paper_trading
from app.quant import paper_portfolio as quant_paper_portfolio  # noqa: F401  (registers routes)
from app.quant import notify as quant_notify
from app.quant import journal as quant_journal
from app.quant import monitoring as quant_monitoring
from app.quant import perp_backtest as quant_perp_backtest
from app.quant import orderflow as quant_orderflow
from app.quant import vector_explore as quant_vector_explore
from app.quant import holdout as quant_holdout
from app.quant import risk_tools as quant_risk_tools
from app.quant import multi_asset as quant_multi_asset
from app.quant import factor_api as quant_factor_api
from app.quant import strategy_registry as quant_strategy_registry
from app.quant import strategy_preview as quant_strategy_preview
from app.quant import backtest_api as quant_backtest_api
from app.quant import performance_api as quant_performance_api
from app.quant import validation_api as quant_validation_api
from app.quant import walk_forward_api as quant_walk_forward_api
from app.quant import optimizer_api as quant_optimizer_api
from app.quant import parameter_walk_forward_api as quant_parameter_walk_forward_api
from app.quant import scenario_api as quant_scenario_api
from app.quant import stress_api as quant_stress_api
from app.quant import multiple_testing_api as quant_multiple_testing_api
from app.quant import mean_evidence_api as quant_mean_evidence_api

BASE_DIR = Path(__file__).resolve().parent
SCAN_TTL_SECONDS = 60
MAX_STALE_SECONDS = 900
_scan_lock = Lock()
_scan_executor = ThreadPoolExecutor(max_workers=1)
_scan_future = None
_scan_result = None
_scan_expires_at = 0.0
_last_good = {}

def _refresh():
    global _scan_result, _scan_expires_at
    try:
        result = run_full_scan()
        now = time.time()
        status = {}
        with _scan_lock:
            for market in ('crypto', 'indian_stocks', 'us_stocks'):
                for kind in ('momentum', 'gainers'):
                    key = (kind, market)
                    target = result if kind == 'momentum' else result['gainers']['markets']
                    errors = result['errors'] if kind == 'momentum' else result['gainers']['errors']
                    failed = market in errors
                    if not failed:
                        _last_good[key] = (target[market], now)
                    previous = _last_good.get(key)
                    stale = bool(failed and previous and now - previous[1] <= MAX_STALE_SECONDS)
                    if stale:
                        target[market] = previous[0]
                    status[f'{kind}:{market}'] = dict(state='stale' if stale else 'error' if failed else 'ok',
                        last_success=datetime.fromtimestamp(previous[1], timezone.utc).isoformat() if previous else None,
                        message=errors.get(market))
            result['status'] = status
            _scan_result = result
            _scan_expires_at = time.monotonic() + (15 if result['errors'] or result['gainers']['errors'] else SCAN_TTL_SECONDS)
        save_scan(result)
    except Exception:
        logging.getLogger(__name__).exception('Snapshot refresh failed')

def _start_refresh():
    global _scan_future
    if _scan_future is None or _scan_future.done():
        _scan_future = _scan_executor.submit(_refresh)


async def scheduled_scans():
    while True:
        await asyncio.sleep(SCAN_TTL_SECONDS)
        with _scan_lock:
            if time.monotonic() >= _scan_expires_at:
                _start_refresh()

@asynccontextmanager
async def lifespan(app):
    with closing(quant_validation_registry.validation_db()) as db:
        interrupted = quant_validation_registry.reconcile_interrupted(db)
    if interrupted:
        logging.getLogger(__name__).warning('Closed %d interrupted research job(s) at startup: %s', len(interrupted), interrupted)
    with _scan_lock:
        _start_refresh()
    paper_task = asyncio.create_task(paper_loop())
    scan_task = asyncio.create_task(scheduled_scans())
    history_task = asyncio.create_task(history_loop())
    quant_paper_task = asyncio.create_task(quant_paper_trading.scheduler())
    alert_task = asyncio.create_task(quant_notify.watcher())
    try:
        yield
    finally:
        paper_task.cancel()
        scan_task.cancel()
        history_task.cancel()
        quant_paper_task.cancel()
        alert_task.cancel()
        with suppress(asyncio.CancelledError):
            await alert_task
        with suppress(asyncio.CancelledError):
            await quant_paper_task
        with suppress(asyncio.CancelledError):
            await paper_task
        with suppress(asyncio.CancelledError):
            await scan_task
        with suppress(asyncio.CancelledError):
            await history_task
        _scan_executor.shutdown(wait=False, cancel_futures=True)

app = FastAPI(title='Momentum Desk', lifespan=lifespan)
app.middleware('http')(quant_monitoring.latency_middleware)
class FreshStatic(StaticFiles):
    """Browsers check for a newer file each time (a cheap 304), so an updated page never mixes with old scripts."""
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers['Cache-Control'] = 'no-cache'
        return response


app.mount('/static', FreshStatic(directory=BASE_DIR / 'static'), name='static')
app.include_router(chart_router)
app.include_router(gainers_router)
app.include_router(market_overview_router)
app.include_router(research_router)
app.include_router(trade_context_router)
app.include_router(strategy_router)
app.include_router(paper_router)
app.include_router(archive_router)
app.include_router(nse_session_router)
app.include_router(quant_router)
app.include_router(nse_algo_router)
app.include_router(nse_desk_router)
app.include_router(nse_paper_router)
app.include_router(nse_practice_router)

def _page(name):
    # never served from an old browser copy: an old page with new scripts shows up empty
    return HTMLResponse((BASE_DIR / 'static' / name).read_text(encoding='utf-8'), headers={'Cache-Control': 'no-cache'})


@app.get('/', response_class=HTMLResponse)
def home():
    return _page('index.html')

@app.get('/lab', response_class=HTMLResponse)
def research_terminal():
    return _page('quant.html')

@app.get('/nse', response_class=HTMLResponse)
def nse_studio():
    return _page('nse.html')

@app.get('/nse/practice', response_class=HTMLResponse)
def nse_practice_page():
    return _page('nse.html')  # the same page; nse-practice.js feeds it a past day

@app.get('/nse/paper-admin', response_class=HTMLResponse)
def nse_paper_admin():
    return _page('paper-admin.html')

@app.get('/health')
def health():
    return {'status': 'ok', 'snapshot_available': _scan_result is not None}

@app.get('/api/scan')
def api_scan():
    with _scan_lock:
        expired = time.monotonic() >= _scan_expires_at
        if expired or _scan_result is None:
            _start_refresh()
        refreshing = _scan_future is not None and not _scan_future.done()
        if _scan_result is None:
            return dict(loading=True, refreshing=refreshing, crypto=[], indian_stocks=[], us_stocks=[], errors={}, gainers={'markets': {}, 'errors': {}})
        result = {**_scan_result, 'cached': True, 'refreshing': refreshing, 'loading': False}
        # A stalled refresh must never leave an old snapshot presented as current.
        age = time.time() - datetime.fromisoformat(result['timestamp'].replace('Z', '+00:00')).timestamp()
        if age > MAX_STALE_SECONDS:
            return dict(loading=False, refreshing=refreshing, expired=True, timestamp=result['timestamp'], crypto=[], indian_stocks=[], us_stocks=[], errors={m:'Snapshot expired' for m in ('crypto','indian_stocks','us_stocks')}, gainers={'markets':{}, 'errors':{m:'Snapshot expired' for m in ('crypto','indian_stocks','us_stocks')}})
        return result
