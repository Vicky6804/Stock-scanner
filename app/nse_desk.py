"""NSE intraday desk: market context, session clock, live setups and an exact-charges trade calculator.

Data: Yahoo Finance 5-minute candles (free; NSE quotes may lag slightly). Setups are read on
completed candles only. Nothing here places orders; the desk is a decision aid.

Setup rules (all on completed 5-minute candles, after the 15-minute opening range 09:15-09:30):
  ORB breakout     close > opening-range high, close > VWAP, relative volume >= 1.5
  ORB breakdown    close < opening-range low,  close < VWAP, relative volume >= 1.5
  VWAP reclaim     previous close below VWAP, latest close above it, stock up on the day
  VWAP rejection   previous close above VWAP, latest close below it, stock down on the day
  Gap and go       gap >= 1.5% in either direction, holding beyond the day open and VWAP, rel. volume >= 2
  Near day high    within 0.3% of the day high, above VWAP, relative volume >= 2 (and mirror for the low)
Stops sit at the structure that invalidates the idea (opening-range mid / VWAP / recent swing), targets
at 2R. A setup whose stop is under 0.25% or over 2% of price is dropped as untradeable.
"""
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.nse_ticks import tick_size
from app.quant.india_costs import order_charges
from app.quant.nse_data import LARGE_CAPS

router = APIRouter(prefix='/api/nse/desk')
IST = ZoneInfo('Asia/Kolkata')
URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=5m&range=10d'
_session = requests.Session()
_session.headers['User-Agent'] = 'Mozilla/5.0'
_cache, _lock = {}, threading.Lock()
INDEX = {'NIFTY 50': '^NSEI', 'BANK NIFTY': '^NSEBANK', 'INDIA VIX': '^INDIAVIX'}


# ---------------------------------------------------------------- data
def _fetch(yahoo):
    r = _session.get(URL.format(requests.utils.quote(yahoo)), timeout=10)
    r.raise_for_status()
    res = r.json()['chart']['result'][0]
    q = res['indicators']['quote'][0]
    bars = []
    for i, t in enumerate(res.get('timestamp') or []):
        o, h, l, c, v = (q[k][i] for k in ('open', 'high', 'low', 'close', 'volume'))
        if None in (o, h, l, c):
            continue
        local = datetime.fromtimestamp(t, IST)
        if not (9 * 60 + 15 <= local.hour * 60 + local.minute < 15 * 60 + 30):
            continue
        bars.append(dict(t=t * 1000, day=local.date(), minute=local.hour * 60 + local.minute, o=o, h=h, l=l, c=c, v=v or 0))
    now = time.time() * 1000
    if bars and bars[-1]['t'] + 300000 > now:
        bars.pop()  # still forming
    meta = res['meta']
    return bars, meta


def bars_for(yahoo, ttl=60):
    with _lock:
        hit = _cache.get(yahoo)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
    data = _fetch(yahoo)
    with _lock:
        _cache[yahoo] = (time.monotonic(), data)
    return data


def _ema(xs, n):
    k, out, prev = 2 / (n + 1), [], None
    for x in xs:
        prev = x if prev is None else prev + k * (x - prev)
        out.append(prev)
    return out


def snapshot(bars, prev_close=None):
    """Today's intraday picture for one instrument; None when there is no completed candle today."""
    if not bars:
        return None
    day = bars[-1]['day']
    today = [b for b in bars if b['day'] == day]
    before = [b for b in bars if b['day'] < day]
    if not today:
        return None
    prev_close = prev_close or (before[-1]['c'] if before else None)
    pv = vol = 0.0; vwap = []
    for b in today:
        tp = (b['h'] + b['l'] + b['c']) / 3; pv += tp * b['v']; vol += b['v']
        vwap.append(pv / vol if vol else tp)
    orb = [b for b in today if b['minute'] < 9 * 60 + 30]
    last = today[-1]
    # relative volume: today's volume so far vs the average of prior days up to the same minute
    prior_days = sorted({b['day'] for b in before})[-5:]
    same = [sum(b['v'] for b in before if b['day'] == d and b['minute'] <= last['minute']) for d in prior_days]
    same = [x for x in same if x > 0]
    rvol = vol / (sum(same) / len(same)) if same and vol else None
    closes = [b['c'] for b in bars[-60:]]
    e9, e21 = _ema(closes, 9)[-1], _ema(closes, 21)[-1]
    return dict(last=last['c'], time=last['t'], minute=last['minute'], prev_close=prev_close, open=today[0]['o'],
                high=max(b['h'] for b in today), low=min(b['l'] for b in today), vwap=vwap[-1], prev_vwap=vwap[-2] if len(vwap) > 1 else None,
                prev_c=today[-2]['c'] if len(today) > 1 else None,
                orb_high=max(b['h'] for b in orb) if len(orb) == 3 else None, orb_low=min(b['l'] for b in orb) if len(orb) == 3 else None,
                change_pct=(last['c'] / prev_close - 1) * 100 if prev_close else None,
                gap_pct=(today[0]['o'] / prev_close - 1) * 100 if prev_close else None,
                rvol=rvol, ema_trend='up' if e9 > e21 else 'down', swing_low=min(b['l'] for b in today[-3:]),
                swing_high=max(b['h'] for b in today[-3:]), candles=len(today), volume=vol)


# ---------------------------------------------------------------- session clock
PHASES = [
    (0, 9 * 60, 'Pre-market', 'Mark yesterday\'s high/low/close and the gap; plan 2-4 trades, no more.'),
    (9 * 60, 9 * 60 + 15, 'Pre-open auction', 'Watch gaps forming. Do not trade the open blindly.'),
    (9 * 60 + 15, 9 * 60 + 30, 'Opening range', 'Let the first 15 minutes set the range. Spreads and whipsaws are widest now.'),
    (9 * 60 + 30, 11 * 60 + 30, 'Prime window', 'Best moves of the day: ORB breaks and VWAP setups with volume, in the market\'s direction.'),
    (11 * 60 + 30, 13 * 60 + 30, 'Midday chop', 'Volume dries up; breakouts fail more. Trade smaller or wait.'),
    (13 * 60 + 30, 15 * 60, 'Afternoon session', 'Trends often resume after 13:30. Only A+ setups; keep stops tight.'),
    (15 * 60, 15 * 60 + 20, 'No new entries', 'Manage open trades only. Broker auto square-off starts about 15:20.'),
    (15 * 60 + 20, 15 * 60 + 30, 'Square-off', 'Close MIS positions yourself to avoid the auto square-off fee.'),
    (15 * 60 + 30, 24 * 60, 'Closed', 'Review today: journal every trade, mistakes first.'),
]


def session_clock(now=None):
    now = now or datetime.now(IST)
    m = now.hour * 60 + now.minute
    if now.weekday() >= 5:
        return dict(phase='Weekend', advice='Market closed. Review the week and backtest ideas in the Backtest tab.', minutes_to_squareoff=None, trading=False)
    for start, end, name, advice in PHASES:
        if start <= m < end:
            left = 15 * 60 + 20 - m
            return dict(phase=name, advice=advice, minutes_to_squareoff=left if 0 < left <= 6 * 60 + 5 else None,
                        trading=9 * 60 + 15 <= m < 15 * 60 + 30, new_entries=9 * 60 + 30 <= m < 15 * 60)


# ---------------------------------------------------------------- setups
def _setup(sym, s, kind, side, entry, stop, why, score):
    risk = abs(entry - stop)
    if risk <= 0 or not (0.25 <= risk / entry * 100 <= 2.0):
        return None
    target = entry + 2 * risk if side == 'long' else entry - 2 * risk
    return dict(symbol=sym, setup=kind, side=side, last=round(s['last'], 2), entry=round(entry, 2), stop=round(stop, 2),
                target=round(target, 2), risk_pct=round(risk / entry * 100, 2), rvol=None if s['rvol'] is None else round(s['rvol'], 2),
                change_pct=None if s['change_pct'] is None else round(s['change_pct'], 2), vwap=round(s['vwap'], 2),
                why=why, score=round(score, 1), time=s['time'])


def find_setups(sym, s, bias):
    if not s or s['orb_high'] is None or s['prev_c'] is None:
        return []
    out, rv = [], s['rvol'] or 0
    aligned = lambda side: (bias == 'bullish' and side == 'long') or (bias == 'bearish' and side == 'short')
    base = lambda side: min(rv, 4) * 10 + (15 if aligned(side) else 0) + (5 if (s['ema_trend'] == 'up') == (side == 'long') else 0)
    c, v, oh, ol = s['last'], s['vwap'], s['orb_high'], s['orb_low']
    mid = (oh + ol) / 2
    if c > oh and c > v and rv >= 1.5:
        out.append(_setup(sym, s, 'ORB breakout', 'long', c, max(mid, v) if max(mid, v) < c else ol,
                          f'Closed above the 15-min opening range high {oh:.2f} and VWAP with {rv:.1f}x volume.', base('long') + 10))
    if c < ol and c < v and rv >= 1.5:
        out.append(_setup(sym, s, 'ORB breakdown', 'short', c, min(mid, v) if min(mid, v) > c else oh,
                          f'Closed below the opening range low {ol:.2f} and VWAP with {rv:.1f}x volume.', base('short') + 10))
    if s['prev_c'] < s['prev_vwap'] and c > v and (s['change_pct'] or 0) > 0:
        out.append(_setup(sym, s, 'VWAP reclaim', 'long', c, s['swing_low'], 'Crossed back above VWAP on a green day; buyers defending the average.', base('long')))
    if s['prev_c'] > s['prev_vwap'] and c < v and (s['change_pct'] or 0) < 0:
        out.append(_setup(sym, s, 'VWAP rejection', 'short', c, s['swing_high'], 'Lost VWAP on a red day; sellers in control.', base('short')))
    g = s['gap_pct'] or 0
    if g >= 1.5 and c > s['open'] and c > v and rv >= 2:
        out.append(_setup(sym, s, 'Gap and go', 'long', c, max(s['open'], v), f'Gapped up {g:.1f}% and holding above the open and VWAP.', base('long') + 5))
    if g <= -1.5 and c < s['open'] and c < v and rv >= 2:
        out.append(_setup(sym, s, 'Gap and go', 'short', c, min(s['open'], v), f'Gapped down {abs(g):.1f}% and holding below the open and VWAP.', base('short') + 5))
    if c >= s['high'] * 0.997 and c > v and rv >= 2 and not any(x and x['setup'] == 'ORB breakout' for x in out):
        out.append(_setup(sym, s, 'Near day high', 'long', s['high'] + float(tick_size(s['high'])), max(v, s['swing_low']), f'Pressing the day high {s["high"]:.2f}; buy only on a break above it.', base('long')))
    if c <= s['low'] * 1.003 and c < v and rv >= 2 and not any(x and x['setup'] == 'ORB breakdown' for x in out):
        out.append(_setup(sym, s, 'Near day low', 'short', s['low'] - float(tick_size(s['low'])), min(v, s['swing_high']), f'Pressing the day low {s["low"]:.2f}; short only on a break below it.', base('short')))
    return [x for x in out if x]


def _universe():
    syms = list(LARGE_CAPS)
    try:
        from app.nse_algo import dashboard_lists
        syms = [r['symbol'] for r in dashboard_lists()[0]['dash-all']] + syms
    except Exception:
        pass
    seen = []
    for s in syms:
        if s not in seen:
            seen.append(s)
    return seen[:80]


@router.get('')
def desk():
    return build(session_clock(), lambda name: snapshot(bars_for(INDEX[name])[0]), _universe(), lambda sym: snapshot(bars_for(sym + '.NS')[0]),
                 'Yahoo Finance 5-minute candles (free, may lag by a minute or more). Setups use completed candles only.')


def build(clock, index_snap, universe, stock_snap, source):
    """Context, breadth, bias, setups and movers from ready snapshots. Practice mode calls this with a past day's candles."""
    ctx, errors = {}, []
    for name in INDEX:
        try:
            s = index_snap(name)
            if s:
                ctx[name] = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items() if k in
                             ('last', 'change_pct', 'vwap', 'high', 'low', 'open', 'prev_close', 'ema_trend', 'orb_high', 'orb_low', 'time')}
                ctx[name]['above_vwap'] = s['last'] > s['vwap']
        except Exception as exc:
            errors.append(f'{name}: {type(exc).__name__}')

    def one(sym):
        try:
            return sym, stock_snap(sym)
        except Exception as exc:
            return sym, None
    with ThreadPoolExecutor(8) as pool:
        snaps = [x for x in pool.map(one, universe) if x[1]]
    up = sum(1 for _, s in snaps if (s['change_pct'] or 0) > 0)
    above = sum(1 for _, s in snaps if s['last'] > s['vwap'])
    n = len(snaps) or 1
    nifty = ctx.get('NIFTY 50')
    points = 0
    if nifty:
        points += 1 if nifty['above_vwap'] else -1
        points += 1 if nifty['ema_trend'] == 'up' else -1
        points += 1 if (nifty['change_pct'] or 0) > 0 else -1
    points += 1 if above / n > 0.6 else -1 if above / n < 0.4 else 0
    bias = 'bullish' if points >= 3 else 'bearish' if points <= -3 else 'mixed'
    vix = ctx.get('INDIA VIX', {}).get('last')
    advice = {'bullish': 'Market is trending up: favour long setups, skip shorts unless the stock is very weak.',
              'bearish': 'Market is trending down: favour short setups (MIS), skip most longs.',
              'mixed': 'No clear market direction: trade only the strongest setups, smaller size, or wait.'}[bias]
    if vix and vix > 18:
        advice += f' India VIX {vix:.1f} is elevated: widen stops or cut size.'
    setups = []
    for sym, s in snaps:
        setups += find_setups(sym, s, bias)
    setups.sort(key=lambda x: -x['score'])
    merged = {}
    for x in setups:  # one row per stock and side; extra matching setups add confidence
        key = (x['symbol'], x['side'])
        if key in merged:
            merged[key]['also'].append(x['setup']); merged[key]['score'] = round(merged[key]['score'] + 5, 1)
        else:
            merged[key] = dict(x, also=[])
    setups = sorted(merged.values(), key=lambda x: -x['score'])
    movers = sorted(({'symbol': sym, 'last': round(s['last'], 2), 'change_pct': round(s['change_pct'] or 0, 2),
                      'rvol': None if s['rvol'] is None else round(s['rvol'], 2), 'above_vwap': s['last'] > s['vwap'],
                      'gap_pct': round(s['gap_pct'] or 0, 2)} for sym, s in snaps), key=lambda r: -abs(r['change_pct']))
    as_of = max((s['time'] for _, s in snaps), default=None)
    return dict(clock=clock, context=ctx, breadth=dict(stocks=len(snaps), advancing=up, declining=len(snaps) - up, above_vwap=above),
                bias=bias, advice=advice, setups=setups[:30], movers=movers[:25], as_of=as_of, errors=errors,
                source=source)


# ---------------------------------------------------------------- calculator
class CalcRequest(BaseModel):
    side: Literal['long', 'short'] = 'long'
    entry: float = Field(gt=0)
    stop: float = Field(gt=0)
    target: float = Field(gt=0)
    capital: float = Field(100000, gt=0)
    risk_pct: float = Field(0.5, gt=0, le=10)
    leverage: float = Field(5, ge=1, le=5)
    quantity: int | None = Field(None, ge=1)


def _charges(side, qty, price):
    return order_charges(side, qty, Decimal(str(round(price, 2))), 'intraday')['total']


@router.post('/calc')
def calc(req: CalcRequest):
    long = req.side == 'long'
    if long and not (req.stop < req.entry < req.target) or not long and not (req.target < req.entry < req.stop):
        raise HTTPException(422, 'Long: stop below entry below target. Short: target below entry below stop.')
    per_share = abs(req.entry - req.stop)
    budget = req.capital * req.risk_pct / 100
    by_risk = math.floor(budget / per_share)
    by_margin = math.floor(req.capital * req.leverage / req.entry)
    qty = req.quantity or max(min(by_risk, by_margin), 0)
    if qty < 1:
        raise HTTPException(422, 'Risk budget is smaller than one share\'s risk; widen the budget or tighten the stop.')
    open_side, close_side = ('buy', 'sell') if long else ('sell', 'buy')
    s = 1 if long else -1

    def outcome(exit_price):
        ch = _charges(open_side, qty, req.entry) + _charges(close_side, qty, exit_price)
        gross = s * qty * (exit_price - req.entry)
        return float(ch), round(gross, 2), round(gross - float(ch), 2)
    ch_t, gross_t, net_t = outcome(req.target)
    ch_s, gross_s, net_s = outcome(req.stop)
    # breakeven exit: smallest move that covers charges (charges barely change with price)
    be = req.entry + s * ch_t / qty
    margin = qty * req.entry / req.leverage
    goal = req.capital * 0.01
    return dict(quantity=qty, limited_by='margin' if req.quantity is None and by_margin < by_risk else 'risk' if req.quantity is None else 'manual',
                position_value=round(qty * req.entry, 2), margin=round(margin, 2), margin_pct=round(margin / req.capital * 100, 1),
                charges_at_target=ch_t, charges_at_stop=ch_s, gross_at_target=gross_t, net_at_target=net_t, gross_at_stop=gross_s,
                net_at_stop=net_s, breakeven=round(be, 2), breakeven_move_pct=round(abs(be - req.entry) / req.entry * 100, 3),
                net_rr=round(net_t / -net_s, 2) if net_s < 0 else None, target_pct_of_capital=round(net_t / req.capital * 100, 2),
                stop_pct_of_capital=round(net_s / req.capital * 100, 2),
                wins_for_1pct=math.ceil(goal / net_t) if net_t > 0 else None,
                charges_share_of_target=round(ch_t / gross_t * 100, 1) if gross_t > 0 else None)
