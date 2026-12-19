"""Audited discrete parameter search on registered training data only."""
from contextlib import closing
from decimal import Decimal
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field,field_validator

from app.quant.api import quant_router
from app.quant.bayesian_search import BAYESIAN_ENGINE,BayesianSearchPlan,prepare_bayesian,propose_bayesian
from app.quant.chronological_validation import compatible_candidate,evaluate_window,prefix_datasets
from app.quant.labs_api import _slots
from app.quant.inference_protocol import bind_protocol, verify_protocol, preflight_protocol
from app.quant.studentized_mean import StudentizedMeanPlan
from app.quant.market_data import encoded
from app.quant.parameter_search import ParameterSearchPlan,SEARCH_ENGINE,generate_candidates,candidate_at_rank
from app.quant.parameter_stability import RobustRegionPolicy,STABILITY_ENGINE,analyze_stability
from app.quant.portfolio_ledger import LedgerError,digest,text,decimal_math
from app.quant.strategy_registry import get_version,save_version,SaveVersion
from app.quant.strategy_rules import StrictModel,StrategyDefinition
from app.quant.validation_api import StrategyReference,check_engines,engines,candidate_identity,finish_trial,get_validation_trial
from app.quant.validation_registry import (validation_db,stored_study,events,append_event,trial_states,optimizer_jobs,research_is_running)
from app.quant.walk_forward import TrainingSelection,choose_training_candidate


class OptimizerRequest(StrictModel):
    request_id:str=Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    base_strategy:StrategyReference
    search:Annotated[ParameterSearchPlan|BayesianSearchPlan,Field(discriminator='method')]
    selection:TrainingSelection=Field(default_factory=TrainingSelection)
    robust_region:RobustRegionPolicy|None=None
    inference_protocol:StudentizedMeanPlan|None=None

    @field_validator('search',mode='before')
    @classmethod
    def default_grid_method(cls,value):
        return dict(method='grid',**value) if isinstance(value,dict) and 'method' not in value else value


@quant_router.get('/validation/studies/{study_id}/optimizer/{request_id}')
def get_optimizer_job(study_id:str,request_id:str):
    with closing(validation_db()) as db:
        stored_study(db,study_id)
        job=next((j for j in optimizer_jobs(events(db,study_id)) if j['request_id']==request_id),None)
    if job is None:raise HTTPException(404,'Optimizer job not found')
    return job


def execute_parameter_candidate(stored,parent_id,row):
    study_id=stored['study_id'];bounds=stored['manifest']['partitions']['train']
    strategy_id='opt-'+digest(dict(study=study_id,job=parent_id,index=row['index'],content=row['content_hash']))[:32]
    candidate=save_version(SaveVersion(strategy_id=strategy_id,definition=row['definition']))
    if candidate['content_hash']!=row['content_hash']:raise LedgerError('Generated and saved candidate identities differ')
    request_id='opt_'+digest(dict(job=parent_id,index=row['index'],candidate=candidate_identity(candidate)))[:40]
    with closing(validation_db()) as db:
        db.execute('BEGIN IMMEDIATE');history=events(db,study_id)
        owner=next((j for j in optimizer_jobs(history) if j['request_id']==parent_id),None)
        if not owner or owner['status']!='running':raise LedgerError('No active owner for this optimizer trial')
        if owner['search']['method']=='bayesian' and not any(p['configuration']==row for p in owner['proposals']):
            raise LedgerError('Bayesian candidate must be committed before execution')
        if any(t['status']=='running' for t in trial_states(history)):raise LedgerError('Another accepted child trial is unresolved')
        if any(e['event_key']=='started_'+request_id for e in history):raise LedgerError('Optimizer trial already accepted; reconcile interrupted work instead of repeating it')
        append_event(db,study_id,'started_'+request_id,'trial_started',dict(request_id=request_id,candidate=candidate_identity(candidate),
            partition='optimizer_train',parent_job=parent_id,configuration_index=row['index'],assignments=row['assignments'],execution_window=bounds));db.commit()
    try:result=evaluate_window(study_id,stored['private'],stored['manifest'],candidate,bounds,'optimizer_'+parent_id+'_'+str(row['index']),
        'Parameter-search training evidence only. Tuning and final segments remain excluded; repeated search is not independent validation.')
    except Exception as error:finish_trial(study_id,request_id,None,str(error) or type(error).__name__)
    else:finish_trial(study_id,request_id,result,None)
    return get_validation_trial(study_id,request_id)


@decimal_math
def sensitivity_summary(configurations,dimensions):
    summaries=[]
    for dimension in dimensions:
        path=dimension['path'];groups={}
        for row in configurations:
            value=row['assignments'][path];key=encoded(value)
            entry=groups.setdefault(key,dict(value=value,planned_configurations=0,verified_configurations=0,returns=[],drawdowns=[]))
            entry['planned_configurations']+=1
            if row['status']=='completed':
                entry['verified_configurations']+=1;entry['returns'].append(Decimal(row['summary']['total_return_pct']))
                entry['drawdowns'].append(Decimal(row['summary']['max_drawdown_pct']))
        values=[]
        for entry in groups.values():
            count=entry['verified_configurations'];returns=entry.pop('returns');drawdowns=entry.pop('drawdowns')
            entry.update(mean_training_return_pct=text(sum(returns)/count) if count else None,
                mean_training_drawdown_pct=text(sum(drawdowns)/count) if count else None)
            values.append(entry)
        summaries.append(dict(path=path,values=values))
    return summaries


@decimal_math
def pair_sensitivity(configurations,dimensions):
    pairs=[]
    for left in range(len(dimensions)):
        for right in range(left+1,len(dimensions)):
            a,b=dimensions[left]['path'],dimensions[right]['path'];cells={}
            for row in configurations:
                x,y=row['assignments'][a],row['assignments'][b];key=encoded([x,y])
                cell=cells.setdefault(key,dict(x=x,y=y,planned_configurations=0,verified_configurations=0,returns=[]))
                cell['planned_configurations']+=1
                if row['status']=='completed':cell['verified_configurations']+=1;cell['returns'].append(Decimal(row['summary']['total_return_pct']))
            output=[]
            for cell in cells.values():
                returns=cell.pop('returns');cell['mean_training_return_pct']=text(sum(returns)/len(returns)) if returns else None;output.append(cell)
            pairs.append(dict(x_path=a,y_path=b,cells=output))
    return pairs


def execute_configuration(stored,request,planned):
    row={k:v for k,v in planned.items() if k!='definition'}
    if planned['status']=='valid':
        trial=execute_parameter_candidate(stored,request.request_id,planned)
        row.update(status=trial['status'],candidate=trial['candidate'],request_id=trial['request_id'])
        if trial['status']=='completed':row.update(summary=trial['summary'],trades=trial['trades'],run_hash=trial['run_hash'])
        else:row['error']=trial.get('error','No verified execution result')
    return row


def training_rows(configurations):
    return [{k:r[k] for k in ('request_id','candidate','status','summary','trades','error') if k in r}
            for r in configurations if 'request_id' in r]


def optimizer_result(configurations,request,generated):
    selection_rows=training_rows(configurations)
    selection=choose_training_candidate(selection_rows,request.selection)
    result=dict(engine=generated['engine'],method=generated['method'],seed=generated['seed'],space_combinations=generated['space_combinations'],
        planned_candidates=len(configurations),verified_configurations=sum(r['status']=='completed' for r in configurations),
        configurations=configurations,selection=selection,sensitivity=sensitivity_summary(configurations,generated['plan']['dimensions']),
        pair_sensitivity=pair_sensitivity(configurations,generated['plan']['dimensions']),
        coverage='all_planned_configurations_verified' if all(r['status']=='completed' for r in configurations) else 'partial_or_rejected_configurations',
        limitations=['Training/development search only. The registered tuning and final segments are not evaluated or exposed by this job.',
            'Every generated configuration, invalid combination, normalized duplicate and accepted execution/failure remains recorded. Invalid choices are never silently replaced.',
            'Valid configurations become immutable saved research versions; choosing the reported best candidate does not lock a final test or deploy a strategy.',
            'Selection uses predeclared net-risk criteria and gates. No eligible result means no selected candidate, not a substitute score.',
            'Sensitivity means summarize only tested successful configurations; they are not independent observations, causal parameter effects or robustness proof.',
            'Grid/random configurations are fixed at acceptance; Bayesian proposals use only earlier eligible training scores within the fixed recorded acquisition pool.',
            'Bayesian posterior uncertainty describes the surrogate, not confidence in future profitability. Numeric geometry and categorical mismatch are declared modeling assumptions.',
            'Multiple-testing correction, untouched prospective validation and complete parameter-stability analysis remain required work.'])
    if request.robust_region is not None:
        stability=analyze_stability(configurations,generated['plan']['dimensions'],request.selection,request.robust_region)
        result['stability']=stability
        selection.update(pointwise_selected=selection['selected'],pointwise_selected_score=selection['selected_score'],
            selected=stability['selected'],selected_score=stability['selected_score'],tie_policy=stability['tie_policy'],
            scoring='Worst objective across the complete tested local neighborhood; '+selection['scoring'])
        result['limitations']+=stability['limitations']
    return result


def bayesian_observation(row,selection):
    if row['status']!='completed':return None
    scored=choose_training_candidate(training_rows([row]),selection)['candidates'][0]
    if not scored['eligible']:return None
    return dict(cartesian_rank=row['cartesian_rank'],score=scored['score'],training_request_id=row['request_id'],run_hash=row['run_hash'])


def execute_optimizer(stored,request,generated):
    if generated['method']!='bayesian':
        return optimizer_result([execute_configuration(stored,request,p) for p in generated['candidates']],request,generated)
    configurations=[];observations=[];attempted=[];seen={}
    definition=StrategyDefinition.model_validate(get_version(request.base_strategy.strategy_id,request.base_strategy.version)['definition'])
    for index in range(1,request.search.max_candidates+1):
        proposal=propose_bayesian(generated,observations,attempted)
        planned=candidate_at_rank(definition,request.search.dimensions,proposal['cartesian_rank'],index,seen)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            owner=next((j for j in optimizer_jobs(events(db,stored['study_id'])) if j['request_id']==request.request_id),None)
            if not owner or owner['status']!='running':raise LedgerError('Bayesian parent is not active')
            append_event(db,stored['study_id'],'optimizer_proposed_'+request.request_id+'_'+str(index),'optimizer_proposed',
                dict(request_id=request.request_id,proposal=proposal,configuration=planned));db.commit()
        row=execute_configuration(stored,request,planned);row['proposal']=proposal;configurations.append(row)
        attempted.append(proposal['cartesian_rank'])
        observed=bayesian_observation(row,request.selection)
        if observed:observations.append(observed)
    return optimizer_result(configurations,request,generated)


def optimizer_request_hash(request):
    payload=request.model_dump(mode='json')
    if request.robust_region is None:payload.pop('robust_region') # Preserve accepted legacy request identities.
    if request.inference_protocol is None:payload.pop('inference_protocol')
    return digest(payload)


def optimizer_input(stored,request,base,generated):
    wanted=dict(request_id=request.request_id,request_hash=optimizer_request_hash(request),base_strategy=candidate_identity(base),
        study_id=stored['study_id'],base_definition=base['definition'],
        search=generated,selection_policy=request.selection.model_dump(mode='json'),engine=generated['engine'],engines=engines(),
        execution_window=stored['manifest']['partitions']['train'],scope='Registered training segment only; tuning/final excluded',
        frozen_training_datasets=prefix_datasets(stored['private']['datasets'],stored['manifest']['partitions']['train']['end']),
        execution_assumptions=stored['private']['execution'])
    if request.robust_region is not None:
        wanted.update(robust_region=request.robust_region.model_dump(mode='json'),stability_engine=STABILITY_ENGINE)
    if request.inference_protocol is not None:
        preflight_protocol(request.inference_protocol, generated['planned_candidates'], wanted['execution_window']['bars'])
        wanted['inference_protocol']=bind_protocol(request.inference_protocol)
    return wanted


def verify_optimizer_protocol(job):
    if job.get('inference_protocol') is None:return None
    plan=verify_protocol(job['inference_protocol'])
    request=OptimizerRequest(request_id=job['request_id'],
        base_strategy={k:job['base_strategy'][k] for k in ('strategy_id','version')},search=job['search']['plan'],
        selection=job['selection_policy'],robust_region=job.get('robust_region'),inference_protocol=plan)
    if optimizer_request_hash(request)!=job['request_hash']:raise LedgerError('Source request identity differs from its predeclared statistical protocol')
    return plan


@quant_router.post('/validation/studies/{study_id}/optimizer')
def create_optimizer_job(study_id:str,request:OptimizerRequest):
    base=get_version(request.base_strategy.strategy_id,request.base_strategy.version)
    definition=StrategyDefinition.model_validate(base['definition']);request_hash=optimizer_request_hash(request)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');stored=stored_study(db,study_id);history=events(db,study_id)
            existing=next((j for j in optimizer_jobs(history) if j['request_id']==request.request_id),None)
            if existing:
                db.rollback()
                if existing['request_hash']!=request_hash:raise HTTPException(409,'Optimizer request ID conflicts with its registered plan')
                return existing
            check_engines(stored)
            if any(e['kind']=='selection_locked' for e in history):raise HTTPException(409,'Final candidate selection is locked; new parameter searches are prohibited')
            if research_is_running(history):raise HTTPException(409,'Accepted study research is still running')
            if len(optimizer_jobs(history))>=10:raise HTTPException(422,'Study parameter-search job budget is exhausted')
            compatible_candidate(stored['manifest'],stored['private']['datasets'],definition)
            generated=prepare_bayesian(definition,request.search) if request.search.method=='bayesian' else generate_candidates(definition,request.search)
            valid=request.search.max_candidates if request.search.method=='bayesian' else sum(c['status']=='valid' for c in generated['candidates'])
            if len(trial_states(history))+valid>100:raise HTTPException(422,'Search exceeds remaining accepted-trial study budget')
            if valid*stored['manifest']['partitions']['train']['bars']*len(definition.symbols)>20000:
                raise HTTPException(422,'Search work exceeds 20000 symbol-candles')
            wanted=optimizer_input(stored,request,base,generated)
            append_event(db,study_id,'optimizer_started_'+request.request_id,'optimizer_started',wanted);db.commit()
        try:result=execute_optimizer(stored,request,generated)
        except Exception as error:terminal=dict(request_id=request.request_id,status='failed',error=str(error) or type(error).__name__)
        else:terminal=dict(request_id=request.request_id,status='completed',result=result)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE');append_event(db,study_id,'optimizer_finished_'+request.request_id,'optimizer_finished',terminal);db.commit()
        return get_optimizer_job(study_id,request.request_id)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.post('/validation/studies/{study_id}/optimizer/{request_id}/replay')
def replay_optimizer(study_id:str,request_id:str):
    job=get_optimizer_job(study_id,request_id)
    if job['status']!='completed':raise HTTPException(409,'A completed search is required for verification')
    verified=[c for c in job['result']['configurations'] if c['status']=='completed']
    if not verified:raise HTTPException(409,'Search has no verified execution configurations to replay')
    expected_engine=BAYESIAN_ENGINE if job['search']['method']=='bayesian' else SEARCH_ENGINE
    if job['engine']!=expected_engine or job['engines']!=engines():raise HTTPException(409,'Research engines changed; preserve this evidence and create a new experiment')
    if job.get('robust_region') is not None and job.get('stability_engine')!=STABILITY_ENGINE:
        raise HTTPException(409,'Parameter stability engine changed; create a new experiment')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        verify_optimizer_protocol(job)
        definition=StrategyDefinition.model_validate(job['base_definition'])
        if job['search']['method']=='bayesian':
            regenerated=prepare_bayesian(definition,BayesianSearchPlan.model_validate(job['search']['plan']))
        else:regenerated=generate_candidates(definition,ParameterSearchPlan.model_validate(job['search']['plan']))
        if regenerated!=job['search']:raise HTTPException(409,'Generated configurations differ from the registered search')
        planned=verify_bayesian_proposals(job,definition) if job['search']['method']=='bayesian' else {c['index']:c for c in job['search']['candidates']}
        if job.get('robust_region') is not None:verify_stability_result(job,planned)
        with closing(validation_db()) as db:stored=stored_study(db,study_id)
        private=dict(datasets=job['frozen_training_datasets'],execution=job['execution_assumptions'])
        for row in verified:
            ref=row['candidate'];candidate=dict(**ref,definition=planned[row['index']]['definition'])
            replay=evaluate_window(study_id,private,stored['manifest'],candidate,job['execution_window'],
                'optimizer_'+request_id+'_'+str(row['index']),
                'Parameter-search training evidence only. Tuning and final segments remain excluded; repeated search is not independent validation.')
            original=get_validation_trial(study_id,row['request_id'])['result']
            for key in ('run_hash','settings','portfolio','equity_curve','decisions','execution_groups','order_events','positions','risk_events','audit','reconciliation'):
                if replay['run'][key]!=original['run'][key]:raise HTTPException(409,'Candidate replay differs: '+str(row['index'])+' '+key)
            if replay['performance']!=original['performance']:raise HTTPException(409,'Candidate performance replay differs: '+str(row['index']))
        return dict(status='verified',request_id=request_id,configurations_verified=len(verified),
            source='Stored training prefixes and definitions; no provider calls or new strategy versions',
            limitation='Invalid/duplicate metadata regenerated exactly. Failed execution attempts remain recorded; their external failure conditions are not certified replayed.')
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


def verify_bayesian_proposals(job,definition):
    plan=BayesianSearchPlan.model_validate(job['search']['plan']);policy=TrainingSelection.model_validate(job['selection_policy'])
    proposals=job['proposals'];rows=job['result']['configurations'];observations=[];attempted=[];seen={};planned={}
    if len(proposals)!=plan.max_candidates or len(rows)!=len(proposals):raise HTTPException(409,'Bayesian proposal coverage differs from the accepted budget')
    with closing(validation_db()) as db:history=events(db,job['study_id'])
    for index,(record,row) in enumerate(zip(proposals,rows),1):
        proposal=propose_bayesian(job['search'],observations,attempted)
        candidate=candidate_at_rank(definition,plan.dimensions,proposal['cartesian_rank'],index,seen)
        if record['proposal']!=proposal or record['configuration']!=candidate or row.get('proposal')!=proposal:
            raise HTTPException(409,'Bayesian causal proposal differs at configuration '+str(index))
        for key in ('index','cartesian_rank','assignments','content_hash','duplicate_of'):
            if row.get(key)!=candidate.get(key):raise HTTPException(409,'Bayesian candidate metadata differs: '+str(index))
        if candidate['status']=='valid':
            trial=get_validation_trial(job['study_id'],row['request_id'])
            expected={k:v for k,v in candidate.items() if k!='definition'}
            expected.update(status=trial['status'],candidate=trial['candidate'],request_id=trial['request_id'],proposal=proposal)
            if trial['status']=='completed':expected.update(summary=trial['summary'],trades=trial['trades'],run_hash=trial['run_hash'])
            else:expected['error']=trial.get('error','No verified execution result')
            if row!=expected:raise HTTPException(409,'Bayesian outcome differs from its committed trial')
            started=next(e['sequence'] for e in history if e['event_key']=='started_'+row['request_id'])
            finished=next(e['sequence'] for e in history if e['event_key']=='finished_'+row['request_id'])
            if not record['sequence']<started<finished or index<len(proposals) and finished>=proposals[index]['sequence']:
                raise HTTPException(409,'Bayesian proposal/outcome chronology is invalid')
        elif row!={**{k:v for k,v in candidate.items() if k!='definition'},'proposal':proposal}:
            raise HTTPException(409,'Bayesian rejected candidate differs from its declaration')
        planned[index]=candidate;attempted.append(proposal['cartesian_rank'])
        observed=bayesian_observation(row,policy)
        if observed:observations.append(observed)
    request=OptimizerRequest(request_id=job['request_id'],base_strategy={k:job['base_strategy'][k] for k in ('strategy_id','version')},search=plan,selection=policy,robust_region=job.get('robust_region'))
    if optimizer_result(rows,request,job['search'])!=job['result']:raise HTTPException(409,'Bayesian result summary differs')
    return planned


def verify_stability_result(job,planned):
    rows=job['result']['configurations']
    if len(rows)!=len(planned):raise HTTPException(409,'Stability configuration coverage differs from its accepted plan')
    for row,accepted in zip(rows,planned.values()):
        expected={k:v for k,v in accepted.items() if k!='definition'}
        if accepted['status']=='valid':
            trial=get_validation_trial(job['study_id'],row['request_id'])
            if trial['candidate']['content_hash']!=accepted['content_hash']:raise HTTPException(409,'Stability trial candidate identity differs')
            expected.update(status=trial['status'],candidate=trial['candidate'],request_id=trial['request_id'])
            if trial['status']=='completed':expected.update(summary=trial['summary'],trades=trial['trades'],run_hash=trial['run_hash'])
            else:expected['error']=trial.get('error','No verified execution result')
        if 'proposal' in row:expected['proposal']=row['proposal'] # Causal proposal verified separately above.
        if row!=expected:raise HTTPException(409,'Stability input differs from its authoritative trial evidence')
    request=OptimizerRequest(request_id=job['request_id'],base_strategy={k:job['base_strategy'][k] for k in ('strategy_id','version')},
        search=job['search']['plan'],selection=job['selection_policy'],robust_region=job['robust_region'])
    if optimizer_result(rows,request,job['search'])!=job['result']:raise HTTPException(409,'Stability analysis or selection differs from the accepted evidence')
