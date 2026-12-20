"""Bounded read-only factor research and provider-free export replay."""
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import HTTPException

from app.quant.api import candles, quant_router
from app.quant.factor_model import FACTOR_DEFINITIONS, FACTOR_ENGINE
from app.quant.factor_research import FactorRequest, check_factor_work, factor_study
from app.quant.labs_api import RESEARCH_ENGINE_VERSION, _slots
from app.quant.market_data import Candle, INTERVAL_MS, utc_ms
from app.quant.portfolio_ledger import LedgerError, digest
from app.quant.strategy_rules import StrictModel

ENGINES=dict(factor=FACTOR_ENGINE,features=RESEARCH_ENGINE_VERSION)
METHODS=[
    'Fixed user-selected universe, not historical exchange membership. Every requested asset and benchmark remains in coverage; missing data never shrinks normalization or outcome denominators.',
    'Completed causal shared indicators; warm-up and gaps remain unavailable. Mandatory quote activity, intended-order participation, known NATR risk and declared-cost gates override every favorable score. Historical spread and derivatives positioning cannot be invented from candles.',
    'Percentile=(ascending average rank-1)/(N-1). RobustZ=(value-median)/(1.4826*MAD), with explicit clipping; constant panels are neutral and nonconstant zero-MAD panels unavailable. Configured higher/lower/target orientation precedes normalization.',
    'Scores are exact-weighted averages of normalized exposures, not profit probabilities. Zero-weight unavailable factors are not imputed; every positive-weight factor must be known for the full fixed universe.',
    'Forward labels enter at next contiguous open and exit at horizon close, using explicit per-side fees/slippage. No funding, leverage, short execution, account capital or historical book fills are modeled.',
    'IC is cross-sectional Pearson(exposure,net forward return); rankIC uses average ranks. At least three nonconstant assets are required. Time averages are descriptive, not independent-sample significance tests.',
    'Deciles require ten assets and preserve midrank ties, including empty buckets. High/low cohorts expand cutoff ties; high-minus-low is a difference of long-event labels, not an executed long/short portfolio.',
    'Turnover is half the L1 change of consecutive equal-weight high-cohort targets; gaps reset continuity. Ablation removes one weight without changing the base eligible sample or refitting remaining weights.',
    'Correlation redundancy uses mean absolute same-time correlations at the declared threshold. Regime breakdowns use benchmark direction known at decision time. Repeated model choices, overlapping outcomes, survivorship and assumed costs limit interpretation.',
    'Signal-decay comparisons use identical decision dates with every requested horizon complete. Full per-horizon descriptive summaries remain separate; no future label alters the original exposures or gates.',
]


class FactorReplayRequest(StrictModel):
    report: dict[str,Any]


@quant_router.get('/labs/factors/schema')
def factor_schema():
    return dict(engines=ENGINES,factors={k:dict(label=v[0],unit=v[1]) for k,v in FACTOR_DEFINITIONS.items()},
        request_schema=FactorRequest.model_json_schema(),maximum_work_units=300000,methods=METHODS)


def source_data(datasets,errors,request):
    if not isinstance(datasets,dict) or not isinstance(errors,dict):raise LedgerError('Frozen source datasets and errors must be mappings')
    expected=set(request.symbols+[request.benchmark])
    if set(datasets)|set(errors)!=expected or set(datasets)&set(errors):raise LedgerError('Frozen source coverage differs from the full requested universe')
    data={s:[] for s in expected}
    for symbol,source in datasets.items():
        if not isinstance(source,dict):raise LedgerError('Each frozen dataset must be a mapping')
        if not isinstance(source.get('bars'),list) or len(source['bars'])>1000:raise LedgerError('Frozen factor source exceeds1000bars')
        if any(source.get(k)!=v for k,v in dict(schema=1,venue='yahoo-nse' if request.dataset.product=='nse' else 'binance',product=request.dataset.product,symbol=symbol,
                interval=request.dataset.interval,start=request.dataset.start,end=request.dataset.end).items()):
            raise LedgerError('Frozen factor source product, interval or window differs')
        identity={k:source[k] for k in ('schema','venue','product','symbol','interval','start','end','bars')}
        if digest(identity)!=source.get('dataset_hash'):raise LedgerError('Frozen dataset fingerprint differs from its source candles')
        bars=[Candle.model_validate(bar) for bar in source['bars']]
        if any(bar.open_time<request.dataset.start or bar.end_time>request.dataset.end for bar in bars):raise LedgerError('Source candles exceed the accepted window')
        data[symbol]=bars
    return data


FUNDING_METHOD='Perpetual sources only: derivatives positioning is the last Binance funding rate settled at or before each decision close (at most 24 hours old), in percent per settlement; funding history is frozen into the report and replayed from it. Spot reports leave it unavailable.'


def report(datasets,errors,request,calculated_at,funding=None):
    data=source_data(datasets,errors,request)
    if funding is not None:
        if not isinstance(funding,dict) or set(funding.get('series',{}))-set(request.symbols):raise LedgerError('Frozen funding coverage differs from the universe')
    research=factor_study(data,request,funding['series'] if funding else None)
    identity=dict(engines=ENGINES,settings=request.model_dump(mode='json'),
        datasets={s:source['dataset_hash'] for s,source in sorted(datasets.items())},errors=errors)
    if funding is not None:identity['funding']=digest(funding)
    return dict(engines=ENGINES,status='partial' if errors or any(s.get('status')!='ok' for s in datasets.values()) or not research['eligible_decisions'] else 'ok',
        calculated_at=calculated_at,analysis_hash=digest(identity),result_hash=digest(research),
        source_snapshot_hash=digest(dict(datasets=datasets,errors=errors,**({'funding':funding} if funding is not None else {}))),
        settings=request.model_dump(mode='json'),datasets=datasets,errors=errors,research=research,methods=METHODS+[FUNDING_METHOD] if funding is not None else METHODS,
        **({'funding':funding} if funding is not None else {}))


@quant_router.post('/labs/factors')
def factor_lab(request:FactorRequest):
    from app.quant.market_data import use_calendar;use_calendar(request.dataset.product)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        start,end=request.dataset.bounds(utc_ms());duration=INTERVAL_MS[request.dataset.interval]
        bars=(end-start+duration-1)//duration
        if bars>1001:raise LedgerError('Factor window exceeds1000completed bars')
        check_factor_work(request,min(bars,1000))
        query=request.dataset.model_copy(update=dict(start=start,end=end,symbol=request.benchmark))
        def collect(symbol):
            try:return symbol,candles(query.model_copy(update=dict(symbol=symbol))),None
            except HTTPException as error:return symbol,None,dict(status=error.status_code,detail=error.detail)
        datasets={};errors={}
        with ThreadPoolExecutor(max_workers=3) as pool:
            for symbol,dataset,error in pool.map(collect,request.symbols+[request.benchmark]):
                if error is None:datasets[symbol]=dataset
                else:errors[symbol]=error
        effective=request.model_copy(update=dict(dataset=query.model_copy(update=dict(refresh=False))))
        funding=None
        if request.dataset.product=='perpetual':
            from app.quant.derivatives import FuturesData
            futures=FuturesData();funding=dict(series={},errors={})
            for symbol in request.symbols:
                try:funding['series'][symbol]=futures.funding(symbol,start-86400000,end)
                except Exception as error:funding['errors'][symbol]=getattr(error,'detail',None) or str(error) or type(error).__name__
        return report(datasets,errors,effective,utc_ms(),funding)
    except (ValueError,KeyError,TypeError) as error:
        raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.post('/labs/factors/replay')
def replay_factor_lab(request:FactorReplayRequest):
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        saved=request.report
        if saved.get('engines')!=ENGINES:raise HTTPException(409,'Factor engines changed; preserve this research and create a new report')
        settings=FactorRequest.model_validate(saved['settings'])
        if settings.dataset.start is None or settings.dataset.end is None or settings.dataset.refresh:
            raise LedgerError('Export replay requires fixed source bounds and refresh disabled')
        recalculated=report(saved['datasets'],saved['errors'],settings,saved['calculated_at'],saved.get('funding'))
        if any(recalculated[k]!=saved.get(k) for k in ('analysis_hash','result_hash','source_snapshot_hash','research','status','methods')):
            raise HTTPException(409,'Factor calculation differs from its exported evidence')
        return dict(status='verified',analysis_hash=saved['analysis_hash'],result_hash=saved['result_hash'],
            eligible_decisions=recalculated['research']['eligible_decisions'],
            scope='Export source consistency and descriptive calculations only; not provider authenticity or prospective validation',
            source='Frozen exported candles and declared model; no provider calls, orders or strategy executions')
    except (ValueError,KeyError,TypeError) as error:
        raise HTTPException(422,str(error)) from None
    finally:_slots.release()
