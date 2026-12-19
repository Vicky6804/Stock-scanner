"""Audited frozen-data execution stress; no post-hoc PnL rescaling."""
from contextlib import closing
from decimal import Decimal
import json

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router
from app.quant.backtest_api import BacktestRequest
from app.quant.chronological_validation import evaluate_window
from app.quant.labs_api import _slots
from app.quant.portfolio_ledger import LedgerError,digest,decimal_math,text
from app.quant.scenario_api import training_source
from app.quant.regime_stress import baseline_regime_diagnostics
from app.quant.strategy_registry import save_version,SaveVersion,get_version
from app.quant.strategy_rules import StrictModel,StrategyDefinition,RULE_ENGINE
from app.quant.stress_testing import STRESS_ENGINE,StressPlan,prepare_stress_cases,regime_coverage
from app.quant.validation_api import check_engines,engines,candidate_identity,finish_trial,get_validation_trial
from app.quant.validation_registry import (validation_db,stored_study,events,append_event,trial_states,stress_jobs,research_is_running)

FINANCIAL_KEYS=('portfolio','equity_curve','decisions','execution_groups','order_events','positions','risk_events','audit','reconciliation')


class StressRequest(StrictModel):
    request_id:str=Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    source_trial_id:str=Field(min_length=1,max_length=80)
    plan:StressPlan=Field(default_factory=StressPlan)


def stress_source(db,stored,history,source_id):
    metadata=training_source(db,stored,history,source_id)
    record=json.loads(db.execute('SELECT result FROM quant_validation_results WHERE study_id=? AND request_id=?',
        (stored['study_id'],source_id)).fetchone()[0]);definition=StrategyDefinition.model_validate(record['run']['settings']['definition'])
    identity=digest(dict(engine=RULE_ENGINE,definition=definition.model_dump(mode='json')))
    if identity!=metadata['source_candidate']['content_hash'] or identity!=record['run']['settings']['strategy_hash']:
        raise HTTPException(409,'Stress source definition differs from its immutable strategy identity')
    execution=BacktestRequest.model_validate(stored['private']['execution'])
    return metadata,record,definition,execution


@quant_router.get('/validation/studies/{study_id}/stress/{request_id}')
def get_stress_job(study_id:str,request_id:str):
    with closing(validation_db()) as db:
        stored_study(db,study_id);job=next((j for j in stress_jobs(events(db,study_id)) if j['request_id']==request_id),None)
    if job is None:raise HTTPException(404,'Stress experiment not found')
    return job


def case_evaluation(stored,parent_id,case,candidate,datasets,bounds):
    symbols=case['definition']['symbols']
    if not set(symbols)<=set(stored['manifest']['symbols']):raise LedgerError('Stress cases cannot add symbols outside the registered universe')
    manifest=dict(stored['manifest'],symbols=sorted(symbols))
    private=dict(datasets={s:datasets[s] for s in symbols},execution=case['execution'])
    return evaluate_window(stored['study_id'],private,manifest,candidate,bounds,'stress_'+parent_id+'_'+str(case['index']),
        'Predeclared frozen training execution stress. Changed costs, isolated symbols or causal regime entry gates are hypotheses, not new final validation.')


def baseline_differences(result,original):
    failures=[key for key in FINANCIAL_KEYS if result['run'][key]!=original['run'][key]]
    for key in ('summary','trades','execution','equity_curve','drawdown','benchmark_analysis'):
        if result['performance'][key]!=original['performance'][key]:failures.append('performance.'+key)
    return failures


def run_stress_case(stored,parent_id,case,source,original,datasets,bounds):
    if case['kind']=='baseline':candidate=dict(**source['source_candidate'],definition=case['definition'])
    else:
        identifier='stress-'+digest(dict(study=stored['study_id'],parent=parent_id,index=case['index'],case=case['case_hash']))[:32]
        candidate=save_version(SaveVersion(strategy_id=identifier,definition=case['definition']))
    if candidate['content_hash']!=case['strategy_hash']:raise LedgerError('Stress candidate version differs from its accepted definition')
    request_id='str_'+digest(dict(job=parent_id,index=case['index'],candidate=candidate_identity(candidate),case=case['case_hash']))[:40]
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE');history=events(db,stored['study_id'])
        owner=next((j for j in stress_jobs(history) if j['request_id']==parent_id),None)
        if not owner or owner['status']!='running' or case not in owner['generated']['cases']:raise LedgerError('No active accepted owner for this stress case')
        if any(t['status']=='running' for t in trial_states(history)):raise LedgerError('An earlier accepted stress execution is unresolved')
        if any(e['event_key']=='started_'+request_id for e in history):raise LedgerError('Stress execution already accepted; reconcile interrupted work instead of rerunning')
        append_event(db,stored['study_id'],'started_'+request_id,'trial_started',dict(request_id=request_id,candidate=candidate_identity(candidate),
            partition='stress_train',parent_job=parent_id,case_index=case['index'],case_label=case['label'],case_kind=case['kind'],
            case_hash=case['case_hash'],execution_window=bounds));db.commit()
    result=None;error=None
    try:
        result=case_evaluation(stored,parent_id,case,candidate,datasets,bounds)
        if case['kind']=='baseline':
            differences=baseline_differences(result,original)
            if differences:error='Baseline financial reproduction differs: '+', '.join(differences)
    except Exception as failure:error=str(failure) or type(failure).__name__
    finish_trial(stored['study_id'],request_id,result,error)
    return get_validation_trial(stored['study_id'],request_id)


@decimal_math
def case_summary(case,trial,baseline):
    row={k:v for k,v in case.items() if k not in ('definition','execution')}
    row.update(request_id=trial['request_id'],candidate=trial['candidate'],status=trial['status'])
    if trial['status']!='completed':row['error']=trial.get('error','No verified stress result');return row
    result=trial['result'];run=result['run'];fills=[e for e in run['order_events'] if e['status']=='fill']
    coverage=regime_coverage(run,case['regime_axis'],case['regime_state']) if case['kind']=='regime' else []
    activity='traded' if fills else 'no_activity'
    if coverage and not any(c['known_observations'] for c in coverage):activity='regime_evidence_unavailable'
    row.update(summary=trial['summary'],trades=trial['trades'],run_hash=trial['run_hash'],fill_count=len(fills),
        fees_quote=result['performance']['execution']['fees_quote'],activity=activity,regime_coverage=coverage,comparison=None)
    if baseline is not None and case['kind'] in ('cost','regime'):
        row['comparison']=dict(net_return_delta_pct=text(Decimal(trial['summary']['total_return_pct'])-Decimal(baseline['summary']['total_return_pct'])),
            max_drawdown_delta_pct=text(Decimal(trial['summary']['max_drawdown_pct'])-Decimal(baseline['summary']['max_drawdown_pct'])),
            fee_delta_quote=text(Decimal(result['performance']['execution']['fees_quote'])-Decimal(baseline['result']['performance']['execution']['fees_quote'])),
            interpretation='Same frozen panel and starting cash; dynamic execution/risk can change trade counts. This is not post-hoc fee subtraction or causal attribution.')
    return row


def stress_result(rows,generated,source,baseline_regime=None):
    reproduced=bool(rows and rows[0]['status']=='completed')
    valid=[r for r in rows if r['status']=='completed']
    return dict(engine=STRESS_ENGINE,baseline_reproduced=reproduced,source_run_hash=source['source_run_hash'],cases=rows,
        planned_cases=len(rows),verified_cases=len(valid),active_cases=sum(r['fill_count']>0 for r in valid),baseline_regime=baseline_regime,
        coverage='all_unique_valid_cases_verified' if reproduced and all(r['status'] in ('completed','invalid','duplicate') for r in rows) else 'incomplete_execution_coverage',
        limitations=generated['limitations']+[
            'The baseline must reproduce every stored financial ledger/position/risk field and independent performance totals before stress comparisons proceed.',
            'Verified means financial execution reproduced or completed under declared assumptions; inactive/regime-unavailable cases do not prove robustness.',
            'Higher friction can prevent trades or trigger risk exits, so returns need not decline monotonically as costs rise.',
            'Regime entry gates define counterfactual strategies on the full chronological panel; these are not isolated regime-episode PnL or unseen-regime validation.',
            'Every case starts flat with independent initial capital. Symbol cases are within the inspected fixed universe; their returns must not be added or treated as held-out assets.',
            'Failures and rejected cases remain recorded. No significance, multiple-testing adjustment, prospective holdout claim or automatic deployment follows.'])


def execute_stress(stored,request,generated,source,original,datasets,bounds):
    rows=[];baseline=None;blocked=False
    for case in generated['cases']:
        row={k:v for k,v in case.items() if k not in ('definition','execution')}
        if blocked:row.update(status='blocked_baseline',error='Baseline reproduction failed; comparison execution stopped')
        elif case['status']=='valid':
            trial=run_stress_case(stored,request.request_id,case,source,original,datasets,bounds)
            row=case_summary(case,trial,baseline)
            if case['kind']=='baseline':
                if trial['status']!='completed':blocked=True
                else:baseline=trial
        elif case['kind']=='baseline':blocked=True
        rows.append(row)
    context=baseline_regime_diagnostics(baseline['result'],datasets,StrategyDefinition.model_validate(generated['cases'][0]['definition']),request.plan.regime_axis) if baseline is not None and request.plan.include_regimes else None
    return stress_result(rows,generated,source,context)


@quant_router.post('/validation/studies/{study_id}/stress')
def create_stress_job(study_id:str,request:StressRequest):
    request_hash=digest(request.model_dump(mode='json'))
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id)
            previous=next((j for j in stress_jobs(history) if j['request_id']==request.request_id),None)
            if previous:
                db.rollback()
                if previous['request_hash']!=request_hash:raise HTTPException(409,'Stress ID conflicts with the accepted source/policy')
                return previous
            check_engines(stored)
            if any(e['kind']=='selection_locked' for e in history):raise HTTPException(409,'Final selection is locked; new development stress is prohibited')
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running')
            if len(stress_jobs(history))>=10:raise HTTPException(422,'Study stress-job budget is exhausted')
            source,original,definition,execution=stress_source(db,stored,history,request.source_trial_id)
            bounds=source['source_execution_window'];datasets=original['run']['datasets'];generated=prepare_stress_cases(definition,execution,bounds,request.plan)
            valid=sum(c['status']=='valid' for c in generated['cases'])
            if len(trial_states(history))+valid>100:raise HTTPException(422,'Stress cases exceed the remaining 100 accepted-trial study budget')
            wanted=dict(study_id=study_id,request_id=request.request_id,request_hash=request_hash,engine=STRESS_ENGINE,engines=engines(),
                plan=request.plan.model_dump(mode='json'),generated=generated,frozen_training_datasets=datasets,
                base_definition=definition.model_dump(mode='json'),base_execution=execution.model_dump(mode='json'),
                scope='Explicit earlier training execution stress only; tuning/final excluded',**source)
            append_event(db,study_id,'stress_started_'+request.request_id,'stress_started',wanted);db.commit()
        try:result=execute_stress(stored,request,generated,source,original,datasets,bounds)
        except Exception as error:terminal=dict(request_id=request.request_id,status='failed',error=str(error) or type(error).__name__)
        else:
            terminal=dict(request_id=request.request_id,status='completed' if result['baseline_reproduced'] else 'failed',result=result)
            if not result['baseline_reproduced']:terminal['error']='Baseline did not reproduce; no stress comparison is certified'
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');append_event(db,study_id,'stress_finished_'+request.request_id,'stress_finished',terminal);db.commit()
        return get_stress_job(study_id,request.request_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.post('/validation/studies/{study_id}/stress/{request_id}/replay')
def replay_stress_job(study_id:str,request_id:str):
    job=get_stress_job(study_id,request_id)
    if job['status']!='completed' or not job['result']['baseline_reproduced']:raise HTTPException(409,'A completed comparable stress experiment is required')
    if job['engine']!=STRESS_ENGINE or job['engines']!=engines():raise HTTPException(409,'Stress/research engines changed; preserve this evidence')
    request=StressRequest(request_id=request_id,source_trial_id=job['source_trial_id'],plan=job['plan'])
    if digest(request.model_dump(mode='json'))!=job['request_hash']:raise HTTPException(409,'Stress policy identity differs')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            stored=stored_study(db,study_id);source,original,definition,execution=stress_source(db,stored,events(db,study_id),job['source_trial_id'])
        if any(job.get(k)!=v for k,v in source.items()) or original['run']['datasets']!=job['frozen_training_datasets']:
            raise HTTPException(409,'Stress source differs from immutable training evidence')
        generated=prepare_stress_cases(definition,execution,source['source_execution_window'],request.plan)
        if generated!=job['generated'] or job['base_definition']!=definition.model_dump(mode='json') or job['base_execution']!=execution.model_dump(mode='json'):
            raise HTTPException(409,'Stress cases differ from the accepted plan')
        rows=[];baseline=None;verified=0
        if len(job['result']['cases'])!=len(generated['cases']):raise HTTPException(409,'Stress case coverage differs')
        for case,row in zip(generated['cases'],job['result']['cases']):
            if case['status']!='valid':expected={k:v for k,v in case.items() if k not in ('definition','execution')}
            else:
                trial=get_validation_trial(study_id,row['request_id']);expected=case_summary(case,trial,baseline)
                if trial['status']=='completed':
                    candidate=get_version(trial['candidate']['strategy_id'],trial['candidate']['version'])
                    if candidate['definition']!=case['definition'] or candidate['content_hash']!=case['strategy_hash']:
                        raise HTTPException(409,'Saved stress version differs')
                    replay=case_evaluation(stored,request_id,case,candidate,job['frozen_training_datasets'],source['source_execution_window'])
                    for key in ('run_hash','settings',*FINANCIAL_KEYS):
                        if replay['run'][key]!=trial['result']['run'][key]:raise HTTPException(409,'Stress execution replay differs: '+str(case['index'])+' '+key)
                    if replay['performance']!=trial['result']['performance']:raise HTTPException(409,'Stress performance replay differs')
                    if case['kind']=='baseline':
                        if baseline_differences(replay,original):raise HTTPException(409,'Baseline financial reproduction differs')
                        baseline=trial
                    verified+=1
            if row!=expected:raise HTTPException(409,'Stress case outcome differs from its immutable evidence')
            rows.append(expected)
        context=baseline_regime_diagnostics(baseline['result'],job['frozen_training_datasets'],definition,request.plan.regime_axis) if baseline is not None and request.plan.include_regimes else None
        if stress_result(rows,generated,source,context)!=job['result']:raise HTTPException(409,'Stress aggregate report differs')
        return dict(status='verified',cases_verified=verified,source='Stored training prefixes, immutable versions and fresh isolated shared-ledger re-execution',
            limitation='Invalid/duplicate metadata regenerated. Failed external execution conditions are not certified reproduced; no providers or new versions were used.')
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()
