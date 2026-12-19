"""Immutable repeated-testing audits of recorded optimizer training families."""
from contextlib import closing
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, model_validator

from app.quant.api import quant_router
from app.quant.bayesian_search import BAYESIAN_ENGINE
from app.quant.experiment_coverage import study_training_source
from app.quant.labs_api import _slots
from app.quant.multiple_testing import (MULTIPLE_TESTING_ENGINE, MultipleTestingPlan,
                                        analyze_multiple_testing, unavailable)
from app.quant.parameter_search import SEARCH_ENGINE
from app.quant.portfolio_ledger import LedgerError, digest
from app.quant.scenario_api import training_source
from app.quant.strategy_rules import StrictModel
from app.quant.validation_api import check_engines
from app.quant.validation_registry import (append_event, events, multiple_testing_jobs, optimizer_jobs,
                                           research_is_running, stored_study, trial_states, validation_db)


class MultipleTestingRequest(StrictModel):
    request_id: str = Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    source_optimizer_id: str | None = Field(default=None, min_length=1, max_length=80)
    source_scope: Literal['optimizer', 'study_training'] = 'optimizer'
    plan: MultipleTestingPlan = Field(default_factory=MultipleTestingPlan)

    @model_validator(mode='after')
    def source_contract(self):
        if (self.source_scope == 'optimizer') != (self.source_optimizer_id is not None):
            raise ValueError('Optimizer scope requires an optimizer ID; whole-study scope must not select a subset')
        return self


def request_identity(request):
    body = request.model_dump(mode='json')
    if request.source_scope == 'optimizer':
        body.pop('source_scope')  # Preserve all accepted legacy request hashes/replays.
    return digest(body)


def request_source(db, stored, history, request):
    return (study_training_source(db, stored, history) if request.source_scope == 'study_training'
            else family_source(db, stored, history, request.source_optimizer_id))


def family_source(db, stored, history, source_id):
    owner = next((j for j in optimizer_jobs(history) if j['request_id'] == source_id), None)
    if owner is None:
        raise HTTPException(404, 'Source optimizer not found')
    if owner['status'] != 'completed':
        raise HTTPException(409, 'A completed source optimizer is required; unresolved attempts remain unresolved')
    expected_engine = BAYESIAN_ENGINE if owner['search']['method'] == 'bayesian' else SEARCH_ENGINE
    if owner['engine'] != expected_engine:
        raise HTTPException(409, 'Source optimizer engine changed; preserve the existing audit')
    rows = owner['result']['configurations']
    trials = trial_states(history)
    panel = []
    sources = []
    attempts = []
    for row in rows:
        attempts.append({k:row[k] for k in ('index', 'status', 'content_hash', 'request_id', 'error', 'duplicate_of') if k in row})
        if row['status'] != 'completed':
            continue
        state = next((t for t in trials if t['request_id'] == row['request_id']), None)
        if state is None or state.get('parent_job') != source_id or state['partition'] != 'optimizer_train':
            raise HTTPException(409, 'Optimizer child is not owned by the accepted training family')
        if state['candidate']['content_hash'] != row['content_hash'] or state['run_hash'] != row['run_hash']:
            raise HTTPException(409, 'Optimizer candidate/run differs from its accepted child')
        source = training_source(db, stored, history, row['request_id'])
        if source['source_execution_window'] != owner['execution_window']:
            raise HTTPException(409, 'Family candidates must use the identical accepted execution window')
        panel.append(dict(candidate_id=row['content_hash'], equity=source['source_equity']))
        sources.append(source)
    # Retain every attempted slot, including invalid/duplicate/failure. Conservative
    # gating avoids making their absence from a numerical matrix look complete.
    complete = len(rows) == owner['search']['planned_candidates'] and all(r['status'] == 'completed' for r in rows)
    # Bayesian proposals were chosen from prior outcomes of this same period;
    # they are not the fixed candidate family required for this CSCV diagnostic.
    fixed = owner['search']['method'] in ('grid', 'random')
    audit = [dict(request_id=t['request_id'], partition=t['partition'], status=t['status'],
                  candidate=t['candidate'], parent_job=t.get('parent_job')) for t in trials]
    searches = [dict(request_id=j['request_id'], method=j['search']['method'], status=j['status'],
                     planned_slots=j['search']['planned_candidates'],
                     recorded_outcomes=[dict(index=r['index'], status=r['status'])
                                        for r in j.get('result', {}).get('configurations', [])]) for j in optimizer_jobs(history)]
    return dict(source_optimizer_id=source_id, source_method=owner['search']['method'],
                source_optimizer_result_hash=digest(owner['result']), source_request_hash=owner['request_hash'],
                source_execution_window=owner['execution_window'], interval=stored['manifest']['timeframe'],
                attempts=attempts, source_candidates=sources, candidate_panel=panel,
                complete_recorded_family=complete, fixed_family=fixed,
                recorded_trial_audit=audit, recorded_search_audit=searches,
                prior_exposure=stored['manifest']['prior_data_exposure'],
                coverage_scope='One recorded optimizer family. All local trial metadata and optimizer slot outcomes through acceptance are listed; other studies, external research and unseen experiments are not certified complete.')


def calculate(source, plan):
    if source.get('pool_unavailable_reason'):
        reason = source['pool_unavailable_reason']
        return dict(engine=MULTIPLE_TESTING_ENGINE, selected_candidate=None,
                    deflated_sharpe=unavailable(reason), pbo=unavailable(reason, folds=[]),
                    limitations=[source['coverage_scope']])
    if len(source['candidate_panel']) < 2:
        return dict(engine=MULTIPLE_TESTING_ENGINE, selected_candidate=None,
                    deflated_sharpe=unavailable('At least two completed candidate series are required; all attempt outcomes remain recorded'),
                    pbo=unavailable('At least two completed candidate series are required', folds=[]),
                    limitations=[source['coverage_scope']])
    result = analyze_multiple_testing(source['candidate_panel'], source['interval'], plan,
                                     complete_family=source['complete_recorded_family'])
    if not source['fixed_family']:
        reason = source.get('inference_unavailable_reason') or 'Adaptive Bayesian candidates used outcomes from this period; fixed-family DSR/CSCV inference is unavailable'
        result['deflated_sharpe'] = unavailable(reason)
        result['pbo'] = unavailable(reason, folds=[])
    return result


@quant_router.get('/validation/studies/{study_id}/experiment-coverage')
def get_experiment_coverage(study_id: str):
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, 'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            # A consistent snapshot prevents concurrent acceptance from making
            # new metadata pair with old financial-result visibility.
            db.execute('BEGIN')
            stored = stored_study(db, study_id)
            history = events(db, study_id)
            source = study_training_source(db, stored, history)
            return dict(study_id=study_id, history_through_sequence=max((e['sequence'] for e in history), default=0), **source)
    except LedgerError as error:
        raise HTTPException(422, str(error)) from None
    finally:
        _slots.release()


@quant_router.get('/validation/studies/{study_id}/multiple-testing/{request_id}')
def get_multiple_testing_job(study_id: str, request_id: str):
    with closing(validation_db()) as db:
        stored_study(db, study_id)
        job = next((j for j in multiple_testing_jobs(events(db, study_id)) if j['request_id'] == request_id), None)
    if job is None:
        raise HTTPException(404, 'Multiple-testing audit not found')
    return job


@quant_router.post('/validation/studies/{study_id}/multiple-testing')
def create_multiple_testing_job(study_id: str, request: MultipleTestingRequest):
    request_hash = request_identity(request)
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, 'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            stored = stored_study(db, study_id)
            history = events(db, study_id)
            previous = next((j for j in multiple_testing_jobs(history) if j['request_id'] == request.request_id), None)
            if previous:
                db.rollback()
                if previous['request_hash'] != request_hash:
                    raise HTTPException(409, 'Audit ID conflicts with its accepted source or policy')
                return previous
            check_engines(stored)
            if any(e['kind'] == 'selection_locked' for e in history):
                raise HTTPException(409, 'Final candidate is locked; new fitted diagnostics are prohibited')
            if research_is_running(history):
                raise HTTPException(409, 'Accepted research is still running')
            if len(multiple_testing_jobs(history)) >= 10:
                raise HTTPException(422, 'Study multiple-testing audit budget is exhausted')
            source = request_source(db, stored, history, request)
            wanted = dict(request_id=request.request_id, request_hash=request_hash, study_id=study_id,
                          engine=MULTIPLE_TESTING_ENGINE, plan=request.plan.model_dump(mode='json'),
                          history_through_sequence=max((e['sequence'] for e in history), default=0), **source)
            append_event(db, study_id, 'multiple_testing_started_' + request.request_id, 'multiple_testing_started', wanted)
            db.commit()
        try:
            result = calculate(source, request.plan)
        except Exception as error:
            terminal = dict(request_id=request.request_id, status='failed', error=str(error) or type(error).__name__)
        else:
            terminal = dict(request_id=request.request_id, status='completed', result=result)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            append_event(db, study_id, 'multiple_testing_finished_' + request.request_id, 'multiple_testing_finished', terminal)
            db.commit()
        return get_multiple_testing_job(study_id, request.request_id)
    except LedgerError as error:
        raise HTTPException(422, str(error)) from None
    finally:
        _slots.release()


@quant_router.post('/validation/studies/{study_id}/multiple-testing/{request_id}/replay')
def replay_multiple_testing_job(study_id: str, request_id: str):
    job = get_multiple_testing_job(study_id, request_id)
    if job['status'] != 'completed' or job['engine'] != MULTIPLE_TESTING_ENGINE:
        raise HTTPException(409, 'A completed audit under the current engine is required')
    request = MultipleTestingRequest(request_id=request_id, source_optimizer_id=job['source_optimizer_id'],
                                    source_scope=job.get('source_scope', 'optimizer'), plan=job['plan'])
    if request_identity(request) != job['request_hash']:
        raise HTTPException(409, 'Accepted diagnostic policy differs from its request identity')
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, 'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            stored = stored_study(db, study_id)
            # Later experiments cannot rewrite the accepted exposure snapshot.
            history = [e for e in events(db, study_id) if e['sequence'] <= job['history_through_sequence']]
            source = request_source(db, stored, history, request)
        if any(job.get(k) != v for k, v in source.items()):
            raise HTTPException(409, 'Accepted family or exposure snapshot differs from immutable evidence')
        if calculate(source, request.plan) != job['result']:
            raise HTTPException(409, 'Diagnostic replay differs from its accepted result')
        return dict(status='verified', request_id=request_id, candidate_series_verified=len(source['candidate_panel']),
                    scope='Diagnostic calculation and source-equity reconciliation only; strategy executions and sampling assumptions are not reverified',
                    source='Accepted training family and historical exposure cutoff; no providers, orders or new strategy versions')
    except LedgerError as error:
        raise HTTPException(422, str(error)) from None
    finally:
        _slots.release()
