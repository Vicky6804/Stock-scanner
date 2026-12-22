"""NSE paper trading: a simulated cash account with an order management system (OMS).

No real orders are ever sent. Market orders fill at the live NSE best ask (buy) or best bid (sell);
limit orders block cash, wait in the order book and fill when the live price reaches the limit.
Every fill pays the NSE charges from app.quant.india_costs. Money is stored in integer paise.
Long only: a sell can only reduce a position you hold.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.quant.india_costs import order_charges

IST = ZoneInfo('Asia/Kolkata')
DATA = Path(__file__).resolve().parent.parent / 'data'
DB_PATH = DATA / 'nse_paper.sqlite3'
SYMBOLS_CACHE = DATA / 'nse_symbols.json'
SYMBOLS_URL = 'https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv'
DEFAULT_CAPITAL = 100_000.0
QUOTE_FRESH_SECONDS = 180
SQUARE_OFF = (15, 20)
SYMBOL = re.compile(r'^[A-Z0-9&-]{1,20}$')

router = APIRouter(prefix='/api/nse/paper')
logger = logging.getLogger(__name__)
_lock = threading.RLock()


# ---------------------------------------------------------------- money
def paise(rupees) -> int:
    return int((Decimal(str(rupees)) * 100).quantize(Decimal('1')))


def rupees(value: int) -> float:
    return round(value / 100, 2)


def charges_paise(side: str, qty: int, price_paise: int, product: str) -> int:
    parts = order_charges(side, qty, Decimal(price_paise) / 100, 'intraday' if product == 'MIS' else 'delivery')
    return paise(parts['total'])


# ---------------------------------------------------------------- storage
SCHEMA = """
CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY CHECK (id = 1), starting_cash INTEGER NOT NULL,
    cash INTEGER NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, placed TEXT NOT NULL, symbol TEXT NOT NULL,
    side TEXT NOT NULL, qty INTEGER NOT NULL, order_type TEXT NOT NULL, product TEXT NOT NULL,
    limit_price INTEGER, blocked INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, fill_price INTEGER,
    charges INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL, time TEXT NOT NULL,
    symbol TEXT NOT NULL, side TEXT NOT NULL, qty INTEGER NOT NULL, price INTEGER NOT NULL, product TEXT NOT NULL,
    charges INTEGER NOT NULL, realized INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS positions (symbol TEXT NOT NULL, product TEXT NOT NULL, qty INTEGER NOT NULL,
    cost INTEGER NOT NULL, opened TEXT NOT NULL, PRIMARY KEY (symbol, product));
"""


def connect(path: Optional[Path] = None):
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    if db.execute('SELECT 1 FROM account').fetchone() is None:
        start = paise(DEFAULT_CAPITAL)
        db.execute('INSERT INTO account VALUES (1, ?, ?, ?)', (start, start, now_ist().isoformat()))
        db.commit()
    return db


def now_ist() -> datetime:
    return datetime.now(IST)


# ---------------------------------------------------------------- symbols and quotes
_symbols = {'at': 0.0, 'rows': []}


def load_symbols():
    """Every NSE-listed equity from the exchange's EQUITY_L list, refreshed daily, cached on disk."""
    with _lock:
        if _symbols['rows'] and time.time() - _symbols['at'] < 86400:
            return _symbols['rows']
    rows = []
    try:
        response = requests.get(SYMBOLS_URL, headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        response.raise_for_status()
        reader = csv.reader(io.StringIO(response.text))
        next(reader)
        for line in reader:
            if len(line) >= 3 and SYMBOL.match(line[0].strip()):
                rows.append(dict(symbol=line[0].strip(), name=line[1].strip(), series=line[2].strip()))
        if len(rows) < 1000:
            raise ValueError('NSE equity list looks incomplete')
        DATA.mkdir(parents=True, exist_ok=True)
        SYMBOLS_CACHE.write_text(json.dumps(rows), encoding='utf-8')
    except Exception:
        logger.warning('NSE equity list download failed; using cached copy', exc_info=True)
        if SYMBOLS_CACHE.exists():
            rows = json.loads(SYMBOLS_CACHE.read_text(encoding='utf-8'))
    with _lock:
        if rows:
            _symbols.update(at=time.time(), rows=rows)
        return _symbols['rows']


_quote_cache: dict = {}
_client = {'session': None, 'at': 0.0}
_client_lock = threading.Lock()


def _nse_session():
    from app.nse_session import NSEClient, ROOT
    with _client_lock:
        if _client['session'] is None or time.time() - _client['at'] > 300:
            client = NSEClient()
            client.session.get(ROOT, timeout=(4, 8)).raise_for_status()
            _client.update(session=client, at=time.time())
        return _client['session']


def _nse_quote(symbol):
    from app.nse_session import number, stamp
    raw = _nse_session().quote(symbol)
    if raw.get('metaData', {}).get('symbol') != symbol:
        raise ValueError('NSE returned a different symbol')
    trade, meta, book = raw.get('tradeInfo', {}), raw.get('metaData', {}), raw.get('orderBook', {})
    ltp, previous = number(trade.get('lastPrice')), number(meta.get('previousClose'))
    if not ltp or ltp <= 0:
        raise ValueError('No last price')
    bid, ask = number(book.get('buyPrice1')), number(book.get('sellPrice1'))
    observed = stamp(raw.get('lastUpdateTime'))
    return dict(symbol=symbol, name=meta.get('companyName') or symbol, ltp=ltp, previous_close=previous,
                change_pct=round((ltp / previous - 1) * 100, 2) if previous else number(meta.get('pChange')),
                bid=bid if bid and bid > 0 else None, ask=ask if ask and ask > 0 else None,
                as_of=observed.isoformat() if observed else None, source='NSE live quote')


def _yahoo_quote(symbol):
    body = requests.get(f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.NS',
                        params=dict(interval='1m', range='1d'), headers={'User-Agent': 'Mozilla/5.0'}, timeout=8).json()
    meta = body['chart']['result'][0]['meta']
    ltp, previous = float(meta['regularMarketPrice']), float(meta.get('chartPreviousClose') or 0)
    return dict(symbol=symbol, name=meta.get('longName') or symbol, ltp=ltp, previous_close=previous or None,
                change_pct=round((ltp / previous - 1) * 100, 2) if previous else None, bid=None, ask=None,
                as_of=datetime.fromtimestamp(meta['regularMarketTime'], IST).isoformat(),
                source='Yahoo Finance (NSE quote unavailable)')


def get_quote(symbol: str, max_age: float = 3.0):
    """Live quote: NSE first, Yahoo as a fallback. `fresh` means traded in the last 3 minutes of a session."""
    symbol = symbol.upper()
    if not SYMBOL.match(symbol):
        raise HTTPException(422, 'Use an NSE symbol such as TCS')
    cached = _quote_cache.get(symbol)
    if cached and time.time() - cached[0] < max_age:
        return cached[1]
    try:
        quote = _nse_quote(symbol)
    except Exception:
        logger.debug('NSE quote failed for %s', symbol, exc_info=True)
        with _client_lock:
            _client['session'] = None
        try:
            quote = _yahoo_quote(symbol)
        except Exception:
            raise HTTPException(502, f'No live quote available for {symbol}') from None
    now = now_ist()
    observed = datetime.fromisoformat(quote['as_of']) if quote['as_of'] else None
    quote['market_open'] = market_open(now)
    quote['fresh'] = bool(quote['market_open'] and observed and (now - observed).total_seconds() <= QUOTE_FRESH_SECONDS)
    if len(_quote_cache) > 500:
        _quote_cache.clear()
    _quote_cache[symbol] = (time.time(), quote)
    return quote


def market_open(now: datetime) -> bool:
    return now.weekday() < 5 and (9, 15) <= (now.hour, now.minute) < (15, 30)


def fill_price(side: str, quote) -> float:
    """Marketable price: buy at the best ask, sell at the best bid, else the last price."""
    return (quote['ask'] if side == 'BUY' else quote['bid']) or quote['ltp']


# ---------------------------------------------------------------- engine
def _available(db) -> int:
    cash = db.execute('SELECT cash FROM account').fetchone()['cash']
    blocked = db.execute("SELECT COALESCE(SUM(blocked), 0) FROM orders WHERE status = 'OPEN'").fetchone()[0]
    return cash - blocked


def _held(db, symbol, product) -> int:
    row = db.execute('SELECT qty FROM positions WHERE symbol = ? AND product = ?', (symbol, product)).fetchone()
    pending = db.execute("SELECT COALESCE(SUM(qty), 0) FROM orders WHERE status = 'OPEN' AND side = 'SELL' "
                         "AND symbol = ? AND product = ?", (symbol, product)).fetchone()[0]
    return (row['qty'] if row else 0) - pending


def execute(db, order_id: int, price: int, when: datetime, note: str = ''):
    """Fill an order completely at `price` (paise): move cash, update the position, record the trade."""
    order = db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    qty, side, product, symbol = order['qty'], order['side'], order['product'], order['symbol']
    fee = charges_paise(side.lower(), qty, price, product)
    value = qty * price
    position = db.execute('SELECT * FROM positions WHERE symbol = ? AND product = ?', (symbol, product)).fetchone()
    realized = 0
    if side == 'BUY':
        db.execute('UPDATE account SET cash = cash - ?', (value + fee,))
        if position:
            db.execute('UPDATE positions SET qty = qty + ?, cost = cost + ? WHERE symbol = ? AND product = ?',
                       (qty, value, symbol, product))
        else:
            db.execute('INSERT INTO positions VALUES (?, ?, ?, ?, ?)', (symbol, product, qty, value, when.isoformat()))
    else:
        if not position or position['qty'] < qty:
            raise ValueError('Sell quantity exceeds the position')
        cost_out = round(position['cost'] * qty / position['qty'])
        realized = value - cost_out
        db.execute('UPDATE account SET cash = cash + ?', (value - fee,))
        if position['qty'] == qty:
            db.execute('DELETE FROM positions WHERE symbol = ? AND product = ?', (symbol, product))
        else:
            db.execute('UPDATE positions SET qty = qty - ?, cost = cost - ? WHERE symbol = ? AND product = ?',
                       (qty, cost_out, symbol, product))
    db.execute("UPDATE orders SET status = 'COMPLETE', fill_price = ?, charges = ?, blocked = 0, updated = ?, "
               "note = CASE WHEN ? = '' THEN note ELSE ? END WHERE id = ?",
               (price, fee, when.isoformat(), note, note, order_id))
    db.execute('INSERT INTO trades (order_id, time, symbol, side, qty, price, product, charges, realized) '
               'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', (order_id, when.isoformat(), symbol, side, qty, price, product, fee, realized))


class OrderRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    side: Literal['BUY', 'SELL']
    qty: int = Field(gt=0, le=1_000_000)
    order_type: Literal['MARKET', 'LIMIT'] = 'MARKET'
    product: Literal['MIS', 'CNC'] = 'MIS'
    limit_price: Optional[float] = Field(default=None, gt=0, le=10_000_000)


def place_order(req: OrderRequest, quote=None, now: Optional[datetime] = None, db_path: Optional[Path] = None):
    now = now or now_ist()
    symbol = req.symbol.upper().removesuffix('.NS')
    quote = quote or get_quote(symbol)
    if req.order_type == 'LIMIT':
        if req.limit_price is None:
            raise HTTPException(422, 'Enter a limit price')
        limit = paise(req.limit_price)
        if limit % 5:
            raise HTTPException(422, 'Limit price must be a multiple of ₹0.05 (NSE tick size)')
    else:
        if not quote['fresh']:
            raise HTTPException(409, 'Market is closed or the live quote is stale. Place a LIMIT order instead; '
                                     'it waits in the order book and fills when the price reaches it.')
        limit = None
    if req.product == 'MIS' and req.side == 'BUY' and (now.hour, now.minute) >= SQUARE_OFF and market_open(now):
        raise HTTPException(409, 'Intraday (MIS) buying stops at 15:20. Use Delivery (CNC).')
    with _lock, closing(connect(db_path)) as db:
        placed = now.isoformat()
        if req.side == 'SELL':
            held = _held(db, symbol, req.product)
            if req.qty > held:
                raise HTTPException(409, f'You can sell at most {max(held, 0)} {symbol} ({req.product}). '
                                         'Short selling is not supported in paper trading.')
            blocked = 0
        else:
            reference = limit if limit is not None else paise(fill_price('BUY', quote))
            need = req.qty * reference + charges_paise('buy', req.qty, reference, req.product)
            available = _available(db)
            if need > available:
                raise HTTPException(409, f'Insufficient balance: need ₹{rupees(need):,.2f}, available ₹{rupees(available):,.2f}')
            blocked = need if limit is not None else 0
        cursor = db.execute('INSERT INTO orders (placed, symbol, side, qty, order_type, product, limit_price, blocked, status, updated) '
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)",
                            (placed, symbol, req.side, req.qty, req.order_type, req.product, limit, blocked, placed))
        order_id = cursor.lastrowid
        if limit is None:
            execute(db, order_id, paise(fill_price(req.side, quote)), now)
        db.commit()
    if limit is not None:
        match_open_orders(now=now, quotes={symbol: quote}, db_path=db_path)
    with closing(connect(db_path)) as db:
        return order_view(db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone())


def estimate(req: OrderRequest, quote=None, db_path: Optional[Path] = None):
    """What the order would cost or return right now, and the balance afterwards."""
    symbol = req.symbol.upper().removesuffix('.NS')
    quote = quote or get_quote(symbol)
    if req.order_type == 'LIMIT' and req.limit_price:
        price = paise(req.limit_price)
    else:
        price = paise(fill_price(req.side, quote))
    fee = charges_paise(req.side.lower(), req.qty, price, req.product)
    value = req.qty * price
    with closing(connect(db_path)) as db:
        available = _available(db)
        sellable = max(_held(db, symbol, req.product), 0)
    after = available - value - fee if req.side == 'BUY' else available + value - fee
    return dict(symbol=symbol, price=rupees(price), value=rupees(value), charges=rupees(fee),
                total=rupees(value + fee if req.side == 'BUY' else value - fee), available=rupees(available),
                balance_after=rupees(after), sellable=sellable, quote=quote,
                max_buy_qty=max(0, available // (price + max(1, fee // max(req.qty, 1)))) if price else 0)


def limit_fill(order, quote):
    """Fill price in paise if a fresh quote makes the limit order marketable, else None."""
    if not quote.get('fresh'):
        return None
    market = paise(fill_price(order['side'], quote))
    limit = order['limit_price']
    if order['side'] == 'BUY' and market <= limit:
        return market
    if order['side'] == 'SELL' and market >= limit:
        return market
    return None


def match_open_orders(now: Optional[datetime] = None, quotes=None, db_path: Optional[Path] = None):
    """Fill marketable limit orders; square off intraday positions from 15:20. Returns fills made."""
    now = now or now_ist()
    fills = 0
    with _lock, closing(connect(db_path)) as db:
        orders = [dict(r) for r in db.execute("SELECT * FROM orders WHERE status = 'OPEN' ORDER BY id")]
        after_cutoff = (now.hour, now.minute) >= SQUARE_OFF
        today = now.date().isoformat()
        # Intraday positions close from 15:20, and any carried past their own day close at the next check.
        mis = [dict(r) for r in db.execute("SELECT * FROM positions WHERE product = 'MIS'")
               if after_cutoff or r['opened'][:10] < today]
        symbols = {o['symbol'] for o in orders} | {p['symbol'] for p in mis}
        quotes = quotes if quotes is not None else {}
        for symbol in symbols - set(quotes):
            try:
                quotes[symbol] = get_quote(symbol)
            except HTTPException:
                continue
        for order in orders:
            quote = quotes.get(order['symbol'])
            price = limit_fill(order, quote) if quote else None
            if price is not None:
                execute(db, order['id'], price, now)
                fills += 1
        for position in mis:
            quote = quotes.get(position['symbol'])
            if not quote:
                continue
            for open_sell in db.execute("SELECT id FROM orders WHERE status = 'OPEN' AND side = 'SELL' AND symbol = ? "
                                        "AND product = 'MIS'", (position['symbol'],)).fetchall():
                db.execute("UPDATE orders SET status = 'CANCELLED', updated = ?, note = 'Cancelled for square-off' "
                           'WHERE id = ?', (now.isoformat(), open_sell['id']))
            cursor = db.execute('INSERT INTO orders (placed, symbol, side, qty, order_type, product, status, updated, note) '
                                "VALUES (?, ?, 'SELL', ?, 'MARKET', 'MIS', 'OPEN', ?, 'Auto square-off 15:20')",
                                (now.isoformat(), position['symbol'], position['qty'], now.isoformat()))
            execute(db, cursor.lastrowid, paise(fill_price('SELL', quote)), now)
            fills += 1
        db.commit()
    return fills


def order_view(o) -> dict:
    o = dict(o)
    return dict(o, limit_price=rupees(o['limit_price']) if o['limit_price'] is not None else None,
                fill_price=rupees(o['fill_price']) if o['fill_price'] is not None else None,
                blocked=rupees(o['blocked']), charges=rupees(o['charges']))


def cancel_order(order_id: int, db_path: Optional[Path] = None):
    with _lock, closing(connect(db_path)) as db:
        row = db.execute('SELECT status FROM orders WHERE id = ?', (order_id,)).fetchone()
        if row is None:
            raise HTTPException(404, 'Order not found')
        if row['status'] != 'OPEN':
            raise HTTPException(409, f"Order is already {row['status'].lower()}")
        db.execute("UPDATE orders SET status = 'CANCELLED', blocked = 0, updated = ? WHERE id = ?",
                   (now_ist().isoformat(), order_id))
        db.commit()
    return dict(ok=True)


def snapshot(quotes=None, db_path: Optional[Path] = None):
    """Funds, positions with live P&L, order book and trade book."""
    with closing(connect(db_path)) as db:
        account = dict(db.execute('SELECT * FROM account').fetchone())
        positions = [dict(r) for r in db.execute('SELECT * FROM positions ORDER BY opened')]
        orders = [dict(r) for r in db.execute('SELECT * FROM orders ORDER BY id DESC LIMIT 300')]
        trades = [dict(r) for r in db.execute('SELECT * FROM trades ORDER BY id DESC LIMIT 300')]
        totals = db.execute('SELECT COALESCE(SUM(realized), 0), COALESCE(SUM(charges), 0), COUNT(*) FROM trades').fetchone()
        blocked = db.execute("SELECT COALESCE(SUM(blocked), 0) FROM orders WHERE status = 'OPEN'").fetchone()[0]
    quotes = quotes if quotes is not None else {}
    for p in positions:
        if p['symbol'] not in quotes:
            try:
                quotes[p['symbol']] = get_quote(p['symbol'])
            except HTTPException:
                pass
    invested = market_value = unrealized = 0
    rows = []
    for p in positions:
        quote = quotes.get(p['symbol'])
        ltp = paise(quote['ltp']) if quote else round(p['cost'] / p['qty'])
        value = p['qty'] * ltp
        pnl = value - p['cost']
        invested += p['cost']
        market_value += value
        unrealized += pnl
        rows.append(dict(symbol=p['symbol'], product=p['product'], qty=p['qty'], avg_price=round(p['cost'] / p['qty'] / 100, 2),
                         ltp=rupees(ltp), invested=rupees(p['cost']), value=rupees(value), pnl=rupees(pnl),
                         pnl_pct=round(pnl / p['cost'] * 100, 2) if p['cost'] else 0.0,
                         day_change_pct=quote.get('change_pct') if quote else None, opened=p['opened'],
                         quote_source=quote['source'] if quote else 'No quote (cost shown)'))
    realized, charges, trade_count = totals
    equity = account['cash'] + market_value
    money = lambda v: rupees(v)
    return dict(
        funds=dict(starting_capital=money(account['starting_cash']), cash=money(account['cash']), blocked=money(blocked),
                   available=money(account['cash'] - blocked), invested=money(invested), market_value=money(market_value),
                   unrealized_pnl=money(unrealized), realized_pnl=money(realized), charges=money(charges),
                   net_pnl=money(equity - account['starting_cash']), equity=money(equity),
                   return_pct=round((equity / account['starting_cash'] - 1) * 100, 2), trades=trade_count,
                   since=account['created']),
        positions=rows,
        orders=[order_view(o) for o in orders],
        trades=[dict(t, price=rupees(t['price']), charges=rupees(t['charges']), realized=rupees(t['realized']),
                     value=rupees(t['qty'] * t['price'])) for t in trades],
        market_open=market_open(now_ist()), as_of=now_ist().isoformat(),
        note='Paper trading only: simulated fills at live NSE bid/ask, real NSE charges, no orders are sent.')


def reset_account(capital: float, db_path: Optional[Path] = None):
    with _lock, closing(connect(db_path)) as db:
        for table in ('orders', 'trades', 'positions', 'account'):
            db.execute(f'DELETE FROM {table}')
        db.execute("DELETE FROM sqlite_sequence WHERE name IN ('orders', 'trades')")
        start = paise(capital)
        db.execute('INSERT INTO account VALUES (1, ?, ?, ?)', (start, start, now_ist().isoformat()))
        db.commit()


# ---------------------------------------------------------------- background matcher
def _loop():
    while True:
        time.sleep(10)
        try:
            now = now_ist()
            if market_open(now) or (15, 20) <= (now.hour, now.minute) < (16, 0):
                match_open_orders(now)
        except Exception:
            logger.warning('Paper order matching failed', exc_info=True)


_started = False


def start_matcher():
    global _started
    with _lock:
        if not _started:
            threading.Thread(target=_loop, name='nse-paper-matcher', daemon=True).start()
            _started = True


# ---------------------------------------------------------------- API
@router.get('/symbols')
def api_symbols():
    rows = load_symbols()
    return dict(count=len(rows), symbols=rows, source='NSE EQUITY_L list (all listed equities)')


@router.get('/quote/{symbol}')
def api_quote(symbol: str):
    return get_quote(symbol)


@router.get('/state')
def api_state():
    start_matcher()
    match_open_orders()
    return snapshot()


@router.post('/orders')
def api_place(req: OrderRequest):
    start_matcher()
    order = place_order(req)
    return dict(order=order, state=snapshot())


@router.post('/estimate')
def api_estimate(req: OrderRequest):
    return estimate(req)


@router.delete('/orders/{order_id}')
def api_cancel(order_id: int):
    cancel_order(order_id)
    return snapshot()


class ResetRequest(BaseModel):
    capital: float = Field(default=DEFAULT_CAPITAL, ge=1000, le=1_000_000_000)


@router.post('/reset')
def api_reset(req: ResetRequest):
    reset_account(req.capital)
    return snapshot()
