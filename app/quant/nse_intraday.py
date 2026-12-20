"""NSE cash-equity intraday (MIS) simulator: long and/or short, leveraged margin, exact Indian charges.

Decisions come from completed candles; orders execute at the next bar open. Per bar:

1. Forced square-off: a position still open when a bar starts at or after ``squareoff`` IST
   (default 15:20, the usual broker auto square-off) closes at that bar's open. A position
   still open at the last bar of a session (data ends early) closes at that bar's close.
2. Pending entry/exit at the open, with adverse slippage and prices rounded to the tick.
3. Protective stop and optional target, checked on the bar's range. If both are touched in
   the same bar the stop is assumed first (conservative). A gap through a level fills at the
   open, which is worse than the level.
4. Signals at the close schedule the next open. No entry is scheduled for a bar starting at
   or after ``last_entry`` IST, or after the day's trade or loss limit is reached.

Sizing: whole shares, the smaller of the risk budget (capital x risk_pct / stop distance) and
the buying power (capital x leverage / price). Every order is charged with
app.quant.india_costs.order_charges (product 'intraday'), so sell-only STT, buy-only stamp duty
and the Rs 20 brokerage cap are exact. Positions never carry overnight.
"""
from datetime import datetime, time as dtime
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR
from zoneinfo import ZoneInfo

from app.quant.india_costs import DEFAULT_SCHEDULE, order_charges

IST = ZoneInfo('Asia/Kolkata')
ENGINE = 'nse-intraday-mis/1'
ZERO = Decimal('0')

DEFAULTS = dict(capital='100000', leverage='5', risk_pct='0.5', stop_pct='0.5', target_pct=None,
                slippage_bps='5', tick='0.05', squareoff='15:20', last_entry='15:00',
                max_trades_per_day=3, daily_loss_limit_pct=None, side='long')


def _d(v):
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _clock(value):
    h, m = str(value).split(':')
    return dtime(int(h), int(m))


def _ist(ms):
    return datetime.fromtimestamp(ms / 1000, IST)


def _tick(price, tick, adverse_up):
    """Round to the exchange tick, always against the trader."""
    steps = price / tick
    return (steps.to_integral_value(ROUND_CEILING if adverse_up else ROUND_FLOOR)) * tick


def simulate_nse_intraday(bars, signals, settings=None, schedule=DEFAULT_SCHEDULE):
    """``bars``: dicts with open_time/end_time (UTC ms) and open/high/low/close.
    ``signals[i]`` (known at bars[i] close): dict(long_entry, long_exit, short_entry, short_exit)."""
    cfg = {**DEFAULTS, **(settings or {})}
    mode = cfg['side']
    if mode not in ('long', 'short', 'both'):
        raise ValueError('side must be long, short or both')
    capital = _d(cfg['capital']); lev = _d(cfg['leverage'])
    if not (1 <= lev <= 5):
        raise ValueError('intraday leverage must be between 1 and 5')
    if len(signals) != len(bars):
        raise ValueError('one signal per bar is required')
    risk = _d(cfg['risk_pct']) / 100; stop_pct = _d(cfg['stop_pct']) / 100
    target_pct = _d(cfg['target_pct']) / 100 if cfg['target_pct'] is not None else None
    slip = _d(cfg['slippage_bps']) / 10000; tick = _d(cfg['tick'])
    squareoff, last_entry = _clock(cfg['squareoff']), _clock(cfg['last_entry'])
    loss_limit = _d(cfg['daily_loss_limit_pct']) / 100 if cfg['daily_loss_limit_pct'] is not None else None
    if stop_pct <= 0 or risk <= 0:
        raise ValueError('stop_pct and risk_pct must be positive')

    cash = capital; position = None; pending = None
    trades, events, curve = [], [], []
    day = None; day_trades = 0; day_start_equity = capital; halted = False
    charges_total = ZERO

    def fill(price, buy):
        return _tick(price * (1 + slip) if buy else price * (1 - slip), tick, buy)

    def close(raw, when, reason, already_filled=False):
        nonlocal cash, position, charges_total
        p = position; s = 1 if p['side'] == 'long' else -1
        price = raw if already_filled else fill(raw, s < 0)
        c = order_charges('sell' if s > 0 else 'buy', p['qty'], price, 'intraday', schedule)
        gross = s * p['qty'] * (price - p['entry'])
        cash += gross - c['total']; charges_total += c['total']
        trades.append(dict(side=p['side'], entry_time=p['time'], exit_time=when, entry_price=str(p['entry']),
                           exit_price=str(price), quantity=int(p['qty']), gross_pnl=str(gross),
                           charges=str(p['charges'] + c['total']), net_pnl=str(gross - p['charges'] - c['total']),
                           exit_reason=reason, bars=p['bars']))
        position = None

    for i, bar in enumerate(bars):
        o, h, l, c = (_d(bar[k]) for k in ('open', 'high', 'low', 'close'))
        start = _ist(bar['open_time'])
        if start.date() != day:
            day = start.date(); day_trades = 0; day_start_equity = cash; halted = False; pending = None
        last_of_day = i == len(bars) - 1 or _ist(bars[i + 1]['open_time']).date() != day

        if position and start.time() >= squareoff:
            close(o, bar['open_time'], 'intraday square-off'); pending = None
        if pending == 'exit' and position:
            close(o, bar['open_time'], position.pop('exit_reason', 'signal exit'))
        elif pending in ('long', 'short') and position is None and start.time() < squareoff:
            s = 1 if pending == 'long' else -1
            price = fill(o, s > 0)
            by_risk = (capital * risk / (price * stop_pct))
            by_power = (cash * lev / price)
            qty = min(by_risk, by_power).to_integral_value(ROUND_DOWN)
            # Margin plus this order's charges must fit within cash.
            while qty >= 1 and qty * price / lev + order_charges('buy' if s > 0 else 'sell', qty, price, 'intraday', schedule)['total'] > cash:
                qty -= 1
            if qty < 1:
                events.append(dict(time=bar['open_time'], event='entry_rejected', reasons=['Size rounds to zero shares']))
            else:
                ch = order_charges('buy' if s > 0 else 'sell', qty, price, 'intraday', schedule)
                cash -= ch['total']; charges_total += ch['total']; day_trades += 1
                stop = _tick(price * (1 - s * stop_pct), tick, s < 0)
                target = _tick(price * (1 + s * target_pct), tick, s > 0) if target_pct else None
                position = dict(side=pending, qty=qty, entry=price, stop=stop, target=target, charges=ch['total'],
                                time=bar['open_time'], bars=0, margin=qty * price / lev)
                events.append(dict(time=bar['open_time'], event='open', side=pending, quantity=int(qty),
                                   price=str(price), margin=str(position['margin'].quantize(Decimal('0.01')))))
        pending = None

        if position:
            s = 1 if position['side'] == 'long' else -1
            position['bars'] += 1
            stop, target = position['stop'], position['target']
            stop_hit = l <= stop if s > 0 else h >= stop
            target_hit = target is not None and (h >= target if s > 0 else l <= target)
            if stop_hit:
                raw = min(o, stop) if s > 0 else max(o, stop)
                close(raw, bar['open_time'], 'protective stop')
            elif target_hit:
                raw = max(o, target) if s > 0 else min(o, target)
                close(_tick(raw, tick, s < 0), bar['open_time'], 'target', already_filled=True)

        if position and last_of_day:
            close(c, bar['end_time'], 'session end (data)')

        equity = cash + ((1 if position['side'] == 'long' else -1) * position['qty'] * (c - position['entry']) if position else ZERO)
        if loss_limit is not None and not halted and equity <= day_start_equity * (1 - loss_limit):
            halted = True
            events.append(dict(time=bar['end_time'], event='daily_loss_halt', equity=str(equity)))

        if not last_of_day:
            sig = signals[i]; nxt = _ist(bars[i + 1]['open_time']).time()
            if position:
                opp = 'short' if position['side'] == 'long' else 'long'
                if sig.get(position['side'] + '_exit') or sig.get(opp + '_entry'):
                    pending = 'exit'
                    position['exit_reason'] = 'signal exit' if sig.get(position['side'] + '_exit') else 'reversal exit'
            else:
                wants = [x for x in ('long', 'short') if (mode in (x, 'both')) and sig.get(x + '_entry')]
                if len(wants) > 1:
                    events.append(dict(time=bar['end_time'], event='entry_rejected', reasons=['Long and short entries both passed; skipped']))
                elif wants:
                    if halted:
                        events.append(dict(time=bar['end_time'], event='entry_rejected', reasons=['Daily loss limit reached']))
                    elif day_trades >= int(cfg['max_trades_per_day']):
                        events.append(dict(time=bar['end_time'], event='entry_rejected', reasons=['Daily trade limit reached']))
                    elif nxt >= last_entry:
                        events.append(dict(time=bar['end_time'], event='entry_rejected', reasons=['After last entry time']))
                    else:
                        pending = wants[0]
        curve.append(dict(time=bar['end_time'], equity=str(equity), open_position=position is not None))

    nets = [_d(t['net_pnl']) for t in trades]
    wins = [x for x in nets if x > 0]; losses = [x for x in nets if x <= 0]
    final = _d(curve[-1]['equity']) if curve else cash
    days = len({_ist(b['open_time']).date() for b in bars})
    return dict(engine=ENGINE, trades=trades, events=events, equity_curve=curve,
                summary=dict(capital=str(capital), final_equity=str(final), net_pnl=str(final - capital),
                             return_pct=str(((final - capital) / capital * 100).quantize(Decimal('0.001'))),
                             trading_days=days, closed_trades=len(trades), wins=len(wins), losses=len(losses),
                             win_rate_pct=str((Decimal(len(wins)) / len(trades) * 100).quantize(Decimal('0.1'))) if trades else None,
                             gross_pnl=str(sum((_d(t['gross_pnl']) for t in trades), ZERO)),
                             charges_total=str(charges_total),
                             avg_net_per_trade=str((sum(nets, ZERO) / len(nets)).quantize(Decimal('0.01'))) if nets else None,
                             avg_daily_return_pct=str(((final - capital) / capital * 100 / days).quantize(Decimal('0.0001'))) if days else None))
