"""NSE Algo Studio: algos, screeners and backtests for NSE stocks on free Yahoo Finance data.

Workflow (modelled on a terminal-style Algo / Screener / Backtest layout):
  * A screener is a saved symbol list plus optional indicator conditions.
  * An algo = strategy template with editable indicator settings (MA crossover, MACD crossover,
    custom rules) + symbols (a screener or a manual list) + timeframe + entry, exit, risk and
    slippage settings.
  * A backtest runs a saved algo over a period and stores a per-symbol report.

Execution model: signals are read at a candle close and filled at the next candle open. Stops,
targets and trailing stops are checked on each candle's range (stop first when both touch; a gap
through a level fills at the open). Every order is charged with Zerodha-style Indian charges
(app.quant.india_costs). No orders are ever sent to a broker.
"""
import json
import math
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import nse_recorder
from app.nse_charges import PARTS, ChargesConfig, charges as charge_parts, describe as describe_charges
from app.nse_ticks import round_tick, tick_size
from app.quant.india_costs import order_charges
from app.quant.nse_data import LARGE_CAPS, SUPPORTED, YahooNSE, in_session

router = APIRouter(prefix='/api/nse')
IST = ZoneInfo('Asia/Kolkata')
STORE = Path(__file__).resolve().parent.parent / 'data' / 'nse_studio.json'
_lock = threading.Lock()
TIMEFRAMES = {'15s': '15 seconds', '30s': '30 seconds', '45s': '45 seconds', '1m': '1 minute', '3m': '3 minutes', '5m': '5 minutes', '15m': '15 minutes', '1d': '1 day'}
SYMBOL = r'^[A-Za-z0-9&-]{1,30}$'   # NSE symbols such as M&M and BAJAJ-AUTO

INDICATORS = ('price', 'open', 'high', 'low', 'volume', 'change_pct', 'sma', 'ema', 'macd', 'macd_signal', 'macd_hist',
              'rsi', 'roc', 'vwap', 'stoch_k', 'atr_pct', 'volume_sma',
              # intraday additions
              'supertrend', 'supertrend_dir', 'bb_upper', 'bb_mid', 'bb_lower', 'bb_pct_b', 'bb_width', 'adx', 'plus_di', 'minus_di',
              'vwap_upper', 'vwap_lower', 'prev_day_high', 'prev_day_low', 'prev_day_close', 'day_high', 'day_low', 'day_open',
              'orb_high', 'orb_low', 'pivot', 'r1', 's1', 'r2', 's2', 'cpr_top', 'cpr_bottom', 'cci', 'mfi', 'obv', 'atr', 'number')


# ---------------------------------------------------------------- models
class Operand(BaseModel):
    kind: Literal[INDICATORS] = 'price'
    period: int = Field(14, ge=1, le=500)
    fast: int = Field(12, ge=1, le=200)
    slow: int = Field(26, ge=2, le=400)
    signal: int = Field(9, ge=1, le=100)
    value: float = 0
    mult: float = Field(2, gt=0, le=10)   # Supertrend ATR multiplier, Bollinger/VWAP band width in standard deviations


class Condition(BaseModel):
    left: Operand
    op: Literal['>', '<', 'crosses_above', 'crosses_below']
    right: Operand


class StrategyConfig(BaseModel):
    template: Literal['ma_cross', 'macd_cross', 'supertrend', 'vwap_orb', 'custom'] = 'macd_cross'
    ma_type: Literal['sma', 'ema'] = 'ema'
    fast: int = Field(9, ge=1, le=400)
    slow: int = Field(21, ge=2, le=500)
    macd_fast: int = Field(12, ge=1, le=200)
    macd_slow: int = Field(26, ge=2, le=400)
    macd_signal: int = Field(9, ge=1, le=100)
    macd_zero_filter: bool = False          # longs only below zero line crosses? -> longs only when MACD > 0
    trend_filter: bool = False               # longs only above / shorts only below the trend MA
    trend_type: Literal['sma', 'ema'] = 'sma'
    trend_period: int = Field(200, ge=2, le=500)
    rsi_filter: bool = False                 # longs only when RSI < max, shorts only when RSI > min
    rsi_period: int = Field(14, ge=2, le=100)
    rsi_long_max: float = Field(70, ge=0, le=100)
    rsi_short_min: float = Field(30, ge=0, le=100)
    st_period: int = Field(10, ge=2, le=100)
    st_mult: float = Field(3, gt=0, le=10)
    orb_minutes: int = Field(15, ge=5, le=120)
    adx_filter: bool = False                 # trade only when ADX shows a trend
    adx_period: int = Field(14, ge=2, le=100)
    adx_min: float = Field(20, ge=0, le=100)
    vwap_filter: bool = False                # longs only above VWAP, shorts only below
    supertrend_filter: bool = False          # longs only in a Supertrend uptrend, shorts only in a downtrend
    long_entry: list[Condition] = Field(default_factory=list, max_length=8)
    short_entry: list[Condition] = Field(default_factory=list, max_length=8)
    long_exit: list[Condition] = Field(default_factory=list, max_length=8)
    short_exit: list[Condition] = Field(default_factory=list, max_length=8)
    exit_on_opposite: bool = True


class Level(BaseModel):
    enabled: bool = False
    unit: Literal['points', 'percent'] = 'percent'
    value: float = Field(1, gt=0, le=100000)


class Algo(BaseModel):
    id: Optional[str] = None
    name: str = Field(min_length=3, max_length=50)
    strategy: StrategyConfig = StrategyConfig()
    symbol_source: Literal['screener', 'manual'] = 'manual'
    screener_id: Optional[str] = None
    symbols: list[str] = Field(default_factory=lambda: ['RELIANCE'], max_length=200)
    timeframe: Literal['15s', '30s', '45s', '1m', '3m', '5m', '15m', '1d'] = '5m'
    direction: Literal['long', 'short', 'both'] = 'both'
    qty_mode: Literal['shares', 'capital'] = 'capital'
    quantity: int = Field(1, ge=1, le=1000000)
    allocation_pct: float = Field(100, gt=0, le=100)          # of capital per entry (x leverage for intraday)
    leverage: float = Field(5, ge=1, le=5)
    capital: float = Field(100000, gt=0)
    time_filter: bool = False
    time_from: str = Field('09:30', pattern=r'^\d\d:\d\d$')
    time_to: str = Field('14:45', pattern=r'^\d\d:\d\d$')
    take_profit: Level = Level()
    stop_loss: Level = Level(value=0.5)
    trailing_stop: Level = Level(value=0.5)
    intraday: bool = True
    squareoff: str = Field('15:15', pattern=r'^\d\d:\d\d$')
    max_loss_day: Optional[float] = Field(None, gt=0)
    max_profit_day: Optional[float] = Field(None, gt=0)
    max_trades_day: Optional[int] = Field(None, ge=1, le=500)
    reentry_block: Optional[int] = Field(None, ge=1, le=500)   # bars to wait after an exit
    pyramid: int = Field(0, ge=0, le=10)                         # extra same-side entries allowed
    entry_slippage: Level = Level(enabled=True, unit='points', value=0.05)
    exit_slippage: Level = Level(enabled=True, unit='points', value=0.05)
    charges: ChargesConfig = ChargesConfig()


class Screener(BaseModel):
    id: Optional[str] = None
    name: str = Field(min_length=2, max_length=50)
    symbols: list[str] = Field(default_factory=lambda: list(LARGE_CAPS), min_length=1, max_length=200)
    timeframe: Literal['5m', '15m', '1d'] = '1d'
    conditions: list[Condition] = Field(default_factory=list, max_length=8)


class BacktestRun(BaseModel):
    algo_id: Optional[str] = None
    algo: Optional[Algo] = None              # unsaved algo (quick test from the editor)
    start: date
    end: date
    name: Optional[str] = Field(None, max_length=60)
    note: str = Field('', max_length=200)
    save: bool = True


# ---------------------------------------------------------------- storage
def _load():
    if STORE.exists():
        try:
            return json.loads(STORE.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    return {'algos': [], 'screeners': [], 'backtests': []}


def _save(db):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix('.tmp')
    tmp.write_text(json.dumps(db, separators=(',', ':')), encoding='utf-8')
    tmp.replace(STORE)


def _seed(db):
    if db.get('seeded'):
        return db
    now = _now()
    db['screeners'] += [
        dict(id='nifty-large', name='NSE large caps', symbols=list(LARGE_CAPS), timeframe='1d', conditions=[], updated=now),
        dict(id='banks', name='Banks', symbols=['HDFCBANK', 'ICICIBANK', 'SBIN', 'KOTAKBANK', 'AXISBANK'], timeframe='1d',
             conditions=[], updated=now),
        dict(id='above-200', name='Above SMA 200, RSI > 50', symbols=list(LARGE_CAPS), timeframe='1d', updated=now,
             conditions=[{'left': {'kind': 'price'}, 'op': '>', 'right': {'kind': 'sma', 'period': 200}},
                         {'left': {'kind': 'rsi', 'period': 14}, 'op': '>', 'right': {'kind': 'number', 'value': 50}}])]
    for name, strat in (('MACD', {'template': 'macd_cross'}), ('SMA', {'template': 'ma_cross', 'ma_type': 'sma', 'fast': 20, 'slow': 50}),
                        ('EMA', {'template': 'ma_cross', 'ma_type': 'ema', 'fast': 9, 'slow': 21})):
        a = Algo(name=name, strategy=StrategyConfig(**strat), symbols=['RELIANCE', 'HDFCBANK', 'INFY'],
                 take_profit=Level(enabled=True, value=1), stop_loss=Level(enabled=True, value=0.5)).model_dump()
        a.update(id=uuid.uuid4().hex[:10], updated=now, active=False)
        db['algos'].append(a)
    db['seeded'] = True
    return db


def db():
    with _lock:
        data = _load()
        if not data.get('seeded'):
            data = _seed(data); _save(data)
        return data


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ---------------------------------------------------------------- data
_cache = {}


def candles(symbol, interval, start_ms, end_ms):
    if interval == '3m':
        return aggregate(candles(symbol, '1m', start_ms, end_ms), 3)
    if interval in nse_recorder.SECONDS:
        return nse_recorder.candles(symbol, interval, start_ms, end_ms)
    retention = SUPPORTED[interval]
    now = int(datetime.now().timestamp() * 1000)
    if retention:
        start_ms = max(start_ms, now - retention * 86400000)
    end_ms = min(end_ms, now)
    key = (symbol, interval, start_ms // 60000, end_ms // 60000)
    if key in _cache:
        return _cache[key]
    rows = YahooNSE().klines(symbol.upper(), interval, start_ms, end_ms)
    bars = [dict(t=r[0], end=r[6], o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4]), v=float(r[5])) for r in rows]
    if interval != '1d':
        bars = [b for b in bars if in_session(b['t'], interval)]
        if bars and bars[-1]['end'] >= now:
            bars = bars[:-1]  # still forming
    if len(_cache) > 300:
        _cache.clear()
    _cache[key] = bars
    return bars


def aggregate(bars, minutes):
    """Groups 1-minute candles into N-minute candles aligned to the 09:15 IST open (09:15, 09:18, ...).
    The last group of a session may hold fewer minutes (15:27-15:29 for 3 minutes)."""
    out, size = [], minutes * 60000
    for b in bars:
        local = _ist(b['t']); start_of_day = local.replace(hour=9, minute=15, second=0, microsecond=0)
        bucket = int(start_of_day.timestamp() * 1000) + ((b['t'] - int(start_of_day.timestamp() * 1000)) // size) * size
        if out and out[-1]['t'] == bucket:
            o = out[-1]; o['h'] = max(o['h'], b['h']); o['l'] = min(o['l'], b['l']); o['c'] = b['c']; o['v'] += b['v']; o['end'] = b['end']
        else:
            out.append(dict(t=bucket, end=b['end'], o=b['o'], h=b['h'], l=b['l'], c=b['c'], v=b['v']))
    return out


# ---------------------------------------------------------------- indicators
def sma(xs, n):
    out, total, count = [None] * len(xs), 0.0, 0
    for i, x in enumerate(xs):
        total += x
        if i >= n: total -= xs[i - n]
        if i >= n - 1: out[i] = total / n
    return out


def ema(xs, n):
    out, k, prev, seen = [None] * len(xs), 2 / (n + 1), None, []
    for i, x in enumerate(xs):
        if x is None: continue
        if prev is None:
            seen.append(x)
            if len(seen) == n: prev = sum(seen) / n; out[i] = prev
            continue
        prev += k * (x - prev); out[i] = prev
    return out


def rsi(xs, n):
    out = [None] * len(xs); gain = loss = 0.0
    for i in range(1, len(xs)):
        d = xs[i] - xs[i - 1]; g, l = max(d, 0.0), max(-d, 0.0)
        if i <= n:
            gain += g / n; loss += l / n
            if i < n: continue
        else:
            gain = (gain * (n - 1) + g) / n; loss = (loss * (n - 1) + l) / n
        out[i] = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    return out


def macd(closes, fast, slow, signal):
    f, s = ema(closes, fast), ema(closes, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(f, s)]
    sig = ema(line, signal)
    hist = [None if a is None or b is None else a - b for a, b in zip(line, sig)]
    return line, sig, hist


def series(bars, o, interval, memo=None):
    o = o if isinstance(o, Operand) else Operand(**o)
    key = (o.kind, o.period, o.fast, o.slow, o.signal, o.value, o.mult)
    if memo is not None and key in memo: return memo[key]
    c = [b['c'] for b in bars]; k = o.kind
    if k == 'number': out = [o.value] * len(bars)
    elif k in ('price', 'open', 'high', 'low', 'volume'):
        out = [b[{'price': 'c', 'open': 'o', 'high': 'h', 'low': 'l', 'volume': 'v'}[k]] for b in bars]
    elif k == 'change_pct': out = [None] + [(c[i] / c[i - 1] - 1) * 100 for i in range(1, len(c))]
    elif k == 'sma': out = sma(c, o.period)
    elif k == 'ema': out = ema(c, o.period)
    elif k in ('macd', 'macd_signal', 'macd_hist'):
        out = macd(c, o.fast, o.slow, o.signal)[('macd', 'macd_signal', 'macd_hist').index(k)]
    elif k == 'rsi': out = rsi(c, o.period)
    elif k == 'roc': out = [None if i < o.period else (c[i] / c[i - o.period] - 1) * 100 for i in range(len(c))]
    elif k == 'volume_sma': out = sma([b['v'] for b in bars], o.period)
    elif k == 'stoch_k':
        out = [None] * len(c)
        for i in range(o.period - 1, len(c)):
            hi = max(b['h'] for b in bars[i - o.period + 1:i + 1]); lo = min(b['l'] for b in bars[i - o.period + 1:i + 1])
            out[i] = 50.0 if hi == lo else (c[i] - lo) / (hi - lo) * 100
    elif k == 'atr_pct':
        tr = [bars[0]['h'] - bars[0]['l']] + [max(b['h'] - b['l'], abs(b['h'] - p['c']), abs(b['l'] - p['c'])) for p, b in zip(bars, bars[1:])]
        out = [None if a is None else a / x * 100 for a, x in zip(ema(tr, o.period), c)]
    elif k == 'vwap':
        out, day, pv, vol = [], None, 0.0, 0.0
        for b in bars:
            d = datetime.fromtimestamp(b['t'] / 1000, IST).date()
            if d != day or interval == '1d': day, pv, vol = d, 0.0, 0.0
            tp = (b['h'] + b['l'] + b['c']) / 3; pv += tp * b['v']; vol += b['v']
            out.append(pv / vol if vol else tp)
    elif k in INTRADAY:
        out = INTRADAY[k](bars, o, interval)
    else:
        raise ValueError(k)
    if memo is not None: memo[key] = out
    return out


# ---------------------------------------------------------------- intraday indicators
def _day(b):
    return datetime.fromtimestamp(b['t'] / 1000, IST).date()


def true_range(bars):
    return [bars[0]['h'] - bars[0]['l']] + [max(b['h'] - b['l'], abs(b['h'] - p['c']), abs(b['l'] - p['c'])) for p, b in zip(bars, bars[1:])]


def wilder(xs, n):
    out, prev = [None] * len(xs), None
    for i, x in enumerate(xs):
        if i < n - 1: continue
        prev = sum(xs[:n]) / n if prev is None else (prev * (n - 1) + x) / n
        out[i] = prev
    return out


def supertrend(bars, n, mult):
    """Supertrend line and direction (+1 up / -1 down) from Wilder ATR."""
    atr = wilder(true_range(bars), n); line, dirs = [None] * len(bars), [None] * len(bars)
    ub = lb = None; d = 1
    for i, b in enumerate(bars):
        if atr[i] is None: continue
        mid = (b['h'] + b['l']) / 2; up, lo = mid + mult * atr[i], mid - mult * atr[i]
        pc = bars[i - 1]['c'] if i else b['c']
        ub = up if ub is None or up < ub or pc > ub else ub
        lb = lo if lb is None or lo > lb or pc < lb else lb
        if d == 1 and b['c'] < lb: d = -1
        elif d == -1 and b['c'] > ub: d = 1
        line[i], dirs[i] = (lb if d == 1 else ub), d
    return line, dirs


def bollinger(c, n, mult):
    mid = sma(c, n); up, lo = [None] * len(c), [None] * len(c)
    for i in range(n - 1, len(c)):
        w = c[i - n + 1:i + 1]; sd = (sum((x - mid[i]) ** 2 for x in w) / n) ** 0.5
        up[i], lo[i] = mid[i] + mult * sd, mid[i] - mult * sd
    return up, mid, lo


def adx(bars, n):
    pdm, mdm = [0.0], [0.0]
    for p, b in zip(bars, bars[1:]):
        u, d = b['h'] - p['h'], p['l'] - b['l']
        pdm.append(u if u > d and u > 0 else 0.0); mdm.append(d if d > u and d > 0 else 0.0)
    tr = wilder(true_range(bars), n); sp, sm = wilder(pdm, n), wilder(mdm, n)
    pdi = [None if t in (None, 0) else 100 * a / t for a, t in zip(sp, tr)]
    mdi = [None if t in (None, 0) else 100 * a / t for a, t in zip(sm, tr)]
    dx = [None if a is None or b is None or a + b == 0 else 100 * abs(a - b) / (a + b) for a, b in zip(pdi, mdi)]
    first = next((i for i, x in enumerate(dx) if x is not None), None); out = [None] * len(bars)
    if first is not None:
        vals = wilder([x for x in dx[first:]], n)
        out[first:] = vals
    return out, pdi, mdi


def vwap_bands(bars, mult, interval):
    up, lo, day, pv, pv2, vol = [], [], None, 0.0, 0.0, 0.0
    for b in bars:
        d = _day(b)
        if d != day or interval == '1d': day, pv, pv2, vol = d, 0.0, 0.0, 0.0
        tp = (b['h'] + b['l'] + b['c']) / 3; pv += tp * b['v']; pv2 += tp * tp * b['v']; vol += b['v']
        if vol:
            v = pv / vol; sd = max(pv2 / vol - v * v, 0) ** 0.5
            up.append(v + mult * sd); lo.append(v - mult * sd)
        else:
            up.append(None); lo.append(None)
    return up, lo


def daily_levels(bars, interval):
    """Per bar: previous session high/low/close and today's open/high/low so far (intraday) or the prior bar (daily)."""
    n = len(bars); out = {k: [None] * n for k in ('ph', 'pl', 'pc', 'do', 'dh', 'dl')}
    if interval == '1d':
        for i in range(1, n):
            p = bars[i - 1]; out['ph'][i], out['pl'][i], out['pc'][i] = p['h'], p['l'], p['c']
        for i, b in enumerate(bars): out['do'][i], out['dh'][i], out['dl'][i] = b['o'], b['h'], b['l']
        return out
    prev = None; day = None; hi = lo = op = None; cur_h = cur_l = cur_c = None
    for i, b in enumerate(bars):
        d = _day(b)
        if d != day:
            if day is not None: prev = (cur_h, cur_l, cur_c)
            day, op, cur_h, cur_l = d, b['o'], b['h'], b['l']
        cur_h, cur_l, cur_c = max(cur_h, b['h']), min(cur_l, b['l']), b['c']
        if prev: out['ph'][i], out['pl'][i], out['pc'][i] = prev
        out['do'][i], out['dh'][i], out['dl'][i] = op, cur_h, cur_l
    return out


def opening_range(bars, minutes, interval):
    hi, lo = [None] * len(bars), [None] * len(bars)
    if interval == '1d': return hi, lo
    day = None; h = l = None; done = False
    for i, b in enumerate(bars):
        t = datetime.fromtimestamp(b['t'] / 1000, IST); m = t.hour * 60 + t.minute - (9 * 60 + 15)
        if t.date() != day: day, h, l, done = t.date(), None, None, False
        if m < minutes:
            h = b['h'] if h is None else max(h, b['h']); l = b['l'] if l is None else min(l, b['l'])
        else:
            done = True
        if done and h is not None: hi[i], lo[i] = h, l   # known only once the range has closed
    return hi, lo


def pivots(bars, interval):
    lv = daily_levels(bars, interval); res = {k: [None] * len(bars) for k in ('pivot', 'r1', 's1', 'r2', 's2', 'cpr_top', 'cpr_bottom')}
    for i in range(len(bars)):
        h, l, c = lv['ph'][i], lv['pl'][i], lv['pc'][i]
        if h is None: continue
        p = (h + l + c) / 3; bc = (h + l) / 2; tc = 2 * p - bc
        res['pivot'][i], res['r1'][i], res['s1'][i] = p, 2 * p - l, 2 * p - h
        res['r2'][i], res['s2'][i] = p + (h - l), p - (h - l)
        res['cpr_top'][i], res['cpr_bottom'][i] = max(tc, bc), min(tc, bc)
    return res


def cci(bars, n):
    tp = [(b['h'] + b['l'] + b['c']) / 3 for b in bars]; m = sma(tp, n); out = [None] * len(bars)
    for i in range(n - 1, len(bars)):
        md = sum(abs(x - m[i]) for x in tp[i - n + 1:i + 1]) / n
        out[i] = 0.0 if md == 0 else (tp[i] - m[i]) / (0.015 * md)
    return out


def mfi(bars, n):
    tp = [(b['h'] + b['l'] + b['c']) / 3 for b in bars]; out = [None] * len(bars)
    for i in range(n, len(bars)):
        pos = sum(tp[j] * bars[j]['v'] for j in range(i - n + 1, i + 1) if tp[j] > tp[j - 1])
        neg = sum(tp[j] * bars[j]['v'] for j in range(i - n + 1, i + 1) if tp[j] < tp[j - 1])
        out[i] = 100.0 if neg == 0 else 100 - 100 / (1 + pos / neg)
    return out


def obv(bars):
    out, total = [0.0], 0.0
    for p, b in zip(bars, bars[1:]):
        total += b['v'] if b['c'] > p['c'] else -b['v'] if b['c'] < p['c'] else 0; out.append(total)
    return out[:len(bars)]


def _bb(i):
    return lambda bars, o, iv: bollinger([b['c'] for b in bars], o.period, o.mult)[i]


def _bb_pct(bars, o, iv):
    up, mid, lo = bollinger([b['c'] for b in bars], o.period, o.mult)
    return [None if u is None or u == l else (b['c'] - l) / (u - l) for b, u, l in zip(bars, up, lo)]


def _bb_width(bars, o, iv):
    up, mid, lo = bollinger([b['c'] for b in bars], o.period, o.mult)
    return [None if m in (None, 0) else (u - l) / m * 100 for u, m, l in zip(up, mid, lo)]


_LV = {'prev_day_high': 'ph', 'prev_day_low': 'pl', 'prev_day_close': 'pc', 'day_open': 'do', 'day_high': 'dh', 'day_low': 'dl'}
INTRADAY = {
    'supertrend': lambda bars, o, iv: supertrend(bars, o.period, o.mult)[0],
    'supertrend_dir': lambda bars, o, iv: supertrend(bars, o.period, o.mult)[1],
    'bb_upper': _bb(0), 'bb_mid': _bb(1), 'bb_lower': _bb(2), 'bb_pct_b': _bb_pct, 'bb_width': _bb_width,
    'adx': lambda bars, o, iv: adx(bars, o.period)[0], 'plus_di': lambda bars, o, iv: adx(bars, o.period)[1],
    'minus_di': lambda bars, o, iv: adx(bars, o.period)[2],
    'vwap_upper': lambda bars, o, iv: vwap_bands(bars, o.mult, iv)[0], 'vwap_lower': lambda bars, o, iv: vwap_bands(bars, o.mult, iv)[1],
    **{k: (lambda key: lambda bars, o, iv: daily_levels(bars, iv)[key])(v) for k, v in _LV.items()},
    'orb_high': lambda bars, o, iv: opening_range(bars, o.period, iv)[0], 'orb_low': lambda bars, o, iv: opening_range(bars, o.period, iv)[1],
    **{k: (lambda key: lambda bars, o, iv: pivots(bars, iv)[key])(k) for k in ('pivot', 'r1', 's1', 'r2', 's2', 'cpr_top', 'cpr_bottom')},
    'cci': lambda bars, o, iv: cci(bars, o.period), 'mfi': lambda bars, o, iv: mfi(bars, o.period), 'obv': lambda bars, o, iv: obv(bars),
    'atr': lambda bars, o, iv: wilder(true_range(bars), o.period),
}
OVERLAY_KINDS = {'sma', 'ema', 'vwap', 'supertrend', 'bb_upper', 'bb_mid', 'bb_lower', 'vwap_upper', 'vwap_lower', 'prev_day_high',
                 'prev_day_low', 'prev_day_close', 'day_high', 'day_low', 'day_open', 'orb_high', 'orb_low', 'pivot', 'r1', 's1', 'r2',
                 's2', 'cpr_top', 'cpr_bottom'}


def evaluate(bars, conditions, interval, memo=None):
    memo = {} if memo is None else memo
    ok = [bool(conditions)] * len(bars)
    for cond in conditions:
        cond = cond if isinstance(cond, Condition) else Condition(**cond)
        a, b = series(bars, cond.left, interval, memo), series(bars, cond.right, interval, memo)
        for i in range(len(bars)):
            if not ok[i]: continue
            x, y = a[i], b[i]
            if x is None or y is None: ok[i] = False; continue
            if cond.op == '>': ok[i] = x > y
            elif cond.op == '<': ok[i] = x < y
            else:
                px, py = (a[i - 1], b[i - 1]) if i else (None, None)
                ok[i] = px is not None and py is not None and (
                    (px <= py and x > y) if cond.op == 'crosses_above' else (px >= py and x < y))
    return ok


def label(o):
    o = o if isinstance(o, Operand) else Operand(**o)
    return {'number': f'{o.value:g}', 'price': 'Close', 'open': 'Open', 'high': 'High', 'low': 'Low', 'volume': 'Volume',
            'change_pct': 'Change %', 'sma': f'SMA {o.period}', 'ema': f'EMA {o.period}', 'macd': f'MACD {o.fast},{o.slow}',
            'macd_signal': f'MACD signal {o.signal}', 'macd_hist': 'MACD histogram', 'rsi': f'RSI {o.period}',
            'roc': f'ROC {o.period} %', 'stoch_k': f'Stoch %K {o.period}', 'atr_pct': f'ATR % {o.period}',
            'volume_sma': f'Volume SMA {o.period}', 'vwap': 'VWAP', 'supertrend': f'Supertrend {o.period},{o.mult:g}',
            'supertrend_dir': f'Supertrend dir {o.period},{o.mult:g}', 'bb_upper': f'BB upper {o.period},{o.mult:g}',
            'bb_mid': f'BB mid {o.period}', 'bb_lower': f'BB lower {o.period},{o.mult:g}', 'bb_pct_b': f'BB %B {o.period}',
            'bb_width': f'BB width % {o.period}', 'adx': f'ADX {o.period}', 'plus_di': f'+DI {o.period}', 'minus_di': f'-DI {o.period}',
            'vwap_upper': f'VWAP +{o.mult:g}σ', 'vwap_lower': f'VWAP -{o.mult:g}σ', 'prev_day_high': 'Prev day high',
            'prev_day_low': 'Prev day low', 'prev_day_close': 'Prev day close', 'day_high': 'Day high', 'day_low': 'Day low',
            'day_open': 'Day open', 'orb_high': f'ORB {o.period}m high', 'orb_low': f'ORB {o.period}m low', 'pivot': 'Pivot',
            'r1': 'R1', 's1': 'S1', 'r2': 'R2', 's2': 'S2', 'cpr_top': 'CPR top', 'cpr_bottom': 'CPR bottom', 'cci': f'CCI {o.period}',
            'mfi': f'MFI {o.period}', 'obv': 'OBV', 'atr': f'ATR {o.period}'}[o.kind]


OP_TEXT = {'>': 'is above', '<': 'is below', 'crosses_above': 'crossed above', 'crosses_below': 'crossed below'}


def rules_text(conditions):
    return ' and '.join(f"{label(c.left)} {OP_TEXT[c.op]} {label(c.right)}"
                        for c in (x if isinstance(x, Condition) else Condition(**x) for x in conditions))


def signal_texts(s: StrategyConfig):
    """Plain-English reason for each raw entry signal, and the filters that also had to pass."""
    if s.template == 'ma_cross':
        m = s.ma_type.upper(); long_, short_ = (f'{m} {s.fast} crossed {d} {m} {s.slow}' for d in ('above', 'below'))
    elif s.template == 'macd_cross':
        long_, short_ = (f'MACD {s.macd_fast},{s.macd_slow} crossed {d} its {s.macd_signal} signal line' for d in ('above', 'below'))
    elif s.template == 'supertrend':
        long_, short_ = (f'Supertrend {s.st_period},{s.st_mult:g} flipped {d}' for d in ('up', 'down'))
    elif s.template == 'vwap_orb':
        long_ = f'Close broke above the {s.orb_minutes}-min opening-range high, above VWAP'
        short_ = f'Close broke below the {s.orb_minutes}-min opening-range low, below VWAP'
    else:
        long_, short_ = rules_text(s.long_entry) or 'no long rule', rules_text(s.short_entry) or 'no short rule'
    lf, sf = [], []
    if s.template == 'macd_cross' and s.macd_zero_filter: lf.append('MACD > 0'); sf.append('MACD < 0')
    if s.trend_filter: t = f'{s.trend_type.upper()} {s.trend_period}'; lf.append(f'close above {t}'); sf.append(f'close below {t}')
    if s.adx_filter: lf.append(f'ADX {s.adx_period} >= {s.adx_min:g}, +DI > -DI'); sf.append(f'ADX {s.adx_period} >= {s.adx_min:g}, -DI > +DI')
    if s.vwap_filter: lf.append('above VWAP'); sf.append('below VWAP')
    if s.supertrend_filter: lf.append('Supertrend up'); sf.append('Supertrend down')
    if s.rsi_filter: lf.append(f'RSI {s.rsi_period} < {s.rsi_long_max:g}'); sf.append(f'RSI {s.rsi_period} > {s.rsi_short_min:g}')
    return dict(long=long_, short=short_, long_filters=lf, short_filters=sf,
                long_exit=rules_text(s.long_exit) if s.template == 'custom' else '',
                short_exit=rules_text(s.short_exit) if s.template == 'custom' else '')


def strategy_signals(bars, s: StrategyConfig, interval, info=None):
    """Returns long_entry, short_entry, long_exit, short_exit lists and overlay/indicator series for charts.
    Pass a dict as info to also get which bars exit because of an exit rule (rule_lx/rule_sx) vs the opposite signal (opp_lx/opp_sx)."""
    n = len(bars); c = [b['c'] for b in bars]; memo = {}
    overlays, panes = {}, {}
    if s.template == 'ma_cross':
        f = (sma if s.ma_type == 'sma' else ema)(c, s.fast); sl = (sma if s.ma_type == 'sma' else ema)(c, s.slow)
        up = [i > 0 and None not in (f[i], sl[i], f[i - 1], sl[i - 1]) and f[i - 1] <= sl[i - 1] and f[i] > sl[i] for i in range(n)]
        dn = [i > 0 and None not in (f[i], sl[i], f[i - 1], sl[i - 1]) and f[i - 1] >= sl[i - 1] and f[i] < sl[i] for i in range(n)]
        overlays[f'{s.ma_type.upper()} {s.fast}'] = f; overlays[f'{s.ma_type.upper()} {s.slow}'] = sl
        le, se = up[:], dn[:]
    elif s.template == 'macd_cross':
        line, sig, hist = macd(c, s.macd_fast, s.macd_slow, s.macd_signal)
        up = [i > 0 and None not in (line[i], sig[i], line[i - 1], sig[i - 1]) and line[i - 1] <= sig[i - 1] and line[i] > sig[i] for i in range(n)]
        dn = [i > 0 and None not in (line[i], sig[i], line[i - 1], sig[i - 1]) and line[i - 1] >= sig[i - 1] and line[i] < sig[i] for i in range(n)]
        le, se = up[:], dn[:]
        if s.macd_zero_filter:
            le = [a and line[i] > 0 for i, a in enumerate(le)]; se = [a and line[i] < 0 for i, a in enumerate(se)]
        panes['MACD'] = dict(macd=line, signal=sig, hist=hist)
    elif s.template == 'supertrend':
        line, d = supertrend(bars, s.st_period, s.st_mult)
        up = [i > 0 and d[i] == 1 and d[i - 1] == -1 for i in range(n)]
        dn = [i > 0 and d[i] == -1 and d[i - 1] == 1 for i in range(n)]
        le, se = up[:], dn[:]
        overlays[f'Supertrend {s.st_period},{s.st_mult:g}'] = line
    elif s.template == 'vwap_orb':
        hi, lo = opening_range(bars, s.orb_minutes, interval)
        vw = series(bars, Operand(kind='vwap'), interval, memo)
        up = [i > 0 and None not in (hi[i], hi[i - 1]) and c[i - 1] <= hi[i - 1] and c[i] > hi[i] and c[i] > vw[i] for i in range(n)]
        dn = [i > 0 and None not in (lo[i], lo[i - 1]) and c[i - 1] >= lo[i - 1] and c[i] < lo[i] and c[i] < vw[i] for i in range(n)]
        le, se = up[:], dn[:]
        overlays[f'ORB {s.orb_minutes}m high'] = hi; overlays[f'ORB {s.orb_minutes}m low'] = lo; overlays['VWAP'] = vw
    else:
        up = evaluate(bars, s.long_entry, interval, memo) if s.long_entry else [False] * n
        dn = evaluate(bars, s.short_entry, interval, memo) if s.short_entry else [False] * n
        le, se = up[:], dn[:]
        for cond in s.long_entry + s.short_entry + s.long_exit + s.short_exit:
            for o in (cond.left, cond.right):
                if o.kind in OVERLAY_KINDS: overlays[label(o)] = series(bars, o, interval, memo)
    if s.trend_filter:
        t = (sma if s.trend_type == 'sma' else ema)(c, s.trend_period)
        le = [a and t[i] is not None and c[i] > t[i] for i, a in enumerate(le)]
        se = [a and t[i] is not None and c[i] < t[i] for i, a in enumerate(se)]
        overlays[f'{s.trend_type.upper()} {s.trend_period} (trend)'] = t
    if s.adx_filter:
        a, pdi, mdi = adx(bars, s.adx_period)
        le = [x and a[i] is not None and a[i] >= s.adx_min and pdi[i] > mdi[i] for i, x in enumerate(le)]
        se = [x and a[i] is not None and a[i] >= s.adx_min and mdi[i] > pdi[i] for i, x in enumerate(se)]
        panes['ADX'] = dict(adx=a, plus_di=pdi, minus_di=mdi)
    if s.vwap_filter:
        vw = series(bars, Operand(kind='vwap'), interval, memo)
        le = [x and c[i] > vw[i] for i, x in enumerate(le)]; se = [x and c[i] < vw[i] for i, x in enumerate(se)]
        overlays['VWAP'] = vw
    if s.supertrend_filter:
        line, d = supertrend(bars, s.st_period, s.st_mult)
        le = [x and d[i] == 1 for i, x in enumerate(le)]; se = [x and d[i] == -1 for i, x in enumerate(se)]
        overlays[f'Supertrend {s.st_period},{s.st_mult:g}'] = line
    if s.rsi_filter:
        r = rsi(c, s.rsi_period)
        le = [a and r[i] is not None and r[i] < s.rsi_long_max for i, a in enumerate(le)]
        se = [a and r[i] is not None and r[i] > s.rsi_short_min for i, a in enumerate(se)]
        panes['RSI'] = dict(rsi=r)
    if s.template == 'custom':
        lx = evaluate(bars, s.long_exit, interval, memo) if s.long_exit else [False] * n
        sx = evaluate(bars, s.short_exit, interval, memo) if s.short_exit else [False] * n
    else:
        lx, sx = [False] * n, [False] * n
    if info is not None:
        info.update(rule_lx=lx[:], rule_sx=sx[:], opp_lx=dn[:] if s.exit_on_opposite else [False] * n,
                    opp_sx=up[:] if s.exit_on_opposite else [False] * n)
    if s.exit_on_opposite:
        lx = [a or b for a, b in zip(lx, dn)]; sx = [a or b for a, b in zip(sx, up)]
    return le, se, lx, sx, overlays, panes


# ---------------------------------------------------------------- engine
def _hm(text):
    h, m = text.split(':'); return int(h) * 60 + int(m)


def _ist(ms):
    return datetime.fromtimestamp(ms / 1000, IST)


def _dist(level: Level, price):
    return level.value if level.unit == 'points' else price * level.value / 100


def _tick(x):
    return round_tick(x) if x > 0 else 0.0


def _charges(side, qty, price, product, cfg: ChargesConfig = ChargesConfig()):
    """Charges on one order as floats by component (brokerage, stt, ... and total)."""
    return {k: float(v) for k, v in charge_parts(side, qty, price, product, cfg).items()}


def _px(x):
    return f'{x:,.2f}'


def _lvl(level: Level):
    return f'{level.value:g}%' if level.unit == 'percent' else f'{level.value:g} pts'


def run_symbol(algo: Algo, bars, interval, start_ms=None):
    """Simulate the algo on one symbol. Signals are read at a candle's close and filled at the next candle's open.
    start_ms: no new position is opened before this time (earlier candles only warm up the indicators).
    Every trade carries reason (short category), exit_detail (which setting fired, its level and price) and entry_detail."""
    n = len(bars)
    info = {}
    le, se, lx, sx, overlays, panes = strategy_signals(bars, algo.strategy, interval, info)
    why = signal_texts(algo.strategy)
    daily = interval == '1d'
    intraday = algo.intraday and not daily
    product = 'intraday' if intraday else 'delivery'
    allow_long = algo.direction in ('long', 'both')
    allow_short = algo.direction in ('short', 'both') and intraday   # cash-equity shorts cannot be carried overnight
    t_from, t_to, sq = _hm(algo.time_from), _hm(algo.time_to), _hm(algo.squareoff)
    lots, trades, pending = [], [], None
    realized = 0.0; day = None; day_pnl = 0.0; day_trades = 0; halted = None; last_exit_bar = -10 ** 9
    curve = []

    def slip(price, buy, level):
        if not level.enabled: return _tick(price)
        d = _dist(level, price)
        return _tick(price + d if buy else price - d)

    def close(lot, raw, i, reason, detail, slipped=True):
        nonlocal realized, day_pnl, last_exit_bar
        s = 1 if lot['side'] == 'long' else -1
        price = slip(raw, s < 0, algo.exit_slippage) if slipped else _tick(raw)
        if slipped and algo.exit_slippage.enabled and price != _tick(raw):
            detail += f' · filled {_px(price)} after {_lvl(algo.exit_slippage)} exit slippage'
        elif abs(price - raw) > 1e-9:
            detail += f' · filled {_px(price)} (NSE ₹{tick_size(price)} tick)'
        exit_parts = _charges('sell' if s > 0 else 'buy', lot['qty'], price, product, algo.charges)
        ch = exit_parts['total']
        gross = s * lot['qty'] * (price - lot['entry'])
        net = gross - ch - lot['charges']
        parts = {k: round(lot['parts'][k] + exit_parts[k], 2) for k in PARTS}
        realized += net; day_pnl += net; last_exit_bar = i
        trades.append(dict(side=lot['side'], entry_time=lot['t'], exit_time=bars[i]['t'], entry=lot['entry'], exit=price,
                           qty=lot['qty'], gross=round(gross, 2), charges=round(ch + lot['charges'], 2), net=round(net, 2),
                           charges_parts=parts, reason=reason, exit_detail=detail, entry_detail=lot['why'], bars=i - lot['i']))

    def open_pnl(price):
        return sum((1 if x['side'] == 'long' else -1) * x['qty'] * (price - x['entry']) - x['charges'] for x in lots)

    for i, b in enumerate(bars):
        when = _ist(b['t']); minute = when.hour * 60 + when.minute
        if when.date() != day:
            if lots and intraday:  # data ended early the previous session
                for lot in lots: close(lot, bars[i - 1]['c'], i - 1, 'session end',
                                       f"Data for {_ist(bars[i - 1]['t']):%d %b} ended before the {algo.squareoff} square-off; closed at the last close {_px(bars[i - 1]['c'])}", False)
                lots = []
            day, day_pnl, day_trades, halted = when.date(), 0.0, 0, None
            if intraday: pending = None
        # 1. square-off
        if intraday and lots and minute >= sq:
            late = f' (the first {TIMEFRAMES[interval]} candle at or after {algo.squareoff})' if minute > sq else ''
            for lot in lots: close(lot, b['o'], i, 'square-off', f'Intraday square-off at {algo.squareoff} IST: closed at the {when:%H:%M} candle open {_px(b["o"])}{late}')
            lots = []; pending = None
        # 2. pending orders at the open
        if pending:
            kind, side, text = pending; pending = None
            if kind == 'exit':
                for lot in [x for x in lots if x['side'] == side]: close(lot, b['o'], i, text[0], f'{text[1]} at the previous candle close; exited at this open {_px(b["o"])}')
                lots = [x for x in lots if x['side'] != side]
            elif kind == 'reverse':
                for lot in lots: close(lot, b['o'], i, 'opposite signal',
                                       f'Reversed: {side} entry signal ({why[side]}) at the previous close; exited at this open {_px(b["o"])}')
                lots = []; kind = 'entry'
            if kind == 'entry' and not halted and not (intraday and minute >= sq):
                buy = side == 'long'
                price = slip(b['o'], buy, algo.entry_slippage)
                qty = algo.quantity if algo.qty_mode == 'shares' else int(
                    algo.capital * algo.allocation_pct / 100 * (algo.leverage if intraday else 1) / price / (1 + algo.pyramid))
                if qty >= 1:
                    parts = _charges('buy' if buy else 'sell', qty, price, product, algo.charges); ch = parts['total']
                    filters = why[f'{side}_filters']
                    sizing = (f'{qty} shares (fixed)' if algo.qty_mode == 'shares' else
                              f"{qty} shares = {algo.allocation_pct:g}% of ₹{algo.capital:,.0f}{f' x {algo.leverage:g} leverage' if intraday and algo.leverage != 1 else ''}"
                              f"{f' / {1 + algo.pyramid} pyramid slots' if algo.pyramid else ''}")
                    text = (f"{'Add-on ' if lots else ''}{side} entry: {why[side]}{' · filters: ' + ', '.join(filters) if filters else ''}"
                            f" · filled {_px(price)} (open {_px(b['o'])}) · {sizing}")
                    lots.append(dict(side=side, qty=qty, entry=price, t=b['t'], i=i, charges=ch, parts=parts, best=price, why=text)); day_trades += 1
        # 3. protective exits on this candle's range (stop is assumed to fill before target when both are inside one candle)
        for lot in list(lots):
            s = 1 if lot['side'] == 'long' else -1
            fixed = lot['entry'] - s * _dist(algo.stop_loss, lot['entry']) if algo.stop_loss.enabled else None
            trail = lot['best'] - s * _dist(algo.trailing_stop, lot['best']) if algo.trailing_stop.enabled else None
            stops = [x for x in (fixed, trail) if x is not None]
            stop = (max(stops) if s > 0 else min(stops)) if stops else None
            target = lot['entry'] + s * _dist(algo.take_profit, lot['entry']) if algo.take_profit.enabled else None
            hit_stop = stop is not None and (b['l'] <= stop if s > 0 else b['h'] >= stop)
            hit_tgt = target is not None and (b['h'] >= target if s > 0 else b['l'] <= target)
            if hit_stop:
                gap = (b['o'] < stop) if s > 0 else (b['o'] > stop)
                by_trail = trail is not None and (fixed is None or (trail > fixed if s > 0 else trail < fixed))
                if by_trail:
                    reason, text = 'trailing stop', (f"Trailing stop {_lvl(algo.trailing_stop)} from the best price {_px(lot['best'])} "
                                                     f"since entry = {_px(stop)}")
                else:
                    reason, text = 'stop loss', f"Stop loss {_lvl(algo.stop_loss)} from entry {_px(lot['entry'])} = {_px(stop)}"
                text += f" · candle opened past it at {_px(b['o'])}, filled at the open" if gap else ' · hit inside this candle'
                if hit_tgt: text += f" (target {_px(target)} was also inside this candle; the stop is assumed first)"
                close(lot, b['o'] if gap else stop, i, reason, text); lots.remove(lot)
            elif hit_tgt:
                gap = (b['o'] > target) if s > 0 else (b['o'] < target)
                text = f"Take profit {_lvl(algo.take_profit)} from entry {_px(lot['entry'])} = {_px(target)}"
                text += f" · candle opened past it at {_px(b['o'])}, filled at the open" if gap else ' · limit filled inside this candle'
                close(lot, b['o'] if gap else target, i, 'take profit', text, slipped=gap); lots.remove(lot)
            else:
                lot['best'] = max(lot['best'], b['h']) if s > 0 else min(lot['best'], b['l'])
        # daily limits: realized P&L today plus the open position marked at this close
        live = day_pnl + open_pnl(b['c']) if lots else day_pnl
        if algo.max_loss_day and live <= -algo.max_loss_day and halted != 'loss':
            halted = 'loss'
            for lot in lots: close(lot, b['c'], i, 'max loss per day',
                                   f'Max loss per day ₹{algo.max_loss_day:,.0f} reached (day P&L ₹{live:,.0f} at the {when:%H:%M} close); closed at {_px(b["c"])}, no more trades today')
            lots = []
        elif algo.max_profit_day and live >= algo.max_profit_day and halted != 'profit':
            halted = 'profit'
            for lot in lots: close(lot, b['c'], i, 'max profit per day',
                                   f'Max profit per day ₹{algo.max_profit_day:,.0f} reached (day P&L ₹{live:,.0f} at the {when:%H:%M} close); closed at {_px(b["c"])}, no more trades today')
            lots = []
        if algo.max_trades_day and day_trades >= algo.max_trades_day and not halted: halted = 'trades'
        # 4. signals at the close -> next open
        if i < n - 1:
            nxt = _ist(bars[i + 1]['t']); nmin = nxt.hour * 60 + nxt.minute
            same_day = nxt.date() == when.date()
            side_now = lots[0]['side'] if lots else None
            for sd, rule, opp in (('long', info['rule_lx'], info['opp_lx']), ('short', info['rule_sx'], info['opp_sx'])):
                if side_now == sd and (rule[i] or opp[i]):
                    other = 'short' if sd == 'long' else 'long'
                    pending = ('exit', sd, ('exit rule', f"{sd.title()} exit rule: {why[sd + '_exit']}") if rule[i] else
                               ('opposite signal', f'Opposite {other} signal: {why[other]}'))
            want = 'long' if le[i] and allow_long else 'short' if se[i] and allow_short else None
            in_window = daily or not algo.time_filter or t_from <= nmin <= t_to
            can_open = (want and not halted and in_window and (start_ms is None or bars[i + 1]['t'] >= start_ms)
                        and (daily or not intraday or (same_day and nmin < sq))
                        and (algo.reentry_block is None or i + 1 - last_exit_bar > algo.reentry_block)
                        and not (algo.max_trades_day and day_trades >= algo.max_trades_day))
            if can_open:
                if side_now is None or (pending and pending[0] == 'exit' and pending[1] == side_now and side_now != want):
                    pending = ('reverse', want, None) if side_now and side_now != want else ('entry', want, None)
                elif side_now == want and len(lots) <= algo.pyramid:
                    pending = pending or ('entry', want, None)
        curve.append([b['t'], round(algo.capital + realized + open_pnl(b['c']), 2)])
    for lot in lots:
        close(lot, bars[-1]['c'], n - 1, 'end of test', f"Still open when the test period ended; valued at the last close {_px(bars[-1]['c'])}", False)
    if curve: curve[-1][1] = round(algo.capital + realized, 2)
    markers = [dict(t=x['entry_time'], side=x['side'], kind='entry', price=x['entry']) for x in trades] + \
              [dict(t=x['exit_time'], side=x['side'], kind='exit', price=x['exit'], reason=x['reason']) for x in trades]
    return trades, curve, overlays, panes, markers


def metrics(trades, curve, capital):
    net = [t['net'] for t in trades]; wins = [x for x in net if x > 0]; losses = [x for x in net if x <= 0]
    peak, dd, dd_amt = capital, 0.0, 0.0
    for _, eq in curve:
        peak = max(peak, eq); dd = max(dd, (peak - eq) / peak * 100 if peak else 0); dd_amt = max(dd_amt, peak - eq)
    streak = best_w = best_l = 0
    for x in net:
        streak = (streak + 1 if streak >= 0 else 1) if x > 0 else (streak - 1 if streak <= 0 else -1)
        best_w = max(best_w, streak); best_l = max(best_l, -streak)
    days = {}
    for t, eq in curve: days[_ist(t).date()] = eq
    eqs = [capital] + list(days.values()); rets = [b / a - 1 for a, b in zip(eqs, eqs[1:]) if a]
    sharpe = 0.0
    if len(rets) > 1:
        m = sum(rets) / len(rets); sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1))
        sharpe = m / sd * math.sqrt(252) if sd else 0.0
    total = sum(net)
    pf = (sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else (None if not wins else 999)
    return dict(total_pnl=round(total, 2), gross_pnl=round(sum(t['gross'] for t in trades), 2),
                charges=round(sum(t['charges'] for t in trades), 2), return_pct=round(total / capital * 100, 2),
                trades=len(trades), wins=len(wins), losses=len(losses), win_rate=round(len(wins) / len(trades) * 100, 1) if trades else 0,
                avg_win=round(sum(wins) / len(wins), 2) if wins else 0, avg_loss=round(sum(losses) / len(losses), 2) if losses else 0,
                largest_win=round(max(wins), 2) if wins else 0, largest_loss=round(min(losses), 2) if losses else 0,
                profit_factor=None if pf is None else round(pf, 2), sharpe=round(sharpe, 2), max_drawdown=round(dd_amt, 2),
                max_drawdown_pct=round(dd, 2), win_streak=best_w, lose_streak=best_l, trading_days=len(days),
                avg_pnl_day=round(total / len(days), 2) if days else 0,
                long_trades=sum(1 for t in trades if t['side'] == 'long'), short_trades=sum(1 for t in trades if t['side'] == 'short'))


DASH_LISTS = {'dash-all': 'Dashboard: all NSE picks', 'dash-scanner': 'Dashboard: NSE scanner',
              'dash-gainers': 'Dashboard: NSE daily gainers', 'dash-session': 'Dashboard: NSE session gainers',
              'dash-60d': 'Dashboard: NSE 60-day gainers'}


def _clean(sym):
    sym = str(sym or '').upper().strip()
    return sym[:-3] if sym.endswith('.NS') else sym


def dashboard_lists():
    """NSE symbols currently shown on the trading dashboard (scanner, gainers, session gainers, 60-day gainers)."""
    import re
    out, errors = {k: [] for k in DASH_LISTS if k != 'dash-all'}, {}

    def add(key, rows):
        for r in rows or []:
            sym = _clean(r.get('symbol'))
            if re.match(SYMBOL, sym) and sym not in [x['symbol'] for x in out[key]]:
                out[key].append(dict(symbol=sym, price=r.get('price'), change_pct=r.get('change_pct')))
    try:
        from app import main
        scan = main.api_scan()
        add('dash-scanner', scan.get('indian_stocks'))
        add('dash-gainers', (scan.get('gainers') or {}).get('markets', {}).get('indian_stocks'))
    except Exception as exc:
        errors['scanner'] = str(exc)[:120]
    try:
        from app.nse_session import nse_gainers
        sess = nse_gainers(min_price=20, min_gain=3, min_turnover=10, min_rvol=2, require_rvol=False,
                           exclude_locked=False, sort='change_pct', descending=True)
        add('dash-session', sess.get('rows'))
    except Exception as exc:
        errors['session'] = str(exc)[:120]
    try:
        from fastapi import Response
        from app.gainers import historical_gainers
        add('dash-60d', historical_gainers(Response()).get('markets', {}).get('indian_stocks'))
    except Exception as exc:
        errors['60d'] = str(exc)[:120]
    seen, allrows = set(), []
    for key in ('dash-session', 'dash-gainers', 'dash-scanner', 'dash-60d'):
        for r in out[key]:
            if r['symbol'] not in seen:
                seen.add(r['symbol']); allrows.append(r)
    out['dash-all'] = allrows
    return out, errors


def dashboard_screeners():
    lists, _ = dashboard_lists()
    return [dict(id=k, name=name, symbols=[r['symbol'] for r in lists[k]] or ['RELIANCE'], timeframe='1d', conditions=[],
                 live=True, updated=_now()) for k, name in DASH_LISTS.items()]


def _symbols(algo: Algo, data):
    if algo.symbol_source == 'screener' and algo.screener_id in DASH_LISTS:
        return [r['symbol'] for r in dashboard_lists()[0][algo.screener_id]]
    if algo.symbol_source == 'screener' and algo.screener_id:
        scr = next((s for s in data['screeners'] if s['id'] == algo.screener_id), None)
        if not scr: raise HTTPException(404, 'The chosen screener no longer exists.')
        if scr.get('conditions'):
            res = screen_rows(Screener(**scr))
            return [r['symbol'] for r in res if r.get('match')] or []
        return scr['symbols']
    return algo.symbols


def backtest(req: BacktestRun):
    data = db()
    if req.algo_id:
        raw = next((a for a in data['algos'] if a['id'] == req.algo_id), None)
        if not raw: raise HTTPException(404, 'Algo not found')
        algo = Algo(**{k: v for k, v in raw.items() if k in Algo.model_fields})
    elif req.algo:
        algo = req.algo
    else:
        raise HTTPException(422, 'Choose an algorithm')
    if req.end < req.start: raise HTTPException(422, 'To date must be after From date')
    symbols = [s.upper() for s in _symbols(algo, data)]
    if not symbols: raise HTTPException(422, 'No symbols: the screener matched nothing today, or the list is empty.')
    if len(symbols) > 60: raise HTTPException(422, 'Backtest at most 60 symbols at a time.')
    start_ms = int(datetime(req.start.year, req.start.month, req.start.day, tzinfo=IST).timestamp() * 1000)
    end_ms = int((datetime(req.end.year, req.end.month, req.end.day, tzinfo=IST) + timedelta(days=1)).timestamp() * 1000)
    tf = algo.timeframe; warmup = {'15s': 1, '30s': 1, '45s': 1, '1m': 2, '3m': 3, '5m': 7, '15m': 15, '1d': 420}[tf] * 86400000
    notes = []

    def one(sym):
        try:
            bars = candles(sym, tf, start_ms - warmup, end_ms)
        except Exception as exc:
            return dict(symbol=sym, error=str(exc)[:160])
        if len(bars) < 30:
            if tf in nse_recorder.SECONDS:
                return dict(symbol=sym, error=f'only {len(bars)} {TIMEFRAMES[tf]} candles recorded so far; the live recorder adds them while NSE is open (09:15-15:30 IST)')
            return dict(symbol=sym, error=f'only {len(bars)} candles available')
        first = next((i for i, b in enumerate(bars) if b['t'] >= start_ms), None)
        if first is None: return dict(symbol=sym, error='no candles in the chosen period')
        trades, curve, overlays, panes, markers = run_symbol(algo, bars, tf, start_ms)
        trades = [t for t in trades if t['entry_time'] >= start_ms]
        curve = curve[first:]
        base = curve[0][1] if curve else algo.capital
        realized = algo.capital
        # rebuild the curve from in-period trades only (warm-up trades excluded)
        eq, k, rebuilt = algo.capital, 0, []
        exits = sorted(trades, key=lambda t: t['exit_time'])
        for t, _ in curve:
            while k < len(exits) and exits[k]['exit_time'] <= t: eq += exits[k]['net']; k += 1
            rebuilt.append([t, round(eq, 2)])
        covered = (_ist(bars[first]['t']).date(), _ist(bars[-1]['t']).date())
        return dict(symbol=sym, trades=trades, curve=rebuilt, metrics=metrics(trades, rebuilt, algo.capital), covered=covered,
                    first=first, bars=len(bars) - first)

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(one, symbols))
    ok = [r for r in results if 'error' not in r]
    for r in results:
        if 'error' in r: notes.append(f"{r['symbol']}: {r['error']}")
        elif tf in nse_recorder.SECONDS and r['covered'][0] > req.start:
            notes.append(f"{r['symbol']}: {TIMEFRAMES[tf]} candles come from the live recorder, which has data from "
                         f"{r['covered'][0]:%d %b %Y}; the test covers {r['covered'][0]:%d %b %Y} to {r['covered'][1]:%d %b %Y}.")
        elif r['covered'][0] > req.start + timedelta(days=4):
            notes.append(f"{r['symbol']}: free data only goes back to {r['covered'][0]:%d %b %Y} for {TIMEFRAMES[tf]} candles, "
                         f"so the test covers {r['covered'][0]:%d %b %Y} to {r['covered'][1]:%d %b %Y}.")
    all_trades = sorted([dict(t, symbol=r['symbol']) for r in ok for t in r['trades']], key=lambda t: t['exit_time'])
    base = algo.capital * max(len(ok), 1)   # every symbol trades its own capital
    eq, curve = base, []
    for t in all_trades:
        eq += t['net']; curve.append([t['exit_time'], round(eq, 2)])
    overall = metrics(all_trades, curve or [[start_ms, base]], base)
    overall['capital'] = base
    report = dict(id=uuid.uuid4().hex[:10], name=req.name or algo.name, note=req.note, saved=_now(), algo=algo.model_dump(),
                  period=[req.start.isoformat(), req.end.isoformat()], timeframe=tf, overall=overall, notes=notes,
                  symbols=[dict(symbol=r['symbol'], **({'error': r['error']} if 'error' in r else r['metrics'])) for r in results],
                  trades=all_trades[-2000:], curve=curve,
                  charges_breakdown={k: round(sum(t['charges_parts'][k] for t in all_trades), 2) for k in PARTS},
                  charges_used=describe_charges(algo.charges),
                  source='Data: Yahoo Finance (free). Charges: ' + describe_charges(algo.charges) + '.')
    if req.save:
        with _lock:
            d = _load(); d['backtests'].insert(0, report); d['backtests'] = d['backtests'][:50]; _save(d)
    return report


def screen_rows(scr: Screener):
    days = {'5m': 10, '15m': 20, '1d': 420}[scr.timeframe]
    end = int(datetime.now().timestamp() * 1000)

    def one(sym):
        try:
            bars = candles(sym, scr.timeframe, end - days * 86400000, end)
            if len(bars) < 2: return dict(symbol=sym, error='no data')
            memo = {}
            hit = evaluate(bars, scr.conditions, scr.timeframe, memo)[-1] if scr.conditions else True
            last, prev = bars[-1], bars[-2]
            cols = {}
            for cond in scr.conditions:
                for o in (cond.left, cond.right):
                    if o.kind not in ('number', 'price'):
                        v = series(bars, o, scr.timeframe, memo)[-1]; cols[label(o)] = None if v is None else round(v, 2)
            day_bars = [b for b in bars if _ist(b['t']).date() == _ist(last['t']).date()]
            vols = [b['v'] for b in bars[-21:-1]]
            return dict(symbol=sym, exchange='NSE', match=bool(hit), open=day_bars[0]['o'], high=max(b['h'] for b in day_bars),
                        low=min(b['l'] for b in day_bars), close=last['c'], change_pct=round((last['c'] / prev['c'] - 1) * 100, 2),
                        volume=sum(b['v'] for b in day_bars), rel_volume=round(last['v'] / (sum(vols) / len(vols)), 2) if vols and sum(vols) else None,
                        values=cols, time=last['t'])
        except Exception as exc:
            return dict(symbol=sym, error=str(exc)[:120])
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(one, [s.upper() for s in scr.symbols]))
    return sorted(rows, key=lambda r: (not r.get('match'), 'error' in r, -(r.get('volume') or 0)))


# ---------------------------------------------------------------- API
CHART_EXTRAS = {
    'supertrend': (('supertrend',), dict(period=10, mult=3)), 'bb': (('bb_upper', 'bb_mid', 'bb_lower'), dict(period=20, mult=2)),
    'vwap_bands': (('vwap', 'vwap_upper', 'vwap_lower'), dict(mult=1)), 'levels': (('prev_day_high', 'prev_day_low', 'prev_day_close'), {}),
    'orb': (('orb_high', 'orb_low'), dict(period=15)), 'pivots': (('cpr_top', 'cpr_bottom', 'r1', 's1'), {}),
    'adx': (('adx', 'plus_di', 'minus_di'), dict(period=14)), 'cci': (('cci',), dict(period=20)), 'mfi': (('mfi',), dict(period=14)),
    'obv': (('obv',), {}),
}


@router.on_event('startup')
def _start_recorder():
    nse_recorder.start()


class ChargesPreview(BaseModel):
    charges: ChargesConfig = ChargesConfig()
    value: float = Field(100000, gt=0, le=1e9)
    price: float = Field(500, gt=0, le=1e6)


@router.post('/charges/preview')
def charges_preview(req: ChargesPreview):
    """Buy + sell at the same price for an intraday and a delivery round trip, by component."""
    from app.nse_charges import PART_NAMES
    qty = max(1, int(req.value // req.price))
    out = dict(value=round(qty * req.price, 2), price=req.price, qty=qty, parts=list(PARTS), names=PART_NAMES,
               description=describe_charges(req.charges))
    for product, label in (('intraday', 'Intraday (MIS)'), ('delivery', 'Delivery (CNC)')):
        b, s_ = charge_parts('buy', qty, req.price, product, req.charges), charge_parts('sell', qty, req.price, product, req.charges)
        parts = {k: float(b[k] + s_[k]) for k in PARTS}; total = float(b['total'] + s_['total'])
        out[product] = dict(label=label, parts=parts, total=total, pct=total / (qty * req.price) * 100)
    return out


@router.get('/recorder')
def recorder_status():
    return nse_recorder.status()


@router.get('/meta')
def meta():
    return dict(universe=list(LARGE_CAPS), timeframes=TIMEFRAMES, history_days={k: v for k, v in SUPPORTED.items()},
                indicators=INDICATORS)


@router.get('/algos')
def list_algos():
    return db()['algos']


@router.post('/algos')
def save_algo(algo: Algo):
    with _lock:
        d = _load(); row = algo.model_dump(); row['symbols'] = [s.upper() for s in row['symbols']]
        row['updated'] = _now()
        if algo.id and any(a['id'] == algo.id for a in d['algos']):
            d['algos'] = [dict(a, **row) if a['id'] == algo.id else a for a in d['algos']]
        else:
            row['id'] = uuid.uuid4().hex[:10]; row['active'] = False; d['algos'].insert(0, row)
        _save(d)
    return row


@router.delete('/algos/{algo_id}')
def delete_algo(algo_id: str):
    with _lock:
        d = _load(); d['algos'] = [a for a in d['algos'] if a['id'] != algo_id]; _save(d)
    return {'ok': True}


@router.get('/screeners')
def list_screeners():
    return dashboard_screeners() + db()['screeners']


@router.get('/dashboard-lists')
def get_dashboard_lists():
    lists, errors = dashboard_lists()
    return dict(lists=lists, names=DASH_LISTS, errors=errors)


@router.post('/screeners')
def save_screener(scr: Screener):
    with _lock:
        d = _load(); row = scr.model_dump(); row['symbols'] = [s.upper() for s in row['symbols']]; row['updated'] = _now()
        if scr.id in DASH_LISTS:
            raise HTTPException(422, 'Dashboard lists update themselves; save a copy under a new name instead.')
        if scr.id and any(s['id'] == scr.id for s in d['screeners']):
            d['screeners'] = [row if s['id'] == scr.id else s for s in d['screeners']]
        else:
            row['id'] = uuid.uuid4().hex[:10]; d['screeners'].insert(0, row)
        _save(d)
    return row


@router.delete('/screeners/{sid}')
def delete_screener(sid: str):
    with _lock:
        d = _load(); d['screeners'] = [s for s in d['screeners'] if s['id'] != sid]; _save(d)
    return {'ok': True}


@router.post('/screen')
def run_screen(scr: Screener):
    rows = screen_rows(scr)
    return dict(rows=rows, matches=sum(1 for r in rows if r.get('match')))


@router.post('/backtests')
def run_backtest(req: BacktestRun):
    return backtest(req)


@router.get('/backtests')
def list_backtests():
    return [dict(id=b['id'], name=b['name'], note=b.get('note', ''), saved=b['saved'], total_pnl=b['overall']['total_pnl'],
                 trades=b['overall']['trades'], timeframe=b['timeframe'], period=b['period']) for b in db()['backtests']]


@router.get('/backtests/{bid}')
def get_backtest(bid: str):
    b = next((x for x in db()['backtests'] if x['id'] == bid), None)
    if not b: raise HTTPException(404, 'Backtest not found')
    return b


@router.patch('/backtests/{bid}')
def rename_backtest(bid: str, body: dict):
    with _lock:
        d = _load()
        for b in d['backtests']:
            if b['id'] == bid:
                b['name'] = str(body.get('name', b['name']))[:60]; b['note'] = str(body.get('note', b.get('note', '')))[:200]
        _save(d)
    return {'ok': True}


@router.delete('/backtests/{bid}')
def delete_backtest(bid: str):
    with _lock:
        d = _load(); d['backtests'] = [b for b in d['backtests'] if b['id'] != bid]; _save(d)
    return {'ok': True}


@router.get('/chart')
def chart(symbol: str, timeframe: Literal['15s', '30s', '45s', '1m', '3m', '5m', '15m', '1d'] = '5m', days: int = 5, algo_id: Optional[str] = None,
          extras: str = ''):
    import re
    if not re.match(SYMBOL, symbol): raise HTTPException(422, 'Invalid symbol')
    end = int(datetime.now().timestamp() * 1000)
    warm = {'15s': 1, '30s': 1, '45s': 1, '1m': 2, '3m': 3, '5m': 7, '15m': 15, '1d': 420}[timeframe]
    try:
        bars = candles(symbol.upper(), timeframe, end - (days + warm) * 86400000, end)
    except Exception as exc:
        raise HTTPException(502, str(exc)[:200])
    if not bars and timeframe in nse_recorder.SECONDS:
        raise HTTPException(404, f'No {TIMEFRAMES[timeframe]} candles recorded yet for {symbol.upper()}. The free live recorder builds them while NSE is open (09:15-15:30 IST, Mon-Fri) for algo symbols and dashboard picks.')
    if not bars: raise HTTPException(404, f'No candles for {symbol.upper()}')
    cut = next((i for i, b in enumerate(bars) if b['t'] >= end - days * 86400000), 0)
    out = dict(symbol=symbol.upper(), timeframe=timeframe, bars=bars[cut:], overlays={}, panes={}, markers=[], levels={})
    memo = {}
    for name in [x for x in extras.split(',') if x][:12]:
        if name not in CHART_EXTRAS: continue
        kind, opts = CHART_EXTRAS[name]
        for k in kind:
            o = Operand(kind=k, **opts); v = series(bars, o, timeframe, memo)[cut:]
            if name in ('adx', 'cci', 'mfi', 'obv'):
                out['panes'].setdefault(name.upper(), {})[label(o)] = v
            elif name in ('levels', 'pivots', 'orb'):
                out['levels'][label(o)] = v
            else:
                out['overlays'][label(o)] = v
    if algo_id:
        raw = next((a for a in db()['algos'] if a['id'] == algo_id), None)
        if raw:
            algo = Algo(**{k: v for k, v in raw.items() if k in Algo.model_fields}); algo.timeframe = timeframe
            trades, curve, overlays, panes, markers = run_symbol(algo, bars, timeframe)
            t0 = bars[cut]['t']
            out['overlays'] = {k: v[cut:] for k, v in overlays.items()}
            out['panes'] = {k: {n: s[cut:] for n, s in v.items()} for k, v in panes.items()}
            out['markers'] = [m for m in markers if m['t'] >= t0]
            out['trades'] = [t for t in trades if t['entry_time'] >= t0]
    return out
