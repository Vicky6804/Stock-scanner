"""Exact-dataset rule replay for immutable versions; no fill or portfolio claims."""
import hashlib
import statsmodels

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router,candles
from app.quant.labs_api import _slots,RESEARCH_ENGINE_VERSION
from app.quant.market_data import Candle,CandleQuery,INTERVAL_MS,bucket_start,encoded,expected_bars,use_calendar,utc_ms
from app.quant.mean_reversion import add_mean_reversion
from app.quant.regime import add_regimes
from app.quant.research_features import research_features
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import (StrictModel,StrategyDefinition,Predicate,RuleGroup,RuleReference,
                                      RuleEvaluator,RULE_ENGINE)
from app.quant.volume import add_volume


class PreviewRequest(StrictModel):
    dataset:CandleQuery=Field(default_factory=CandleQuery)


def required_fields(definition):
    fields={definition.timeframe:set()}
    def visit(rule):
        if isinstance(rule,Predicate):
            fields.setdefault(rule.timeframe,set()).add(rule.field)
            if rule.rhs_field:fields[rule.timeframe].add(rule.rhs_field)
        elif isinstance(rule,RuleReference):visit(definition.blocks[rule.name])
        else:
            for child in rule.children:visit(child)
    for rule in [definition.entry,definition.regime_filter,definition.asset_selection,definition.confirmation,
                 definition.exit,definition.invalidation_exit]:
        if rule is not None:visit(rule)
    return fields


def strategy_observations(definition,datasets):
    """Shared causal feature preparation for rule replay and execution research."""
    use_calendar(definition.product)  # replays must see the same session breaks as the original collection
    observations={};p=definition.parameters
    for frame,fields in required_fields(definition).items():
        bars=[Candle.model_validate(c) for c in datasets[frame]['bars']]
        rows=research_features(bars,frame,p)
        if any(field.startswith('mr_') for field in fields):add_mean_reversion(bars,rows,p)
        if any(field.startswith(('volume_','regime_')) for field in fields):add_volume(bars,rows,frame,p)
        if any(field.startswith('regime_') for field in fields):add_regimes(bars,rows,p)
        for candle,row in zip(bars,rows):
            row.update({key:float(getattr(candle,key)) for key in ('open','high','low','close')})
        observations[frame]=rows
    return observations


@quant_router.post('/strategies/{strategy_id}/versions/{version}/preview')
def preview_version(strategy_id:str,version:int,request:PreviewRequest):
    stored=get_version(strategy_id,version)
    definition=StrategyDefinition.model_validate(stored['definition'])
    query=request.dataset
    if not query.closed_only or query.limit>1000:
        raise HTTPException(422,'Rule previews require closed candles and at most 1000 primary bars')
    if query.product!=definition.product or query.interval!=definition.timeframe or query.symbol not in definition.symbols:
        raise HTTPException(422,'Preview product, symbol and timeframe must match the saved strategy')
    if query.end is None:
        try:
            start,end=query.bounds(utc_ms())
            end=bucket_start(end,query.interval)
            if start>=end:raise ValueError('Rule preview window contains no completed primary interval')
            query=query.model_copy(update={'start':start,'end':end})
        except ValueError as error:raise HTTPException(422,str(error)) from None
    # Explicit frozen ends are checked against the provider clock by canonical
    # collection. A second local-clock check can wrongly reject an immediate
    # replay when the validated exchange clock is a few seconds ahead.
    if query.start is not None and query.end is not None and expected_bars(query.product,query.interval,query.start,query.end)>1001:
        raise HTTPException(422,'Rule preview exceeds 1000 primary bars')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        primary=candles(query)
        if len(primary['bars'])>1000:raise HTTPException(422,'Rule preview exceeds 1000 primary bars')
        effective=query.model_copy(update={'start':primary['start'],'end':primary['end'],'refresh':False})
        datasets={definition.timeframe:primary};observations={}
        p=definition.parameters
        warmup=max(250,p.volatility_window+p.percentile_lookback+5,p.mr_window+5,
                   p.volume_profile_window+5,p.lookback+p.retest_bars+5)
        for frame,fields in required_fields(definition).items():
            if frame!=definition.timeframe:
                start=bucket_start(max(0,primary['start']-warmup*INTERVAL_MS[frame]),frame)
                datasets[frame]=candles(CandleQuery(product=definition.product,symbol=query.symbol,interval=frame,
                    start=start,end=primary['end'],limit=5000,closed_only=True,refresh=query.refresh))
        observations=strategy_observations(definition,datasets)
        evaluator=RuleEvaluator(observations,definition.blocks)
        decisions=[evaluator.decision(definition,row['end_time']) for row in observations[definition.timeframe]]
        identity=dict(rule_engine=RULE_ENGINE,feature_engine=RESEARCH_ENGINE_VERSION,
            statistical_backend='statsmodels/'+statsmodels.__version__,strategy_hash=stored['content_hash'],
            dataset_hashes={frame:data['dataset_hash'] for frame,data in datasets.items()},settings=effective.model_dump(mode='json'))
        return dict(**identity,evaluation_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),
            strategy_id=strategy_id,version=version,calculated_at=utc_ms(),datasets=datasets,decisions=decisions,
            counts={key:sum(row['entry_passed'] is value for row in decisions) for key,value in [('passed',True),('rejected',False),('unknown',None)]},
            limitations=['Completed-candle rule replay only; entry and exit truth values are not trades or simultaneous-position decisions.',
                'Sizing, stops, cooldown, pyramiding, portfolio capital, exchange constraints and independent risk must be enforced by the execution simulator; this preview does not claim to enforce them.',
                'Historical spread/depth, funding, leverage and account execution remain outside this rule preview. No orders are submitted.'])
    except ValueError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()
