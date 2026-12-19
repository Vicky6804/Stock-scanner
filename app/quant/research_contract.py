"""Whitelisted research hypotheses and higher-timeframe confirmation contracts."""
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.quant.event_study import MomentumRequest, MomentumMetric, compare
from app.quant.market_data import INTERVAL_MS, Interval
from app.quant.research_features import ResearchParameters

MODULES = {
    'trend': dict(title='Trend Lab',purpose='Test persistence, pullbacks and failure under causal trend measurements.',
        default_metric='trend_direction',default_threshold=0,default_trigger='cross',metrics={
        'trend_sma':('Simple moving average','price'),'trend_wma':('Weighted moving average','price'),
        'trend_hma':('Hull moving average','price'),'trend_ema':('Exponential moving average','price'),
        'trend_slope_pct':('Linear-regression slope','percent of mean per bar'),
        'trend_r2':('Regression fit R²','fraction, not profit probability'),
        'trend_direction':('Close/EMA/slope direction','-1 / 0 / 1'),'trend_age_bars':('Consecutive directional bars','bars'),
        'adx':('Wilder ADX14','0–100'),'plus_di':('Positive DMI14','0–100'),'minus_di':('Negative DMI14','0–100'),
        'supertrend_direction':('Supertrend direction','-1 / 1'),'distance_supertrend_pct':('Distance from Supertrend','percent'),
        'aroon_up':('Aroon up','0–100'),'aroon_down':('Aroon down','0–100'),'aroon_oscillator':('Aroon oscillator','-100–100'),
        'psar_direction':('Parabolic SAR direction','-1 / 1'),'distance_psar_pct':('Distance from Parabolic SAR','percent'),
        'ichimoku_direction':('Price versus decision-time cloud','-1 / 0 / 1'),
        'structure_direction':('Confirmed swing structure','-1 / 0 / 1'),
        'higher_high':('Latest confirmed high is higher','0 / 1'),'higher_low':('Latest confirmed low is higher','0 / 1'),
        'lower_high':('Latest confirmed high is lower','0 / 1'),'lower_low':('Latest confirmed low is lower','0 / 1')}),
    'breakout': dict(title='Breakout Lab',purpose='Research preceding ranges, volume participation, confirmed retests and failures.',
        default_metric='breakout_up',default_threshold=.5,default_trigger='level',metrics={
        'breakout_up':('Close above preceding high','0 / 1'),'breakout_down':('Close below preceding low','0 / 1'),
        'distance_prior_high_pct':('Distance from preceding high','percent'),'distance_prior_low_pct':('Distance from preceding low','percent'),
        'donchian_width_pct':('Preceding Donchian range width','percent of midpoint'),'quote_rvol':('Quote-volume relative participation','multiple'),
        'breakout_volume_confirmed':('Upward break with quote RVOL','0 / 1'),'breakdown_volume_confirmed':('Downward break with quote RVOL','0 / 1'),
        'squeeze':('Bollinger envelope inside Keltner','0 / 1'),'squeeze_release':('Known squeeze released','0 / 1'),
        'breakout_retest_up':('Upward retest confirmed now','0 / 1'),'breakout_failure_up':('Upward break failed now','0 / 1'),
        'breakout_retest_down':('Downward retest confirmed now','0 / 1'),'breakout_failure_down':('Downward break failed now','0 / 1'),
        'bos_up':('Break above confirmed swing high','0 / 1'),'bos_down':('Break below confirmed swing low','0 / 1'),
        'choch_up':('Upward counter-BOS confirmation','0 / 1'),'choch_down':('Downward counter-BOS confirmation','0 / 1')}),
    'volatility': dict(title='Volatility Lab',purpose='Compare return and range estimators, contractions and expansions without confusing volatility with direction.',
        default_metric='volatility_percentile',default_threshold=80,default_trigger='cross',metrics={
        'research_atr':('Wilder ATR','price'),'research_natr':('Normalized ATR','percent'),
        'realized_volatility_pct':('Realized log-return volatility','annualized percent'),
        'parkinson_volatility_pct':('Parkinson range volatility','annualized percent'),
        'garman_klass_volatility_pct':('Garman–Klass OHLC volatility','annualized percent'),
        'downside_volatility_pct':('Zero-target downside volatility','annualized percent'),
        'volatility_percentile':('Volatility versus preceding reference','percentile, midranks'),
        'volatility_zscore':('Volatility versus preceding reference','standard deviations'),
        'volatility_expansion_pct':('Volatility versus preceding five readings','percent'),
        'bollinger_bandwidth_pct':('Bollinger bandwidth','percent of middle'),
        'squeeze':('Bollinger envelope inside Keltner','0 / 1')})}
MODULES['mean-reversion'] = dict(title='Mean Reversion Lab',purpose='Test deviations from trailing equilibrium with trend safeguards and explicit statistical limitations.',
    default_metric='mr_price_zscore',default_threshold=-2,default_trigger='cross',metrics={
        'mr_price_zscore':('Trailing price Z-score','sample standard deviations'),
        'mr_return_zscore':('Trailing log-return Z-score','sample standard deviations'),
        'mr_price_std':('Trailing price deviation','price'),
        'mr_distance_sma_pct':('Distance from statistical-window SMA','percent'),
        'mr_distance_vwap_pct':('Distance from complete UTC-session VWAP','percent'),
        'rsi':('Wilder RSI14','0–100'),
        'price_zscore':('Bollinger-window price Z-score','sample standard deviations'),
        'mr_ar1_phi':('Log-price AR(1) coefficient','coefficient'),
        'mr_half_life_bars':('AR(1) half-life, only 0 < phi < 1','bars'),
        'mr_hurst':('Log-price variogram Hurst estimate','unclipped exploratory slope'),
        'mr_adf_statistic':('Constant-only ADF statistic','test statistic'),
        'mr_adf_pvalue':('ADF unit-root null p-value','exploratory p-value'),
        'mr_stationarity_rejected':('ADF rejects unit-root null at configured alpha','0 / 1'),
        'mr_trend_guard':('ADX below configured safeguard limit','0 / 1')})
MODULES['volume'] = dict(title='Volume and Liquidity Lab',purpose='Research participation and price outcomes with mandatory candle-capacity screening; current books remain separate.',
    default_metric='volume_quote_rvol',default_threshold=2,default_trigger='cross',metrics={
        'volume_base':('Base activity','base units'),'volume_quote':('Quote activity','quote units'),
        'volume_base_rvol':('Base RVOL versus prior window','multiple'),
        'volume_quote_rvol':('Quote RVOL versus prior window','multiple'),
        'volume_tod_rvol':('Same UTC-slot quote RVOL','multiple'),
        'volume_obv':('Segment-seeded OBV','base units'),
        'volume_ad':('Accumulation/distribution line','base units'),
        'volume_cmf':('Chaikin Money Flow','-1 to 1'),
        'volume_mfi':('Money Flow Index','0 to 100'),
        'volume_acceleration_pct':('Quote volume versus previous candle','percent'),
        'volume_session_vwap':('Complete UTC-session VWAP','price'),
        'volume_anchored_vwap':('Exact quote/base anchored VWAP','price'),
        'volume_distance_anchor_pct':('Distance from anchored VWAP','percent'),
        'volume_profile_poc':('Approximate candle profile POC','price'),
        'volume_profile_concentration_pct':('Approximate POC base-volume share','percent'),
        'volume_distance_poc_pct':('Distance from approximate POC','percent'),
        'volume_order_participation_pct':('Intended order / candle quote volume','percent'),
        'volume_capacity_pass':('Mandatory candle-capacity gate','0 / 1')})
MODULES['regime'] = dict(title='Market Regime Engine',purpose='Study independent causal market states, persistence and transition history; evidence agreement is not a forecast probability.',
    default_metric='regime_direction',default_threshold=0,default_trigger='cross',metrics={
        'regime_direction':('Persistent direction','-1 bearish / 0 neutral / 1 bullish'),
        'regime_trend':('Persistent trend strength','0 range / 1 weak / 2 strong'),
        'regime_volatility':('Persistent volatility level','-1 low / 0 normal / 1 high'),
        'regime_volatility_motion':('Persistent volatility motion','-1 contracting / 0 stable / 1 expanding'),
        'regime_liquidity':('Persistent candle-liquidity condition','-1 insufficient / 0 deteriorating / 1 healthy'),
        'regime_evidence_agreement':('Known dimensions supporting held states','fraction, not profit probability'),
        'regime_evidence_coverage':('Available state dimensions','fraction')})
MODULES['structure'] = dict(title='Market Structure Lab',purpose='Research confirmed swings, frozen support/resistance zones and later break/retest events using actual confirmation times.',
    default_metric='bos_up',default_threshold=.5,default_trigger='level',metrics={
        'structure_direction':('Confirmed swing direction','-1 down / 0 mixed / 1 up'),
        'higher_high':('Confirmed higher high','0 / 1'),'higher_low':('Confirmed higher low','0 / 1'),
        'lower_high':('Confirmed lower high','0 / 1'),'lower_low':('Confirmed lower low','0 / 1'),
        'last_swing_high':('Last confirmed swing high','price'),'last_swing_low':('Last confirmed swing low','price'),
        'bos_up':('Close breaks confirmed swing high','0 / 1'),'bos_down':('Close breaks confirmed swing low','0 / 1'),
        'choch_up':('Upward BOS after prior downward BOS','0 / 1'),'choch_down':('Downward BOS after prior upward BOS','0 / 1'),
        'structure_transition':('Change in known confirmed swing direction','0 / 1'),
        'prior_high':('Prior-window range upper boundary','price'),'prior_low':('Prior-window range lower boundary','price'),
        'structure_support_lower':('Frozen support zone lower','price'),'structure_support_upper':('Frozen support zone upper','price'),
        'structure_resistance_lower':('Frozen resistance zone lower','price'),'structure_resistance_upper':('Frozen resistance zone upper','price'),
        'structure_zone_break_up':('Close breaks resistance zone upper edge','0 / 1'),
        'structure_zone_break_down':('Close breaks support zone lower edge','0 / 1'),
        'structure_zone_retest_up':('Later resistance-zone retest','0 / 1'),'structure_zone_retest_down':('Later support-zone retest','0 / 1'),
        'structure_zone_failure_up':('Later resistance break failure','0 / 1'),'structure_zone_failure_down':('Later support break failure','0 / 1')})
ALL_METRICS = set(get_args(MomentumMetric)) | {field for module in MODULES.values() for field in module['metrics']}


class HigherConfirmation(BaseModel):
    model_config = ConfigDict(extra='forbid',allow_inf_nan=False)
    timeframe: Interval = '4h'
    metric: str = 'trend_direction'
    operator: Literal['gt','gte','lt','lte'] = 'gt'
    threshold: float = 0

    @model_validator(mode='after')
    def supported(self):
        if self.metric not in ALL_METRICS:
            raise ValueError('Unknown higher-timeframe research metric')
        return self


class ResearchRequest(MomentumRequest):
    module: Literal['trend','breakout','volatility','mean-reversion','volume','regime','structure'] = 'trend'
    metric: str | None = None
    parameters: ResearchParameters = Field(default_factory=ResearchParameters)
    confirmation: HigherConfirmation | None = None
    mean_reversion_guard: bool = True

    @model_validator(mode='after')
    def research_contract(self):
        if self.metric is None:
            self.metric = MODULES[self.module]['default_metric']
        if 'threshold' not in self.model_fields_set:
            self.threshold = MODULES[self.module]['default_threshold']
        if 'trigger' not in self.model_fields_set:
            self.trigger = MODULES[self.module]['default_trigger']
        if self.module=='mean-reversion' and 'operator' not in self.model_fields_set:
            self.operator='lt'
        if self.metric not in MODULES[self.module]['metrics']:
            raise ValueError('Metric is not available in the requested research module')
        if self.confirmation and INTERVAL_MS[self.confirmation.timeframe]<=INTERVAL_MS[self.dataset.interval]:
            raise ValueError('Confirmation timeframe must be strictly higher than the decision timeframe')
        return self


def join_confirmation(primary, higher, confirmation):
    """Only completed as-of information; a missing whole higher interval is stale."""
    duration = INTERVAL_MS[confirmation.timeframe]
    cursor, mask = -1, []
    for row in primary:
        while cursor+1<len(higher) and higher[cursor+1]['end_time']<=row['end_time']:
            cursor += 1
        selected = higher[cursor] if cursor>=0 else None
        stale = selected is not None and row['end_time']-selected['end_time']>=duration
        value = selected.get(confirmation.metric) if selected is not None and not stale else None
        passed = compare(value,confirmation.operator,confirmation.threshold)
        row['higher_timeframe_evidence'] = dict(timeframe=confirmation.timeframe,metric=confirmation.metric,
            value=value,passed=passed,bar_end=selected['end_time'] if selected else None,
            unavailable_reason='missing completed higher bar' if selected is None else 'higher interval missing or stale' if stale else 'indicator warm-up' if value is None else None)
        mask.append(passed)
    return mask
