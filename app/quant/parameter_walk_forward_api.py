"""Audited grid/random/Bayesian searches retrained before each later fold."""
from contextlib import closing
from copy import deepcopy
from decimal import Decimal

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router
from app.quant.bayesian_search import prepare_bayesian
from app.quant.chronological_validation import compatible_candidate,evaluate_window,prefix_datasets
from app.quant.labs_api import _slots
from app.quant.inference_protocol import preflight_protocol
from app.quant.optimizer_api import (OptimizerRequest,optimizer_input,execute_optimizer,get_optimizer_job,replay_optimizer)
from app.quant.parameter_search import generate_candidates
from app.quant.parameter_stability import STABILITY_ENGINE
from app.quant.portfolio_ledger import LedgerError,digest,decimal_math,text
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import StrategyDefinition
from app.quant.validation_api import check_engines,engines,candidate_identity,get_validation_trial
from app.quant.validation_registry import (validation_db,stored_study,events,append_event,trial_states,
    optimizer_jobs,parameter_walk_forward_jobs,research_is_running)
from app.quant.walk_forward import WalkForwardWindows,WalkForwardPlan,walk_forward_windows
from app.quant.walk_forward_api import run_subtrial

PARAMETER_WALK_FORWARD_ENGINE='chronological-parameter-search/1'
FORWARD_INTERPRETATION='Later chronological fold for a candidate selected only on preceding training results. This is development data, not the sealed final holdout.'


class ParameterWalkForwardRequest(OptimizerRequest):
    windows:WalkForwardWindows=Field(default_factory=WalkForwardWindows)


def fold_search_id(request_id,fold):
    return 'pwf_'+digest(dict(parent=request_id,fold=fold))[:40]


def fold_context(stored,window):
    manifest=deepcopy(stored['manifest']);manifest['partitions']['train']=window['train']
    return dict(stored,manifest=manifest,private=dict(datasets=prefix_datasets(stored['private']['datasets'],window['train']['end']),
        execution=stored['private']['execution']))


def child_request(request,fold):
    return OptimizerRequest(request_id=fold_search_id(request.request_id,fold),base_strategy=request.base_strategy,
        search=request.search,selection=request.selection,robust_region=request.robust_region,inference_protocol=request.inference_protocol)


def parameter_request_payload(request):
    payload=request.model_dump(mode='json')
    if request.inference_protocol is None:payload.pop('inference_protocol')
    return payload


def prepared_search(definition,search):
    return prepare_bayesian(definition,search) if search.method=='bayesian' else generate_candidates(definition,search)


def planned_windows(stored,request,generated):
    plan=WalkForwardPlan.model_validate({**request.windows.model_dump(mode='json'),**request.selection.model_dump(mode='json')})
    return walk_forward_windows(stored['manifest'],plan,generated['planned_candidates'])


@quant_router.get('/validation/studies/{study_id}/parameter-walk-forward/{request_id}')
def get_parameter_walk_forward(study_id:str,request_id:str):
    with closing(validation_db()) as db:
        stored_study(db,study_id)
        job=next((j for j in parameter_walk_forward_jobs(events(db,study_id)) if j['request_id']==request_id),None)
    if job is None:raise HTTPException(404,'Parameter walk-forward job not found')
    return job


def run_fold_search(stored,request,base,generated,window):
    child=child_request(request,window['fold']);context=fold_context(stored,window)
    wanted=optimizer_input(context,child,base,generated)
    wanted.update(parent_walk_forward=request.request_id,fold=window['fold'],
        scope='This fold training window only; later fold, tuning and final outcomes excluded')
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE');history=events(db,stored['study_id'])
        parent=next((j for j in parameter_walk_forward_jobs(history) if j['request_id']==request.request_id),None)
        if not parent or parent['status']!='running':raise LedgerError('No active parameter walk-forward owner')
        if any(j['status']=='running' for j in optimizer_jobs(history)) or any(t['status']=='running' for t in trial_states(history)):
            raise LedgerError('Earlier accepted fold work is unresolved')
        if any(j['request_id']==child.request_id for j in optimizer_jobs(history)):raise LedgerError('Fold search already accepted; reconcile interrupted work')
        append_event(db,stored['study_id'],'optimizer_started_'+child.request_id,'optimizer_started',wanted);db.commit()
    try:result=execute_optimizer(context,child,generated)
    except Exception as error:terminal=dict(request_id=child.request_id,status='failed',error=str(error) or type(error).__name__)
    else:terminal=dict(request_id=child.request_id,status='completed',result=result)
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE');append_event(db,stored['study_id'],'optimizer_finished_'+child.request_id,'optimizer_finished',terminal);db.commit()
    return get_optimizer_job(stored['study_id'],child.request_id)


@decimal_math
def temporal_diagnostics(folds,objective):
    groups={};switches=0;comparisons=0
    for index,fold in enumerate(folds):
        search=fold.get('search_result')
        if not search:continue
        ranks={r['training_request_id']:r for r in search['selection']['candidates']}
        selected=fold['selection']['selected'];seen=set()
        if index and selected is not None and folds[index-1]['selection']['selected'] is not None:
            comparisons+=1;switches+=selected['content_hash']!=folds[index-1]['selection']['selected']['content_hash']
        # A normalized duplicate is not a second independent parameter outcome.
        for row in search['configurations']:
            identity=row.get('content_hash')
            if not identity or row['status']=='duplicate' or identity in seen:continue
            seen.add(identity);rank=ranks.get(row.get('request_id'))
            group=groups.setdefault(identity,dict(content_hash=identity,assignments=row['assignments'],folds=[]))
            chosen=selected is not None and selected['content_hash']==identity
            forward=fold.get('forward') if chosen else None
            group['folds'].append(dict(fold=fold['fold'],training_status=row['status'],
                eligible=bool(rank and rank['eligible']),training_score=rank['score'] if rank else None,
                training_request_id=row.get('request_id'),selected=chosen,
                forward_return_pct=forward.get('summary',{}).get('total_return_pct') if forward else None,
                forward_request_id=forward['request_id'] if forward else None))
    output=[]
    for group in groups.values():
        scores=[Decimal(r['training_score']) for r in group['folds'] if r['eligible'] and r['training_score'] is not None]
        group.update(observed_folds=len(group['folds']),planned_folds=len(folds),eligible_training_folds=len(scores),
            complete_eligible_training_coverage=len(scores)==len(folds),
            worst_training_score=text(min(scores)) if scores else None,
            training_score_range=text(max(scores)-min(scores)) if len(scores)>=2 else None,
            mean_training_score=text(sum(scores)/len(scores)) if scores else None,
            selected_folds=sum(r['selected'] for r in group['folds']))
        output.append(group)
    return dict(objective=objective,configurations=sorted(output,key=lambda r:r['content_hash']),
        adjacent_selected_fold_comparisons=comparisons,selected_parameter_switches=switches,
        interpretation='Descriptive fold evidence computed after all decisions; never fed back into earlier selection',
        limitations=['Overlapping training windows are not independent observations.',
            'Adaptive searches may test different configurations in each fold; missing scores are unavailable, not zero.',
            'Later outcomes exist only for the candidate actually selected in that fold; no unexecuted forward results are inferred.',
            'Training score ranges do not establish prospective robustness, statistical significance or a deployable strategy.'])


def parameter_walk_forward_result(folds,request):
    verified=sum(f['status']=='forward_completed' for f in folds)
    return dict(engine=PARAMETER_WALK_FORWARD_ENGINE,folds=folds,planned_folds=len(folds),verified_forward_folds=verified,
        coverage='all_forward_folds_verified' if verified==len(folds) else 'incomplete_forward_coverage',
        temporal_stability=temporal_diagnostics(folds,request.selection.objective),
        limitations=['Each fold starts a new predeclared grid/random/Bayesian search using only its earlier training window and causal warm-up history.',
            'Search policy, windows, budgets and gates precede execution; each selected version is committed before later testing.',
            'Later training may include previously observed forward history when it becomes past data. No surrogate observations carry between fold searches.',
            'All folds stay inside registered training/development data; tuning and final segments remain sealed.',
            'Each train/test simulation starts flat with independent capital and marks open positions at its end. Returns are not compounded into a continuous portfolio.',
            'No eligible training region/candidate means no forward execution. Failed attempts remain visible; no profitable fallback is substituted.',
            'Repeated development and prior data exposure remain selection risks; multiple-testing correction, continuous portfolio validation and prospective holdout evidence remain required.',
            'No final candidate is automatically locked, deployed or sent to an exchange.'])


def execute_parameter_walk_forward(stored,request,base,generated,windows):
    folds=[]
    for window in windows:
        child=run_fold_search(stored,request,base,generated,window)
        selection=child['result']['selection'] if child['status']=='completed' else dict(selected=None,selected_score=None,
            reason='Fold search failed: '+child.get('error','No verified search result'))
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');append_event(db,stored['study_id'],
                'parameter_walkforward_selection_'+request.request_id+'_'+str(window['fold']),'parameter_walkforward_selection',
                dict(parent_job=request.request_id,fold=window['fold'],search_request_id=child['request_id'],
                    training_end=window['train']['end'],forward_start=window['test']['start'],selection=selection));db.commit()
        record=dict(**window,search_request_id=child['request_id'],search_status=child['status'],search_result=child.get('result'),
            selection=selection,status='no_eligible_training_candidate' if child['status']=='completed' else 'training_search_failed',forward=None)
        if selection['selected'] is not None:
            reference=selection['selected'];candidate=get_version(reference['strategy_id'],reference['version'])
            if candidate_identity(candidate)!=reference:raise LedgerError('Selected immutable version differs from its search evidence')
            trial=run_subtrial(stored,request.request_id,window['fold'],'parameter_test',candidate,window['test'],owner_kind='parameter')
            record['status']='forward_completed' if trial['status']=='completed' else 'forward_failed'
            record['forward']={k:trial[k] for k in ('request_id','candidate','status')}
            if trial['status']=='completed':record['forward'].update(summary=trial['summary'],trades=trial['trades'],run_hash=trial['run_hash'])
            else:record['forward']['error']=trial.get('error','No verified forward result')
        folds.append(record)
    return parameter_walk_forward_result(folds,request)


@quant_router.post('/validation/studies/{study_id}/parameter-walk-forward')
def create_parameter_walk_forward(study_id:str,request:ParameterWalkForwardRequest):
    base=get_version(request.base_strategy.strategy_id,request.base_strategy.version)
    definition=StrategyDefinition.model_validate(base['definition']);request_hash=digest(parameter_request_payload(request))
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id)
            existing=next((j for j in parameter_walk_forward_jobs(history) if j['request_id']==request.request_id),None)
            if existing:
                db.rollback()
                if existing['request_hash']!=request_hash:raise HTTPException(409,'Parameter walk-forward ID conflicts with the registered plan')
                return existing
            check_engines(stored)
            if any(e['kind']=='selection_locked' for e in history):raise HTTPException(409,'Final candidate selection is locked; further development is prohibited')
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running')
            if len(parameter_walk_forward_jobs(history))>=10:raise HTTPException(422,'Study parameter walk-forward budget is exhausted')
            compatible_candidate(stored['manifest'],stored['private']['datasets'],definition)
            generated=prepared_search(definition,request.search);windows=planned_windows(stored,request,generated)
            for window in windows:preflight_protocol(request.inference_protocol,generated['planned_candidates'],window['train']['bars'])
            budget=len(windows)*(generated['planned_candidates']+1)
            if len(trial_states(history))+budget>100:raise HTTPException(422,'Fold searches exceed the remaining 100 accepted-subtrial study budget')
            if len(optimizer_jobs(history))+len(windows)>10:raise HTTPException(422,'Fold searches exceed the remaining 10 optimizer-job study budget')
            children={fold_search_id(request.request_id,w['fold']) for w in windows}
            if children.intersection(j['request_id'] for j in optimizer_jobs(history)):raise HTTPException(409,'A planned fold search ID already exists')
            wanted=dict(study_id=study_id,request_id=request.request_id,request_hash=request_hash,request=parameter_request_payload(request),
                base_strategy=candidate_identity(base),base_definition=base['definition'],search=generated,
                window_plan=request.windows.model_dump(mode='json'),windows=windows,maximum_subtrials=budget,
                engine=PARAMETER_WALK_FORWARD_ENGINE,engines=engines(),stability_engine=STABILITY_ENGINE if request.robust_region else None,
                scope='Fold searches and later folds within registered training only; tuning/final excluded')
            append_event(db,study_id,'parameter_walkforward_started_'+request.request_id,'parameter_walkforward_started',wanted);db.commit()
        try:result=execute_parameter_walk_forward(stored,request,base,generated,windows)
        except Exception as error:terminal=dict(request_id=request.request_id,status='failed',error=str(error) or type(error).__name__)
        else:terminal=dict(request_id=request.request_id,status='completed',result=result)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');append_event(db,study_id,'parameter_walkforward_finished_'+request.request_id,'parameter_walkforward_finished',terminal);db.commit()
        return get_parameter_walk_forward(study_id,request.request_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.post('/validation/studies/{study_id}/parameter-walk-forward/{request_id}/replay')
def replay_parameter_walk_forward(study_id:str,request_id:str):
    job=get_parameter_walk_forward(study_id,request_id)
    if job['status']!='completed':raise HTTPException(409,'A completed parameter walk-forward job is required')
    if job['engine']!=PARAMETER_WALK_FORWARD_ENGINE or job['engines']!=engines() or job['stability_engine'] not in (None,STABILITY_ENGINE):
        raise HTTPException(409,'Parameter walk-forward engines changed; preserve this evidence')
    request=ParameterWalkForwardRequest.model_validate(job['request']);definition=StrategyDefinition.model_validate(job['base_definition'])
    base=get_version(request.base_strategy.strategy_id,request.base_strategy.version)
    if candidate_identity(base)!=job['base_strategy'] or base['definition']!=job['base_definition'] or job['window_plan']!=request.windows.model_dump(mode='json'):
        raise HTTPException(409,'Parameter walk-forward immutable base or windows differ')
    if job['stability_engine']!=(STABILITY_ENGINE if request.robust_region else None):raise HTTPException(409,'Accepted stability policy identity differs')
    with closing(validation_db()) as db:stored=stored_study(db,study_id);history=events(db,study_id)
    generated=prepared_search(definition,request.search);windows=planned_windows(stored,request,generated)
    if digest(parameter_request_payload(request))!=job['request_hash'] or generated!=job['search'] or windows!=job['windows']:
        raise HTTPException(409,'Registered parameter walk-forward policy differs')
    folds=job['result']['folds']
    if len(folds)!=len(windows) or len(job['selections'])!=len(windows):raise HTTPException(409,'Fold/selection coverage differs')
    verified_searches=0;verified_forwards=0;previous_finished=0
    for window,fold,selection_event in zip(windows,folds,job['selections']):
        child_id=fold_search_id(request_id,window['fold']);child=get_optimizer_job(study_id,child_id)
        expected_input=optimizer_input(fold_context(stored,window),child_request(request,window['fold']),
            dict(**job['base_strategy'],definition=job['base_definition']),generated)
        expected_input.update(parent_walk_forward=request_id,fold=window['fold'],scope='This fold training window only; later fold, tuning and final outcomes excluded')
        if any(child.get(k)!=v for k,v in expected_input.items()):raise HTTPException(409,'Fold search acceptance differs from parent policy')
        if child['status']!='completed':raise HTTPException(409,'A failed fold search cannot be certified replayed')
        replay_optimizer(study_id,child_id);verified_searches+=1
        if any(fold.get(k)!=v for k,v in window.items()) or fold['search_request_id']!=child_id or fold['search_status']!=child['status'] or fold['search_result']!=child['result'] or fold['selection']!=child['result']['selection']:
            raise HTTPException(409,'Fold outcome differs from its immutable search')
        expected_selection=dict(parent_job=request_id,fold=window['fold'],search_request_id=child_id,
            training_end=window['train']['end'],forward_start=window['test']['start'],selection=child['result']['selection'])
        if any(selection_event.get(k)!=v for k,v in expected_selection.items()):raise HTTPException(409,'Committed fold selection differs')
        started=next(e['sequence'] for e in history if e['event_key']=='optimizer_started_'+child_id)
        finished=next(e['sequence'] for e in history if e['event_key']=='optimizer_finished_'+child_id)
        if not previous_finished<started<finished<selection_event['sequence']:raise HTTPException(409,'Search/selection chronology differs')
        previous_finished=selection_event['sequence']
        selected=fold['selection']['selected']
        if selected is None:
            if fold['forward'] is not None or fold['status']!='no_eligible_training_candidate':raise HTTPException(409,'Unexpected forward result without selection')
            continue
        forward=fold['forward'];trial=get_validation_trial(study_id,forward['request_id'])
        if trial['status']!='completed':raise HTTPException(409,'Failed forward execution conditions cannot be certified replayed')
        expected_forward={k:trial[k] for k in ('request_id','candidate','status','summary','trades','run_hash')}
        if forward!=expected_forward or trial['candidate']!=selected or fold['status']!='forward_completed':raise HTTPException(409,'Forward evidence differs')
        accepted=next(e['sequence'] for e in history if e['event_key']=='started_'+trial['request_id'])
        previous_finished=next(e['sequence'] for e in history if e['event_key']=='finished_'+trial['request_id'])
        if not selection_event['sequence']<accepted<previous_finished:raise HTTPException(409,'Selection was not committed before forward execution')
        if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
        try:
            candidate=get_version(selected['strategy_id'],selected['version'])
            replay=evaluate_window(study_id,stored['private'],stored['manifest'],candidate,window['test'],
                f'walkforward_{request_id}_{window["fold"]}_parameter_test',FORWARD_INTERPRETATION)
            original=trial['result']
            for key in ('run_hash','settings','portfolio','equity_curve','decisions','execution_groups','order_events','positions','risk_events','audit','reconciliation'):
                if replay['run'][key]!=original['run'][key]:raise HTTPException(409,'Forward execution replay differs: '+key)
            if replay['performance']!=original['performance']:raise HTTPException(409,'Forward performance replay differs')
        finally:_slots.release()
        verified_forwards+=1
    if parameter_walk_forward_result(folds,request)!=job['result']:raise HTTPException(409,'Parameter temporal diagnostics differ')
    return dict(status='verified',training_searches_verified=verified_searches,forward_folds_verified=verified_forwards,
        source='Immutable registered datasets, earlier fold searches, committed selections and stored-data shared-ledger replay',
        limitation='No provider calls or new versions. Failed external execution conditions are not certified reproduced; windows remain independent portfolios.')
