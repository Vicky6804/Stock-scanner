"""Backtests on the NSE momentum shortlist as it was on each past day.

The dashboard's shortlist changes all day, and a stock on it today is usually gone tomorrow. Testing today's names on past days
would mostly buy stocks because they rose later. So this module re-runs the scanner's own rules (app.scanner) at every 5-minute
close of every session, on what was known at that moment, and an algo may trade a stock only while it is on that list.

  * Signals: the algo's rules on 3, 5 or 15-minute candles, read when the candle closes.
  * Orders: at the open one minute after that close. Stops, targets and square-off are followed on 1-minute candles
    (stop first when one minute touches both; a target fills only when price trades through it).
  * Money: one shared account. Signals are taken in time order, highest relative volume first, one trade per stock per day.
  * A team runs several algos in that one account: each keeps its own rules, hours and exits, the team sets the money.

Not replayed: the scanner's bid/ask spread check, because past order books are not published.
Data: free Upstox 1-minute and daily candles, cached under data/archive-nse/shortlist. Nothing is ever sent to a broker.
"""
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import quote
from zoneinfo import ZoneInfo

import numpy as np
import requests
from fastapi import HTTPException

from app import archive_nse, nse_algo as A
from app.scanner import nse_momentum_config

IST = ZoneInfo('Asia/Kolkata')
STORE = archive_nse.CACHE_DIR / 'shortlist'
INDEX = 'NSE_INDEX|Nifty 50'
MINUTES, SCANS = 375, 75       # 09:15-15:30 in 1-minute candles; one scan per 5-minute close
DELAY = 1                      # minutes between the candle's close and the order
CANDLES = {'3m': 3, '5m': 5, '15m': 15}
MAX_DAYS = 190                 # calendar days per test
OFF = 99                       # rank of a stock that is not on the list
_progress = dict(running=False, text='', done=0, total=0)
_busy = threading.Lock()
_http = threading.local()
_live = {}                     # today's candles while the session is still running


def progress():
    return dict(_progress)


def _step(text, done=0, total=0):
    _progress.update(text=text, done=done, total=total)


# ---------------------------------------------------------------- download and store
def _candles(path):
    if not hasattr(_http, 'session'):
        _http.session = requests.Session(); _http.session.headers['Accept'] = 'application/json'
    for attempt in range(6):
        try:
            return archive_nse._candles(_http.session, path)
        except requests.HTTPError as exc:
            code = exc.response.status_code
            if attempt == 5 or (code < 500 and code != 429): raise
            time.sleep(4 * (attempt + 1) if code == 429 else 1.5)
        except (requests.RequestException, ValueError):
            if attempt == 5: raise
            time.sleep(1.5)


def _num(day):
    return day.year * 10000 + day.month * 100 + day.day


def _parallel(work, items, text):
    """Runs work(item) on 8 threads; returns the results and the items that failed."""
    out, bad = {}, []
    with ThreadPoolExecutor(8) as pool:
        jobs = [(x, pool.submit(work, x)) for x in items]
        for i, (x, job) in enumerate(jobs, 1):
            try: out[x] = job.result()
            except Exception: bad.append(x)
            _step(text, i, len(items))
    if len(bad) > max(3, len(items) * 0.05):
        raise HTTPException(502, f'The free data source did not answer for {len(bad)} of {len(items)} stocks. Try again in a few minutes.')
    return out, bad


def trading_days(start, end, now):
    """NSE sessions in the range, oldest first. Today counts once it has traded."""
    today = now.date(); rows = _candles(f"/{quote(INDEX, safe='')}/days/1/{min(end, today)}/{start}")
    days = {date.fromisoformat(r[0][:10]) for r in rows}
    if end >= today and today.weekday() < 5 and today not in days and (now.hour, now.minute) >= (9, 21):
        if _candles(f"/intraday/{quote(INDEX, safe='')}/minutes/1"): days.add(today)
    return sorted(d for d in days if start <= d <= end)


def last_session(now=None):
    """The newest day NSE traded, today included once candles exist."""
    now = now or datetime.now(IST); return trading_days(now.date() - timedelta(days=12), now.date(), now)[-1]


def membership(days, now):
    """{day: (index members, date of that list)}, using the saved list nearest to each day. Today's list is saved at most once a week."""
    folder = STORE / 'members'; folder.mkdir(parents=True, exist_ok=True)
    saved = {datetime.strptime(p.stem, '%Y%m%d').date(): p for p in folder.glob('*.json')}
    if not saved or (now.date() - max(saved)).days >= 7:
        try:
            from app.nse_session import NSEClient, ROOT
            client = NSEClient(); index = nse_momentum_config().index
            with client.session:
                client.session.get(ROOT, timeout=(4, 8)).raise_for_status(); body = client.get('equity-stock-indices', index=index)
            names = sorted({r['symbol'] for r in body.get('data', []) if r.get('series') == 'EQ' and r.get('symbol') != index})
            if len(names) >= 20:
                archive_nse._write(folder / f'{now:%Y%m%d}.json', names); saved[now.date()] = folder / f'{now:%Y%m%d}.json'
        except Exception:
            pass                                                                            # an older saved list still works
    if not saved: raise HTTPException(502, 'NSE did not return the list of index stocks. Try again in a few minutes.')
    lists = {}
    for d in days:
        near = min(saved, key=lambda x: abs((x - d).days))
        if near not in lists: lists[near] = set(json.loads(saved[near].read_text(encoding='utf-8')))
    return {d: (lists[n], n) for d in days for n in [min(saved, key=lambda x: abs((x - d).days))]}


def _file(day):
    return STORE / 'minutes' / f'{_num(day)}.npz'


def _stored(day):
    """Symbols already saved for a session, or None. An empty set marks a day without a normal session (e.g. Muhurat trading)."""
    try:
        with np.load(_file(day)) as z: return {str(s) for s in z['syms']}
    except (OSError, ValueError, KeyError):
        return None


def _save(day, table):
    path = _file(day); path.parent.mkdir(parents=True, exist_ok=True)
    old = {}
    if path.exists():
        with np.load(path) as z: old = dict(zip((str(s) for s in z['syms']), z['M']))
    table = {**old, **table}; names = sorted(table); tmp = path.with_suffix('.tmp.npz')
    np.savez_compressed(tmp, syms=np.array(names, dtype='U30'), M=np.stack([table[s] for s in names]) if names else np.zeros((0, MINUTES, 5), np.float32))
    tmp.replace(path)


def _table(rows, wanted):
    """Upstox rows -> {session: [375, 5] open, high, low, close, volume}; a minute without trades stays empty."""
    out = {d: np.full((MINUTES, 5), np.nan, np.float32) for d in wanted}
    keys = {d.isoformat(): d for d in wanted}
    for r in rows:
        d, m = keys.get(r[0][:10]), int(r[0][11:13]) * 60 + int(r[0][14:16]) - 555
        if d is None or not 0 <= m < MINUTES: continue
        o, h, l, c, v = (float(x) for x in r[1:6])
        if min(o, h, l, c) > 0: out[d][m] = (o, max(o, h, c), min(o, l, c), c, v)     # high and low always contain open and close
    return out


def _normal(table):
    """True for a regular full session: at least half of the stocks trade in most of its 375 minutes."""
    seen = np.array([np.isfinite(t[:, 3]).sum() for t in table.values()])
    return len(seen) > 0 and (seen >= 300).mean() >= 0.5


def ensure_minutes(symbols, days, keys, now):
    """Downloads the sessions that are not stored yet. Returns symbols that could not be loaded."""
    today, final, failed = now.date(), (now.hour, now.minute) >= (15, 45), set()
    if final or _live.get('day') != today: _live.clear()
    months = {}
    for d in days:
        if d < today or final: months.setdefault((d.year, d.month), []).append(d)      # one request covers at most a month
    for (year, month), part in sorted(months.items()):
        have = {d: _stored(d) for d in part}
        part = [d for d in part if have[d] is None or have[d]]                           # an empty set = known to be no normal session
        need = {s: [d for d in part if s not in (have[d] or ())] for s in symbols}; need = {s: v for s, v in need.items() if v}
        if not need: continue

        def fetch(s):
            k, rows, past = quote(keys[s], safe=''), [], [d for d in need[s] if d < today]
            if past: rows += _candles(f'/{k}/minutes/1/{past[-1]}/{past[0]}')
            if today in need[s]: rows += _candles(f'/intraday/{k}/minutes/1')
            return _table(rows, need[s])
        got, bad = _parallel(fetch, list(need), f'Downloading 1-minute candles for {date(year, month, 1):%b %Y}'); failed.update(bad)
        for d in part:
            table = {s: t[d] for s, t in got.items() if d in t}
            if not table: continue
            if have[d] or _normal(table): _save(d, table)
            elif (today - d).days > 5: _save(d, {})                                      # settled: never ask for this day again
    if today in days and not final and time.time() - _live.get('at', 0) > 60:
        got, bad = _parallel(lambda s: _table(_candles(f"/intraday/{quote(keys[s], safe='')}/minutes/1"), [today])[today], symbols, "Downloading today's candles so far")
        _live.update(at=time.time(), day=today, table=got); failed.update(bad)
    return failed


def load_session(day, symbols):
    """[stocks, 375, 5] for one session, or None when it was not a normal session."""
    if _live.get('day') == day: names, M = list(_live['table']), None
    else:
        try:
            with np.load(_file(day)) as z: names, M = [str(s) for s in z['syms']], z['M']
        except OSError: return None
    if not names: return None
    ix = {s: i for i, s in enumerate(names)}; out = np.full((len(symbols), MINUTES, 5), np.nan)
    for i, s in enumerate(symbols):
        if s in ix: out[i] = _live['table'][s] if M is None else M[ix[s]]
    return out


def daily_candles(symbols, start, end, keys):
    """{symbol: (days as yyyymmdd, [n, 5])} from start to end (a trading day); asks again only when the saved candles stop earlier."""
    path, have, a, b = STORE / 'daily.npz', {}, _num(start), _num(end)
    try:
        with np.load(path) as z:
            cut, dd, px = z['cut'], z['days'], z['px']
            have = {str(s): (int(z0), int(z1), dd[i:j], px[i:j]) for s, z0, z1, i, j in zip(z['syms'], z['lo'], z['hi'], cut, cut[1:])}
    except (OSError, ValueError, KeyError):
        pass
    need = [s for s in symbols if s not in have or have[s][0] > a or have[s][1] < b]

    def fetch(s):
        lo, hi = (min(a, have[s][0]), max(b, have[s][1])) if s in have else (a, b)
        iso = lambda n: f'{n // 10000}-{n // 100 % 100:02d}-{n % 100:02d}'
        rows = sorted(_candles(f"/{quote(keys[s], safe='')}/days/1/{iso(hi)}/{iso(lo)}"), key=lambda r: r[0])
        dd = np.array([int(r[0][:10].replace('-', '')) for r in rows], np.int64); px = np.array([[float(x) for x in r[1:6]] for r in rows]).reshape(-1, 5)
        return lo, int(dd[-1]) if len(dd) else lo, dd, px
    if need:
        got, _ = _parallel(fetch, need, 'Downloading daily candles'); have.update(got); names = sorted(have); path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp.npz')
        np.savez_compressed(tmp, syms=np.array(names, dtype='U30'), lo=[have[s][0] for s in names], hi=[have[s][1] for s in names],
                            cut=np.cumsum([0] + [len(have[s][2]) for s in names]), days=np.concatenate([have[s][2] for s in names]), px=np.concatenate([have[s][3] for s in names]))
        tmp.replace(path)
    return {s: have[s][2:] for s in symbols if s in have}


# ---------------------------------------------------------------- one table of everything the replay needs
def fill(M, last, upto=MINUTES):
    """Minutes without a trade repeat the last price with no volume. A stock with no trade all session stays empty."""
    S = len(M); ok = np.isfinite(M[..., 3]); traded = ok.any(1); at = np.where(ok, np.arange(MINUTES), -1); np.maximum.accumulate(at, axis=1, out=at)
    price = np.take_along_axis(M[..., 3], np.maximum(at, 0), 1); start = np.where(np.isfinite(last), last, M[np.arange(S), ok.argmax(1), 0])
    price = np.where(at < 0, start[:, None], price)
    for k in range(4): M[..., k] = np.where(ok, M[..., k], price)
    M[..., 4] = np.where(ok, M[..., 4], 0); M[~traded] = np.nan; M[:, upto:] = np.nan
    return traded


def group(M, tf):
    """Minutes -> tf-minute candles: open, high, low, close, volume, each [stocks, 375 / tf]."""
    B = M.reshape(len(M), MINUTES // tf, tf, 5)
    return B[:, :, 0, 0], B[..., 1].max(2), B[..., 2].min(2), B[:, :, -1, 3], B[..., 4].sum(2)


def build(symbols, days, test, tf, sessions, daily, upto=None):
    """Arrays for the replay. sessions(day) gives raw minutes; test = the days to trade, the earlier ones only give history."""
    S, D, J = len(symbols), len(days), MINUTES // tf; upto = upto or {}
    F = SimpleNamespace(symbols=symbols, days=days, test=[days.index(d) for d in test], tf=tf, J=J, upto=[upto.get(d, MINUTES) for d in days],
                        five=[np.full((S, D, SCANS), np.nan) for _ in range(5)], member=np.ones((S, D), bool),
                        vwap=np.full((S, D, SCANS), np.nan), value=np.full((S, D, SCANS), np.nan), vw=np.full((S, D, J), np.nan), have=np.zeros((S, D), bool))
    F.own = F.five if tf == 5 else [np.full((S, D, J), np.nan) for _ in range(5)]; last = np.full(S, np.nan); before = {}
    for d, day in enumerate(days):
        M = sessions(day); before[d] = last; F.have[:, d] = fill(M, last, F.upto[d])
        for a, x in zip(F.five, group(M, 5)): a[:, d] = x
        if tf != 5:
            for a, x in zip(F.own, group(M, tf)): a[:, d] = x
        money = np.cumsum(M[..., 1:4].mean(2) * M[..., 4], 1); vol = np.cumsum(M[..., 4], 1); v = money / np.maximum(vol, 1)
        F.value[:, d], F.vwap[:, d], F.vw[:, d] = money[:, 4::5] / 1e7, v[:, 4::5], v[:, tf - 1::tf]
        closes = M[:, F.upto[d] - 1, 3]; last = np.where(np.isfinite(closes), closes, last)
        _step('Preparing candles', d + 1, D)

    def minutes(d):
        M = sessions(days[d]); fill(M, before[d], F.upto[d]); return M
    F.minutes = minutes
    F.prev, F.adtv, F.w5, F.datr = (np.full((S, D), np.nan) for _ in range(4))
    for i, s in enumerate(symbols):
        dd, px = daily.get(s, (np.zeros(0, np.int64), np.zeros((0, 5))))
        for d in F.test:
            k = int(np.searchsorted(dd, _num(days[d])))                                   # daily candles strictly before this session
            if k < 1 or d and dd[k - 1] < _num(days[d - 1]) and F.have[i, d - 1]: continue    # yesterday's official close is not published yet
            c = px[max(0, k - 21):k, 3]; F.prev[i, d] = c[-1]; w = px[max(0, k - 20):k]
            if len(w) >= 10: F.adtv[i, d] = (w[:, 3] * w[:, 4]).mean() / 1e7               # rupees crore a day, as the scanner measures it
            if k >= 6: F.w5[i, d] = (c[-1] / c[-6] - 1) * 100
            if k >= 15:
                q = px[k - 15:k]; F.datr[i, d] = np.maximum(q[1:, 1] - q[1:, 2], np.maximum(abs(q[1:, 1] - q[:-1, 3]), abs(q[1:, 2] - q[:-1, 3]))).mean() / c[-1] * 100
    return F


# ---------------------------------------------------------------- the scanner, replayed
def _ema(x, n):
    """app.indicators.ema along the last axis (seeded with the first n values); missing sessions are skipped."""
    out = np.full(x.shape, np.nan); whole = np.isfinite(x).all(1); rows = [np.flatnonzero(whole)] + [np.array([i]) for i in np.flatnonzero(~whole)]
    for r in rows:
        if not len(r): continue
        at = np.flatnonzero(np.isfinite(x[r[0]]))
        if len(at) < n: continue
        y = x[np.ix_(r, at)]; cur = y[:, :n].mean(1); a = 2 / (n + 1); z = np.full(y.shape, np.nan); z[:, n - 1] = cur
        for i in range(n, y.shape[1]): cur = cur + a * (y[:, i] - cur); z[:, i] = cur
        out[np.ix_(r, at)] = z
    return out


def _median(x, least=1):
    """Median over the session axis [stocks, sessions, slots]; empty when fewer than `least` sessions count."""
    n = np.isfinite(x).sum(1); out = np.full(n.shape, np.nan)
    if x.shape[1]:
        full = (n == x.shape[1]).all(1); out[full] = np.median(x[full], 1)
        for i in np.flatnonzero(~full):
            for b in np.flatnonzero(n[i] >= least): out[i, b] = np.nanmedian(x[i, :, b])
    return np.where(n >= least, out, np.nan)


def replay(F, cfg=None):
    """Runs the scanner at all 75 five-minute closes of every test day. Sets F.rank (0 = top, 99 = not listed) and F.rvol, [stocks, day, 75]."""
    cfg = cfg or nse_momentum_config(); S, D = F.have.shape; c, h, v = F.five[3], F.five[1], F.five[4]
    flat = c.reshape(S, -1); fast, slow = (_ema(flat, n).reshape(S, D, SCANS) for n in (cfg.ema_fast, cfg.ema_slow))
    F.rank = np.full((S, D, SCANS), OFF, np.int16); F.rvol = np.full((S, D, SCANS), np.nan); total = np.cumsum(v, 2)
    names = np.array(F.symbols)
    for step, d in enumerate(F.test, 1):
        with np.errstate(all='ignore'):
            _replay_day(F, cfg, d, c[:, d], h[:, d], v[:, d], total, v, fast[:, d] > slow[:, d], names)
        _step('Rebuilding the shortlist for every 5 minutes', step, len(F.test))
    return F


def _replay_day(F, cfg, d, c, h, v, total, vols, up, names):
    S = len(c); back = slice(max(0, d - cfg.baseline_sessions), d); past = np.where(total[:, back] > 0, total[:, back], np.nan)
    rvol = np.round(total[:, d] / _median(past, cfg.min_baseline_sessions), 2); slot = _median(vols[:, back]); ratio = np.round(v / np.where(slot > 0, slot, np.nan), 2)
    opening = h[:, :3].max(1); found = np.zeros((S, SCANS), bool); strong = found.copy()
    for b in range(SCANS):
        for i in range(b, max(-1, b - cfg.breakout_recent_bars), -1):
            hit = np.zeros(S, bool); before = max(0, i - cfg.breakout_lookback_bars)
            if i >= 3: hit |= (c[:, i - 1] <= opening) & (c[:, i] > opening) & (c[:, b] > opening)
            if i - before >= 3: top = h[:, before:i].max(1); hit |= (c[:, i] > top) & (c[:, b] > top)
            found[:, b] |= hit; strong[:, b] |= hit & (np.nan_to_num(ratio[:, i]) >= cfg.breakout_volume_mult)
    adtv = F.adtv[:, d][:, None]; vwap = F.vwap[:, d]; above = c > vwap; change = np.round((c / F.prev[:, d][:, None] - 1) * 100, 2)
    score = 20 * np.clip(np.log10(np.maximum(adtv, 1e-9) / cfg.min_avg_value_cr), 0, 1) + 30 * np.clip((np.nan_to_num(rvol) - 1) / 2, 0, 1)
    score = np.round(score + 15 * above + 15 * up + np.where(strong, 20, np.where(found, 8, 0)), 1)
    met = (rvol >= cfg.tod_rvol_min).astype(int) + above + up + strong
    base = F.member[:, d][:, None] & (c >= cfg.min_price) & (c <= cfg.max_price) & (adtv >= cfg.min_avg_value_cr) & (change >= cfg.min_day_change_pct) & (change <= cfg.max_day_change_pct)
    fits = ((c / vwap - 1) * 100 <= cfg.max_vwap_extension_pct) & (met >= cfg.min_conditions) & np.isfinite(rvol); pace = F.value[:, d] / adtv
    for b in range(SCANS):
        pool = np.flatnonzero(base[:, b]); pool = pool[np.argsort(-pace[pool, b], kind='stable')][:cfg.intraday_candidates]
        listed = sorted(pool[fits[pool, b]], key=lambda s: (rvol[s, b] < cfg.tod_rvol_min, -score[s, b], -round(adtv[s, 0], 1), names[s]))[:cfg.limit]
        F.rank[listed, d, b] = np.arange(len(listed))
    F.rvol[:, d] = rvol


# ---------------------------------------------------------------- signals
def _open_ms(day):
    return int(datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST).timestamp() * 1000)


def _plain(a):
    return [None if x != x else x for x in a.tolist()]


def candles_for(F, i, first, last, usual):
    """One stock's candles for the algo engine, with the official previous close, relative volumes and VWAP attached."""
    out, at, step = [], {}, F.tf * 60000
    for d in range(first, last + 1):
        if not F.have[i, d]: continue
        open_, day = _open_ms(F.days[d]), F.days[d]; pc, w5, datr = _plain(np.array([F.prev[i, d], F.w5[i, d], F.datr[i, d]]))
        o, h, l, c, v = (a[i, d].tolist() for a in F.own); vw = F.vw[i, d].tolist()
        with np.errstate(all='ignore'): sv = _plain(F.own[4][i, d] / usual[d][i]) if d in usual else [None] * F.J
        scan = np.minimum((np.arange(F.J) + 1) * F.tf // 5, SCANS) - 1; rv = _plain(np.where(scan >= 0, F.rvol[i, d][scan], np.nan))
        for j in range(F.upto[d] // F.tf):
            at[d, j] = len(out)
            out.append(dict(t=open_ + j * step, end=open_ + (j + 1) * step - 1, o=o[j], h=h[j], l=l[j], c=c[j], v=v[j], day=day, pc=pc, w5=w5, datr=datr, vw=vw[j], sv=sv[j], rv=rv[j]))
    return out, at


def _longest(strategy):
    """Longest indicator length used, to decide how many earlier sessions the indicators need."""
    s = strategy; n = [s.fast, s.slow] if s.template == 'ma_cross' else [s.macd_slow + s.macd_signal] if s.template == 'macd_cross' else [s.st_period, 26]
    if s.trend_filter: n.append(s.trend_period)
    for c in s.long_entry + s.short_entry + s.long_exit + s.short_exit:
        for o in (c.left, c.right): n.append(o.slow + o.signal if o.kind.startswith('macd') else o.period)
    return max(n)


def _in_order(signals):
    return sorted(signals, key=lambda x: (x.d, x.at, -(x.rvol if x.rvol == x.rvol else 0), x.i))


def find_signals(F, algo):
    """First usable signal of each stock on each day: rules true, listed (now or recently), inside the entry window."""
    tf, J = F.tf, F.J; end = tf * (np.arange(J) + 1); scan = end // 5 - 1; first, last, close = (A._hm(t) - 555 for t in (algo.time_from, algo.time_to, algo.squareoff))
    window = (scan >= 0) & (end + DELAY < close) & ((end >= first) & (end <= last) if algo.time_filter else True)
    marks = 5 * (np.arange(SCANS) + 1); warm = max(5, math.ceil(4 * _longest(algo.strategy) / J) + 1); usual = {}
    for d in F.test:
        x = _median(F.own[4][:, max(0, d - 20):d], 10); usual[d] = np.where(x > 0, x, np.nan)
    listed = {d: F.rank[:, d] < OFF for d in F.test}; days_on = {}
    for d in F.test:
        for i in np.flatnonzero(listed[d].any(1)): days_on.setdefault(int(i), []).append(d)
    out, kinds = [], {'long': algo.direction in ('long', 'both'), 'short': algo.direction in ('short', 'both')}
    for n, (i, ds) in enumerate(sorted(days_on.items()), 1):
        bars, at = candles_for(F, i, max(0, ds[0] - warm), ds[-1], usual); info = {}
        le, se, _, _, _, _ = A.strategy_signals(bars, algo.strategy, algo.timeframe, info); atr = A.wilder(A.true_range(bars), 14)
        for d in ds:
            on = listed[d][i]; seen = np.maximum.accumulate(np.where(on, marks, -999)); age = marks - seen
            for j in range(F.upto[d] // tf):
                if not window[j] or not (age[scan[j]] == 0 or age[scan[j]] < algo.list_within): continue
                k = at[d, j]; side = 'long' if le[k] and kinds['long'] else 'short' if se[k] and kinds['short'] else None
                if not side: continue
                leave = {}
                for q in range(j, F.upto[d] // tf):                                       # exit rules, read at each later close
                    r = at[d, q]; rule, other = (info['rule_lx'][r], info['opp_lx'][r]) if side == 'long' else (info['rule_sx'][r], info['opp_sx'][r])
                    if q > j and (rule or other): leave[tf * (q + 1) + DELAY] = 'exit rule' if rule else 'opposite signal'
                out.append(SimpleNamespace(algo=algo, i=i, d=d, at=int(end[j]) + DELAY, side=side, atr=atr[k], rvol=F.rvol[i, d, scan[j]], rank=int(F.rank[i, d, scan[j]]), leave=leave,
                                           since=int(marks[on.argmax()]), close=bars[k]['c'], signal=bars[k]['t'] + tf * 60000))
                break
        _step('Checking the entry rules', n, len(days_on))
    return _in_order(out)


# ---------------------------------------------------------------- one shared account
def _clock(minute):
    return f'{(minute + 555) // 60:02d}:{(minute + 555) % 60:02d}'


def _price(raw, buy, level):
    return A._tick(raw) if not level.enabled else A._tick(raw + A._dist(level, raw) * (1 if buy else -1))


def follow(algo, rows, sig, entry, lot, upto, why):
    """Follows one position minute by minute. Returns (exit minute, price, reason, detail)."""
    s = 1 if sig.side == 'long' else -1; close = min(A._hm(algo.squareoff) - 555, MINUTES - 1); end = min(close, upto); best = entry
    stop0 = entry - s * lot['risk'] if algo.stop_loss.enabled else None; target = entry + s * A._dist(algo.take_profit, entry, lot) if algo.take_profit.enabled else None
    slipped = lambda raw: _price(raw, s < 0, algo.exit_slippage)
    for m in range(sig.at, end):
        o, h, l, c, _ = rows[m]
        if m in sig.leave and m > sig.at:
            text = f"{sig.side.title()} exit rule: {why[sig.side + '_exit']}" if sig.leave[m] == 'exit rule' else f"Opposite signal: {why['short' if s > 0 else 'long']}"
            return m, slipped(o), sig.leave[m], f'{text} · sold at the {_clock(m)} open' if s > 0 else f'{text} · bought back at the {_clock(m)} open'
        trail = A.trail_stop(algo, entry, best, s, lot)
        stops = [x for x in (stop0, trail) if x is not None]; stop = (max(stops) if s > 0 else min(stops)) if stops else None
        if stop is not None and (l <= stop if s > 0 else h >= stop):
            gap = o < stop if s > 0 else o > stop; price = slipped(o if gap else stop); trailing = trail is not None and stop == trail and stop != stop0
            text = (f'{A.trail_text(algo)} from the best price {best:,.2f}' if trailing else f'Stop loss {A._lvl(algo.stop_loss)} from entry {entry:,.2f}') + f' = {stop:,.2f}'
            return m, price, 'trailing stop' if trailing else 'stop loss', text + (f' · price jumped past it to {o:,.2f}' if gap else '') + f' · filled {price:,.2f} after slippage'
        if target is not None and (h > target if s > 0 else l < target):
            gap = o > target if s > 0 else o < target
            return m, A._tick(o if gap else target), 'take profit', f'Take profit {A._lvl(algo.take_profit)} from entry {entry:,.2f} = {target:,.2f}' + (f' · opened past it at {o:,.2f}' if gap else '')
        best = max(best, h) if s > 0 else min(best, l)
    if end < close:
        return end, rows[end - 1][3], 'still open', f'Still open; valued at the last price {rows[end - 1][3]:,.2f}'
    price = slipped(rows[end][0]); return end, price, 'square-off', f'Intraday square-off at {algo.squareoff} · filled {price:,.2f} after slippage'


SKIPS = dict(stock='stock already traded today', open='all position slots in use', trades='trade limit for the day reached', loss='daily loss limit reached', profit='daily profit target reached', size='too small or no buying power left', stop='not enough candles for ATR')


def trade(F, algo, signals):
    """Takes the signals in time order in one account. Returns trades and, per day, how many signals were skipped and why."""
    trades, skipped, state, power = [], {d: {} for d in F.test}, None, algo.capital * algo.leverage; max_loss, max_profit = A.day_limits(algo)
    for x in signals:
        if state is None or state.d != x.d: state = SimpleNamespace(d=x.d, open=[], done=set(), real=0.0, minutes=F.minutes(x.d))
        by = getattr(x, 'algo', algo); why = A.signal_texts(by.strategy)                       # in a team: the member that gave the signal
        state.real += sum(p[1] for p in state.open if p[0] <= x.at); state.open = [p for p in state.open if p[0] > x.at]

        def skip(k): skipped[x.d][SKIPS[k]] = skipped[x.d].get(SKIPS[k], 0) + 1
        if x.at >= F.upto[x.d]: continue                                                   # the next minute has not traded yet
        if max_loss and state.real <= -max_loss: skip('loss'); continue
        if max_profit and state.real >= max_profit: skip('profit'); continue
        if algo.max_trades_day and len(state.done) >= algo.max_trades_day: skip('trades'); continue
        if x.i in state.done: skip('stock'); continue
        if len(state.open) >= algo.max_open: skip('open'); continue
        if x.atr is None: skip('stop'); continue
        rows = state.minutes[x.i].tolist(); buy = x.side == 'long'; entry = _price(rows[x.at][0], buy, algo.entry_slippage)
        lot = dict(atr=x.atr, risk=0.0); lot['risk'] = A._dist(by.stop_loss, entry, lot) if by.stop_loss.enabled else 0.0
        free = power - sum(p[2] for p in state.open)
        if algo.qty_mode == 'risk':
            qty = A.risk_qty(algo, entry, lot['risk'], min(free, power / algo.max_open)); size = f"{qty} shares: {algo.risk_pct:g}% risk with the stop ₹{lot['risk']:,.2f} away"
            if qty < int(algo.capital * algo.risk_pct / 100 / lot['risk']): size = f"{qty} shares: buying power for one of {algo.max_open} positions"
        elif algo.qty_mode == 'shares': qty = algo.quantity if algo.quantity * entry <= free else 0; size = f'{qty} shares (fixed)'
        else: qty = int(min(power * algo.allocation_pct / 100, free) / entry); size = f'{qty} shares: {algo.allocation_pct:g}% of ₹{algo.capital:,.0f} x {algo.leverage:g}'
        if qty < 1: skip('size'); continue
        out, price, reason, detail = follow(by, rows, x, entry, lot, F.upto[x.d], why); s = 1 if buy else -1
        a, b = (A._charges(side, qty, p, 'intraday', algo.charges) for side, p in (('buy' if buy else 'sell', entry), ('sell' if buy else 'buy', price)))
        gross = s * qty * (price - entry); fee = a['total'] + b['total']; net = gross - fee; t0 = _open_ms(F.days[x.d])
        listed = f'#{x.rank + 1} on the shortlist' if x.rank < OFF else 'on the shortlist earlier'; filters = why[f'{x.side}_filters']
        rule = f'all {x.side} entry rules true' if by.strategy.template == 'custom' else why[x.side]
        trades.append(dict(symbol=F.symbols[x.i], **(dict(strategy=by.name) if by is not algo else {}), side=x.side, entry_time=t0 + x.at * 60000, exit_time=t0 + out * 60000, entry=entry, exit=price, qty=qty, gross=round(gross, 2), charges=round(fee, 2),
                           net=round(net, 2), charges_parts={k: round(a[k] + b[k], 2) for k in A.PARTS}, reason=reason, exit_detail=detail, bars=(out - x.at) // F.tf, d=x.d,
                           entry_detail=f"{listed} (first listed {_clock(x.since)}, volume {x.rvol:.1f}x usual) · {rule}{' · filters: ' + ', '.join(filters) if filters else ''} at the {_clock(x.at - DELAY)} close · {size}"))
        state.open.append((out, net, qty * entry)); state.done.add(x.i)
    return trades, skipped


# ---------------------------------------------------------------- report
def daily_stats(pct):
    """Average day with the range that luck alone could produce around it (two standard errors)."""
    x = np.array(pct, float); n = len(x); mean = float(x.mean()) if n else 0.0; wide = 2 * float(x.std(ddof=1)) / math.sqrt(n) if n > 1 else None
    return dict(days=n, avg=round(mean, 3), low=None if wide is None else round(mean - wide, 2), high=None if wide is None else round(mean + wide, 2), green=int((x > 0).sum()), red=int((x < 0).sum()),
                target=int((x >= 1).sum()), best=round(float(x.max()), 2) if n else 0, worst=round(float(x.min()), 2) if n else 0)


def summarise(F, algo, signals, trades, skipped):
    days, curve, eq, pct = [], [], algo.capital, []
    for d in F.test:
        mine = [t for t in trades if t['d'] == d]
        for t in sorted(mine, key=lambda t: t['exit_time']): eq += t['net']; curve.append([t['exit_time'], round(eq, 2)])
        curve.append([_open_ms(F.days[d]) + (MINUTES + 10) * 60000, round(eq, 2)]); net = sum(t['net'] for t in mine); pct.append(net / algo.capital * 100)
        on = F.rank[:, d] < OFF; names = []
        for i in np.flatnonzero(on.any(1)): names.append([F.symbols[i], _clock(5 * (int(on[i].argmax()) + 1)), int(on[i].sum()) * 5, int(F.rank[i, d].min()) + 1])
        scans = F.upto[d] // 5; days.append(dict(date=F.days[d].isoformat(), names=sorted(names, key=lambda x: (x[1], x[3])), size=round(float(on[:, :scans].sum(0).mean()), 1) if scans else 0,
                                                  signals=sum(1 for x in signals if x.d == d), trades=len(mine), net=round(net, 2), pct=round(pct[-1], 2), skipped=skipped[d], live=F.upto[d] < MINUTES))
    per = {}
    for t in trades: per.setdefault(t['symbol'], []).append(t)
    symbols = [dict(symbol=s, **A.metrics(ts, [[t['exit_time'], round(algo.capital + sum(q['net'] for q in ts[:k + 1]), 2)] for k, t in enumerate(ts)], algo.capital)) for s, ts in sorted(per.items())]
    ordered = sorted(({k: v for k, v in t.items() if k != 'd'} for t in trades), key=lambda t: t['exit_time'])
    return dict(mode='shortlist', overall=dict(A.metrics(ordered, curve, algo.capital), capital=algo.capital), daily=daily_stats(pct), days=days, symbols=symbols, trades=ordered[-2000:], curve=curve,
                charges_breakdown={k: round(sum(t['charges_parts'][k] for t in trades), 2) for k in A.PARTS})


def team_signals(F, algo, team):
    """Every member's signals in the order the shared account sees them. In a tie on one stock the member listed first wins."""
    same = dict(squareoff=algo.squareoff, exit_slippage=algo.exit_slippage)
    return _in_order([x for member in team for x in find_signals(F, member.model_copy(update=same))])


def by_strategy(algo, team, signals, trades, days):
    """What each member of a team added to the shared account."""
    out = []
    for name in dict.fromkeys(m.name for m in team):
        mine = [t['net'] for t in trades if t['strategy'] == name]
        out.append(dict(name=name, signals=sum(x.algo.name == name for x in signals), trades=len(mine), wins=sum(n > 0 for n in mine), net=round(sum(mine), 2), avg=round(sum(mine) / algo.capital * 100 / days, 3)))
    return out


def backtest(algo, start, end, now=None, team=(), cut=None):
    """The whole test for one algo, or for a team of algos in one account; called by app.nse_algo.backtest, which names and saves the report.
    cut = a practice clock: that day is read only up to this moment."""
    now = now or datetime.now(IST)
    if algo.timeframe not in CANDLES: raise HTTPException(422, 'The shortlist is rebuilt every 5 minutes, so test it on 3, 5 or 15-minute candles.')
    if (end - start).days > MAX_DAYS: raise HTTPException(422, 'Test at most 6 months of shortlists at a time.')
    if cut and end >= cut.date() and cut.hour * 60 + cut.minute - 555 < 5:                 # the first 5-minute scan has not happened yet
        end = cut.date() - timedelta(days=1)
        if start > end: raise HTTPException(422, 'The first shortlist of the day appears at 09:20. Move the practice clock on, or start the test on an earlier day.')
    if not _busy.acquire(blocking=False): raise HTTPException(409, 'Another shortlist backtest is still running. Wait for it to finish.')
    try:
        _progress.update(running=True); _step('Reading the trading calendar'); F, notes = prepare(start, min(end, now.date()), CANDLES[algo.timeframe], now, **(dict(cut=cut) if cut else {}))
        replay(F); signals = team_signals(F, algo, team) if team else find_signals(F, algo)
        trades, skipped = trade(F, algo, signals); report = summarise(F, algo, signals, trades, skipped)
        if team: report['strategies'] = by_strategy(algo, team, signals, trades, len(F.test))
    except requests.RequestException as exc:
        raise HTTPException(502, 'The free data source is not answering. Try again in a few minutes.') from exc
    finally:
        _progress.update(running=False); _busy.release()
    within = sorted({m.list_within for m in team or [algo]})
    report.update(notes=notes, method=f'Signals on {CANDLES[algo.timeframe]}-minute candles. Orders go in one minute after the candle closes; stops and targets are followed on 1-minute candles. The shortlist is rebuilt every 5 minutes of each day, '
                  'and a stock can be traded only while it is on it' + (f' or was within the last {within[-1]} minutes' + (', depending on the strategy.' if within[0] != within[-1] else '.') if within[-1] else '.'),
                  charges_used=A.describe_charges(algo.charges), source='Data: Upstox 1-minute candles (free). Charges: ' + A.describe_charges(algo.charges) + '.')
    return report


def prepare(start, end, tf, now, cut=None):
    """Downloads what is missing and returns the arrays for the replay plus notes for the report."""
    calendar = trading_days(start - timedelta(days=50), end, now); test = [d for d in calendar if d >= start]
    if not test: raise HTTPException(422, 'NSE had no session on these dates.' + (f' The last one before them was {calendar[-1]:%d %b %Y}.' if calendar else ''))
    chosen = [d for d in calendar if d < start][-24:] + test; keys = archive_nse.instrument_keys(now); lists = membership(test, now)
    members = sorted(set().union(*(m for m, _ in lists.values()))); symbols = [s for s in members if s in keys]; notes = []
    lost = ensure_minutes(symbols, chosen, keys, now); symbols = [s for s in symbols if s not in lost]
    daily = daily_candles(symbols, test[0] - timedelta(days=60), calendar[calendar.index(test[-1]) - 1], keys); symbols = [s for s in symbols if s in daily]
    days = [d for d in chosen if _live.get('day') == d or _stored(d)]; kept = [d for d in test if d in days]
    if not kept: raise HTTPException(422, 'No 1-minute candles are available for these dates yet.')
    minute = now.hour * 60 + now.minute - 555; upto = {now.date(): max(5, min(MINUTES, minute))} if _live.get('day') == now.date() and now.date() in kept else {}
    if cut and cut.date() in kept: upto[cut.date()] = min(upto.get(cut.date(), MINUTES), max(0, cut.hour * 60 + cut.minute - 555))
    F = build(symbols, days, kept, tf, lambda d: load_session(d, symbols), daily, upto)
    if np.isnan(F.prev[:, F.test[-1]]).mean() > 0.5: raise HTTPException(503, "Yesterday's official closing prices are not published yet. Try again later, or end the test one day earlier.")
    for d in F.test: F.member[:, d] = [s in lists[days[d]][0] for s in symbols]
    gone = len(members) - len(symbols); old = [w for d, (_, w) in lists.items() if abs((w - d).days) > 120]
    if gone: notes.append(f'{gone} of {len(members)} index stocks have no free price data and were left out.')
    if old: notes.append(f'The index members come from a list dated {old[0]:%d %b %Y}. Stocks that joined or left between then and the test can make past results look slightly better.')
    if cut and cut.date() in kept: notes[:0] = A.practice_note(cut)
    elif upto: notes.append(f"Today's session is still running: this covers it up to {_clock(upto[now.date()])}.")
    notes.append('The scanner also skips stocks with a wide bid/ask spread. Past order books are not published, so this test could not apply that check.')
    return F, notes
