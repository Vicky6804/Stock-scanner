"""Audited candidate-cohort walk-forward jobs inside registered training data."""
from contextlib import closing

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router
from app.quant.chronological_validation import compatible_candidate,evaluate_window
from app.quant.labs_api import _slots
from app.quant.portfolio_ledger import LedgerError,digest
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import StrictModel,StrategyDefinition
from app.quant.validation_api import StrategyReference,check_engines,engines,candidate_identity,finish_trial,get_validation_trial
from app.quant.validation_registry import (validation_db,stored_study,events,append_event,trial_states,
    walk_forward_jobs,parameter_walk_forward_jobs,research_is_running)
from app.quant.walk_forward import WALK_FORWARD_ENGINE,WalkForwardPlan,walk_forward_windows,choose_training_candidate


class WalkForwardRequest(StrictModel):
    request_id:str=Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    candidates:list[StrategyReference]=Field(min_length=1,max_length=10)
    plan:WalkForwardPlan=Field(default_factory=WalkForwardPlan)


@quant_router.get('/validation/studies/{study_id}/walk-forward/{request_id}')
def get_walk_forward(study_id:str,request_id:str):
    with closing(validation_db()) as db:
        stored_study(db,study_id)
        job=next((j for j in walk_forward_jobs(events(db,study_id)) if j['request_id']==request_id),None)
    if job is None:raise HTTPException(404,'Walk-forward job not found')
    return job


def subtrial_id(job_id,fold,phase,candidate):
    return 'wf_'+digest(dict(job=job_id,fold=fold,phase=phase,candidate=candidate_identity(candidate)))[:40]


def run_subtrial(stored,job_id,fold,phase,candidate,bounds,owner_kind='cohort'):
    request_id=subtrial_id(job_id,fold,phase,candidate);study_id=stored['study_id']
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE');history=events(db,study_id)
        if any(e['event_key']=='started_'+request_id for e in history):raise LedgerError('Walk-forward subtrial already accepted; interrupted work requires reconciliation')
        owners=walk_forward_jobs(history) if owner_kind=='cohort' else parameter_walk_forward_jobs(history)
        job=next((j for j in owners if j['request_id']==job_id),None)
        if not job or job['status']!='running':raise LedgerError('No active owner for this walk-forward job')
        if any(t['status']=='running' for t in trial_states(history)):raise LedgerError('Another accepted subtrial is unresolved')
        append_event(db,study_id,'started_'+request_id,'trial_started',dict(request_id=request_id,candidate=candidate_identity(candidate),
            partition='walkforward_'+phase,parent_job=job_id,fold=fold,execution_window=bounds));db.commit()
    try:
        result=evaluate_window(study_id,stored['private'],stored['manifest'],candidate,bounds,
            f'walkforward_{job_id}_{fold}_{phase}',
            'Earlier-window candidate selection evidence.' if phase=='train' else
            'Later chronological fold for a candidate selected only on preceding training results. This is development data, not the sealed final holdout.')
    except Exception as error:finish_trial(study_id,request_id,None,str(error) or type(error).__name__)
    else:finish_trial(study_id,request_id,result,None)
    return get_validation_trial(study_id,request_id)


def execute_walk_forward(stored,request,candidates,windows):
    folds=[];training_failures=0;tested=0
    by_identity={(c['strategy_id'],c['version'],c['content_hash']):c for c in candidates}
    for window in windows:
        rows=[]
        for candidate in candidates:
            trial=run_subtrial(stored,request.request_id,window['fold'],'train',candidate,window['train'])
            row={key:trial[key] for key in ('request_id','candidate','status')}
            if trial['status']=='completed':row.update(summary=trial['summary'],trades=trial['trades'])
            else:row['error']=trial.get('error','No verified training result');training_failures+=1
            rows.append(row)
        selection=choose_training_candidate(rows,request.plan)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            append_event(db,stored['study_id'],f'walkforward_selection_{request.request_id}_{window["fold"]}',
                'walkforward_selection',dict(parent_job=request.request_id,fold=window['fold'],training_end=window['train']['end'],
                    forward_start=window['test']['start'],**selection));db.commit()
        record=dict(**window,selection=selection,status='no_eligible_training_candidate',forward=None)
        if selection['selected'] is not None:
            chosen=selection['selected'];candidate=by_identity[(chosen['strategy_id'],chosen['version'],chosen['content_hash'])]
            trial=run_subtrial(stored,request.request_id,window['fold'],'test',candidate,window['test'])
            record['status']='forward_completed' if trial['status']=='completed' else 'forward_failed'
            record['forward']={key:trial[key] for key in ('request_id','candidate','status')}
            if trial['status']=='completed':
                tested+=1;record['forward'].update(summary=trial['summary'],trades=trial['trades'],run_hash=trial['run_hash'])
            else:record['forward']['error']=trial.get('error','No verified forward result')
        folds.append(record)
    return dict(engine=WALK_FORWARD_ENGINE,folds=folds,planned_folds=len(windows),verified_forward_folds=tested,
        failed_training_trials=training_failures,coverage='all_forward_folds_verified' if tested==len(windows) else 'incomplete_forward_coverage',
        limitations=['All folds stay inside registered training/development data. The tuning partition and sealed final holdout are not evaluated by this job.',
            'The candidate cohort, windows, objective and eligibility gates were registered before job execution; every accepted subtrial/failure is retained.',
            'Selection events are persisted before forward execution. Future fold outcomes cannot enter that fold selection.',
            'Later expanding/rolling training may include previously observed forward history once its timestamps are in the past.',
            'Each window starts flat with independent cash and marks open positions at its end. No continuous equity curve or combined portfolio return is inferred.',
            'Prior public/history inspection and repeated plan choices remain selection risks; these folds do not certify an untouched final test.',
            'A high training score does not override drawdown/campaign-count gates or execution/risk admission. No eligible candidate means no forward execution.',
            'Fixed candidate-cohort selection is implemented here; automated parameter generation, Bayesian optimization and statistical multiple-testing corrections remain additional work.'])


@quant_router.post('/validation/studies/{study_id}/walk-forward')
def create_walk_forward(study_id:str,request:WalkForwardRequest):
    candidates=[get_version(c.strategy_id,c.version) for c in request.candidates]
    if len({c['content_hash'] for c in candidates})!=len(candidates):raise HTTPException(422,'Identical saved candidate content appears more than once')
    wanted=dict(request_id=request.request_id,request_hash=digest(request.model_dump(mode='json')),
        candidates=[candidate_identity(c) for c in candidates],plan=request.plan.model_dump(mode='json'),
        engine=WALK_FORWARD_ENGINE,engines=engines())
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id)
            existing=next((j for j in walk_forward_jobs(history) if j['request_id']==request.request_id),None)
            if existing:
                db.rollback()
                if existing['request_hash']!=wanted['request_hash']:raise HTTPException(409,'Walk-forward request ID conflicts with its registered plan')
                return existing
            check_engines(stored)
            if any(e['kind']=='selection_locked' for e in history):raise HTTPException(409,'Final candidate selection is locked; further development jobs are prohibited')
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running')
            if len(walk_forward_jobs(history))>=10:raise HTTPException(422,'Study walk-forward plan budget is exhausted')
            for candidate in candidates:compatible_candidate(stored['manifest'],stored['private']['datasets'],StrategyDefinition.model_validate(candidate['definition']))
            windows=walk_forward_windows(stored['manifest'],request.plan,len(candidates))
            budget=len(windows)*(len(candidates)+1)
            if len(trial_states(history))+budget>100:raise HTTPException(422,'Walk-forward plan exceeds the remaining 100 accepted-subtrial study budget')
            wanted.update(windows=windows,maximum_subtrials=budget,scope='Registered training segment only; tuning/final holdout excluded')
            append_event(db,study_id,'walkforward_started_'+request.request_id,'walkforward_started',wanted);db.commit()
        try:result=execute_walk_forward(stored,request,candidates,windows)
        except Exception as error:terminal=dict(request_id=request.request_id,status='failed',error=str(error) or type(error).__name__)
        else:terminal=dict(request_id=request.request_id,status='completed',result=result)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');append_event(db,study_id,'walkforward_finished_'+request.request_id,'walkforward_finished',terminal);db.commit()
        return get_walk_forward(study_id,request.request_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()
