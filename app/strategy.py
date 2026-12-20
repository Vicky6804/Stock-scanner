"""Configurable signal evaluation and deterministic, single-symbol execution simulation."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
import math
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.charts import Market, get_chart
from app.indicators import indicator_series


strategy_router = APIRouter()
MINUTES = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "1d": 1440}


class StrategySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str = Field(default="My momentum rules", min_length=1, max_length=80)
    trigger: Literal["macd_cross", "ema_cross", "breakout"] = "macd_cross"
    direction: Literal["long", "short", "both"] = "long"
    ma_type: Literal["ema", "sma"] = "ema"
    fast: int = Field(default=12, ge=2, le=100)
    slow: int = Field(default=26, ge=3, le=200)
    signal: int = Field(default=9, ge=2, le=100)
    atr_period: int = Field(default=14, ge=2, le=100)
    volume_period: int = Field(default=20, ge=2, le=100)
    rsi_period: int = Field(default=14, ge=2, le=100)
    breakout_period: int = Field(default=20, ge=2, le=100)
    trend_filter: bool = True
    vwap_filter: bool = False
    rsi_filter: bool = False
    rsi_low: float = Field(default=40, ge=0, le=100)
    rsi_high: float = Field(default=70, ge=0, le=100)
    min_volume_ratio: float = Field(default=1, ge=0, le=100)
    initial_equity: float = Field(default=10000, gt=0, le=1e12)
    risk_pct: float = Field(default=0.5, gt=0, le=10)
    max_exposure_pct: float = Field(default=100, gt=0, le=100)
    stop_mode: Literal["atr", "percent"] = "atr"
    stop_atr: float = Field(default=1.5, gt=0, le=20)
    stop_pct: float = Field(default=1, gt=0, le=50)
    target_r: float = Field(default=2, gt=0, le=30)
    min_net_rr: float = Field(default=1.5, gt=0, le=30)
    fee_bps: float = Field(default=5, ge=0, le=100)
    slippage_bps: float = Field(default=5, ge=0, le=100)
    quantity_step: float | None = Field(default=None, gt=0, le=1e9)
    min_notional: float = Field(default=0, ge=0, le=1e12)
    max_trades_per_day: int = Field(default=3, ge=1, le=100)
    daily_loss_pct: float = Field(default=2, gt=0, le=100)
    max_drawdown_pct: float = Field(default=10, gt=0, le=100)
    cooldown_bars: int = Field(default=3, ge=0, le=200)
    max_holding_bars: int = Field(default=30, ge=1, le=2000)
    break_even_r: float = Field(default=0, ge=0, le=30)
    trailing_atr: float = Field(default=0, ge=0, le=20)
    exit_on_opposite: bool = True
    session_exit: bool = True
    entry_start: str = "09:30"
    entry_end: str = "15:00"
    exit_time: str = "15:55"

    @model_validator(mode="after")
    def check_rules(self):
        if self.fast >= self.slow:
            raise ValueError("Fast moving average must be shorter than slow")
        if self.rsi_low >= self.rsi_high:
            raise ValueError("RSI lower bound must be below the upper bound")
        for value in (self.entry_start, self.entry_end, self.exit_time):
            if len(value) != 5:
                raise ValueError("Session times must use HH:MM")
            try:
                datetime.strptime(value, "%H:%M")
            except ValueError:
                raise ValueError("Session times must use HH:MM") from None
        if not self.entry_start <= self.entry_end < self.exit_time:
            raise ValueError("Entry start must precede entry end, and exit must be later")
        return self


class StrategyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    market: Market
    symbol: str = Field(min_length=1, max_length=40)
    range: Literal["5d", "1mo", "60d", "3mo", "6mo", "1y", "custom"] = "5d"
    interval: Literal["1m", "5m", "15m", "1h", "1d"] = "15m"
    start: str | None = None
    end: str | None = None
    settings: StrategySettings = Field(default_factory=StrategySettings)


def closed_bars(points, interval, now, tz):
    """Withhold today's daily candle and any intraday candle still forming."""
    zone = ZoneInfo(tz)
    result = []
    for point in points:
        opened = datetime.fromisoformat(point["time"].replace("Z", "+00:00"))
        if interval == "1d":
            complete = opened.astimezone(zone).date() < now.astimezone(zone).date()
        else:
            complete = opened + timedelta(minutes=MINUTES[interval]) <= now
        if complete:
            result.append(point)
    return result


def rule_checks(bars, values, index, settings, side):
    """Return a complete explanation, including insufficient warmup."""
    current = values[index]
    previous = values[index - 1] if index else {}
    long = side == "long"
    if settings.trigger == "macd_cross":
        a, b = current["macd_histogram"], previous.get("macd_histogram")
        trigger = a is not None and b is not None and (a > 0 >= b if long else a < 0 <= b)
    elif settings.trigger == "ema_cross":
        a, b = current["ema_fast"], current["ema_slow"]
        c, d = previous.get("ema_fast"), previous.get("ema_slow")
        trigger = all(v is not None for v in (a, b, c, d)) and (a > b and c <= d if long else a < b and c >= d)
    else:
        window = bars[max(0, index - settings.breakout_period):index]
        trigger = len(window) == settings.breakout_period and (
            bars[index]["close"] > max(bar["high"] for bar in window) if long else
            bars[index]["close"] < min(bar["low"] for bar in window))
    checks = [dict(rule=settings.trigger, passed=bool(trigger), value=current.get("macd_histogram") if settings.trigger == "macd_cross" else bars[index]["close"])]
    if settings.trend_filter:
        fast, slow = current["ema_fast"], current["ema_slow"]
        checks.append(dict(rule=f"{settings.ma_type.upper()} trend", passed=fast is not None and slow is not None and (fast > slow if long else fast < slow), value=fast))
    if settings.vwap_filter:
        vwap = current["vwap"]
        checks.append(dict(rule="Session bar VWAP", passed=vwap is not None and (bars[index]["close"] > vwap if long else bars[index]["close"] < vwap), value=vwap))
    if settings.rsi_filter:
        rsi = current["rsi"]
        low, high = (settings.rsi_low, settings.rsi_high) if long else (100 - settings.rsi_high, 100 - settings.rsi_low)
        checks.append(dict(rule=f"RSI {low:g}–{high:g}", passed=rsi is not None and low <= rsi <= high, value=rsi))
    if settings.min_volume_ratio > 0:
        volume = current["volume_ratio"]
        checks.append(dict(rule=f"Bar volume ≥ {settings.min_volume_ratio:g}× prior-bar average", passed=volume is not None and volume >= settings.min_volume_ratio, value=volume))
    return checks


def position_plan(entry, atr, side, equity, settings, market):
    direction = 1 if side == "long" else -1
    distance = atr * settings.stop_atr if settings.stop_mode == "atr" and atr is not None else entry * settings.stop_pct / 100 if settings.stop_mode == "percent" else None
    if distance is None or distance <= 0:
        return dict(eligible=False, reason="ATR warmup incomplete")
    stop, target = entry - direction * distance, entry + direction * distance * settings.target_r
    if stop <= 0 or target <= 0:
        return dict(eligible=False, reason="Stop or target is outside positive price bounds")
    slip, fee = settings.slippage_bps / 10000, settings.fee_bps / 10000
    fill = entry * (1 + direction * slip)
    stop_fill, target_fill = stop * (1 - direction * slip), target * (1 - direction * slip)
    risk = direction * (fill - stop_fill) + (fill + stop_fill) * fee
    reward = direction * (target_fill - fill) - (fill + target_fill) * fee
    rr = reward / risk if risk > 0 else 0
    if rr < settings.min_net_rr:
        return dict(eligible=False, reason="Net reward/risk below minimum after costs", net_rr=rr)
    budget = equity * settings.risk_pct / 100
    raw = min(budget / risk, equity * settings.max_exposure_pct / 100 / (fill * (1 + fee)))
    step = settings.quantity_step or (0.00000001 if market == "crypto" else 1)
    if market != "crypto":
        step = max(1, math.ceil(step))
    quantity = float((Decimal(str(raw)) / Decimal(str(step))).to_integral_value(rounding=ROUND_FLOOR) * Decimal(str(step)))
    if quantity <= 0 or quantity * fill < settings.min_notional:
        return dict(eligible=False, reason="Quantity or minimum notional constraint")
    return dict(eligible=True, side=side, entry=entry, entry_fill=fill, stop=stop, target=target,
                quantity=quantity, risk_per_unit=risk, risk_budget=budget, modeled_risk=quantity * risk,
                net_rr=rr, notional=quantity * fill, stop_distance=distance)


def simulate(bars, settings, market, interval, tz, *, trading_start=0, finalize=True, earliest_entry=None):
    """Evaluate at close, enter next bar open, and resolve ambiguous bars stop-first."""
    values = indicator_series(bars, settings.fast, settings.slow, settings.signal,
                              settings.atr_period, settings.volume_period, settings.rsi_period)
    if settings.ma_type == "sma":  # crossover and trend filter use simple averages; MACD stays EMA-based
        closes = [bar["close"] for bar in bars]
        for key, n in (("ema_fast", settings.fast), ("ema_slow", settings.slow)):
            run = 0.0
            for i, close in enumerate(closes):
                run += close - (closes[i - n] if i >= n else 0)
                values[i][key] = run / n if i >= n - 1 else None
    zone = ZoneInfo(tz)
    equity = peak = settings.initial_equity
    day, day_start, day_trades = None, equity, 0
    position, pending = None, None
    trades, signals, equity_curve = [], [], []
    cooldown_until = -1
    halted = False
    blocked = {}

    def reject(reason):
        blocked[reason] = blocked.get(reason, 0) + 1

    def close_position(price, index, reason):
        nonlocal position, equity, cooldown_until
        direction = 1 if position["side"] == "long" else -1
        exit_fill = price * (1 - direction * settings.slippage_bps / 10000)
        quantity = position["quantity"]
        fees = quantity * (position["entry_fill"] + exit_fill) * settings.fee_bps / 10000
        net = direction * (exit_fill - position["entry_fill"]) * quantity - fees
        equity += net
        trades.append(dict(**position, exit_time=bars[index]["time"], exit_fill=exit_fill,
                           reason=reason, fees=fees, pnl=net, r_multiple=net / position["modeled_risk"],
                           equity_after=equity))
        position = None
        cooldown_until = index + settings.cooldown_bars

    for index, bar in enumerate(bars):
        local = datetime.fromisoformat(bar["time"]).astimezone(zone)
        session_day = bar.get("session_date", local.date().isoformat())
        # A missing overnight exit is filled at the next available open, preserving gaps.
        if position and settings.session_exit and session_day != day:
            close_position(bar["open"], index, "Session gap exit")
        if session_day != day:
            day, day_start, day_trades = session_day, equity, 0
        minute = local.strftime("%H:%M")
        entry_window = interval == "1d" or market == "crypto" or settings.entry_start <= minute <= settings.entry_end
        if pending:
            side, atr, signal_time, signal_day = pending
            pending = None
            if earliest_entry is not None and datetime.fromisoformat(bar["time"]) < earliest_entry:
                reject("Entry open precedes runner start")
            elif settings.session_exit and session_day != signal_day:
                reject("Signal expired at session change")
            elif not entry_window:
                reject("Outside entry window")
            elif halted or equity <= 0:
                reject("Drawdown/equity circuit breaker")
            elif equity <= day_start * (1 - settings.daily_loss_pct / 100):
                reject("Daily loss limit")
            elif day_trades >= settings.max_trades_per_day:
                reject("Daily trade limit")
            else:
                plan = position_plan(bar["open"], atr, side, equity, settings, market)
                if plan["eligible"]:
                    position = {key: value for key, value in plan.items() if key != "eligible"}
                    position.update(entry_time=bar["time"], signal_time=signal_time, entry_index=index, active_stop=plan["stop"])
                    day_trades += 1
                else:
                    reject(plan["reason"])
        if position:
            long = position["side"] == "long"
            stop, target = position["active_stop"], position["target"]
            if (bar["open"] <= stop if long else bar["open"] >= stop):
                close_position(bar["open"], index, "Stop gap")
            elif (bar["open"] >= target if long else bar["open"] <= target):
                close_position(target, index, "Target")
            elif (bar["low"] <= stop if long else bar["high"] >= stop):
                close_position(stop, index, "Stop")
            elif (bar["high"] >= target if long else bar["low"] <= target):
                close_position(target, index, "Target")
        if position:
            next_bar_end = local + timedelta(minutes=MINUTES[interval])
            if settings.session_exit and interval != "1d" and (
                next_bar_end.date() != local.date() if market == "crypto" else
                next_bar_end.strftime("%H:%M") >= settings.exit_time):
                close_position(bar["close"], index, "Session exit")
            elif index - position["entry_index"] + 1 >= settings.max_holding_bars:
                close_position(bar["close"], index, "Time exit")
            elif settings.exit_on_opposite and all(item["passed"] for item in rule_checks(
                    bars, values, index, settings, "short" if position["side"] == "long" else "long")):
                close_position(bar["close"], index, "Opposite signal")
        if position:
            direction = 1 if position["side"] == "long" else -1
            stop = position["active_stop"]
            favorable = direction * (bar["close"] - position["entry_fill"])
            if settings.break_even_r > 0 and favorable >= settings.break_even_r * position["stop_distance"]:
                fee, slip = settings.fee_bps / 10000, settings.slippage_bps / 10000
                # Price that covers modeled entry and exit fees/slippage.
                breakeven = position["entry_fill"] * (1 + direction * fee) / ((1 - direction * fee) * (1 - direction * slip))
                stop = max(stop, breakeven) if direction == 1 else min(stop, breakeven)
            atr = values[index]["atr"]
            if settings.trailing_atr > 0 and atr is not None:
                trail = bar["close"] - direction * atr * settings.trailing_atr
                stop = max(stop, trail) if direction == 1 else min(stop, trail)
            position["active_stop"] = stop
        mark = equity
        if position:
            direction = 1 if position["side"] == "long" else -1
            mark += direction * (bar["close"] - position["entry_fill"]) * position["quantity"]
            mark -= position["quantity"] * (position["entry_fill"] + bar["close"]) * settings.fee_bps / 10000
        peak = max(peak, mark)
        if mark <= peak * (1 - settings.max_drawdown_pct / 100):
            halted = True
            if position:
                close_position(bar["close"], index, "Drawdown exit")
                mark = equity
        if position and mark <= day_start * (1 - settings.daily_loss_pct / 100):
            close_position(bar["close"], index, "Daily loss exit")
            mark = equity
        equity_curve.append(dict(time=bar["time"], equity=mark))
        for side in ("long", "short") if settings.direction == "both" else (settings.direction,):
            checks = rule_checks(bars, values, index, settings, side)
            if index >= trading_start and all(item["passed"] for item in checks):
                signals.append(dict(time=bar["time"], side=side, index=index))
                if not position and not pending and index > cooldown_until:
                    pending = (side, values[index]["atr"], bar["time"], session_day)
    if position and finalize:
        close_position(bars[-1]["close"], len(bars) - 1, "End of sample")
        equity_curve[-1]["equity"] = equity
    wins = [trade["pnl"] for trade in trades if trade["pnl"] > 0]
    losses = [trade["pnl"] for trade in trades if trade["pnl"] < 0]
    high, drawdown = settings.initial_equity, 0
    for point in equity_curve:
        high = max(high, point["equity"])
        drawdown = max(drawdown, (high - point["equity"]) / high * 100)
    guard_reasons = []
    if halted or equity <= 0:
        guard_reasons.append("Drawdown/equity circuit breaker")
    if equity <= day_start * (1 - settings.daily_loss_pct / 100):
        guard_reasons.append("Daily loss limit")
    if day_trades >= settings.max_trades_per_day:
        guard_reasons.append("Daily trade limit")
    return dict(indicators=values, signals=signals, trades=trades, equity_curve=equity_curve,
                blocked=blocked, halted=halted,
                open_position=position, pending_signal=dict(side=pending[0], time=pending[2]) if pending else None,
                guard_state=dict(session_date=day, entries=day_trades, reasons=guard_reasons),
                metrics=dict(trades=len(trades), net_pnl=equity - settings.initial_equity,
                             return_pct=(equity / settings.initial_equity - 1) * 100,
                             win_rate=len(wins) / len(trades) * 100 if trades else None,
                             profit_factor=sum(wins) / -sum(losses) if losses else None,
                             max_drawdown_pct=drawdown, ending_equity=equity,
                             average_r=sum(t["r_multiple"] for t in trades) / len(trades) if trades else None))


@strategy_router.post("/api/strategy/evaluate")
def evaluate_strategy(request: StrategyRequest):
    def parse(value):
        try:
            return datetime.strptime(value, "%Y-%m-%d").date() if value else None
        except ValueError:
            raise HTTPException(422, "Use YYYY-MM-DD dates") from None

    if request.settings.vwap_filter and request.interval == "1d":
        raise HTTPException(422, "Use intraday bars for the session VWAP rule")
    if request.settings.session_exit and request.interval == "1d":
        raise HTTPException(422, "Daily bars cannot model intraday session exits. Use intraday bars or turn session exit off.")
    chart = get_chart(request.market, request.symbol, request.range, request.interval,
                      parse(request.start), parse(request.end))
    bars = closed_bars(chart["points"], chart["interval"], datetime.now(timezone.utc), chart["timezone"])
    if not bars:
        raise HTTPException(422, "No completed bars available for these dates")
    result = simulate(bars, request.settings, request.market, chart["interval"], chart["timezone"])
    index = len(bars) - 1
    latest = []
    for side in ("long", "short") if request.settings.direction == "both" else (request.settings.direction,):
        checks = rule_checks(bars, result["indicators"], index, request.settings, side)
        plan = position_plan(bars[-1]["close"], result["indicators"][-1]["atr"], side,
                             max(0, result["metrics"]["ending_equity"]), request.settings, request.market)
        if result["guard_state"]["reasons"]:
            plan = dict(eligible=False, reason="Simulation risk guard: " + ", ".join(result["guard_state"]["reasons"]))
        if request.market != "crypto" and request.interval != "1d":
            projected_open = (datetime.fromisoformat(bars[-1]["time"]) +
                              timedelta(minutes=MINUTES[request.interval])).astimezone(ZoneInfo(chart["timezone"]))
            if not request.settings.entry_start <= projected_open.strftime("%H:%M") <= request.settings.entry_end:
                plan = dict(eligible=False, reason="Projected next bar is outside the configured stock entry window")
        latest.append(dict(side=side, matched=all(item["passed"] for item in checks), checks=checks, plan=plan))
    last_open = datetime.fromisoformat(bars[-1]["time"])
    age = (datetime.now(timezone.utc) - last_open - timedelta(minutes=MINUTES[chart["interval"]])).total_seconds()
    return dict(market=request.market, symbol=chart["symbol"], source=chart["source"],
                currency=chart["currency"], timezone=chart["timezone"], interval=chart["interval"],
                observation_age_seconds=max(0, age),
                observation_status="recent_bar" if age < MINUTES[chart["interval"]] * 120 else "historical_or_delayed",
                fetched_at=chart["fetched_at"], last_bar=bars[-1]["time"], completed_bars=len(bars),
                settings=request.settings.model_dump(), latest=latest, **result,
                assumptions=[
                    "Research simulation. Sample defaults are editable and unvalidated.",
                    "Signals use completed bars. Entries use the following bar open plus configured slippage.",
                    "Stop wins when both stop and target occur in one bar. Stop gaps fill at the open.",
                    "Trailing and break-even stop changes take effect on the next bar.",
                    "Returns include configured percentage fees and slippage. Borrow costs, spread variation, liquidity and taxes are excluded.",
                    "Stock regular-session windows use your exchange-local clock settings. Verify holidays and early closes.",
                    "Volume ratio uses preceding bars, not the same time on prior days. VWAP uses typical-price bar estimates.",
                    "Single-symbol exposure only. All prices are provider historical observations, and may be delayed.",
                    "A latest-bar rule match can be historical. It does not establish present execution availability.",
                    "Simulation session limits start from the first observed bar in each session. Warmup uses only this selected sample.",
                    "Quantity increments and minimum notional use your settings. Verify broker/exchange restrictions.",
                    "Short results are hypothetical and require separate availability checks.",
                ])
