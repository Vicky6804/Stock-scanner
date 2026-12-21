"""Sealed chronological studies with auditable trials and one selected holdout."""
from contextlib import closing
from typing import Literal
import json

from fastapi import HTTPException
from pydantic import Field,model_validator

from app.quant.api import quant_router
from app.quant.backtest_api import BacktestRequest,collect_strategy_datasets,feature_identity
from app.quant.backtest_runner import BACKTEST_ENGINE
from app.quant.chronological_validation import (ChronologicalSplit,VALIDATION_ENGINE,split_manifest,compatible_candidate,evaluate_partition)
from app.quant.event_broker import BROKER_ENGINE
from app.quant.execution_model import EXECUTION_ENGINE
from app.quant.labs_api import _slots
from app.quant.market_data import encoded,expected_bars,utc_ms,bucket_start,INTERVAL_MS
from app.quant.performance import ANALYTICS_ENGINE
from app.quant.portfolio_ledger import digest,LedgerError,LEDGER_ENGINE
from app.quant.position_lifecycle import POSITION_ENGINE
from app.quant.risk_circuit import RISK_ENGINE
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import StrictModel,StrategyDefinition,RULE_ENGINE
from app.quant.validation_registry import (validation_db,stored_study,events,append_event,trial_states,public_study,read_public_study,known_outcome_overlap,research_is_running)


class StrategyReference(StrictModel):
    strategy_id:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')
    version:int=Field(ge=1,strict=True)


class CreateValidationStudy(StrictModel):
    study_id:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{7,79}$')
    name:str=Field(min_length=3,max_length=100)
    strategy:StrategyReference
    execution:BacktestRequest
    split:ChronologicalSplit=Field(default_factory=ChronologicalSplit)
    prior_data_exposure:Literal['unknown','previously_inspected','not_inspected_declared']='unknown'

    @model_validator(mode='after')
    def exact_length(self):
        if self.split.total()!=self.execution.dataset.limit:raise ValueError('Sample count must equal partition counts plus two embargo gaps')
        return self


class CandidateTrial(StrictModel):
    request_id:str=Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    strategy:StrategyReference
    partition:Literal['train','validation']

    @model_validator(mode='after')
    def reserved_identity(self):
        if self.request_id=='final_holdout':raise ValueError('final_holdout is reserved for the locked final evaluation')
        return self


class LockSelection(StrictModel):
    strategy:StrategyReference
    rationale:str=Field(min_length=10,max_length=2000)


def engines():
    return dict(validation=VALIDATION_ENGINE,backtest=BACKTEST_ENGINE,broker=BROKER_ENGINE,execution=EXECUTION_ENGINE,
        ledger=LEDGER_ENGINE,position=POSITION_ENGINE,risk=RISK_ENGINE,rules=RULE_ENGINE,analytics=ANALYTICS_ENGINE,**feature_identity())


def check_engines(stored):
    if stored['manifest']['engines']!=engines():raise HTTPException(409,'Research engines changed since registration; preserve this study and register a new one')


def candidate_identity(candidate):return {k:candidate[k] for k in ('strategy_id','version','content_hash')}


@quant_router.post('/validation/studies')
def create_validation_study(request:CreateValidationStudy):
    request_hash=digest(request.model_dump(mode='json'))
    with closing(validation_db()) as db:
        exists=db.execute('SELECT request_hash FROM quant_validation_studies WHERE study_id=?',(request.study_id,)).fetchone()
        if exists:
            if exists[0]!=request_hash:raise HTTPException(409,'Study ID already has different registered settings')
            return public_study(stored_study(db,request.study_id),events(db,request.study_id))
    candidate=get_version(request.strategy.strategy_id,request.strategy.version)
    definition=StrategyDefinition.model_validate(candidate['definition']);execution=request.execution;query=execution.dataset
    if definition.product not in ('spot','nse') or definition.direction!='long':raise HTTPException(422,'Chronological execution currently supports unlevered spot or NSE cash long')
    if set(execution.instruments)!=set(definition.symbols):raise HTTPException(422,'Declare assumptions for every saved-universe symbol')
    if query.product!=definition.product or query.interval!=definition.timeframe or query.symbol not in definition.symbols:
        raise HTTPException(422,'Dataset must match the registered strategy universe/product/timeframe')
    if query.end is None:
        start,end=query.bounds(utc_ms());end=bucket_start(end,query.interval);query=query.model_copy(update={'start':start,'end':end})
    if query.start is not None and expected_bars(query.product,query.interval,query.start,query.end)>1001:
        raise HTTPException(422,'Validation exceeds 1000 primary candles')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        datasets,frozen=collect_strategy_datasets(definition,query)
        manifest=split_manifest(definition,datasets,request.split)
        manifest.update(name=request.name,engine=VALIDATION_ENGINE,engines=engines(),registered_strategy=candidate_identity(candidate),
            prior_data_exposure=request.prior_data_exposure,
            holdout_claim='Application-sealed historical segment; prior/external observation is not certified absent',
            execution_assumptions=execution.model_dump(mode='json',exclude={'dataset'}),
            data_sources={s:{f:{key:d.get(key) for key in ('source','product','start','end','fetched_at')} for f,d in frames.items()} for s,frames in datasets.items()})
        execution_json=execution.model_dump(mode='json');execution_json['dataset'].update(start=frozen[0],end=frozen[1],refresh=False)
        private=dict(datasets=datasets,execution=execution_json)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT request_hash FROM quant_validation_studies WHERE study_id=?',(request.study_id,)).fetchone()
            if existing:
                db.rollback()
                if existing[0]!=request_hash:raise HTTPException(409,'Study ID concurrently registered with different settings')
            else:
                manifest['prior_application_outcomes']=known_outcome_overlap(db,manifest)
                db.execute('INSERT INTO quant_validation_studies VALUES(?,?,?,?,?)',
                    (request.study_id,utc_ms(),request_hash,encoded(manifest),encoded(private)));db.commit()
        return read_public_study(request.study_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.get('/validation/studies')
def list_validation_studies():
    with closing(validation_db()) as db:
        rows=db.execute('SELECT study_id,created,manifest FROM quant_validation_studies ORDER BY created DESC LIMIT 50').fetchall()
    return dict(studies=[dict(study_id=r[0],created=r[1],manifest=json.loads(r[2])) for r in rows])


@quant_router.get('/validation/studies/{study_id}')
def get_validation_study(study_id:str):return read_public_study(study_id)


@quant_router.get('/validation/studies/{study_id}/trials/{request_id}')
def get_validation_trial(study_id:str,request_id:str):
    with closing(validation_db()) as db:
        stored_study(db,study_id)
        state=next((t for t in trial_states(events(db,study_id)) if t['request_id']==request_id),None)
        if state is None:raise HTTPException(404,'Validation trial not found')
        result=db.execute('SELECT result FROM quant_validation_results WHERE study_id=? AND request_id=?',(study_id,request_id)).fetchone()
    if result:state['result']=json.loads(result[0])
    return state


def finish_trial(study_id,request_id,result,error,holdout=False):
    payload=dict(request_id=request_id,status='failed' if error else 'completed')
    if error:payload['error']=error
    else:
        report=result['performance'];payload.update(summary=report['summary'],trades=report['trades'],run_hash=report['run_hash'])
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE')
        if result is not None:db.execute('INSERT INTO quant_validation_results VALUES(?,?,?)',(study_id,request_id,encoded(result)))
        append_event(db,study_id,'finished_'+request_id,'holdout_finished' if holdout else 'trial_finished',payload);db.commit()


def compute_accepted_trial(stored,candidate,partition,request_id,holdout=False):
    try:result=evaluate_partition(stored['study_id'],stored['private'],stored['manifest'],candidate,partition)
    except Exception as error:
        finish_trial(stored['study_id'],request_id,None,str(error) or type(error).__name__,holdout)
    else:finish_trial(stored['study_id'],request_id,result,None,holdout)
    return get_validation_trial(stored['study_id'],request_id)


@quant_router.post('/validation/studies/{study_id}/trials')
def evaluate_validation_candidate(study_id:str,request:CandidateTrial):
    candidate=get_version(request.strategy.strategy_id,request.strategy.version)
    wanted=dict(request_id=request.request_id,candidate=candidate_identity(candidate),partition=request.partition)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id);states=trial_states(history)
            existing=next((s for s in states if s['request_id']==request.request_id),None)
            if existing:
                db.rollback()
                if any(existing[k]!=v for k,v in wanted.items()):raise HTTPException(409,'Trial request ID conflicts with its accepted contents')
                return get_validation_trial(study_id,request.request_id)
            check_engines(stored)
            if request.request_id.startswith(('wf_','opt_','str_')):raise HTTPException(422,'wf_/opt_/str_ request IDs are reserved for registered research subtrials')
            if any(e['kind']=='selection_locked' for e in history):raise HTTPException(409,'Candidate selection is locked; further tuning trials are prohibited')
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running; inspect its state before selecting or starting another')
            if len(states)>=100:raise HTTPException(422,'Study accepted-trial budget is exhausted; all attempts remain recorded')
            compatible_candidate(stored['manifest'],stored['private']['datasets'],StrategyDefinition.model_validate(candidate['definition']))
            append_event(db,study_id,'started_'+request.request_id,'trial_started',wanted);db.commit()
        return compute_accepted_trial(stored,candidate,request.partition,request.request_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.post('/validation/studies/{study_id}/selection')
def lock_validation_selection(study_id:str,request:LockSelection):
    candidate=get_version(request.strategy.strategy_id,request.strategy.version)
    wanted=dict(candidate=candidate_identity(candidate),rationale=request.rationale)
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id);states=trial_states(history)
        selected=next((e['payload'] for e in history if e['kind']=='selection_locked'),None)
        if selected:
            db.rollback()
            if selected!=wanted:raise HTTPException(409,'Selection is immutable; it cannot be changed after locking')
            return read_public_study(study_id)
        check_engines(stored)
        if research_is_running(history):raise HTTPException(409,'Cannot lock selection while accepted research is running')
        completed={s['partition'] for s in states if s['candidate']==wanted['candidate'] and s['status']=='completed'}
        if not {'train','validation'}<=completed:raise HTTPException(422,'Selected immutable candidate needs successful train and validation trials in this study')
        append_event(db,study_id,'selection','selection_locked',wanted);db.commit()
    return read_public_study(study_id)


@quant_router.post('/validation/studies/{study_id}/holdout')
def reveal_validation_holdout(study_id:str):
    selection=read_public_study(study_id)['selection']
    if not selection:raise HTTPException(409,'Lock one immutable candidate before revealing the final holdout')
    reference=selection['candidate'];candidate=get_version(reference['strategy_id'],reference['version'])
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id);states=trial_states(history)
            selected=next((e['payload'] for e in history if e['kind']=='selection_locked'),None)
            if not selected:raise HTTPException(409,'Lock one immutable candidate before revealing the final holdout')
            existing=next((s for s in states if s['partition']=='holdout'),None)
            if existing:
                db.rollback();return get_validation_trial(study_id,existing['request_id'])
            check_engines(stored)
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running')
            ref=selected['candidate']
            if candidate['content_hash']!=ref['content_hash']:raise HTTPException(409,'Locked strategy identity no longer matches')
            request_id='final_holdout'
            exposure=known_outcome_overlap(db,stored['manifest'])
            append_event(db,study_id,'started_'+request_id,'holdout_started',dict(request_id=request_id,partition='holdout',candidate=ref,
                outcome_exposure_at_reveal=exposure));db.commit()
        return compute_accepted_trial(stored,candidate,'holdout',request_id,True)
    finally:_slots.release()
