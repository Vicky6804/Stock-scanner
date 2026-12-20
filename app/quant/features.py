"""Shared causal feature definitions. Gaps reset warm-up rather than compressing time."""
from datetime import datetime, timezone
import math
from statistics import mean, stdev

from app.indicators import ema, indicator_series
from app.quant.market_data import Candle, INTERVAL_MS, adjacent


def directional_movement(bars, period=14):
    """Wilder DMI: n changes warm-up, then n DX observations seed ADX."""
    output = [dict(adx=None, plus_di=None, minus_di=None) for _ in bars]
    tr_sum = plus_sum = minus_sum = 0
    dx_values = []
    adx = None
    for i in range(1, len(bars)):
        bar, previous = bars[i], bars[i-1]
        up, down = bar['high']-previous['high'], previous['low']-bar['low']
        plus = up if up > down and up > 0 else 0
        minus = down if down > up and down > 0 else 0
        tr = max(bar['high']-bar['low'], abs(bar['high']-previous['close']), abs(bar['low']-previous['close']))
        if i <= period:
            tr_sum += tr;plus_sum += plus;minus_sum += minus
        else:
            tr_sum += tr - tr_sum/period
            plus_sum += plus - plus_sum/period
            minus_sum += minus - minus_sum/period
        if i < period:
            continue
        positive = 100*plus_sum/tr_sum if tr_sum else 0
        negative = 100*minus_sum/tr_sum if tr_sum else 0
        dx = 100*abs(positive-negative)/(positive+negative) if positive+negative else 0
        dx_values.append(dx)
        if len(dx_values) == period:
            adx = mean(dx_values)
        elif len(dx_values) > period:
            adx += (dx-adx)/period
        output[i] = dict(adx=adx, plus_di=positive, minus_di=negative)
    return output


def features(candles: list[Candle], interval):
    if any(not candle.closed for candle in candles):
        raise ValueError('Features require completed candles')
    segments, group = [], []
    for candle in candles:
        if group and not adjacent(group[-1], candle):
            segments.append(group)
            group = []
        group.append(candle)
    if group:
        segments.append(group)
    output = []
    duration = INTERVAL_MS[interval]
    annual_bars = 365 * 86400000 / duration
    for segment in segments:
        bars = []
        for candle in segment:
            instant = datetime.fromtimestamp(candle.open_time / 1000, timezone.utc)
            row = {key: float(getattr(candle, key)) for key in ('open', 'high', 'low', 'close')}
            row.update(time=instant.isoformat(), session_date=instant.date().isoformat(), volume=float(candle.base_volume))
            if not all(math.isfinite(value) for key, value in row.items() if isinstance(value, float)):
                raise ValueError('Dataset exceeds supported finite statistical precision')
            bars.append(row)
        values = indicator_series(bars)
        movement = directional_movement(bars)
        closes = [bar['close'] for bar in bars]
        averages = {n: ema(closes, n) for n in (20, 50, 200)}
        simple = {n: [sum(closes[i-n+1:i+1]) / n if i >= n-1 else None for i in range(len(closes))] for n in (50, 200)}
        returns = [None] + [math.log(b) - math.log(a) for a, b in zip(closes, closes[1:])]
        for i, (candle, existing) in enumerate(zip(segment, values)):
            lookback = closes[max(0, i - 19):i + 1]
            volatility_window = returns[max(1, i - 19):i + 1]
            std = stdev(lookback) if len(lookback) == 20 else None
            avg = mean(lookback) if len(lookback) == 20 else None
            realized = stdev(volatility_window) * math.sqrt(annual_bars) * 100 if len(volatility_window) == 20 else None
            vwap = float(candle.quote_volume / candle.base_volume) if candle.base_volume else None
            # Actual quote/base is this bar's trade-weighted mean, not a session VWAP.
            row = dict(existing, open_time=candle.open_time, end_time=candle.end_time,
                       bars_since_gap=i + 1, sma_20=avg,
                       bollinger_upper=avg + 2 * std if std is not None else None,
                       bollinger_lower=avg - 2 * std if std is not None else None,
                       price_zscore=(closes[i] - avg) / std if std else None,
                       normalized_atr=100 * existing['atr'] / closes[i] if existing['atr'] is not None else None,
                       realized_volatility_20_pct=realized,
                       bar_trade_vwap=vwap,
                       taker_delta_base=str(2 * candle.taker_buy_base - candle.base_volume),
                       roc_10_pct=100 * (closes[i] / closes[i - 10] - 1) if i >= 10 else None,
                       ema_50_slope_5_pct=100*(averages[50][i]/averages[50][i-5]-1) if i >= 54 else None,
                       **movement[i],
                       **{f'sma_{n}': simple[n][i] for n in simple},
                       **{f'ema_{n}': averages[n][i] for n in averages})
            if duration >= 86400000 or segment[0].open_time % 86400000 and candle.open_time // 86400000 == segment[0].open_time // 86400000:
                row['vwap'] = None  # A truncated first session cannot claim a full-session VWAP.
            if any(isinstance(value, float) and not math.isfinite(value) for value in row.values()):
                raise ValueError('Statistical feature exceeds supported finite precision')
            output.append(row)
    return output
