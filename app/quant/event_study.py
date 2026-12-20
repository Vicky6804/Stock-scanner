"""Retrospective event labels, with causal decisions and explicit next-open timing."""
from decimal import Decimal
import math
from statistics import mean, median, stdev
from typing import Literal, Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.quant.market_data import CandleQuery, INTERVAL_MS, adjacent
from app.quant.momentum import momentum_features

MomentumMetric = Literal['roc_1_pct','roc_3_pct','roc_5_pct','roc_10_pct','roc_20_pct','roc_50_pct',
    'rsi','macd','macd_histogram','stochastic_rsi','stochastic_rsi_k','stochastic_rsi_d','tsi_25_13',
    'momentum_acceleration_10_5_pp','positive_return_fraction_20','risk_adjusted_return_20',
    'volatility_adjusted_momentum_20','bearish_rsi_divergence','bullish_rsi_divergence','upside_exhaustion','downside_exhaustion',
    'momentum_direction','phase_emerging','phase_accelerating','phase_sustained','phase_decelerating','phase_exhaustion']


class MomentumRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    dataset: CandleQuery = Field(default_factory=CandleQuery)
    metric: MomentumMetric = 'roc_10_pct'
    operator: Literal['gt','gte','lt','lte'] = 'gt'
    threshold: float = 0
    trigger: Literal['cross','level'] = 'cross'
    horizons: list[Annotated[int, Field(strict=True, ge=1, le=500)]] = Field(default_factory=lambda: [1,5,10,20], min_length=1, max_length=8)
    event_spacing_bars: int = Field(default=20, ge=1, le=5000)
    fee_bps_per_side: Decimal = Field(default=Decimal('10'), ge=0, le=200)
    slippage_bps_per_side: Decimal = Field(default=Decimal('5'), ge=0, le=1000)

    @model_validator(mode='after')
    def valid(self):
        if not self.dataset.closed_only:
            raise ValueError('Event studies require completed candles')
        if any(isinstance(h,bool) or h < 1 or h > 500 for h in self.horizons):
            raise ValueError('Horizons must be integers between 1 and 500 bars')
        self.horizons = sorted(set(self.horizons))
        return self


def compare(value, operator, threshold):
    if value is None:
        return None
    return {'gt': value>threshold, 'gte':value>=threshold, 'lt':value<threshold, 'lte':value<=threshold}[operator]


def forward_label(candles, index, horizon, fee_bps, slippage_bps):
    """One unlevered base unit. No portfolio capital, funding or leverage model."""
    if index+1 >= len(candles):
        return None, 'end_of_sample'
    stop = min(len(candles),index+horizon+1)
    previous = candles[index]
    for candle in candles[index+1:stop]:
        if not adjacent(previous, candle):
            return None, 'data_gap'
        previous = candle
    if index+horizon >= len(candles):
        return None, 'end_of_sample'
    path = candles[index+1:index+horizon+1]
    entry, exit_ = path[0].open, path[-1].close
    fee, slip = Decimal(str(fee_bps))/10000, Decimal(str(slippage_bps))/10000
    entry_fill, exit_fill = entry*(1+slip), exit_*(1-slip)
    fees = (entry_fill+exit_fill)*fee
    spent, received = entry_fill*(1+fee), exit_fill*(1-fee)
    result = dict(entry_time=path[0].open_time, exit_time=path[-1].end_time,
        reference_entry=str(entry), reference_exit=str(exit_), entry_fill=str(entry_fill), exit_fill=str(exit_fill),
        fees_quote_per_base_unit=str(fees), net_price_pnl_quote_per_base_unit=str(received-spent),
        gross_return_pct=float(100*(exit_/entry-1)),
        cost_adjusted_return_pct=float(100*(received/spent-1)),
        mfe_pct=float(100*(max(c.high for c in path)/entry-1)),
        mae_pct=float(100*(min(c.low for c in path)/entry-1)))
    if any(isinstance(v,float) and not math.isfinite(v) for v in result.values()):
        raise ValueError('Forward label exceeds finite statistical precision')
    return result, None


def describe(labels):
    values = [r['cost_adjusted_return_pct'] for r in labels]
    return dict(count=len(labels), mean_cost_adjusted_return_pct=mean(values) if values else None,
        median_cost_adjusted_return_pct=median(values) if values else None,
        sample_std_return_pct=stdev(values) if len(values)>1 else None,
        mean_gross_return_pct=mean(r['gross_return_pct'] for r in labels) if labels else None,
        positive_outcome_fraction=sum(v>0 for v in values)/len(values) if values else None,
        mean_mfe_pct=mean(r['mfe_pct'] for r in labels) if labels else None,
        mean_mae_pct=mean(r['mae_pct'] for r in labels) if labels else None)


def study(candles, request, observations=None, decision_mask=None):
    observations = momentum_features(candles,request.dataset.interval) if observations is None else observations
    if len(observations)!=len(candles) or any(row['end_time']!=c.end_time for row,c in zip(observations,candles)):
        raise ValueError('Decision observations must align exactly with the source candles')
    if decision_mask is not None and (len(decision_mask)!=len(candles) or any(v is not None and not isinstance(v,bool) for v in decision_mask)):
        raise ValueError('Confirmation mask must contain an aligned boolean or unknown for each candle')
    decisions, baseline, last_event = [], [], None
    eligible = 0
    confirmation_unknown = confirmation_rejected = 0
    for i, row in enumerate(observations):
        value = row[request.metric]
        if value is None:
            continue
        if decision_mask is not None and decision_mask[i] is not True:
            confirmation_unknown += decision_mask[i] is None
            confirmation_rejected += decision_mask[i] is False
            continue
        eligible += 1
        baseline.append(i)
        matches = compare(value,request.operator,request.threshold)
        if request.trigger == 'cross':
            previous = observations[i-1][request.metric] if i and candles[i-1].end_time == candles[i].open_time else None
            matches = matches and compare(previous,request.operator,request.threshold) is False
        if matches and (last_event is None or row['end_time']-last_event >= request.event_spacing_bars*INTERVAL_MS[request.dataset.interval]):
            decisions.append(i)
            last_event = row['end_time']
    events = []
    summary = {}
    for h in request.horizons:
        selected, all_labels = [], []
        exclusions = dict(end_of_sample=0,data_gap=0)
        baseline_exclusions = dict(end_of_sample=0,data_gap=0)
        for i in decisions:
            label, reason = forward_label(candles,i,h,request.fee_bps_per_side,request.slippage_bps_per_side)
            if label is not None:
                selected.append(label)
            else:
                exclusions[reason] += 1
        for i in baseline:
            label, reason = forward_label(candles,i,h,request.fee_bps_per_side,request.slippage_bps_per_side)
            if label is not None:
                all_labels.append(label)
            else:
                baseline_exclusions[reason] += 1
        summary[str(h)] = dict(selected=describe(selected), unconditional_same_sample=describe(all_labels),
                                selected_exclusions=exclusions, baseline_exclusions=baseline_exclusions)
    for i in decisions:
        outcomes = {}
        for h in request.horizons:
            label, reason = forward_label(candles,i,h,request.fee_bps_per_side,request.slippage_bps_per_side)
            outcomes[str(h)] = dict(label=label, unavailable_reason=reason)
        events.append(dict(decision_time=candles[i].end_time, signal_bar_open=candles[i].open_time,
                           value=observations[i][request.metric], features=observations[i], outcomes=outcomes))
    return dict(status='ok' if candles else 'unavailable', settings=request.model_dump(mode='json'),
        eligible_signal_bars=eligible, event_count=len(events), observations=observations,
        confirmation_unknown_bars=confirmation_unknown,confirmation_rejected_bars=confirmation_rejected,
        events=events, horizon_summary=summary,
        methods=[
            'Signals use completed candles only; each gap resets indicator warm-up. Missing previous values cannot trigger a crossover.',
            'Earliest modeled entry is the next contiguous candle open. Horizon H exits at the close of the Hth bar beginning with the entry bar.',
            'Long, one-base-unit unlevered price event study. Buy fill=open*(1+slippage); sell fill=close*(1-slippage). Fees apply per side to fill notional. Return denominator includes entry fee.',
            'MFE/MAE are gross high/low excursions relative to the raw next-open entry reference, not stop/target fill simulations.',
            'All future outcomes are retrospective labels, never decision features. Censored and gap paths are excluded separately for every horizon.',
            'Unconditional comparison uses all decision bars with the selected metric available in the same sample. Overlapping labels are dependent.',
            'Descriptive averages and positive-outcome fractions are not independent-sample significance tests or probabilities of future profit.',
            'This is in-sample hypothesis exploration, not a portfolio backtest. Funding, leverage, margin, order precision, book liquidity and partial fills are not simulated.'])
