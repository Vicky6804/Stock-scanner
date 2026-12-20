"""Shared causal trend, range-volatility and breakout measurements."""
import math
from statistics import mean, stdev

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.indicators import ema
from app.quant.market_data import INTERVAL_MS, adjacent
from app.quant.momentum import momentum_features
from app.quant.structure import confirmed_structure, add_structure_context


class ResearchParameters(BaseModel):
    model_config = ConfigDict(extra='forbid',allow_inf_nan=False,strict=True)
    lookback: int = Field(default=20,ge=2,le=200,description='Preceding candles for Donchian levels and quote RVOL')
    trend_period: int = Field(default=50,ge=2,le=200,description='SMA, WMA, HMA, EMA and linear-regression period')
    volatility_window: int = Field(default=20,ge=5,le=200,description='Return/range volatility and Bollinger/Keltner centerline window')
    percentile_lookback: int = Field(default=100,ge=20,le=500,description='Strictly preceding realized volatilities in percentile and Z-score reference')
    atr_period: int = Field(default=14,ge=2,le=200)
    supertrend_period: int = Field(default=10,ge=2,le=200)
    supertrend_multiplier: float = Field(default=3,gt=0,le=20)
    aroon_period: int = Field(default=25,ge=2,le=200)
    bollinger_sigma: float = Field(default=2,gt=0,le=10)
    keltner_multiple: float = Field(default=1.5,gt=0,le=20)
    psar_step: float = Field(default=.02,gt=0,le=1)
    psar_max: float = Field(default=.2,gt=0,le=1)
    swing_left: int = Field(default=2,ge=1,le=20)
    swing_right: int = Field(default=2,ge=1,le=20)
    retest_bars: int = Field(default=10,ge=1,le=100)
    breakout_min_quote_rvol: float = Field(default=2,ge=0,le=1000)
    trend_adx_threshold: float = Field(default=25,ge=0,le=100)
    volatility_low_percentile: float = Field(default=20,ge=0,le=100)
    volatility_high_percentile: float = Field(default=80,ge=0,le=100)
    mr_window: int = Field(default=100,ge=30,le=500,description='Trailing log-price statistical window; price and return Z-scores use the same window')
    mr_adf_lags: int = Field(default=1,ge=0,le=10,description='Fixed lagged differences in constant-only ADF regression, no automatic lag selection')
    mr_adf_alpha: float = Field(default=.05,gt=0,lt=1,description='Exploratory ADF unit-root null rejection threshold')
    mr_max_adx: float = Field(default=25,ge=0,le=100,description='Maximum ADX14 allowed by the default Mean Reversion trend safeguard')
    volume_window: int = Field(default=20,ge=2,le=200,description='CMF/MFI window and strictly preceding RVOL reference')
    volume_tod_sessions: int = Field(default=5,ge=2,le=30,description='Prior UTC days at the same candle slot for quote RVOL')
    volume_anchor_ms: int = Field(default=0,ge=0,description='Anchor candle open UTC milliseconds; 0 anchors at exact dataset first bar. Missing anchor or subsequent gaps invalidate AVWAP')
    volume_profile_window: int = Field(default=50,ge=2,le=500)
    volume_profile_bins: int = Field(default=24,ge=2,le=100)
    volume_order_quote: float = Field(default=1000,gt=0,le=1000000000,description='Intended quote order size, for candle capacity screening only')
    volume_min_quote: float = Field(default=100000,ge=0,le=1000000000000,description='Minimum decision-candle quote volume')
    volume_max_participation_pct: float = Field(default=1,gt=0,le=100,description='Maximum intended order as percent of decision-candle quote volume; not a fill guarantee')
    regime_persistence: int = Field(default=3,ge=1,le=50,description='Consecutive completed candidate bars before a regime transition; insufficient capacity applies immediately')
    regime_slope_enter: float = Field(default=.01,gt=0,le=10)
    regime_slope_exit: float = Field(default=.002,ge=0,le=10)
    regime_distance_enter: float = Field(default=.1,gt=0,le=100)
    regime_distance_exit: float = Field(default=0,ge=0,le=100)
    regime_adx_enter: float = Field(default=25,ge=0,le=100)
    regime_adx_exit: float = Field(default=20,ge=0,le=100)
    regime_range_enter: float = Field(default=15,ge=0,le=100)
    regime_range_exit: float = Field(default=18,ge=0,le=100)
    regime_vol_hysteresis: float = Field(default=5,ge=0,le=40)
    regime_motion_enter: float = Field(default=10,gt=0,le=1000)
    regime_motion_exit: float = Field(default=5,ge=0,le=1000)
    regime_liquidity_deteriorate: float = Field(default=.7,ge=0,le=100)
    regime_liquidity_recover: float = Field(default=1,ge=0,le=100)
    structure_zone_atr: float = Field(default=.25,ge=0,le=10,description='Support/resistance half-width in research ATR units, frozen at pivot confirmation')

    @model_validator(mode='after')
    def consistent(self):
        if self.psar_step>self.psar_max:
            raise ValueError('PSAR step cannot exceed maximum acceleration')
        if self.volatility_low_percentile>=self.volatility_high_percentile:
            raise ValueError('Low volatility percentile must be below high percentile')
        if not self.regime_range_enter<=self.regime_range_exit<self.regime_adx_exit<=self.regime_adx_enter:
            raise ValueError('Regime ADX thresholds must satisfy range enter <= range exit < trend exit <= trend enter')
        if self.regime_slope_exit>=self.regime_slope_enter or self.regime_distance_exit>=self.regime_distance_enter:
            raise ValueError('Regime direction exit thresholds must be below entry thresholds')
        if self.regime_motion_exit>=self.regime_motion_enter:
            raise ValueError('Regime motion exit must be below entry')
        if self.volatility_low_percentile+self.regime_vol_hysteresis>=self.volatility_high_percentile-self.regime_vol_hysteresis:
            raise ValueError('Regime volatility hysteresis bands must not overlap')
        if self.regime_liquidity_deteriorate>=self.regime_liquidity_recover:
            raise ValueError('Liquidity recovery RVOL must exceed deterioration threshold')
        return self


def weighted_average(values, period):
    denominator = period*(period+1)/2
    output = []
    for i in range(len(values)):
        window = values[i-period+1:i+1] if i>=period-1 else []
        output.append(sum((j+1)*v for j,v in enumerate(window))/denominator
                      if len(window)==period and all(v is not None for v in window) else None)
    return output


def wilder(values, period):
    output, current = [], None
    for i, value in enumerate(values):
        if i==period-1:
            current = mean(values[:period])
        elif i>=period:
            current += (value-current)/period
        output.append(current)
    return output


def parabolic_sar(bars, step=.02, maximum=.2):
    output = [(None,None)]*len(bars)
    if len(bars)<2:
        return output
    direction = 1 if bars[1]['close']>=bars[0]['close'] else -1
    sar = min(b['low'] for b in bars[:2]) if direction==1 else max(b['high'] for b in bars[:2])
    extreme = max(b['high'] for b in bars[:2]) if direction==1 else min(b['low'] for b in bars[:2])
    acceleration = step
    output[1] = (sar,direction)
    for i in range(2,len(bars)):
        proposed = sar+acceleration*(extreme-sar)
        if direction==1:
            proposed = min(proposed,bars[i-1]['low'],bars[i-2]['low'])
            if bars[i]['low']<=proposed:
                direction,sar,extreme,acceleration = -1,max(extreme,bars[i]['high']),bars[i]['low'],step
            else:
                sar = proposed
                if bars[i]['high']>extreme:
                    extreme,acceleration = bars[i]['high'],min(maximum,acceleration+step)
        else:
            proposed = max(proposed,bars[i-1]['high'],bars[i-2]['high'])
            if bars[i]['high']>=proposed:
                direction,sar,extreme,acceleration = 1,min(extreme,bars[i]['low']),bars[i]['high'],step
            else:
                sar = proposed
                if bars[i]['low']<extreme:
                    extreme,acceleration = bars[i]['low'],min(maximum,acceleration+step)
        output[i] = (sar,direction)
    return output


def supertrend(bars, ranges, period, multiplier):
    atr = wilder(ranges,period)
    upper = lower = direction = None
    output = []
    for i, bar in enumerate(bars):
        if atr[i] is None or atr[i]==0:
            output.append((None,None));upper=lower=direction=None
            continue
        midpoint = (bar['high']+bar['low'])/2
        basic_upper,basic_lower = midpoint+multiplier*atr[i],midpoint-multiplier*atr[i]
        next_upper = basic_upper if upper is None or basic_upper<upper or bars[i-1]['close']>upper else upper
        next_lower = basic_lower if lower is None or basic_lower>lower or bars[i-1]['close']<lower else lower
        if direction is None:
            direction = 1 if bar['close']>=midpoint else -1
        elif direction==-1 and bar['close']>next_upper:
            direction = 1
        elif direction==1 and bar['close']<next_lower:
            direction = -1
        upper,lower = next_upper,next_lower
        output.append((lower if direction==1 else upper,direction))
    return output


def research_features(candles, interval, parameters=None):
    p = parameters or ResearchParameters()
    output = momentum_features(candles,interval)  # Also validates ordering/alignment/completion.
    duration = INTERVAL_MS[interval]
    annual = 365*86400000/duration
    start = 0
    while start<len(candles):
        end = start+1
        while end<len(candles) and adjacent(candles[end-1],candles[end]):
            end += 1
        segment = candles[start:end]
        bars = [{key:float(getattr(c,key)) for key in ('open','high','low','close')} for c in segment]
        closes = [b['close'] for b in bars]
        quote_volumes = [float(c.quote_volume) for c in segment]
        returns = [None]+[math.log(b)-math.log(a) for a,b in zip(closes,closes[1:])]
        ranges = [max(b['high']-b['low'],abs(b['high']-(closes[i-1] if i else b['open'])),
                      abs(b['low']-(closes[i-1] if i else b['open']))) for i,b in enumerate(bars)]
        atr = wilder(ranges,p.atr_period)
        trend_ema = ema(closes,p.trend_period)
        wma = weighted_average(closes,p.trend_period)
        half_wma = weighted_average(closes,max(1,p.trend_period//2))
        raw_hull = [2*a-b if a is not None and b is not None else None for a,b in zip(half_wma,wma)]
        hull = weighted_average(raw_hull,max(1,int(math.sqrt(p.trend_period))))
        center = ema(closes,p.volatility_window)
        psar = parabolic_sar(bars,p.psar_step,p.psar_max)
        super_values = supertrend(bars,ranges,p.supertrend_period,p.supertrend_multiplier)
        structure = confirmed_structure(segment,p.swing_left,p.swing_right)
        projected_a, projected_b, realized = [], [], []
        active_breakout = None
        active_breakdown = None
        last_direction = None
        age = 0
        for i, bar in enumerate(bars):
            row = output[start+i]
            def midpoint(n):
                window = bars[i-n+1:i+1] if i>=n-1 else []
                return (max(b['high'] for b in window)+min(b['low'] for b in window))/2 if window else None
            conversion,base,span_b = midpoint(9),midpoint(26),midpoint(52)
            span_a = (conversion+base)/2 if conversion is not None and base is not None else None
            projected_a.append(span_a);projected_b.append(span_b)
            cloud_a,cloud_b = (projected_a[i-26],projected_b[i-26]) if i>=26 else (None,None)
            cloud_direction = (1 if closes[i]>max(cloud_a,cloud_b) else -1 if closes[i]<min(cloud_a,cloud_b) else 0) if cloud_a is not None and cloud_b is not None else None
            trend_window = closes[i-p.trend_period+1:i+1] if i>=p.trend_period-1 else []
            slope = r2 = trend_mean = None
            if trend_window:
                n = p.trend_period
                trend_mean = mean(trend_window)
                covariance = sum((j-(n-1)/2)*(value-trend_mean) for j,value in enumerate(trend_window))
                variance_x = n*(n*n-1)/12
                variance_y = sum((value-trend_mean)**2 for value in trend_window)
                slope = covariance/variance_x/trend_mean*100
                r2 = min(1,max(0,covariance*covariance/(variance_x*variance_y))) if variance_y else None
            direction = (1 if closes[i]>trend_ema[i] and slope>0 else -1 if closes[i]<trend_ema[i] and slope<0 else 0) if trend_ema[i] is not None and slope is not None else None
            age = age+1 if direction and direction==last_direction else 1 if direction else 0
            phase = 'neutral' if direction==0 else None
            if direction:
                fast = row['ema_20']
                phase = 'pullback' if fast is not None and (direction==1 and trend_ema[i]<closes[i]<fast or direction==-1 and trend_ema[i]>closes[i]>fast) else 'established' if row['adx'] is not None and row['adx']>=p.trend_adx_threshold else 'weak'
            elif trend_ema[i] is not None and last_direction and (closes[i]-trend_ema[i])*last_direction<0:
                phase = 'potential_failure'
            if direction:
                last_direction = direction
            ar_up = ar_down = None
            if i>=p.aroon_period:
                window = bars[i-p.aroon_period:i+1]
                high_index = max(range(len(window)),key=lambda j:(window[j]['high'],j))
                low_index = min(range(len(window)),key=lambda j:(window[j]['low'],-j))
                ar_up,ar_down = 100*high_index/p.aroon_period,100*low_index/p.aroon_period
            volatility_returns = returns[i-p.volatility_window+1:i+1] if i>=p.volatility_window else []
            volatility = stdev(volatility_returns)*math.sqrt(annual)*100 if volatility_returns else None
            realized.append(volatility)
            price_window = closes[i-p.volatility_window+1:i+1] if i>=p.volatility_window-1 else []
            average = mean(price_window) if price_window else None
            deviation = stdev(price_window) if price_window else None
            bb_upper = average+p.bollinger_sigma*deviation if average is not None else None
            bb_lower = average-p.bollinger_sigma*deviation if average is not None else None
            kc_upper = center[i]+p.keltner_multiple*atr[i] if center[i] is not None and atr[i] is not None else None
            kc_lower = center[i]-p.keltner_multiple*atr[i] if center[i] is not None and atr[i] is not None else None
            squeeze = int(bb_upper<=kc_upper and bb_lower>=kc_lower) if bb_upper is not None and kc_upper is not None else None
            reference = realized[i-p.percentile_lookback:i] if i>=p.percentile_lookback else []
            reference_ok = len(reference)==p.percentile_lookback and all(v is not None for v in reference) and volatility is not None
            percentile = 100*(sum(v<volatility for v in reference)+.5*sum(v==volatility for v in reference))/len(reference) if reference_ok else None
            reference_std = stdev(reference) if reference_ok else None
            recent = realized[i-5:i] if i>=5 else []
            recent_mean = mean(recent) if len(recent)==5 and all(v is not None for v in recent) else None
            range_window = bars[i-p.volatility_window+1:i+1] if i>=p.volatility_window-1 else []
            parkinson = math.sqrt(mean(math.log(b['high']/b['low'])**2 for b in range_window)/(4*math.log(2))*annual)*100 if range_window else None
            garman = math.sqrt(max(0,mean(.5*math.log(b['high']/b['low'])**2-(2*math.log(2)-1)*math.log(b['close']/b['open'])**2 for b in range_window))*annual)*100 if range_window else None
            prior = bars[i-p.lookback:i] if i>=p.lookback else []
            upper,lower = (max(b['high'] for b in prior),min(b['low'] for b in prior)) if prior else (None,None)
            breakout = int(closes[i]>upper) if upper is not None else None
            breakdown = int(closes[i]<lower) if lower is not None else None
            volume_reference = quote_volumes[i-p.lookback:i] if prior else []
            volume_mean = mean(volume_reference) if volume_reference else None
            quote_rvol = quote_volumes[i]/volume_mean if volume_mean else None
            retest = failure = down_retest = down_failure = 0
            confirmation_up = confirmation_down = None
            if active_breakout:
                level,opened,decision_time = active_breakout
                if i-opened>p.retest_bars:
                    active_breakout = None
                elif closes[i]<level:
                    confirmation_up = dict(level=level,origin_decision_time=decision_time,confirmed_at=segment[i].end_time)
                    failure,active_breakout = 1,None
                elif bar['low']<=level<=bar['high'] and closes[i]>=level:
                    confirmation_up = dict(level=level,origin_decision_time=decision_time,confirmed_at=segment[i].end_time)
                    retest,active_breakout = 1,None
            tracked_level = active_breakout[0] if active_breakout else None
            tracked_time = active_breakout[2] if active_breakout else None
            if active_breakout is None and breakout:
                active_breakout = (upper,i,segment[i].end_time)
            if active_breakdown:
                level,opened,decision_time = active_breakdown
                if i-opened>p.retest_bars:
                    active_breakdown = None
                elif closes[i]>level:
                    confirmation_down = dict(level=level,origin_decision_time=decision_time,confirmed_at=segment[i].end_time)
                    down_failure,active_breakdown = 1,None
                elif bar['low']<=level<=bar['high'] and closes[i]<=level:
                    confirmation_down = dict(level=level,origin_decision_time=decision_time,confirmed_at=segment[i].end_time)
                    down_retest,active_breakdown = 1,None
            if active_breakdown is None and breakdown:
                active_breakdown = (lower,i,segment[i].end_time)
            previous_squeeze = output[start+i-1].get('squeeze') if i else None
            row.update(trend_sma=trend_mean,trend_wma=wma[i],trend_hma=hull[i],trend_ema=trend_ema[i],
                trend_slope_pct=slope,trend_r2=r2,trend_direction=direction,trend_age_bars=age if direction is not None else None,
                trend_phase=phase,aroon_up=ar_up,aroon_down=ar_down,aroon_oscillator=ar_up-ar_down if ar_up is not None else None,
                psar=psar[i][0],psar_direction=psar[i][1],distance_psar_pct=100*(closes[i]/psar[i][0]-1) if psar[i][0] and psar[i][0]>0 else None,
                supertrend=super_values[i][0],supertrend_direction=super_values[i][1],
                distance_supertrend_pct=100*(closes[i]/super_values[i][0]-1) if super_values[i][0] and super_values[i][0]>0 else None,
                ichimoku_conversion=conversion,ichimoku_base=base,ichimoku_span_a_projected=span_a,ichimoku_span_b_projected=span_b,
                ichimoku_projection_time=segment[i].end_time+26*duration if span_a is not None or span_b is not None else None,
                ichimoku_cloud_a=cloud_a,ichimoku_cloud_b=cloud_b,ichimoku_direction=cloud_direction,
                chikou_relative_pct=100*(closes[i]/closes[i-26]-1) if i>=26 else None,
                research_atr=atr[i],research_natr=100*atr[i]/closes[i] if atr[i] is not None else None,
                realized_volatility_pct=volatility,parkinson_volatility_pct=parkinson,garman_klass_volatility_pct=garman,
                downside_volatility_pct=math.sqrt(mean(min(v,0)**2 for v in volatility_returns)*annual)*100 if volatility_returns else None,
                volatility_percentile=percentile,volatility_zscore=(volatility-mean(reference))/reference_std if reference_std else None,
                volatility_expansion_pct=100*(volatility/recent_mean-1) if volatility is not None and recent_mean else None,
                volatility_state='low' if percentile is not None and percentile<=p.volatility_low_percentile else 'high' if percentile is not None and percentile>=p.volatility_high_percentile else 'normal' if percentile is not None else None,
                bollinger_upper=bb_upper,bollinger_lower=bb_lower,bollinger_middle=average,
                price_zscore=(closes[i]-average)/deviation if deviation else None,
                bollinger_bandwidth_pct=100*(bb_upper-bb_lower)/average if average else None,
                keltner_upper=kc_upper,keltner_lower=kc_lower,squeeze=squeeze,
                squeeze_release=int(previous_squeeze==1 and squeeze==0) if previous_squeeze is not None and squeeze is not None else None,
                prior_high=upper,prior_low=lower,breakout_up=breakout,breakout_down=breakdown,
                distance_prior_high_pct=100*(closes[i]/upper-1) if upper else None,
                distance_prior_low_pct=100*(closes[i]/lower-1) if lower else None,
                donchian_width_pct=100*(upper-lower)/((upper+lower)/2) if upper else None,
                quote_rvol=quote_rvol,breakout_volume_confirmed=int(bool(breakout) and quote_rvol>=p.breakout_min_quote_rvol) if breakout is not None and quote_rvol is not None else None,
                breakdown_volume_confirmed=int(bool(breakdown) and quote_rvol>=p.breakout_min_quote_rvol) if breakdown is not None and quote_rvol is not None else None,
                breakout_retest_up=retest,breakout_failure_up=failure,tracked_breakout_level=tracked_level,
                breakout_retest_down=down_retest,breakout_failure_down=down_failure,
                breakout_confirmation_up=confirmation_up,breakout_confirmation_down=confirmation_down,
                tracked_breakout_decision_time=tracked_time,**structure[i])
            if any(isinstance(value,float) and not math.isfinite(value) for value in row.values()):
                raise ValueError('Research measurement exceeds finite statistical precision')
        start = end
    return add_structure_context(candles,output,p)
