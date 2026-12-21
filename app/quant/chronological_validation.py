"""Chronological split contracts and causal dataset prefixes for sealed research."""
from copy import deepcopy

from pydantic import Field

from app.quant.backtest_api import BacktestRequest,execute_frozen
from app.quant.execution_model import validate_bar
from app.quant.market_data import Candle,INTERVAL_MS,bucket_start,follows,use_calendar
from app.quant.performance import performance_report
from app.quant.portfolio_ledger import LedgerError,digest
from app.quant.strategy_preview import required_fields
from app.quant.strategy_rules import StrictModel,StrategyDefinition

VALIDATION_ENGINE='sealed-chronological-validation/1'


class ChronologicalSplit(StrictModel):
    train_bars:int=Field(default=120,ge=30,le=900,strict=True)
    validation_bars:int=Field(default=40,ge=20,le=900,strict=True)
    holdout_bars:int=Field(default=40,ge=20,le=900,strict=True)
    embargo_bars:int=Field(default=0,ge=0,le=100,strict=True)

    def total(self):return self.train_bars+self.validation_bars+self.holdout_bars+2*self.embargo_bars


def split_manifest(definition,datasets,split):
    frame=definition.timeframe;duration=INTERVAL_MS[frame];times=None;use_calendar(definition.product)
    for symbol in definition.symbols:
        bars=[Candle.model_validate(b) for b in datasets[symbol][frame]['bars']]
        if len(bars)!=split.total():raise LedgerError('Complete primary panel must equal train + validation + holdout + two embargo gaps')
        for bar in bars:validate_bar(bar,frame)
        observed=[b.open_time for b in bars]
        if any(not follows(a+duration,b,duration) for a,b in zip(observed,observed[1:])):raise LedgerError('Validation primary panel must be contiguous')
        if times is not None and observed!=times:raise LedgerError('Validation symbols have different primary coverage')
        times=observed
    offset=0;partitions={}
    for name,count in [('train',split.train_bars),('validation',split.validation_bars),('holdout',split.holdout_bars)]:
        partitions[name]=dict(start=times[offset],end=times[offset+count-1]+duration,bars=count)
        offset+=count+(split.embargo_bars if name!='holdout' else 0)
    return dict(partitions=partitions,embargo_bars=split.embargo_bars,total_bars=len(times),timeframe=frame,
        start=times[0],end=times[-1]+duration,symbols=sorted(definition.symbols),product=definition.product,
        dataset_hashes={s:{f:d['dataset_hash'] for f,d in frames.items()} for s,frames in datasets.items()},
        protocol=['Chronological train, tuning validation, then sealed final holdout; no random shuffling.',
            'Every segment starts with fresh initial cash and no positions. First decision follows its first completed candle.',
            'Earlier candles may warm causal features. Only candles ending at or before the segment end enter feature preparation.',
            'Embargo gaps are not traded. Earlier gap observations may warm later causal features.',
            'Positions remain marked at each segment end; no trade outcome or position is carried across partitions.',
            'Application sealing does not prove historical/public data were never viewed externally. Prior exposure is recorded.',
            'Candidate evaluations and selection are recorded. Final holdout is exposed for one locked immutable candidate only.'])


def prefix_datasets(datasets,end):
    output={}
    for symbol,frames in datasets.items():
        output[symbol]={}
        for frame,source in frames.items():
            data=deepcopy(source);bars=[b for b in data['bars'] if b['end_time']<=end]
            data['bars']=bars;data['end']=end
            identity={key:data[key] for key in ('schema','venue','product','symbol','interval','start','end','bars') if key in data}
            data['dataset_hash']=digest(identity)
            duration=INTERVAL_MS[frame];start=bucket_start(data['start'],frame)
            expected=[t for t in range(start,end,duration) if t+duration<=end]
            known={b['open_time'] for b in bars};missing=[t for t in expected if t not in known]
            data['quality']=dict(expected_bars=len(expected),returned_bars=len(bars),missing_count=len(missing),missing_open_times=missing,
                provenance='Prefix coverage recomputed; original revisions/diagnostics retained privately with sealed source')
            data['status']='partial' if missing else 'ok' if bars else 'unavailable'
            data.pop('provider_error',None)
            output[symbol][frame]=data
    return output


def compatible_candidate(manifest,datasets,definition):
    if definition.product!=manifest['product'] or definition.timeframe!=manifest['timeframe'] or sorted(definition.symbols)!=manifest['symbols']:
        raise LedgerError('Candidate must preserve the sealed universe, product and primary timeframe')
    for symbol in definition.symbols:
        if set(required_fields(definition))-set(datasets[symbol]):raise LedgerError('Candidate requires a timeframe not collected at study registration')


def evaluate_window(study_id,private,manifest,candidate,bounds,partition,interpretation):
    definition=StrategyDefinition.model_validate(candidate['definition'])
    compatible_candidate(manifest,private['datasets'],definition)
    datasets=prefix_datasets(private['datasets'],bounds['end'])
    request=BacktestRequest.model_validate(private['execution'])
    request=request.model_copy(update={'dataset':request.dataset.model_copy(update={
        'start':bounds['start'],'end':bounds['end'],'limit':bounds['bars'],'refresh':False})})
    reference=dict(strategy_id=candidate['strategy_id'],version=candidate['version'],study_id=study_id,partition=partition)
    result=execute_frozen(definition,candidate['content_hash'],request,datasets,reference,(bounds['start'],bounds['end']))
    result.update(strategy_id=candidate['strategy_id'],version=candidate['version'],datasets=datasets,
        partition=partition,study_id=study_id,execution_window=bounds)
    report=performance_report(result)
    return dict(run=result,performance=report,interpretation=interpretation)


def evaluate_partition(study_id,private,manifest,candidate,partition):
    interpretation='Sealed final segment for the preselected candidate; prior/public exposure is not certified unseen.' if partition=='holdout' else \
        'Development/tuning evidence. Repeated use and all accepted attempts are recorded; this is not the final holdout.'
    return evaluate_window(study_id,private,manifest,candidate,manifest['partitions'][partition],partition,interpretation)
