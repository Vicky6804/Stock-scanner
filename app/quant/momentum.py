"""Causal momentum measurements; forward labels belong in event_study, not here."""
import math
from statistics import mean, stdev

from app.indicators import ema
from app.quant.features import features
from app.quant.market_data import INTERVAL_MS, bucket_start


def nullable_average(values, period, exponential=False):
    """Warm up again after an unavailable input; never compress missing time."""
    result = [None] * len(values)
    segment, start = [], 0
    for i in range(len(values)+1):
        value = values[i] if i < len(values) else None
        if value is not None:
            if not segment:
                start = i
            segment.append(value)
        elif segment:
            calculated = ema(segment, period) if exponential else [
                mean(segment[j-period+1:j+1]) if j >= period-1 else None for j in range(len(segment))]
            result[start:start+len(segment)] = calculated
            segment = []
    return result


DIVERGENCE_LOOKBACK = 20
DIVERGENCE_SEPARATION = 5
DIVERGENCE_RSI_MARGIN = 2.0


def momentum_events(closes, rsi, ema20, atr, acceleration):
    """Causal 1/0/None event flags; every input is known at the bar close.

    Divergence: the close makes a new high (low) beyond the strongest close in the window
    [i-LOOKBACK, i-SEPARATION], while RSI is at least MARGIN points below (above) the RSI at that
    earlier extreme. Exhaustion: RSI >= 75 (<= 25), close at least 2 ATR beyond EMA20, and
    10-bar momentum already decelerating (accelerating) over the last 5 bars.
    """
    n = len(closes)
    out = {k: [None]*n for k in ('bearish_rsi_divergence','bullish_rsi_divergence','upside_exhaustion','downside_exhaustion')}
    for i in range(n):
        if i >= DIVERGENCE_LOOKBACK and rsi[i] is not None:
            window = range(i-DIVERGENCE_LOOKBACK, i-DIVERGENCE_SEPARATION+1)
            hi = max(window, key=lambda j: closes[j]); lo = min(window, key=lambda j: closes[j])
            if rsi[hi] is not None:
                out['bearish_rsi_divergence'][i] = int(closes[i] > closes[hi] and rsi[i] <= rsi[hi]-DIVERGENCE_RSI_MARGIN)
            if rsi[lo] is not None:
                out['bullish_rsi_divergence'][i] = int(closes[i] < closes[lo] and rsi[i] >= rsi[lo]+DIVERGENCE_RSI_MARGIN)
        if None not in (rsi[i], ema20[i], atr[i], acceleration[i]) and atr[i] > 0:
            stretch = (closes[i]-ema20[i])/atr[i]
            out['upside_exhaustion'][i] = int(rsi[i] >= 75 and stretch >= 2 and acceleration[i] < 0)
            out['downside_exhaustion'][i] = int(rsi[i] <= 25 and stretch <= -2 and acceleration[i] > 0)
    return out


PHASES = ('emerging','accelerating','sustained','decelerating','exhaustion')
PHASE_DIRECTION_Z = 0.5      # |volatility-adjusted 20-bar momentum| needed to call a direction
PHASE_EMERGING_BARS = 10     # direction absent/opposite this many bars ago -> emerging
PHASE_ACCEL_SHARE = 0.1      # |ROC10 5-bar change| below this share of |ROC10| -> sustained


def momentum_phases(vam, roc10, acceleration, upside_exhaustion, downside_exhaustion):
    """Causal momentum phase per bar; every input is known at the bar close.

    Direction d = sign(vam) when |vam| >= PHASE_DIRECTION_Z, else none (phase None, direction 0).
    Precedence: exhaustion (existing same-direction exhaustion flag) > emerging (direction was not
    d PHASE_EMERGING_BARS bars ago) > accelerating (d*accel >= share*|ROC10|) > decelerating
    (d*accel <= -share*|ROC10|) > sustained. Any missing required input gives None.
    """
    n = len(vam)
    direction, phase = [None]*n, [None]*n
    def sign(i):
        v = vam[i]
        return None if v is None else (1 if v >= PHASE_DIRECTION_Z else -1 if v <= -PHASE_DIRECTION_Z else 0)
    for i in range(n):
        d = sign(i)
        if d is None:
            continue
        direction[i] = d
        if d == 0:
            phase[i] = 'none'
            continue
        exhausted = upside_exhaustion[i] if d > 0 else downside_exhaustion[i]
        prior = sign(i-PHASE_EMERGING_BARS) if i >= PHASE_EMERGING_BARS else None
        if exhausted:
            phase[i] = 'exhaustion'
        elif prior is not None and prior != d:
            phase[i] = 'emerging'
        elif None in (acceleration[i], roc10[i]) or exhausted is None or prior is None:
            direction[i] = None
        else:
            band = PHASE_ACCEL_SHARE*abs(roc10[i])
            phase[i] = ('accelerating' if d*acceleration[i] >= band and acceleration[i] != 0 else
                'decelerating' if d*acceleration[i] <= -band and acceleration[i] != 0 else 'sustained')
    return direction, phase


def momentum_features(candles, interval):
    duration = INTERVAL_MS[interval]
    for i, candle in enumerate(candles):
        if (not candle.closed or candle.end_time-candle.open_time != duration
                or bucket_start(candle.open_time, interval) != candle.open_time):
            raise ValueError('Momentum research requires aligned completed candles')
        if i and candle.open_time < candles[i-1].end_time:
            raise ValueError('Momentum research rejects duplicate or out-of-order candles')
    output = features(candles, interval)
    start = 0
    while start < len(candles):
        end = start+1
        while end < len(candles) and candles[end].open_time == candles[end-1].end_time:
            end += 1
        bars = candles[start:end]
        closes = [float(c.close) for c in bars]
        returns = [None]+[math.log(b)-math.log(a) for a,b in zip(closes,closes[1:])]
        changes = [None]+[b-a for a,b in zip(closes,closes[1:])]
        numerator = nullable_average(nullable_average(changes,25,True),13,True)
        denominator = nullable_average(nullable_average([abs(v) if v is not None else None for v in changes],25,True),13,True)
        roc = {n: [100*(closes[i]/closes[i-n]-1) if i >= n else None for i in range(len(bars))]
               for n in (1,3,5,10,20,50)}
        stoch = []
        for i in range(len(bars)):
            rsi = [row['rsi'] for row in output[start+max(0,i-13):start+i+1]]
            valid = len(rsi)==14 and all(v is not None for v in rsi)
            spread = max(rsi)-min(rsi) if valid else 0
            stoch.append(100*(rsi[-1]-min(rsi))/spread if spread else None)
        k = nullable_average(stoch,3)
        d = nullable_average(k,3)
        for i in range(len(bars)):
            window = returns[i-19:i+1] if i >= 20 else []
            sigma = stdev(window) if window else None
            row = output[start+i]
            row.update(**{f'roc_{n}_pct': roc[n][i] for n in roc},
                stochastic_rsi=stoch[i], stochastic_rsi_k=k[i], stochastic_rsi_d=d[i],
                tsi_25_13=100*numerator[i]/denominator[i] if denominator[i] else None,
                momentum_acceleration_10_5_pp=roc[10][i]-roc[10][i-5] if i >= 15 else None,
                positive_return_fraction_20=sum(v>0 for v in window)/20 if window else None,
                risk_adjusted_return_20=mean(window)/sigma if sigma else None,
                volatility_adjusted_momentum_20=(math.log(closes[i])-math.log(closes[i-20]))/(sigma*math.sqrt(20)) if sigma else None)
            if any(isinstance(v,float) and not math.isfinite(v) for v in row.values()):
                raise ValueError('Momentum measurement exceeds finite statistical precision')
        rows = output[start:end]
        events = momentum_events(closes, [r['rsi'] for r in rows], [r.get('ema_20') for r in rows], [r.get('atr') for r in rows],
            [r['momentum_acceleration_10_5_pp'] for r in rows])
        direction, phase = momentum_phases([r['volatility_adjusted_momentum_20'] for r in rows],
            [r['roc_10_pct'] for r in rows], [r['momentum_acceleration_10_5_pp'] for r in rows],
            events['upside_exhaustion'], events['downside_exhaustion'])
        for i, row in enumerate(rows):
            row.update(**{k: v[i] for k, v in events.items()}, momentum_direction=direction[i], momentum_phase=phase[i],
                **{f'phase_{p}': (None if phase[i] is None else int(phase[i] == p)) for p in PHASES})
        start = end
    return output
