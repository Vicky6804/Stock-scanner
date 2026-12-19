"""Immutable conditional scenario experiments on completed training trials."""
from contextlib import closing
import json

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router
from app.quant.labs_api import _slots
from app.quant.portfolio_ledger import LedgerError,digest
from app.quant.performance import number
from app.quant.scenario_analysis import SCENARIO_ENGINE,ScenarioPlan,scenario_source,analyze_scenarios
from app.quant.strategy_rules import StrictModel
from app.quant.validation_api import check_engines
from app.quant.validation_registry import (validation_db,stored_study,events,append_event,trial_states,scenario_jobs,research_is_running)


class ScenarioRequest(StrictModel):
    request_id:str=Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    source_trial_id:str=Field(min_length=1,max_length=80)
    plan:ScenarioPlan=Field(default_factory=ScenarioPlan)


def training_source(db,stored,history,source_id):
    state=next((t for t in trial_states(history) if t['request_id']==source_id),None)
    if state is None:raise HTTPException(404,'Scenario source trial not found')
    # Authorize metadata before reading any result, especially final/tuning data.
    if state['partition'] not in ('train','optimizer_train','walkforward_train'):
        raise HTTPException(422,'Scenario fitting requires an earlier training trial; tuning, later test and final outcomes are prohibited')
    if state['status']!='completed':raise HTTPException(409,'A completed training source is required')
    row=db.execute('SELECT result FROM quant_validation_results WHERE study_id=? AND request_id=?',(stored['study_id'],source_id)).fetchone()
    if row is None:raise HTTPException(409,'Completed source has no immutable result')
    record=json.loads(row[0]);execution=record['run'];bounds=execution['execution_window'];train=stored['manifest']['partitions']['train']
    if not train['start']<=bounds['start']<bounds['end']<=train['end']:
        raise HTTPException(422,'Source execution must stay within registered training bounds')
    if execution['run_hash']!=state['run_hash']:raise HTTPException(409,'Source run identity differs from its accepted result')
    interval=execution['settings']['definition']['timeframe']
    points=[dict(time=bounds['start'],equity=execution['portfolio']['initial_cash']),*execution['equity_curve']]
    canonical,_,source=scenario_source(points,interval)
    if source['end']!=bounds['end'] or source['sample_returns']!=bounds['bars']:
        raise HTTPException(409,'Scenario equity coverage differs from the accepted native execution window')
    audited,_,_=scenario_source(record['performance']['equity_curve'],interval)
    if canonical!=audited or number(source['observed_net_return_pct'])!=number(record['performance']['summary']['total_return_pct']):
        raise HTTPException(409,'Scenario equity differs from the independently audited performance baseline or return')
    return dict(source_trial_id=source_id,source_role=state['partition'],source_candidate=state['candidate'],
        source_run_hash=state['run_hash'],source_execution_window=bounds,source_equity=canonical,interval=interval,
        source_series=source,source_engines=stored['manifest']['engines'],
        source_dataset_hashes={s:{f:d['dataset_hash'] for f,d in frames.items()} for s,frames in execution['datasets'].items()})


@quant_router.get('/validation/studies/{study_id}/scenarios/{request_id}')
def get_scenario_job(study_id:str,request_id:str):
    with closing(validation_db()) as db:
        stored_study(db,study_id);job=next((j for j in scenario_jobs(events(db,study_id)) if j['request_id']==request_id),None)
    if job is None:raise HTTPException(404,'Scenario experiment not found')
    return job


@quant_router.post('/validation/studies/{study_id}/scenarios')
def create_scenario_job(study_id:str,request:ScenarioRequest):
    request_hash=digest(request.model_dump(mode='json'))
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id)
            previous=next((j for j in scenario_jobs(history) if j['request_id']==request.request_id),None)
            if previous:
                db.rollback()
                if previous['request_hash']!=request_hash:raise HTTPException(409,'Scenario request ID conflicts with its accepted policy')
                return previous
            check_engines(stored)
            if any(e['kind']=='selection_locked' for e in history):raise HTTPException(409,'Final candidate selection is locked; new fitted research is prohibited')
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running')
            if len(scenario_jobs(history))>=10:raise HTTPException(422,'Study scenario experiment budget is exhausted')
            source=training_source(db,stored,history,request.source_trial_id)
            horizon=request.plan.horizon_bars or source['source_series']['sample_returns']
            if request.plan.paths*horizon*len(request.plan.methods)>2000000:
                raise HTTPException(422,'Scenario work exceeds two million path-bars')
            wanted=dict(study_id=study_id,request_id=request.request_id,request_hash=request_hash,engine=SCENARIO_ENGINE,
                plan=request.plan.model_dump(mode='json'),scope='Conditional scenarios fitted only to this immutable earlier training trial; no tuning/final fitting',**source)
            append_event(db,study_id,'scenario_started_'+request.request_id,'scenario_started',wanted);db.commit()
        try:result=analyze_scenarios(source['source_equity'],source['interval'],request.plan)
        except Exception as error:terminal=dict(request_id=request.request_id,status='failed',error=str(error) or type(error).__name__)
        else:terminal=dict(request_id=request.request_id,status='completed',result=result)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');append_event(db,study_id,'scenario_finished_'+request.request_id,'scenario_finished',terminal);db.commit()
        return get_scenario_job(study_id,request.request_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.post('/validation/studies/{study_id}/scenarios/{request_id}/replay')
def replay_scenario_job(study_id:str,request_id:str):
    job=get_scenario_job(study_id,request_id)
    if job['status']!='completed':raise HTTPException(409,'A completed scenario experiment is required')
    if job['engine']!=SCENARIO_ENGINE:raise HTTPException(409,'Scenario engine changed; preserve this evidence and create a new experiment')
    request=ScenarioRequest(request_id=request_id,source_trial_id=job['source_trial_id'],plan=job['plan'])
    if digest(request.model_dump(mode='json'))!=job['request_hash']:raise HTTPException(409,'Scenario policy differs from accepted identity')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            stored=stored_study(db,study_id);source=training_source(db,stored,events(db,study_id),job['source_trial_id'])
        if any(job.get(k)!=v for k,v in source.items()):raise HTTPException(409,'Scenario source differs from immutable training evidence')
        replay=analyze_scenarios(source['source_equity'],source['interval'],request.plan)
        if replay!=job['result']:raise HTTPException(409,'Scenario replay differs from the accepted result')
        return dict(status='verified',request_id=request_id,methods_recomputed=len(replay['methods']),
            scope='Scenario calculation only; source strategy execution was not recomputed',
            source='Stored immutable training equity and accepted seeds/policy; no provider calls or new strategy versions',
            interpretation='Reproducibility does not certify model calibration, future profit probabilities or an independent trading edge')
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()
