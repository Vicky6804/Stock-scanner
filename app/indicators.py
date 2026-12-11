"""Causal indicators: each output uses only observations through that bar."""

import math


def ema(values, period):
    if period < 1:
        raise ValueError('EMA period must be positive')
    result = [None] * len(values)
    if len(values) < period:
        return result
    average = sum(values[:period]) / period
    result[period - 1] = average
    alpha = 2 / (period + 1)
    for index in range(period, len(values)):
        average += alpha * (values[index] - average)
        result[index] = average
    return result


def rsi(values, period=14):
    result = [None] * len(values)
    if len(values) <= period:
        return result
    moves = [right - left for left, right in zip(values, values[1:])]
    gain = sum(max(value, 0) for value in moves[:period]) / period
    loss = sum(max(-value, 0) for value in moves[:period]) / period
    for index in range(period, len(values)):
        if index > period:
            gain = (gain * (period - 1) + max(moves[index - 1], 0)) / period
            loss = (loss * (period - 1) + max(-moves[index - 1], 0)) / period
        result[index] = 100 - 100 / (1 + gain / loss) if loss else 100 if gain else 50
    return result


def indicator_series(bars, fast=12, slow=26, signal=9, atr_period=14, volume_period=20, rsi_period=14):
    if not 1 <= fast < slow or min(signal, atr_period, volume_period, rsi_period) < 1:
        raise ValueError('Indicator periods are invalid')
    for bar in bars:
        if not all(math.isfinite(bar[key]) and bar[key] > 0 for key in ('open', 'high', 'low', 'close')):
            raise ValueError('Invalid price bar')
        if not bar['low'] <= min(bar['open'], bar['close']) <= max(bar['open'], bar['close']) <= bar['high']:
            raise ValueError('Inconsistent OHLC prices')
    closes = [bar['close'] for bar in bars]
    rsi_values = rsi(closes, rsi_period)
    fast_values, slow_values = ema(closes, fast), ema(closes, slow)
    macd = [a - b if a is not None and b is not None else None for a, b in zip(fast_values, slow_values)]
    valid_macd = [value for value in macd if value is not None]
    signal_values = [None] * min(slow - 1, len(bars)) + ema(valid_macd, signal)
    output = []
    ranges = []
    atr = None
    session, cumulative_value, cumulative_volume = None, 0, 0
    for index, bar in enumerate(bars):
        day = bar.get('session_date', bar['time'][:10])
        if day != session:
            session, cumulative_value, cumulative_volume = day, 0, 0
        observed_volume = bar.get('volume')
        if isinstance(observed_volume, (int, float)) and math.isfinite(observed_volume) and observed_volume >= 0:
            cumulative_value += (bar['high'] + bar['low'] + bar['close']) / 3 * observed_volume
            cumulative_volume += observed_volume
        else:
            cumulative_value = float('nan')
        previous = closes[index - 1] if index else bar['open']
        ranges.append(max(bar['high'] - bar['low'], abs(bar['high'] - previous), abs(bar['low'] - previous)))
        if index == atr_period - 1:
            atr = sum(ranges) / atr_period
        elif index >= atr_period:
            atr += (ranges[-1] - atr) / atr_period
        baseline = [item.get('volume') for item in bars[max(0, index - volume_period):index]]
        complete = len(baseline) == volume_period and all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in baseline)
        volume = bar.get('volume')
        ratio = volume / (sum(baseline) / volume_period) if complete and isinstance(volume, (int, float)) and math.isfinite(volume) and volume >= 0 else None
        line, sig = macd[index], signal_values[index]
        output.append(dict(time=bar['time'], ema_fast=fast_values[index], ema_slow=slow_values[index],
                           macd=line, macd_signal=sig, macd_histogram=line - sig if line is not None and sig is not None else None,
                           atr=atr, volume_ratio=ratio, rsi=rsi_values[index],
                           vwap=cumulative_value / cumulative_volume if cumulative_volume and math.isfinite(cumulative_value) else None))
    return output
