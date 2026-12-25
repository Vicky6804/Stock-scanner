"""NSE paper trading: a simulated cash account with an order management system (OMS).

No real orders are ever sent. Market orders fill at the live NSE best ask (buy) or best bid (sell);
limit orders block margin, wait in the order book and fill when the live price reaches the limit.
Intraday (MIS) positions block value / leverage as margin and may be short; delivery (CNC) is fully paid and long only.
Every fill pays the configured charges (app.nse_charges). Money is stored in integer paise.
Every rule (leverage, shorts, square-off time, charges, fills, risk limits) is a PaperSettings field set on the admin page.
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

from app.nse_charges import ChargesConfig, charges as charge_parts, describe as describe_charges
from app.nse_ticks import on_tick, round_tick, tick_size

IST = ZoneInfo('Asia/Kolkata')
DATA = Path(__file__).resolve().parent.parent / 'data'
DB_PATH = DATA / 'nse_paper.sqlite3'
SYMBOLS_CACHE = DATA / 'nse_symbols.json'
SYMBOLS_URL = 'https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv'
DEFAULT_CAPITAL = 100_000.0
QUOTE_FRESH_SECONDS = 180
SYMBOL = re.compile(r'^[A-Z0-9&-]{1,20}$')

router = APIRouter(prefix='/api/nse/paper')
logger = logging.getLogger(__name__)
_lock = threading.RLock()


# ---------------------------------------------------------------- money
def paise(rupees) -> int:
    return int((Decimal(str(rupees)) * 100).quantize(Decimal('1')))


def rupees(value: int) -> float:
    return round(value / 100, 2)


def charges_paise(side: str, qty: int, price_paise: int, product: str, cfg: Optional[ChargesConfig] = None) -> int:
    parts = charge_parts(side, qty, Decimal(price_paise) / 100, 'intraday' if product == 'MIS' else 'delivery', cfg or ChargesConfig())
    return paise(parts['total'])


# ---------------------------------------------------------------- settings (the admin page)
class FillSlippage(BaseModel):
    enabled: bool = False
    unit: Literal['points', 'percent'] = 'percent'
    value: float = Field(0.02, ge=0, le=100)


class PaperSettings(BaseModel):
    trading_enabled: bool = True                     # off = every new order is rejected (kill switch)
    mis_leverage: float = Field(5, ge=1, le=20)      # intraday exposure per ₹ of margin; delivery is always 1x
    allow_short: bool = True                         # intraday (MIS) short selling
    square_off: str = Field('15:20', pattern=r'^(09|1[0-5]):[0-5]\d$')   # MIS auto square-off and new-MIS cut-off
    fill_at: Literal['bid_ask', 'ltp'] = 'bid_ask'   # market orders: best ask/bid, or the last traded price
    slippage: FillSlippage = FillSlippage()          # extra cost on market fills
    charges: ChargesConfig = ChargesConfig()
    max_loss_day: Optional[float] = Field(None, gt=0)       # ₹; realized net + open P&L today
    exit_on_max_loss: bool = True                    # square off intraday positions when the max loss is hit
    max_trades_day: Optional[int] = Field(None, ge=1, le=1000)   # entries (orders that open or add to a position)
    max_order_value: Optional[float] = Field(None, gt=0)    # ₹ per order


def get_settings(db) -> PaperSettings:
    row = db.execute('SELECT value FROM settings WHERE id = 1').fetchone()
    if not row:
        return PaperSettings()
    try:
        return PaperSettings(**json.loads(row['value']))
    except Exception:
        logger.warning('Invalid paper settings; using defaults', exc_info=True)
        return PaperSettings()


def save_settings(cfg: PaperSettings, db_path: Optional[Path] = None) -> PaperSettings:
    with _lock, closing(connect(db_path)) as db:
        db.execute('INSERT OR REPLACE INTO settings (id, value) VALUES (1, ?)', (cfg.model_dump_json(),))
        db.commit()
    return cfg


def _hm(text):
    h, m = text.split(':')
    return int(h), int(m)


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
CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL);
"""
# positions.qty and .cost are signed (negative = short); margin is the cash blocked for an intraday position.
MIGRATIONS = (('positions', 'margin', 'INTEGER NOT NULL DEFAULT 0'), ('trades', 'opening', 'INTEGER NOT NULL DEFAULT 0'),
              ('orders', 'system', 'INTEGER NOT NULL DEFAULT 0'))


def connect(path: Optional[Path] = None):
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    for table, column, kind in MIGRATIONS:
        if column not in {r['name'] for r in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {kind}')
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


def fill_price(side: str, quote, cfg: Optional[PaperSettings] = None) -> float:
    """Marketable price: buy at the best ask, sell at the best bid (or the last price), plus any configured slippage."""
    cfg = cfg or PaperSettings()
    base = ((quote['ask'] if side == 'BUY' else quote['bid']) if cfg.fill_at == 'bid_ask' else None) or quote['ltp']
    if cfg.slippage.enabled and cfg.slippage.value:
        d = cfg.slippage.value if cfg.slippage.unit == 'points' else base * cfg.slippage.value / 100
        base = base + d if side == 'BUY' else max(0.01, base - d)
    return round_tick(base)


# ---------------------------------------------------------------- engine
def _blocked(db) -> int:
    return db.execute("SELECT COALESCE(SUM(blocked), 0) FROM orders WHERE status = 'OPEN'").fetchone()[0]


def _margin_used(db) -> int:
    return db.execute('SELECT COALESCE(SUM(margin), 0) FROM positions').fetchone()[0]


def _available(db) -> int:
    """Cash not tied up: cash - margin held by intraday positions - margin/cash blocked by open orders."""
    return db.execute('SELECT cash FROM account').fetchone()['cash'] - _margin_used(db) - _blocked(db)


def _position(db, symbol, product):
    return db.execute('SELECT * FROM positions WHERE symbol = ? AND product = ?', (symbol, product)).fetchone()


def _pending(db, symbol, product, side) -> int:
    return db.execute("SELECT COALESCE(SUM(qty), 0) FROM orders WHERE status = 'OPEN' AND side = ? AND symbol = ? AND product = ?",
                      (side, symbol, product)).fetchone()[0]


def _held(db, symbol, product) -> int:
    """Delivery shares you can still sell (held minus open sell orders)."""
    row = _position(db, symbol, product)
    return (row['qty'] if row and row['qty'] > 0 else 0) - _pending(db, symbol, product, 'SELL')


def _split(db, symbol, product, side, qty):
    """(closing, opening): how much of an order reduces the current position and how much opens new exposure,
    counting open orders on the same side as if they had filled. Waiting orders on the other side do not count: they may never fill."""
    row = _position(db, symbol, product); signed = qty if side == 'BUY' else -qty
    pos = (row['qty'] if row else 0) + (1 if side == 'BUY' else -1) * _pending(db, symbol, product, side)
    closing = min(qty, abs(pos)) if pos and (pos > 0) != (signed > 0) else 0
    return closing, qty - closing


def _margin(value: int, cfg: PaperSettings) -> int:
    """Intraday margin in paise for an exposure of `value` paise: value / leverage, rounded up."""
    return -(-value * 100 // round(cfg.mis_leverage * 100))


def _need(product, side, qty_open, qty_total, price, cfg: PaperSettings) -> int:
    """Paise required to place an order: margin (MIS) or full value (CNC buy) for the opening part, plus charges."""
    fee = charges_paise(side.lower(), qty_total, price, product, cfg.charges)
    if product == 'MIS':
        return _margin(qty_open * price, cfg) + fee
    return (qty_open * price if side == 'BUY' else 0) + fee


def execute(db, order_id: int, price: int, when: datetime, note: str = '', cfg: Optional[PaperSettings] = None):
    """Fill an order completely at `price` (paise): move cash and margin, update the position, record the trade."""
    cfg = cfg or get_settings(db)
    order = db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    qty, side, product, symbol = order['qty'], order['side'], order['product'], order['symbol']
    fee = charges_paise(side.lower(), qty, price, product, cfg.charges)
    d = qty if side == 'BUY' else -qty
    row = _position(db, symbol, product)
    q, cost, margin = (row['qty'], row['cost'], row['margin']) if row else (0, 0, 0)
    realized = 0
    closing = min(qty, abs(q)) if q and (q > 0) != (d > 0) else 0
    opening = qty - closing
    if product == 'CNC' and (d < 0 and closing < qty):
        raise ValueError('Delivery sell exceeds the shares held')
    if closing:
        avg_cost = cost * closing // abs(q) if q > 0 else -((-cost) * closing // abs(q))   # signed cost of the closed part
        realized = (price * closing - avg_cost) if q > 0 else (-avg_cost - price * closing)
        released = margin * closing // abs(q)
        cash_back = (price * closing if product == 'CNC' else realized)   # CNC: sale value; MIS: P&L only
        q, cost, margin = q + (closing if d > 0 else -closing), cost - avg_cost, margin - released
        db.execute('UPDATE account SET cash = cash + ?', (cash_back,))
    if opening:
        signed = opening if d > 0 else -opening
        if product == 'MIS':
            margin += _margin(opening * price, cfg)
        else:
            db.execute('UPDATE account SET cash = cash - ?', (opening * price,))
        q, cost = q + signed, cost + signed * price
    db.execute('UPDATE account SET cash = cash - ?', (fee,))
    if q == 0:
        db.execute('DELETE FROM positions WHERE symbol = ? AND product = ?', (symbol, product))
    elif row and (row['qty'] > 0) == (q > 0):
        db.execute('UPDATE positions SET qty = ?, cost = ?, margin = ? WHERE symbol = ? AND product = ?',
                   (q, cost, margin, symbol, product))
    else:   # new position, or the order flipped it from long to short (or back)
        db.execute('INSERT OR REPLACE INTO positions (symbol, product, qty, cost, opened, margin) VALUES (?, ?, ?, ?, ?, ?)',
                   (symbol, product, q, cost, when.isoformat(), margin))
    db.execute("UPDATE orders SET status = 'COMPLETE', fill_price = ?, charges = ?, blocked = 0, updated = ?, "
               "note = CASE WHEN ? = '' THEN note ELSE ? END WHERE id = ?",
               (price, fee, when.isoformat(), note, note, order_id))
    db.execute('INSERT INTO trades (order_id, time, symbol, side, qty, price, product, charges, realized, opening) '
               'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
               (order_id, when.isoformat(), symbol, side, qty, price, product, fee, realized, 1 if opening else 0))


def day_stats(db, now: datetime, quotes=None) -> dict:
    """Today's realized P&L net of charges, open P&L (from the quotes given or cached) and entries made."""
    today = now.date().isoformat()
    realized, fees, entries = db.execute(
        "SELECT COALESCE(SUM(t.realized), 0), COALESCE(SUM(t.charges), 0), COALESCE(SUM(CASE WHEN t.opening = 1 AND o.system = 0 THEN 1 ELSE 0 END), 0) "
        "FROM trades t JOIN orders o ON o.id = t.order_id WHERE substr(t.time, 1, 10) = ?", (today,)).fetchone()
    unrealized = 0
    for p in db.execute('SELECT * FROM positions'):
        if p['product'] != 'MIS' and p['opened'][:10] != today:   # delivery bought earlier is not today's trading
            continue
        quote = (quotes or {}).get(p['symbol']) or (_quote_cache.get(p['symbol']) or (0, None))[1]
        if quote:
            unrealized += p['qty'] * paise(quote['ltp']) - p['cost']
    return dict(realized=realized, charges=fees, unrealized=unrealized, pnl=realized - fees + unrealized, entries=entries)


class OrderRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    side: Literal['BUY', 'SELL']
    qty: int = Field(gt=0, le=1_000_000)
    order_type: Literal['MARKET', 'LIMIT'] = 'MARKET'
    product: Literal['MIS', 'CNC'] = 'MIS'
    limit_price: Optional[float] = Field(default=None, gt=0, le=10_000_000)


def place_order(req: OrderRequest, quote=None, now: Optional[datetime] = None, db_path: Optional[Path] = None, quotes=None):
    """`quotes` are prices already known for other symbols; practice mode passes them so nothing is read from the live market."""
    now = now or now_ist()
    symbol = req.symbol.upper().removesuffix('.NS')
    quote = quote or get_quote(symbol)
    with closing(connect(db_path)) as db:
        cfg = get_settings(db)
    if not cfg.trading_enabled:
        raise HTTPException(409, 'Paper trading is switched off on the admin page.')
    if req.order_type == 'LIMIT':
        if req.limit_price is None:
            raise HTTPException(422, 'Enter a limit price')
        limit = paise(req.limit_price)
        if not on_tick(req.limit_price):
            raise HTTPException(422, f'Limit price must be a multiple of ₹{tick_size(req.limit_price)} '
                                     f'(the NSE tick for a ₹{req.limit_price:,.2f} share)')
    else:
        if not quote['fresh']:
            raise HTTPException(409, 'Market is closed or the live quote is stale. Place a LIMIT order instead; '
                                     'it waits in the order book and fills when the price reaches it.')
        limit = None
    reference = limit if limit is not None else paise(fill_price(req.side, quote, cfg))
    if cfg.max_order_value and req.qty * reference > paise(cfg.max_order_value):
        raise HTTPException(409, f'Order value ₹{rupees(req.qty * reference):,.2f} is above the ₹{cfg.max_order_value:,.0f} '
                                 'max order value set on the admin page.')
    with _lock, closing(connect(db_path)) as db:
        closing_qty, opening_qty = _split(db, symbol, req.product, req.side, req.qty)
        if opening_qty:
            cutoff = _hm(cfg.square_off)
            if req.product == 'MIS' and (now.hour, now.minute) >= cutoff and market_open(now):
                raise HTTPException(409, f'New intraday (MIS) positions stop at {cfg.square_off}, the square-off time. Use Delivery (CNC).')
            if req.side == 'SELL' and req.product == 'CNC':
                raise HTTPException(409, f'You can sell at most {max(_held(db, symbol, "CNC"), 0)} {symbol} (CNC). '
                                         'Delivery cannot be sold short; use Intraday (MIS).')
            if req.side == 'SELL' and not cfg.allow_short:
                raise HTTPException(409, f'You can sell at most {closing_qty} {symbol} ({req.product}). '
                                         'Short selling is switched off on the admin page.')
            stats = day_stats(db, now, {**(quotes or {}), symbol: quote})
            if cfg.max_loss_day and stats['pnl'] <= -paise(cfg.max_loss_day):
                raise HTTPException(409, f"Max loss per day reached (today ₹{rupees(stats['pnl']):,.2f}); only exits are allowed until tomorrow.")
            if cfg.max_trades_day and stats['entries'] >= cfg.max_trades_day:
                raise HTTPException(409, f'Max {cfg.max_trades_day} trades per day reached; only exits are allowed until tomorrow.')
        need = _need(req.product, req.side, opening_qty, req.qty, reference, cfg)
        available = _available(db)
        if opening_qty and need > available:      # getting out is always allowed, even with too little cash left for its charges
            raise HTTPException(409, f'Insufficient balance: need ₹{rupees(need):,.2f}'
                                     f"{f' ({cfg.mis_leverage:g}x intraday margin)' if req.product == 'MIS' and opening_qty else ''}"
                                     f', available ₹{rupees(available):,.2f}')
        placed = now.isoformat()
        blocked = need if limit is not None else 0
        cursor = db.execute('INSERT INTO orders (placed, symbol, side, qty, order_type, product, limit_price, blocked, status, updated) '
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)",
                            (placed, symbol, req.side, req.qty, req.order_type, req.product, limit, blocked, placed))
        order_id = cursor.lastrowid
        if limit is None:
            execute(db, order_id, reference, now, cfg=cfg)
        db.commit()
    if limit is not None:
        match_open_orders(now=now, quotes={**(quotes or {}), symbol: quote}, db_path=db_path)
    with closing(connect(db_path)) as db:
        return order_view(db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone())


def estimate(req: OrderRequest, quote=None, db_path: Optional[Path] = None):
    """What the order would cost or return right now, the margin it needs and the balance afterwards."""
    symbol = req.symbol.upper().removesuffix('.NS')
    quote = quote or get_quote(symbol)
    with closing(connect(db_path)) as db:
        cfg = get_settings(db)
        price = paise(req.limit_price) if req.order_type == 'LIMIT' and req.limit_price else paise(fill_price(req.side, quote, cfg))
        closing_qty, opening_qty = _split(db, symbol, req.product, req.side, req.qty)
        available = _available(db)
        sellable = max(_held(db, symbol, req.product), 0)
        row = _position(db, symbol, req.product)
    fee = charges_paise(req.side.lower(), req.qty, price, req.product, cfg.charges)
    value = req.qty * price
    need = _need(req.product, req.side, opening_qty, req.qty, price, cfg)
    lev = cfg.mis_leverage if req.product == 'MIS' else 1
    per_share = -(-price * 100 // round(lev * 100)) + max(1, fee // max(req.qty, 1))
    short_blocked = req.side == 'SELL' and opening_qty and (req.product == 'CNC' or not cfg.allow_short)
    return dict(symbol=symbol, price=rupees(price), value=rupees(value), charges=rupees(fee),
                margin=rupees(need - fee), leverage=lev, need=rupees(need),
                total=rupees(value + fee if req.side == 'BUY' else value - fee), available=rupees(available),
                balance_after=rupees(available - need), sellable=sellable, position=row['qty'] if row else 0,
                closes=closing_qty, opens=opening_qty, opens_short=bool(req.side == 'SELL' and opening_qty and not short_blocked),
                short_blocked=bool(short_blocked), quote=quote, charges_text=describe_charges(cfg.charges),
                max_buy_qty=max(0, available // per_share) if price else 0)


def limit_fill(order, quote, cfg: Optional[PaperSettings] = None):
    """Fill price in paise if a fresh quote makes the limit order marketable, else None."""
    if not quote.get('fresh'):
        return None
    market = paise(fill_price(order['side'], quote, cfg))
    limit = order['limit_price']
    if order['side'] == 'BUY' and market <= limit:
        return market
    if order['side'] == 'SELL' and market >= limit:
        return market
    return None


def session_close(placed: datetime) -> datetime:
    """A DAY order is valid until the close (15:30) of the session it was placed for: placed before 15:30 on a
    weekday -> that day's close; placed after the close or on a weekend (after-market order) -> the next weekday's close."""
    day = placed.astimezone(IST)
    if day.weekday() < 5 and (day.hour, day.minute) < (15, 30):
        return day.replace(hour=15, minute=30, second=0, microsecond=0)
    day = (day + timedelta(days=1)).replace(hour=15, minute=30, second=0, microsecond=0)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _square_off(db, position, quote, now, note, cfg):
    """Close one intraday position at market (sell a long, buy back a short); cancel its open exit orders first."""
    side = 'SELL' if position['qty'] > 0 else 'BUY'
    for o in db.execute("SELECT id FROM orders WHERE status = 'OPEN' AND symbol = ? AND product = ?",
                        (position['symbol'], position['product'])).fetchall():
        db.execute("UPDATE orders SET status = 'CANCELLED', blocked = 0, updated = ?, note = 'Cancelled for square-off' WHERE id = ?",
                   (now.isoformat(), o['id']))
    cursor = db.execute('INSERT INTO orders (placed, symbol, side, qty, order_type, product, status, updated, note, system) '
                        "VALUES (?, ?, ?, ?, 'MARKET', ?, 'OPEN', ?, ?, 1)",
                        (now.isoformat(), position['symbol'], side, abs(position['qty']), position['product'], now.isoformat(), note))
    execute(db, cursor.lastrowid, paise(fill_price(side, quote, cfg)), now, cfg=cfg)


def match_open_orders(now: Optional[datetime] = None, quotes=None, db_path: Optional[Path] = None):
    """Expire stale orders, fill marketable limit orders, enforce the max daily loss and square off intraday
    positions from the square-off time. Returns fills made."""
    now = now or now_ist()
    fills = 0
    with _lock, closing(connect(db_path)) as db:
        cfg = get_settings(db)
        after_cutoff = (now.hour, now.minute) >= _hm(cfg.square_off)
        today = now.date().isoformat()
        # DAY validity: an order not filled by its session's close is cancelled and its blocked cash released.
        orders = []
        for o in [dict(r) for r in db.execute("SELECT * FROM orders WHERE status = 'OPEN' ORDER BY id")]:
            close_at = session_close(datetime.fromisoformat(o['placed']))
            if now >= close_at:
                db.execute("UPDATE orders SET status = 'CANCELLED', blocked = 0, updated = ?, note = ? WHERE id = ?",
                           (now.isoformat(), f"Expired: DAY order not filled by the {close_at:%d %b} 15:30 close", o['id']))
            elif o['product'] == 'MIS' and after_cutoff and close_at.date() == now.date() and _split(db, o['symbol'], 'MIS', o['side'], o['qty'])[1]:
                db.execute("UPDATE orders SET status = 'CANCELLED', blocked = 0, updated = ?, note = ? WHERE id = ?",
                           (now.isoformat(), f'Cancelled: new intraday (MIS) positions stop at {cfg.square_off}', o['id']))
            else:
                orders.append(o)
        open_mis = lambda: [dict(r) for r in db.execute("SELECT * FROM positions WHERE product = 'MIS'")
                            if after_cutoff or r['opened'][:10] < today]
        quotes = quotes if quotes is not None else {}
        want = {o['symbol'] for o in orders} | {p['symbol'] for p in open_mis()}
        if cfg.max_loss_day and cfg.exit_on_max_loss:
            want |= {r['symbol'] for r in db.execute("SELECT symbol FROM positions WHERE product = 'MIS'")}
        for symbol in want - set(quotes):
            try:
                quotes[symbol] = get_quote(symbol)
            except HTTPException:
                continue
        for order in orders:
            quote = quotes.get(order['symbol'])
            price = limit_fill(order, quote, cfg) if quote else None
            if price is not None:
                execute(db, order['id'], price, now, cfg=cfg)
                fills += 1
        if cfg.max_loss_day and cfg.exit_on_max_loss and market_open(now):
            stats = day_stats(db, now, quotes)
            if stats['pnl'] <= -paise(cfg.max_loss_day):
                for position in [dict(r) for r in db.execute("SELECT * FROM positions WHERE product = 'MIS'")]:
                    if position['symbol'] in quotes:
                        _square_off(db, position, quotes[position['symbol']], now,
                                    f'Max loss per day ₹{cfg.max_loss_day:,.0f} reached', cfg)
                        fills += 1
        for position in open_mis():   # read after the fills above, so nothing bought now survives the square-off
            quote = quotes.get(position['symbol'])
            if quote:
                _square_off(db, position, quote, now, f'Auto square-off {cfg.square_off}', cfg)
                fills += 1
        db.commit()
    return fills


def order_view(o) -> dict:
    o = dict(o)
    return dict(o, limit_price=rupees(o['limit_price']) if o['limit_price'] is not None else None,
                fill_price=rupees(o['fill_price']) if o['fill_price'] is not None else None,
                blocked=rupees(o['blocked']), charges=rupees(o['charges']))


def cancel_order(order_id: int, db_path: Optional[Path] = None, now: Optional[datetime] = None):
    with _lock, closing(connect(db_path)) as db:
        row = db.execute('SELECT status FROM orders WHERE id = ?', (order_id,)).fetchone()
        if row is None:
            raise HTTPException(404, 'Order not found')
        if row['status'] != 'OPEN':
            raise HTTPException(409, f"Order is already {row['status'].lower()}")
        db.execute("UPDATE orders SET status = 'CANCELLED', blocked = 0, updated = ? WHERE id = ?",
                   ((now or now_ist()).isoformat(), order_id))
        db.commit()
    return dict(ok=True)


def snapshot(quotes=None, db_path: Optional[Path] = None, now: Optional[datetime] = None):
    """Funds, positions with live P&L, order book, trade book and the settings in force."""
    now = now or now_ist()
    with closing(connect(db_path)) as db:
        cfg = get_settings(db)
        account = dict(db.execute('SELECT * FROM account').fetchone())
        positions = [dict(r) for r in db.execute('SELECT * FROM positions ORDER BY opened')]
        orders = [dict(r) for r in db.execute('SELECT * FROM orders ORDER BY id DESC LIMIT 300')]
        trades = [dict(r) for r in db.execute('SELECT * FROM trades ORDER BY id DESC LIMIT 300')]
        totals = db.execute('SELECT COALESCE(SUM(realized), 0), COALESCE(SUM(charges), 0), COUNT(*) FROM trades').fetchone()
        blocked, margin_used = _blocked(db), _margin_used(db)
        quotes = quotes if quotes is not None else {}
        for p in positions:
            if p['symbol'] not in quotes:
                try:
                    quotes[p['symbol']] = get_quote(p['symbol'])
                except HTTPException:
                    pass
        today = day_stats(db, now, quotes)
    delivery_value = exposure = unrealized = invested = 0
    rows = []
    for p in positions:
        quote = quotes.get(p['symbol'])
        avg = p['cost'] / p['qty']
        ltp = paise(quote['ltp']) if quote else round(avg)
        pnl = p['qty'] * ltp - p['cost']
        unrealized += pnl
        exposure += abs(p['qty']) * ltp
        if p['product'] == 'CNC':
            delivery_value += p['qty'] * ltp
            invested += p['cost']
        else:
            invested += p['margin']
        rows.append(dict(symbol=p['symbol'], product=p['product'], qty=p['qty'], side='SHORT' if p['qty'] < 0 else 'LONG',
                         avg_price=round(avg / 100, 2), ltp=rupees(ltp), invested=rupees(abs(p['cost'])),
                         margin=rupees(p['margin']), value=rupees(abs(p['qty']) * ltp), pnl=rupees(pnl),
                         pnl_pct=round(pnl / abs(p['cost']) * 100, 2) if p['cost'] else 0.0,
                         pnl_on_margin_pct=round(pnl / p['margin'] * 100, 2) if p['margin'] else None,
                         day_change_pct=quote.get('change_pct') if quote else None, opened=p['opened'],
                         quote_source=quote['source'] if quote else 'No quote (cost shown)'))
    realized, charges, trade_count = totals
    mis_pnl = sum(p['qty'] * (paise(quotes[p['symbol']]['ltp']) if p['symbol'] in quotes else round(p['cost'] / p['qty'])) - p['cost']
                  for p in positions if p['product'] == 'MIS')
    equity = account['cash'] + delivery_value + mis_pnl
    return dict(
        funds=dict(starting_capital=rupees(account['starting_cash']), cash=rupees(account['cash']), blocked=rupees(blocked),
                   margin_used=rupees(margin_used), available=rupees(account['cash'] - blocked - margin_used),
                   invested=rupees(invested), market_value=rupees(delivery_value), exposure=rupees(exposure),
                   unrealized_pnl=rupees(unrealized), realized_pnl=rupees(realized), charges=rupees(charges),
                   net_pnl=rupees(equity - account['starting_cash']), equity=rupees(equity),
                   return_pct=round((equity / account['starting_cash'] - 1) * 100, 2), trades=trade_count,
                   since=account['created'], today_pnl=rupees(today['pnl']), today_entries=today['entries']),
        positions=rows,
        orders=[order_view(o) for o in orders],
        trades=[dict(t, price=rupees(t['price']), charges=rupees(t['charges']), realized=rupees(t['realized']),
                     value=rupees(t['qty'] * t['price'])) for t in trades],
        settings=cfg.model_dump(), charges_text=describe_charges(cfg.charges),
        market_open=market_open(now), as_of=now.isoformat(),
        note='Paper trading only: simulated fills at live NSE prices with the configured charges; no orders are sent.')


def reset_account(capital: float, db_path: Optional[Path] = None):
    """Delete orders, trades and positions and start again with `capital`. Settings are kept."""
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
            if market_open(now) or (15, 30) <= (now.hour, now.minute) < (16, 0):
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


@router.get('/settings')
def api_get_settings():
    with closing(connect()) as db:
        return dict(settings=get_settings(db).model_dump(), defaults=PaperSettings().model_dump())


@router.put('/settings')
def api_put_settings(cfg: PaperSettings):
    save_settings(cfg)
    return snapshot()


class ResetRequest(BaseModel):
    capital: float = Field(default=DEFAULT_CAPITAL, ge=1000, le=1_000_000_000)


@router.post('/reset')
def api_reset(req: ResetRequest):
    reset_account(req.capital)
    return snapshot()
