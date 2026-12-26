"""Practice a past NSE day as if it were live.

You pick a day and a start time; a clock then runs through that session. Everything the page shows is cut at the clock:
  * Scanner: app.scanner's own functions (the live shortlist rules), every minute, on what was known at that minute.
  * Session gainers: the live defaults (price, gain, turnover, same-time volume) on NIFTY 500 stocks.
  * Desk: app.nse_desk's own rules. Charts: 1-minute prices up to the clock; the last candle is still forming.
  * Orders: app.nse_paper's engine in a separate database. The clock moves in whole minutes. At 10:30 you know every price
    before 10:30, and a market order fills at the first price traded from 10:30 on, plus slippage. Inside a minute the order
    of prices is unknown, so a stop is always taken before a target, and a limit or target needs price to trade through it.

Not available for past days, and never made up: bid/ask prices, the scanner's spread check, and circuit-lock status.
Data: free Upstox 1-minute and daily candles. Nothing is ever sent to a broker.
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from statistics import fmean
from types import SimpleNamespace
from typing import Literal, Optional
from urllib.parse import quote as url_quote

import numpy as np
import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import archive_nse, nse_algo as A, nse_desk, nse_paper as P, nse_shortlist as N, scanner

IST, MINUTES = N.IST, N.MINUTES
DB_PATH = P.DATA / 'nse_practice.sqlite3'
INDEXES = {'NIFTY 50': 'NSE_INDEX|Nifty 50', 'BANK NIFTY': 'NSE_INDEX|Nifty Bank', 'INDIA VIX': 'NSE_INDEX|India VIX'}
SESSIONS = {'1m': 5, '3m': 10, '5m': 24, '15m': 24}      # sessions of history on the chart
SLIPPAGE = 0.02                                          # percent, when the paper settings have none: past bid/ask is unknown
LISTS = {'dash-all': 'Dashboard: all NSE picks', 'dash-scanner': 'Dashboard: NSE scanner', 'dash-session': 'Dashboard: NSE session gainers'}
SOURCE = 'Upstox 1-minute candles of that day'
router = APIRouter(prefix='/api/nse/practice')
_lock = threading.RLock()
_loaded = SimpleNamespace(day=None, box=None)
_calendar = {}

SCHEMA = """
CREATE TABLE IF NOT EXISTS practice (id INTEGER PRIMARY KEY CHECK (id = 1), run INTEGER NOT NULL, day TEXT NOT NULL, start INTEGER NOT NULL,
    minute INTEGER NOT NULL, capital REAL NOT NULL);
CREATE TABLE IF NOT EXISTS results (run INTEGER PRIMARY KEY, day TEXT NOT NULL, start INTEGER NOT NULL, minute INTEGER NOT NULL, capital REAL NOT NULL,
    net REAL NOT NULL, charges REAL NOT NULL, trades INTEGER NOT NULL, wins INTEGER NOT NULL, saved TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS brackets (symbol TEXT PRIMARY KEY, stop INTEGER, target INTEGER);
"""


def db():
    con = P.connect(DB_PATH); con.executescript(SCHEMA); return con


def clock_text(m):
    return f'{(555 + m) // 60:02d}:{(555 + m) % 60:02d}'


def at(day, m):
    return datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST) + timedelta(minutes=m)


# ---------------------------------------------------------------- one past day, loaded once
class Day:
    """All candles of one session and the 24 before it. Every public method takes the clock minute m and uses only minutes before m."""

    def __init__(self, day):
        now = datetime.now(IST); pool = ThreadPoolExecutor(4); asked = {name: pool.submit(self._index, day, key) for name, key in INDEXES.items()}; pool.shutdown(wait=False)
        F, self.notes = N.prepare(day, day, 5, now)
        self.day, self.F, self.d, self.days, self.symbols = day, F, F.test[-1], F.days, F.symbols
        self.ix = {s: i for i, s in enumerate(F.symbols)}; self.cfg = scanner.nse_momentum_config()
        self.raw = np.stack([N.load_session(x, F.symbols).astype(np.float32) for x in F.days], 1)      # [stock, session, minute, ohlcv]; empty = no trade
        M = F.minutes(self.d); self.close = M[..., 3]
        self.high, self.low = np.maximum.accumulate(M[..., 1], 1), np.minimum.accumulate(M[..., 2], 1)
        self.volume = np.cumsum(M[..., 4], 1); self.value = np.cumsum(M[..., 1:4].mean(2) * M[..., 4], 1)
        self.prev, self.adtv = F.prev[:, self.d], F.adtv[:, self.d]
        with np.errstate(all='ignore'):
            opened = np.where(np.isfinite(self.raw[:, self.d, 0, 0]), self.raw[:, self.d, 0, 0], self.close[:, 0])
            self.sane = np.abs(opened / self.prev - 1) < 0.21     # a bigger opening gap is a split or bonus the reference price misses
        self.keys = archive_nse.instrument_keys(now); self.extra, self.past, self.cache = {}, {}, {}
        self.daily = N.daily_candles(F.symbols, day - timedelta(days=60), F.days[self.d - 1], self.keys)
        self.index = {}
        for name, job in asked.items():
            days, rows, prev = job.result(); at_ = {x: i for i, x in enumerate(days)}; empty = np.full((MINUTES, 5), np.nan, np.float32)
            self.index[name] = np.stack([rows[at_[x]] if x in at_ else empty for x in F.days]), prev

    def _rows(self, key):
        first, parts = self.days[0], []; k = url_quote(key, safe='')
        while first <= self.day:                                    # one request covers at most a month
            last = min(first + timedelta(days=27), self.day); parts.append(f'/{k}/minutes/1/{last}/{first}'); first = last + timedelta(days=1)
        with ThreadPoolExecutor(3) as pool: out = sum(pool.map(N._candles, parts), [])
        table = N._table(out, self.days); return np.stack([table[x] for x in self.days])

    @staticmethod
    def _daily(key, day, back=700):
        rows = sorted(N._candles(f"/{url_quote(key, safe='')}/days/1/{day - timedelta(days=1)}/{day - timedelta(days=back)}"), key=lambda r: r[0])
        return np.array([int(r[0][:10].replace('-', '')) for r in rows], np.int64), np.array([[float(x) for x in r[1:6]] for r in rows]).reshape(-1, 5)

    @classmethod
    def _index(cls, day, key):
        """Minutes of an index for this day and the week before, and its previous official close; saved once read."""
        path = N.STORE / 'index' / f"{N._num(day)}-{key.split('|')[1].replace(' ', '')}.npz"
        try:
            with np.load(path) as z: return [date.fromisoformat(str(x)) for x in z['days']], z['rows'], float(z['prev'])
        except (OSError, ValueError, KeyError): pass
        with ThreadPoolExecutor(2) as pool:
            daily = pool.submit(cls._daily, key, day, 20); got = N._candles(f"/{url_quote(key, safe='')}/minutes/1/{day}/{day - timedelta(days=12)}"); _, px = daily.result()
        days = sorted({date.fromisoformat(r[0][:10]) for r in got}); table = N._table(got, days); rows = np.stack([table[x] for x in days]); prev = float(px[-1, 3])
        path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix('.tmp.npz'); np.savez_compressed(tmp, days=np.array([x.isoformat() for x in days]), rows=rows, prev=prev); tmp.replace(path)
        return days, rows, prev

    def series(self, symbol):
        """[session, minute, ohlcv] and the previous close. Stocks outside the NIFTY 500 are downloaded when first opened."""
        if symbol in self.ix: i = self.ix[symbol]; return self.raw[i], (None if np.isnan(self.prev[i]) else float(self.prev[i]))
        if symbol not in self.extra:
            if symbol not in self.keys: raise HTTPException(404, f'No candles for {symbol} on {self.day:%d %b %Y}.')
            try: table, (dd, px) = self._rows(self.keys[symbol]), self._daily(self.keys[symbol], self.day)
            except (requests.RequestException, ValueError) as exc: raise HTTPException(502, f'The free data source did not answer for {symbol}. Try again.') from exc
            self.daily[symbol] = (dd, px); self.extra[symbol] = table, float(px[-1, 3]) if len(px) else None
        return self.extra[symbol]

    def daily_bars(self, symbol):
        """Finished daily candles before this day; two years, read once per stock."""
        if symbol not in self.past:
            try: self.past[symbol] = self._daily(self.keys[symbol], self.day)
            except (KeyError, requests.RequestException, ValueError): self.past[symbol] = self.daily.get(symbol, (np.zeros(0, np.int64), np.zeros((0, 5))))
        return self.past[symbol]

    # ---- prices
    def last(self, symbol, m):
        """(last traded price, previous close) as known at minute m."""
        rows, prev = self.series(symbol); c = rows[self.d, :m, 3]; c = c[np.isfinite(c)]
        if len(c): return round(float(c[-1]), 2), prev
        if prev is None: raise HTTPException(404, f'{symbol} had not traded yet at {clock_text(m)}.')
        return prev, prev

    def candle(self, symbol, m):
        """The candle of minute m itself, or None if nothing traded. Only the order engine reads this, to fill orders already placed."""
        if m >= MINUTES: return None
        r = self.series(symbol)[0][self.d, m]; return None if np.isnan(r[3]) else [round(float(x), 2) for x in r]

    def quote(self, symbol, m):
        ltp, prev = self.last(symbol, m); known = at(self.day, m)
        return dict(symbol=symbol, name=symbol, ltp=ltp, previous_close=prev, change_pct=round((ltp / prev - 1) * 100, 2) if prev else None, bid=None, ask=None,
                    as_of=known.isoformat(), source=f'{self.day:%d %b %Y}, {clock_text(m)}', market_open=m < MINUTES, fresh=m < MINUTES)

    def fill_quote(self, symbol, m):
        c = self.candle(symbol, m); q = self.quote(symbol, m); return dict(q, ltp=c[0], fresh=True) if c else dict(q, fresh=False)

    # ---- lists
    def _memo(self, name, m, make):
        key = name, m
        if key not in self.cache:
            if len(self.cache) > 60: self.cache.clear()
            self.cache[key] = make()
        return self.cache[key]

    def _bars(self, i, b):
        """Five-minute bars finished by scan b, as the live scanner receives them."""
        F, d, step = self.F, self.d, timedelta(minutes=5); key = 'bars', i
        if key not in self.extra:
            o, h, l, c, v = (a[i].tolist() for a in F.five); starts = [at(x, 0) for x in F.days]
            self.extra[key] = [scanner.Bar(starts[s] + k * step, o[s][k], h[s][k], l[s][k], c[s][k], v[s][k]) for s in range(d) for k in range(N.SCANS) if c[s][k] == c[s][k]]
        o, h, l, c, v = (a[i, d, :b].tolist() for a in F.five); start = at(self.day, 0)
        return self.extra[key] + [scanner.Bar(start + k * step, o[k], h[k], l[k], c[k], v[k]) for k in range(b) if c[k] == c[k]]

    def scan(self, m):
        return self._memo('scan', m, lambda: self._scan(m))

    def _scan(self, m):
        cfg, b = self.cfg, m // 5
        if b < 1: return []                                         # the live scanner also waits for the first finished 5-minute candle
        k = m - 1
        with np.errstate(all='ignore'):
            price, value, vol = self.close[:, k], self.value[:, k], self.volume[:, k]; change = (price / self.prev - 1) * 100; vwap = value / vol
            ok = self.sane & self.F.member[:, self.d] & (price >= cfg.min_price) & (price <= cfg.max_price) & (self.adtv >= cfg.min_avg_value_cr) & (change >= cfg.min_day_change_pct) \
                & (change <= cfg.max_day_change_pct) & (vol > 0)
            pace = value / 1e7 / self.adtv
        picked = np.flatnonzero(ok); picked = picked[np.argsort(-pace[picked], kind='stable')][:cfg.intraday_candidates]; now, rows = at(self.day, m), []
        for i in picked:
            q = dict(symbol=self.symbols[i], price=round(float(price[i]), 2), change_pct=float(change[i]), vwap=float(vwap[i]), turnover_cr=float(value[i]) / 1e7, volume=float(vol[i]),
                     day_high=round(float(self.high[i, k]), 2), day_low=round(float(self.low[i, k]), 2), session_date=self.day)
            row, _ = scanner.evaluate_nse_candidate(q, float(self.adtv[i]), self._bars(i, b), now, cfg)
            if row: rows.append(dict(row, as_of=now.isoformat(), spread_status='Not available for past days'))
        return scanner.rank_nse(rows, cfg)[:cfg.limit]

    def gainers(self, m):
        return self._memo('gainers', m, lambda: self._gainers(m))

    def _gainers(self, m, min_price=20, min_gain=3, min_turnover=10, min_rvol=2):
        """The live session-gainer rules with the dashboard's default filters."""
        if m < 1: return []
        k, d, b = m - 1, self.d, m // 5; out = []
        with np.errstate(all='ignore'):
            price, value = self.close[:, k], self.value[:, k] / 1e7; change = (price / self.prev - 1) * 100
            found = np.flatnonzero(self.sane & self.F.member[:, d] & (price >= min_price) & (change >= min_gain) & (value >= min_turnover))
        for i in found:
            rvol, v = None, self.F.five[4][i]
            if b:                                                    # same finished 5-minute candles today and on the four sessions before
                whole = lambda s: float(v[s, :b].sum()) if np.all(v[s, :b] > 0) else None
                today, before = whole(d), [x for x in map(whole, range(max(0, d - 4), d)) if x is not None]
                if today is not None and len(before) >= 2: rvol = today / fmean(before)
            if rvol is not None and rvol < min_rvol: continue
            out.append(dict(symbol=self.symbols[i], price=round(float(price[i]), 2), change_pct=float(change[i]), turnover=round(float(value[i]), 2), volume=float(self.volume[i, k]), rvol=None if rvol is None else round(rvol, 2)))
        return sorted(out, key=lambda r: (-r['change_pct'], r['symbol']))

    def lists(self, m):
        brief = lambda rows: [dict(symbol=r['symbol'], price=r['price'], change_pct=r['change_pct']) for r in rows]
        out = {'dash-session': brief(self.gainers(m)), 'dash-scanner': brief(self.scan(m))}
        out['dash-all'] = list({r['symbol']: r for r in reversed(out['dash-session'] + out['dash-scanner'])}.values())[::-1]
        return out

    def prices(self, m):
        """Every NIFTY 500 stock at minute m, for the watchlist."""
        if m < 1: return [dict(symbol=s, close=round(float(p), 2), change_pct=0.0) for s, p in zip(self.symbols, self.prev) if p == p]
        k = m - 1; rows = []
        for i, s in enumerate(self.symbols):
            if self.close[i, k] != self.close[i, k] or self.prev[i] != self.prev[i]: continue
            c = float(self.close[i, k]); rows.append(dict(symbol=s, close=round(c, 2), change_pct=round((c / float(self.prev[i]) - 1) * 100, 2), high=round(float(self.high[i, k]), 2), low=round(float(self.low[i, k]), 2), volume=float(self.volume[i, k])))
        return rows

    # ---- desk and chart
    def _five(self, rows, m):
        """Finished 5-minute candles of the last six sessions in the desk's format."""
        out = []
        for s in range(max(0, self.d - 5), self.d + 1):
            for x in self._group(rows[s], 5, m // 5 * 5 if s == self.d else MINUTES):
                out.append(dict(t=int(at(self.days[s], x[0]).timestamp() * 1000), day=self.days[s], minute=555 + x[0], o=x[1], h=x[2], l=x[3], c=x[4], v=x[5]))
        return out

    @staticmethod
    def _group(rows, tf, upto):
        """[(minute, open, high, low, close, volume)] from the minutes before `upto`; minutes without a trade add nothing."""
        out, cur = [], None
        for j, r in enumerate(rows[:upto].tolist()):
            if r[3] != r[3]: continue
            slot = j - j % tf
            if cur is None or cur[0] != slot: cur = [slot, r[0], r[1], r[2], r[3], r[4]]; out.append(cur)
            else: cur[2] = max(cur[2], r[1]); cur[3] = min(cur[3], r[2]); cur[4] = r[3]; cur[5] += r[4]
        return [[x[0], *(round(y, 2) for y in x[1:5]), x[5]] for x in out]

    def desk(self, m):
        return self._memo('desk', m, lambda: self._desk(m))

    def _desk(self, m):
        def snap(rows, prev):
            bars = self._five(rows, m); return nse_desk.snapshot(bars, prev if bars and bars[-1]['day'] == self.day else None)
        names = list(dict.fromkeys([r['symbol'] for r in self.lists(m)['dash-all']] + [s for s in nse_desk.LARGE_CAPS if s in self.ix]))[:80]
        return nse_desk.build(nse_desk.session_clock(at(self.day, m)), lambda name: snap(*self.index[name]), names, lambda s: snap(*self.series(s)),
                              f'Practice: {SOURCE} ({self.day:%d %b %Y}), finished 5-minute candles only.')

    def chart(self, symbol, tf, m, only_today=False):
        rows, _ = self.series(symbol)
        if tf == '1d':
            dd, px = self.daily_bars(symbol); bars = []
            for n, p in zip(dd.tolist(), px.tolist()):
                t = int(datetime(n // 10000, n // 100 % 100, n % 100, tzinfo=N.ZoneInfo('UTC')).timestamp() * 1000); bars.append(dict(t=t, end=t + 86399999, o=p[0], h=p[1], l=p[2], c=p[3], v=p[4]))
            x = self._group(rows[self.d], MINUTES, m)
            if x: t = int(datetime(self.day.year, self.day.month, self.day.day, tzinfo=N.ZoneInfo('UTC')).timestamp() * 1000); bars.append(dict(t=t, end=t + 86399999, **dict(zip('ohlcv', x[0][1:]))))
            return bars
        n, first, bars = int(tf[:-1]), self.d if only_today and m else max(0, self.d - SESSIONS[tf]), []
        for s in range(first, self.d + 1):
            base = int(at(self.days[s], 0).timestamp() * 1000)
            bars += [dict(t=base + x[0] * 60000, end=base + (x[0] + n) * 60000 - 1, **dict(zip('ohlcv', x[1:]))) for x in self._group(rows[s], n, m if s == self.d else MINUTES)]
        return bars


# ---------------------------------------------------------------- the running session
def _row():
    with closing(db()) as con: r = con.execute('SELECT * FROM practice').fetchone()
    return dict(r, day=date.fromisoformat(r['day'])) if r else None


def _load(day):
    with _lock:
        if _loaded.day != day:
            _loaded.box = None; _loaded.day = None                   # free the old day first
            try: _loaded.box = Day(day)
            except requests.RequestException as exc: raise HTTPException(502, 'The free data source is not answering. Try again in a few minutes.') from exc
            _loaded.day = day
        return _loaded.box


def session():
    s = _row()
    if not s: raise HTTPException(409, 'Start a practice day first.')
    return s, _load(s['day'])


def state(s=None):
    s = s or _row()
    if not s: return dict(active=False)
    return dict(active=True, run=s['run'], day=s['day'].isoformat(), start=s['start'], minute=s['minute'], time=clock_text(s['minute']), now=int(at(s['day'], s['minute']).timestamp() * 1000), ended=s['minute'] >= MINUTES, capital=s['capital'])


def days_available():
    """Finished NSE sessions with 24 earlier ones behind them, oldest first. Weekend special sessions are left out."""
    now = datetime.now(IST); final = (now.hour, now.minute) >= (15, 45); key = now.date(), final
    if _calendar.get('key') != key:
        saved = sorted(datetime.strptime(p.stem, '%Y%m%d').date() for p in (N.STORE / 'minutes').glob('[0-9]*.npz') if '.' not in p.stem)
        first = saved[0] if saved else now.date() - timedelta(days=120)
        try: found = N.trading_days(first, now.date(), now)
        except requests.RequestException:
            if not saved: raise HTTPException(502, 'The trading calendar is not available. Check the internet connection and try again.')
            return [d for d in saved if d.weekday() < 5][24:]
        _calendar.update(key=key, days=[d for d in found if d < now.date() or final][24:])
    return [d for d in _calendar['days'] if d.weekday() < 5]


# ---------------------------------------------------------------- orders
def _busy_symbols(con):
    return [r[0] for r in con.execute("SELECT symbol FROM positions UNION SELECT symbol FROM orders WHERE status = 'OPEN'")]


def _paper(s, box):
    m = s['minute']
    with closing(db()) as con: names = _busy_symbols(con); brackets = {r['symbol']: r for r in con.execute('SELECT * FROM brackets')}
    out = P.snapshot({n: box.quote(n, m) for n in names}, DB_PATH, at(s['day'], m))
    for p in out['positions']:
        b = brackets.get(p['symbol']); p['stop'], p['target'] = ((None if b[k] is None else P.rupees(b[k])) for k in ('stop', 'target')) if b else (None, None)
    return dict(out, practice=True, note='Practice trades at prices of a past day. Nothing is sent to an exchange.')


def _tidy(con):
    """A stop or target lives as long as its position or an order that may open one."""
    con.execute("DELETE FROM brackets WHERE symbol NOT IN (SELECT symbol FROM positions UNION SELECT symbol FROM orders WHERE status = 'OPEN')")


def _open(s, box, m):
    """What happens at the first price of minute m: waiting orders that are now good, square-off, the daily loss limit, expiry at the close."""
    with closing(db()) as con: names = _busy_symbols(con)
    if names: P.match_open_orders(at(s['day'], m), {n: box.fill_quote(n, m) for n in names}, DB_PATH)


def _inside(s, box, m):
    """Follows minute m's candle: stops first, then targets, then limit orders (and the stop of a position a limit order just opened)."""
    when = at(s['day'], m)
    with P._lock, closing(db()) as con:
        cfg = P.get_settings(con); exact = cfg.model_copy(update=dict(slippage=P.FillSlippage())); _tidy(con)

        def leave(symbol, just_opened=False):
            p, b, c = P._position(con, symbol, 'MIS'), con.execute('SELECT * FROM brackets WHERE symbol = ?', (symbol,)).fetchone(), box.candle(symbol, m)
            if not (p and b and c): return
            o, h, l = (P.paise(x) for x in c[:3]); long = p['qty'] > 0; stop, target = b['stop'], b['target']
            if stop is not None and (l <= stop if long else h >= stop):
                worse = stop if just_opened else min(o, stop) if long else max(o, stop)
                P._square_off(con, dict(p), dict(ltp=worse / 100, bid=None, ask=None), when, f'Stop loss {P.rupees(stop):,.2f} hit', cfg)
            elif not just_opened and target is not None and (h > target if long else l < target):
                better = max(o, target) if long else min(o, target)
                P._square_off(con, dict(p), dict(ltp=better / 100, bid=None, ask=None), when, f'Target {P.rupees(target):,.2f} hit', exact)
        for r in [dict(x) for x in con.execute("SELECT symbol FROM positions WHERE product = 'MIS'")]: leave(r['symbol'])
        for order in [dict(x) for x in con.execute("SELECT * FROM orders WHERE status = 'OPEN' ORDER BY id")]:
            c = box.candle(order['symbol'], m)
            if not c or c[4] < order['qty'] or con.execute('SELECT status FROM orders WHERE id = ?', (order['id'],)).fetchone()[0] != 'OPEN': continue
            limit = order['limit_price']
            if (P.paise(c[2]) < limit) if order['side'] == 'BUY' else (P.paise(c[1]) > limit):
                P.execute(con, order['id'], limit, when, 'Limit price reached', cfg); leave(order['symbol'], True)
        _tidy(con); con.commit()


def _save_result(s):
    trips = round_trips(); net = sum(t['net'] for t in trips)
    if not trips: return
    with closing(db()) as con:
        con.execute('INSERT OR REPLACE INTO results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (s['run'], s['day'].isoformat(), s['start'], s['minute'], s['capital'], round(net, 2),
                    round(sum(t['charges'] for t in trips), 2), len(trips), sum(t['net'] > 0 for t in trips), datetime.now(IST).isoformat())); con.commit()


def round_trips():
    """Finished trades of this run: from flat to flat in one stock, after charges."""
    with closing(db()) as con: rows = [dict(r) for r in con.execute('SELECT t.*, o.note FROM trades t JOIN orders o ON o.id = t.order_id ORDER BY t.id')]
    out, live = [], {}
    for r in rows:
        d, left = (1 if r['side'] == 'BUY' else -1), r['qty']
        while left:
            x = live.get(r['symbol'])
            if not x: x = live[r['symbol']] = dict(symbol=r['symbol'], side=d, held=0, bought=0, cost=0, sold=0, back=0, fees=0.0, opened=r['time'])
            n = left if x['side'] == d else min(left, x['held']); x['fees'] += r['charges'] * n / r['qty']; left -= n
            if x['side'] == d: x['held'] += n; x['bought'] += n; x['cost'] += n * r['price']; continue
            x['held'] -= n; x['sold'] += n; x['back'] += n * r['price']
            if x['held']: continue
            gross = x['side'] * (x['back'] - x['cost']); live.pop(r['symbol'])
            out.append(dict(symbol=x['symbol'], side='Long' if x['side'] > 0 else 'Short', qty=x['bought'], entry=round(x['cost'] / x['bought'] / 100, 2), exit=round(x['back'] / x['sold'] / 100, 2), entry_time=x['opened'][11:16],
                            exit_time=r['time'][11:16], gross=round(gross / 100, 2), charges=round(x['fees'] / 100, 2), net=round((gross - x['fees']) / 100, 2), pct=round(gross / x['cost'] * 100, 2), why=r['note'] or 'You closed it'))
    return out


# ---------------------------------------------------------------- API: the clock
class Start(BaseModel):
    day: date
    time: str = Field('09:15', pattern=r'^(09|1[0-5]):[0-5]\d$')
    capital: float = Field(P.DEFAULT_CAPITAL, ge=1000, le=1_000_000_000)


class Step(BaseModel):
    run: int
    to: int = Field(ge=0, le=MINUTES)


@router.get('/days')
def api_days():
    with closing(db()) as con: results = [dict(r) for r in con.execute('SELECT * FROM results ORDER BY saved DESC LIMIT 30')]
    return dict(days=[d.isoformat() for d in days_available()], results=results)


@router.get('/progress')
def api_progress():
    p = N.progress(); return dict(text=p['text'], done=p['done'], total=p['total'])


@router.get('/state')
def api_state():
    return state()


@router.post('/start')
def api_start(req: Start):
    h, mm = P._hm(req.time); m = h * 60 + mm - 555
    if not 0 <= m < MINUTES: raise HTTPException(422, 'Choose a time from 09:15 to 15:29.')
    days = days_available()
    if req.day not in days:
        if req.day > days[-1]: raise HTTPException(422, f'The newest finished day is {days[-1]:%a %d %b %Y}.')
        before, after = [d for d in days if d < req.day][-1:], [d for d in days if d > req.day][:1]; near = ' or '.join(f'{d:%a %d %b}' for d in before + after)
        raise HTTPException(422, f'NSE was closed on {req.day:%a %d %b %Y}. Pick {near}.' if before else f'Practice days start on {days[0]:%d %b %Y}.')
    with _lock:
        old = _row()
        if old: _save_result(old)
        box = _load(req.day)
        with closing(P.connect()) as con: cfg = P.get_settings(con)      # same leverage, charges and limits as your paper account
        slip = cfg.slippage if cfg.slippage.enabled and cfg.slippage.value else P.FillSlippage(enabled=True, unit='percent', value=SLIPPAGE)
        cfg = cfg.model_copy(update=dict(trading_enabled=True, fill_at='ltp', slippage=slip, square_off=min(cfg.square_off, '15:29')))
        P.reset_account(req.capital, DB_PATH); P.save_settings(cfg, DB_PATH)
        with closing(db()) as con:
            run = max((old or {}).get('run', 0), con.execute('SELECT COALESCE(MAX(run), 0) FROM results').fetchone()[0]) + 1
            con.execute('DELETE FROM brackets'); con.execute('INSERT OR REPLACE INTO practice VALUES (1, ?, ?, ?, ?, ?)', (run, req.day.isoformat(), m, m, req.capital)); con.commit()
        return dict(state(), notes=box.notes)


@router.post('/step')
def api_step(req: Step):
    """Moves the clock forward minute by minute, so no order, stop or square-off is skipped."""
    with _lock:
        s, box = session()
        if req.run != s['run']: raise HTTPException(409, 'Another practice day was started. Reload this page.')
        if req.to < s['minute']: raise HTTPException(422, 'The clock only moves forward. Start the day again to go back.')
        with closing(db()) as con: seen = con.execute('SELECT COALESCE(MAX(id), 0) FROM trades').fetchone()[0]
        with closing(db()) as con: live = bool(_busy_symbols(con))
        for m in range(s['minute'], req.to):
            if not live: break                                       # nothing is open, so nothing can happen on the way
            _inside(s, box, m); _open(s, box, m + 1)
            with closing(db()) as con: _tidy(con); con.execute('UPDATE practice SET minute = ?', (m + 1,)); con.commit(); live = bool(_busy_symbols(con))
        with closing(db()) as con: con.execute('UPDATE practice SET minute = ?', (req.to,)); con.commit()
        s = _row()
        with closing(db()) as con:
            events = [dict(symbol=r['symbol'], side=r['side'], qty=r['qty'], price=P.rupees(r['price']), realized=P.rupees(r['realized']), note=r['note'], time=r['time'][11:16])
                      for r in con.execute('SELECT t.*, o.note FROM trades t JOIN orders o ON o.id = t.order_id WHERE t.id > ? ORDER BY t.id', (seen,))]
        if s['minute'] >= MINUTES: _save_result(s)
        return dict(state(s), events=events)


@router.get('/review')
def api_review():
    s = _row(); trips = round_trips(); net = sum(t['net'] for t in trips); wins = sum(t['net'] > 0 for t in trips)
    if not s: raise HTTPException(409, 'Start a practice day first.')
    return dict(state(s), trades=trips, net=round(net, 2), pct=round(net / s['capital'] * 100, 2), wins=wins, charges=round(sum(t['charges'] for t in trips), 2))


# ---------------------------------------------------------------- API: the same data the live page reads
@router.get('/scan')
def api_scan():
    s, box = session()
    with _lock: return dict(indian_stocks=box.scan(s['minute']), loading=False, waiting=s['minute'] < 5)


@router.get('/dashboard-lists')
def api_lists():
    s, box = session()
    with _lock: return dict(lists=box.lists(s['minute']), names=LISTS, errors={})


@router.get('/screeners')
def api_screeners():
    """The day's own lists, then every other saved screener marked `other`, so an algo that uses one keeps it when edited here."""
    rest = [dict(id=k, name=n, symbols=[], timeframe='1d', conditions=[], live=True, other=True) for k, n in A.DASH_LISTS.items() if k not in LISTS] + [dict(s, other=True) for s in A.db()['screeners']]
    lists = api_lists()['lists']; return [dict(id=k, name=n, symbols=[r['symbol'] for r in lists[k]], timeframe='1d', conditions=[], live=True) for k, n in LISTS.items()] + rest


class PracticeRun(A.BacktestRun):
    whole_day: bool = True                                   # False = stop at the practice clock


@router.post('/backtests')
def api_backtest(req: PracticeRun):
    """The strategy tester on the practice day: all of it, or up to the clock. Days after it are never used, and live lists stay as they were at the clock."""
    s, box = session(); return A.backtest(req, until=at(s['day'], s['minute'] if not req.whole_day else MINUTES), lists=box.lists(s['minute']))


@router.post('/screen')
def api_screen():
    s, box = session(); return dict(rows=box.prices(s['minute']), matches=0)


@router.get('/recorder')
def api_recorder():
    return dict(market_open=False, symbols=[], samples_today=0, days_recorded=0, last_poll=None)


@router.get('/desk')
def api_desk():
    s, box = session()
    with _lock: return box.desk(s['minute'])


@router.get('/chart')
def api_chart(symbol: str, timeframe: Literal['1m', '3m', '5m', '15m', '1d'] = '5m', days: int = 5):
    symbol = _symbol(symbol); s, box = session()
    bars = box.chart(symbol, timeframe, s['minute'], days == 1)
    if not bars: raise HTTPException(404, f'No candles for {symbol} yet.')
    return dict(symbol=symbol, timeframe=timeframe, bars=bars, overlays={}, panes={}, markers=[], levels={})


def _symbol(text):
    text = text.upper().removesuffix('.NS')
    if not P.SYMBOL.match(text): raise HTTPException(422, 'Use an NSE symbol such as TCS')
    return text


# ---------------------------------------------------------------- API: practice account
class PracticeOrder(P.OrderRequest):
    stop_points: Optional[float] = Field(None, gt=0)         # distance from the fill (or limit) price, in rupees
    target_points: Optional[float] = Field(None, gt=0)


class Bracket(BaseModel):
    symbol: str
    stop: Optional[float] = Field(None, gt=0)                # prices
    target: Optional[float] = Field(None, gt=0)


@router.get('/paper/state')
def api_paper():
    with _lock: return _paper(*session())


@router.get('/paper/quote/{symbol}')
def api_quote(symbol: str):
    s, box = session(); return box.quote(_symbol(symbol), s['minute'])


def _order(req):
    return P.OrderRequest(symbol=_symbol(req.symbol), side=req.side, qty=req.qty, order_type=req.order_type, product='MIS', limit_price=req.limit_price)


@router.post('/paper/estimate')
def api_estimate(req: PracticeOrder):
    s, box = session(); order = _order(req); return P.estimate(order, box.quote(order.symbol, s['minute']), DB_PATH)


@router.post('/paper/orders')
def api_place(req: PracticeOrder):
    with _lock:
        s, box = session(); order, m = _order(req), s['minute']; symbol = order.symbol
        if m >= MINUTES: raise HTTPException(409, 'This practice day is over. Start a new one.')
        q, c = box.fill_quote(symbol, m), box.candle(symbol, m)
        if order.order_type == 'MARKET':
            if not c: raise HTTPException(409, f'{symbol} did not trade in this minute. Move the clock on and try again.')
            if c[4] < order.qty: raise HTTPException(409, f'Too few {symbol} shares traded in this minute to fill {order.qty:,}. Use a smaller quantity.')
        elif c and c[4] < order.qty: q = dict(q, fresh=False)
        with closing(db()) as con:
            names = _busy_symbols(con); held = P._position(con, symbol, 'MIS'); before = held['qty'] if held else 0
        base = P.paise(order.limit_price if order.order_type == 'LIMIT' and order.limit_price else q['ltp']); s1 = 1 if order.side == 'BUY' else -1
        if req.stop_points and P.paise(req.stop_points) >= base or req.target_points and s1 < 0 and P.paise(req.target_points) >= base:
            raise HTTPException(422, 'The stop or target distance is larger than the share price.')
        done = P.place_order(order, q, at(s['day'], m), DB_PATH, {n: box.fill_quote(n, m) for n in names})
        after = before + s1 * order.qty
        if before == 0 or (after > 0) == (s1 > 0) and after:            # it opens or adds to a position (or turns it around)
            level = P.paise(done['fill_price']) if done['fill_price'] else base; tick = lambda x: P.paise(P.round_tick(x / 100))
            stop = tick(level - s1 * P.paise(req.stop_points)) if req.stop_points else None; target = tick(level + s1 * P.paise(req.target_points)) if req.target_points else None
            with closing(db()) as con:
                if before and (before > 0) != (s1 > 0): con.execute('DELETE FROM brackets WHERE symbol = ?', (symbol,))
                if stop or target: con.execute('INSERT INTO brackets VALUES (?, ?, ?) ON CONFLICT (symbol) DO UPDATE SET stop = COALESCE(excluded.stop, stop), target = COALESCE(excluded.target, target)', (symbol, stop, target))
                con.commit()
        with closing(db()) as con: _tidy(con); con.commit()
        return dict(order=done, state=_paper(s, box))


@router.post('/paper/bracket')
def api_bracket(req: Bracket):
    with _lock:
        s, box = session(); symbol = _symbol(req.symbol); ltp = box.quote(symbol, s['minute'])['ltp']
        with closing(db()) as con:
            p = P._position(con, symbol, 'MIS')
            if not p: raise HTTPException(404, f'No open position in {symbol}.')
            long = p['qty'] > 0
            if req.stop and (req.stop >= ltp if long else req.stop <= ltp): raise HTTPException(422, f"The stop must be {'below' if long else 'above'} the last price ₹{ltp:,.2f}.")
            if req.target and (req.target <= ltp if long else req.target >= ltp): raise HTTPException(422, f"The target must be {'above' if long else 'below'} the last price ₹{ltp:,.2f}.")
            tick = lambda x: P.paise(P.round_tick(x)) if x else None
            con.execute('INSERT OR REPLACE INTO brackets VALUES (?, ?, ?)', (symbol, tick(req.stop), tick(req.target))); con.commit()
        return _paper(s, box)


@router.delete('/paper/orders/{order_id}')
def api_cancel(order_id: int):
    with _lock:
        s, box = session(); P.cancel_order(order_id, DB_PATH, at(s['day'], s['minute']))
        with closing(db()) as con: _tidy(con); con.commit()
        return _paper(s, box)
