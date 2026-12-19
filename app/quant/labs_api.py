"""Dataset-backed research labs; statistical labels never create orders."""
import hashlib
from threading import BoundedSemaphore
import statsmodels

from fastapi import HTTPException

from app.quant.api import candles, quant_router
from app.quant.event_study import MomentumRequest, study
from app.quant.market_data import Candle, CandleQuery, INTERVAL_MS, bucket_start, encoded, utc_ms
from app.quant.research_contract import ResearchRequest, MODULES, ALL_METRICS, join_confirmation
from app.quant.research_features import ResearchParameters, research_features
from app.quant.mean_reversion import add_mean_reversion
from app.quant.volume import add_volume
from app.quant.regime import add_regimes

ENGINE_VERSION = 'momentum-event-study/1'
RESEARCH_ENGINE_VERSION = 'causal-research-study/6'
_slots = BoundedSemaphore(2)


@quant_router.post('/labs/momentum')
def momentum_lab(request: MomentumRequest):
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, 'Two research studies are already running; retry after completion')
    try:
        dataset = candles(request.dataset)
        bars = [Candle.model_validate(bar) for bar in dataset['bars']]
        effective = request.model_copy(update={'dataset': request.dataset.model_copy(update={
            'start':dataset['start'],'end':dataset['end'],'refresh':False})})
        try:
            research = study(bars,effective)
        except ValueError as error:
            raise HTTPException(422,str(error)) from None
        identity = dict(engine=ENGINE_VERSION,dataset_hash=dataset['dataset_hash'],settings=research['settings'])
        return dict(engine=ENGINE_VERSION,calculated_at=utc_ms(),
            analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            dataset=dataset,research=research,requested_settings=request.model_dump(mode='json'),
            limitations=[
                'A single-symbol event study does not establish cross-sectional momentum or historical universe performance.',
                'Costs are explicit research assumptions, not this account fee tier or guaranteed fills.',
                'Perpetual price labels exclude funding, leverage, margin and liquidation and are not total futures returns.'
                if request.dataset.product=='perpetual' else 'Spot labels model unlevered long price exposure without account or order-book execution.'])
    finally:
        _slots.release()


@quant_router.get('/labs/contract')
def research_contract():
    return dict(engine=RESEARCH_ENGINE_VERSION,modules={name:dict(value,
        metrics={key:dict(label=label,unit=unit) for key,(label,unit) in value['metrics'].items()})
        for name,value in MODULES.items()},parameters=ResearchParameters.model_json_schema(),
        confirmation_metrics=sorted(ALL_METRICS),interval_ms=INTERVAL_MS,maximum_bars=5000,maximum_horizons=8,
        methods=[
            'Structure zones freeze pivot price ± configured ATR multiple at actual pivot confirmation; zero lower bound clips at zero. Unavailable ATR leaves a new zone unavailable. Zone breaks cross the outer edge; only subsequent candles can retest or fail the frozen break zone. A retest touches the edge and closes outside; failure closes through the opposite edge. Tracking expires after the configured retest bars. All events retain pivot, zone confirmation, break and actual event timestamps.',
            'Regimes are independent direction/trend/volatility-level/volatility-motion/liquidity state machines. Configurable entry/exit hysteresis and consecutive completed-bar persistence govern transitions at confirmation time, never retroactively. Missing evidence invalidates that dimension; gaps reset all state. Insufficient candle capacity applies immediately. Evidence agreement is supporting known dimensions divided by all five dimensions, not calibrated probability. This is single-symbol context, not market-wide breadth or historical book liquidity.',
            'Volume uses base-volume OBV (zero segment seed), HLC/3 MFI, close-location accumulation/distribution and CMF; flat high/low contributes zero money-flow volume. RVOL references only preceding candles. Same UTC-slot RVOL requires configured prior days and remains unavailable at daily/higher intervals or insufficient history.',
            'Anchored VWAP is actual cumulative quote/base from the exact anchor candle; missing anchors and subsequent gaps invalidate it. Profile is a candle approximation: whole base volume assigned at HLC/3 to equal-width trailing high/low bins, lower bin wins POC ties. It is not trade-level volume at price.',
            'Volume studies require decision-candle minimum quote activity and intended-order participation limits in both cohorts. These are capacity screens, not executable fills. Historical spread, book depth and market impact remain unavailable; current liquidity snapshots must not be joined retrospectively.',
            'Mean Reversion uses trailing price/sample deviation and log-return Z-scores. Log-price AR(1) has an intercept; half-life is -log(2)/log(phi), available only for 0<phi<1. ADF is constant-only with explicit fixed lags and MacKinnon p-values; rejection does not prove tradability. Hurst is an unclipped log-lag/log-difference-deviation slope for lags 2..20, limited to window/4. Short-window and repeated tests are exploratory, without multiple-testing correction.',
            'Mean Reversion studies default to an ADX14 <= configured maximum context gate. Unknown ADX cannot pass. The gate applies to both cohorts and can be explicitly disabled. Oversold prices need not recover; VWAP distance is unavailable for truncated UTC sessions.',
            'All measurements use contiguous completed candles; gaps reset warm-up and state.',
            'HMA uses integer-truncated half/square-root periods. Aroon n spans n elapsed intervals using n+1 bars; most recent tied extreme wins.',
            'Trend slope is normalized by its trailing window mean. Regression R² is fit, not a probability of profit.',
            'PSAR starts from the first two completed bars, close-based direction and high/low extremes. Recursion uses preceding AF/EP and two-bar clamps. Touch reversals reset AF and enclose the current outside-bar range.',
            'Supertrend uses median price ± configured multiple of SMA-seeded Wilder ATR. Tightening or a preceding-close band crossing updates final bands; close crossing the active band changes direction. The seed compares close with median; zero ATR is unavailable.',
            'Ichimoku uses 9/26/52-bar high-low midpoints. Decision-time clouds use spans calculated 26 bars earlier. Current projections carry a target timestamp, never a realized future price; Chikou comparison uses the current close and close 26 bars ago.',
            'Realized volatility uses sample log-return deviation. Parkinson variance uses mean(log(H/L)^2)/(4 log 2); Garman–Klass uses mean(0.5 log(H/L)^2−(2 log 2−1)log(C/O)^2). Downside variance averages squared negative log returns over all window bars. Volatility annualization is sqrt(365 continuous days/native interval), in percent.',
            'Volatility percentiles/Z-scores compare only strictly preceding reference values. Instant low/high labels do not implement persistent regime hysteresis.',
            'Donchian levels exclude the decision candle; retests and failures carry the original frozen level and actual later confirmation time.',
            'Bollinger bands use the configured price-window mean and sample deviation; Keltner uses its EMA and research ATR. Quote RVOL uses preceding lookback volumes. Donchian width is percent of the prior-bound midpoint.',
            'Strict swing pivots retain pivot and confirmation times. BOS uses confirmed levels; CHoCH requires an earlier opposite BOS direction.'])


@quant_router.post('/labs/research')
def research_lab(request: ResearchRequest):
    if not _slots.acquire(blocking=False):
        raise HTTPException(429,'Two research studies are already running; retry after completion')
    try:
        dataset = candles(request.dataset)
        bars = [Candle.model_validate(bar) for bar in dataset['bars']]
        effective = request.model_copy(update={'dataset':request.dataset.model_copy(update={
            'start':dataset['start'],'end':dataset['end'],'refresh':False})})
        confirmation_dataset = None
        try:
            observations = research_features(bars,request.dataset.interval,request.parameters)
            volume_profile = None
            if request.module in ('volume','regime'):
                volume_profile = add_volume(bars,observations,request.dataset.interval,request.parameters)
            regime_transitions = add_regimes(bars,observations,request.parameters) if request.module=='regime' else None
            if request.module=='mean-reversion':
                add_mean_reversion(bars,observations,request.parameters)
            mask = None
            if request.confirmation:
                p = request.parameters
                warmup = max(250,p.volume_profile_window+5,p.volume_window+5,p.mr_window+5,p.volatility_window+p.percentile_lookback+5,
                             p.trend_period+30,p.lookback+p.retest_bars+5)
                frame = request.confirmation.timeframe
                start = bucket_start(max(0,dataset['start']-warmup*INTERVAL_MS[frame]),frame)
                confirmation_dataset = candles(CandleQuery(product=request.dataset.product,symbol=request.dataset.symbol,
                    interval=frame,start=start,end=dataset['end'],limit=5000,closed_only=True,refresh=request.dataset.refresh))
                higher_bars = [Candle.model_validate(bar) for bar in confirmation_dataset['bars']]
                higher = research_features(higher_bars,frame,p)
                if request.confirmation.metric.startswith('mr_'):
                    add_mean_reversion(higher_bars,higher,p)
                if request.confirmation.metric.startswith(('volume_','regime_')):
                    add_volume(higher_bars,higher,frame,p)
                if request.confirmation.metric.startswith('regime_'):
                    add_regimes(higher_bars,higher,p)
                mask = join_confirmation(observations,higher,request.confirmation)
            guard_counts = dict(enabled=request.module=='mean-reversion' and request.mean_reversion_guard,
                                rejected=0,unknown=0)
            if guard_counts['enabled']:
                combined=[]
                for i,row in enumerate(observations):
                    guard = row['mr_trend_guard']
                    guard_counts['unknown'] += int(guard is None)
                    guard_counts['rejected'] += int(guard==0)
                    context = mask[i] if mask is not None else True
                    combined.append(False if guard==0 or context is False else None if guard is None or context is None else True)
                mask=combined
            volume_counts=dict(enabled=request.module=='volume',rejected=0)
            if volume_counts['enabled']:
                combined=[]
                for i,row in enumerate(observations):
                    capacity=row['volume_capacity_pass']==1
                    volume_counts['rejected']+=int(not capacity)
                    context=mask[i] if mask is not None else True
                    combined.append(False if not capacity or context is False else context)
                mask=combined
            research = study(bars,effective,observations,mask)
            research['mean_reversion_guard']=guard_counts
            research['volume_capacity_gate']=volume_counts
            research['volume_profile']=volume_profile
            research['regime_transitions']=regime_transitions
        except ValueError as error:
            raise HTTPException(422,str(error)) from None
        if request.confirmation:
            research['methods'].append('Both cohorts are restricted to the same available, passing completed higher-timeframe context. Unknown/stale confirmations cannot pass. Evidence is recorded for every primary decision.')
        research['indicator_methods'] = research_contract()['methods']
        statistical_backend = 'statsmodels/'+statsmodels.__version__
        identity = dict(engine=RESEARCH_ENGINE_VERSION,statistical_backend=statistical_backend,module=request.module,dataset_hash=dataset['dataset_hash'],
            confirmation_dataset_hash=confirmation_dataset['dataset_hash'] if confirmation_dataset else None,
            settings=research['settings'])
        return dict(engine=RESEARCH_ENGINE_VERSION,statistical_backend=statistical_backend,calculated_at=utc_ms(),
            analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            dataset=dataset,confirmation_dataset=confirmation_dataset,research=research,
            requested_settings=request.model_dump(mode='json'),limitations=[
                'Single-symbol descriptive event study, not a complete strategy/portfolio backtest or statistical validation.',
                'Bearish conditions still describe subsequent long-price outcomes; this model does not claim executed short positions.',
                'Fees/slippage are explicit assumptions; funding, leverage, margin, order-book fills and account restrictions are not modeled.'])
    finally:
        _slots.release()
