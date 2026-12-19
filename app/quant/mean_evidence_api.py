"""Persisted conditional mean evidence under a pre-outcome source protocol."""
from contextlib import closing

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router
from app.quant.labs_api import _slots
from app.quant.multiple_testing import unavailable
from app.quant.multiple_testing_api import family_source
from app.quant.optimizer_api import verify_optimizer_protocol
from app.quant.portfolio_ledger import LedgerError, digest
from app.quant.strategy_rules import StrictModel
from app.quant.studentized_mean import STUDENTIZED_ENGINE, analyze_studentized_mean
from app.quant.validation_api import check_engines
from app.quant.validation_registry import (append_event, events, mean_evidence_jobs, optimizer_jobs,
    research_is_running, stored_study, validation_db)

MEAN_EVIDENCE_ENGINE = 'immutable-studentized-mean-evidence/1'


class MeanEvidenceRequest(StrictModel):
    request_id: str = Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]{7,79}$')
    source_optimizer_id: str = Field(min_length=1, max_length=80)


def accepted_source(db, stored, history, source_id):
    owner = next((j for j in optimizer_jobs(history) if j['request_id'] == source_id), None)
    if owner is None:
        raise HTTPException(404, 'Source optimizer not found')
    plan = verify_optimizer_protocol(owner)
    if plan is None:
        raise HTTPException(422, 'Source has no pre-outcome inference protocol; post hoc settings cannot be declared retroactively')
    accepted = next(e for e in history if e['kind'] == 'optimizer_started' and e['payload']['request_id'] == source_id)
    children = [e for e in history if e['kind'] == 'trial_started' and e['payload'].get('parent_job') == source_id]
    if any(e['sequence'] <= accepted['sequence'] for e in children):
        raise HTTPException(409, 'Source protocol was not accepted before its child trials')
    source = family_source(db, stored, history, source_id)
    source['inference_protocol'] = owner['inference_protocol']
    source['protocol_accepted_sequence'] = accepted['sequence']
    source['source_snapshot_hash'] = digest(source)
    return source, plan


def calculate(source, plan):
    if not source['candidate_panel']:
        reason = 'No completed source series; every failed, invalid and duplicate attempt remains recorded'
        return dict(engine=STUDENTIZED_ENGINE, plan=plan.model_dump(mode='json'), candidates=[],
                    holm=unavailable(reason, hypotheses=[]),
                    calibration=dict(production_eligible=False, status='no_source_series'),
                    limitations=[source['coverage_scope'], 'No probability of future trading profit is estimated.'])
    return analyze_studentized_mean(source['candidate_panel'], source['interval'], plan,
        complete_family=source['complete_recorded_family'], fixed_family=source['fixed_family'])


@quant_router.get('/validation/studies/{study_id}/mean-evidence/{request_id}')
def get_mean_evidence(study_id: str, request_id: str):
    with closing(validation_db()) as db:
        stored_study(db, study_id)
        job = next((j for j in mean_evidence_jobs(events(db, study_id)) if j['request_id'] == request_id), None)
    if job is None:
        raise HTTPException(404, 'Mean-evidence job not found')
    return job


@quant_router.post('/validation/studies/{study_id}/mean-evidence')
def create_mean_evidence(study_id: str, request: MeanEvidenceRequest):
    request_hash = digest(request.model_dump(mode='json'))
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, 'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            stored = stored_study(db, study_id)
            history = events(db, study_id)
            previous = next((j for j in mean_evidence_jobs(history) if j['request_id'] == request.request_id), None)
            if previous:
                db.rollback()
                if previous['request_hash'] != request_hash:
                    raise HTTPException(409, 'Evidence ID conflicts with its accepted source')
                return previous
            check_engines(stored)
            if any(e['kind'] == 'selection_locked' for e in history):
                raise HTTPException(409, 'Final candidate is locked; new fitted diagnostics are prohibited')
            if research_is_running(history):
                raise HTTPException(409, 'Accepted research is still running')
            if len(mean_evidence_jobs(history)) >= 10:
                raise HTTPException(422, 'Study mean-evidence budget is exhausted')
            source, plan = accepted_source(db, stored, history, request.source_optimizer_id)
            wanted = dict(request_id=request.request_id, request_hash=request_hash, study_id=study_id,
                engine=MEAN_EVIDENCE_ENGINE, math_engine=STUDENTIZED_ENGINE,
                history_through_sequence=max((e['sequence'] for e in history), default=0), **source)
            append_event(db, study_id, 'mean_evidence_started_' + request.request_id, 'mean_evidence_started', wanted)
            db.commit()
        try:
            result = calculate(source, plan)
        except Exception as error:
            terminal = dict(request_id=request.request_id, status='failed', error=str(error) or type(error).__name__)
        else:
            terminal = dict(request_id=request.request_id, status='completed', result=result)
        with closing(validation_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            append_event(db, study_id, 'mean_evidence_finished_' + request.request_id, 'mean_evidence_finished', terminal)
            db.commit()
        return get_mean_evidence(study_id, request.request_id)
    except LedgerError as error:
        raise HTTPException(422, str(error)) from None
    finally:
        _slots.release()


@quant_router.post('/validation/studies/{study_id}/mean-evidence/{request_id}/replay')
def replay_mean_evidence(study_id: str, request_id: str):
    job = get_mean_evidence(study_id, request_id)
    if job['status'] != 'completed' or job['engine'] != MEAN_EVIDENCE_ENGINE or job['math_engine'] != STUDENTIZED_ENGINE:
        raise HTTPException(409, 'A completed job under the current evidence engines is required')
    request = MeanEvidenceRequest(request_id=request_id, source_optimizer_id=job['source_optimizer_id'])
    if digest(request.model_dump(mode='json')) != job['request_hash']:
        raise HTTPException(409, 'Accepted source differs from its request identity')
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, 'Two research studies are already running')
    try:
        with closing(validation_db()) as db:
            db.execute('BEGIN')
            stored = stored_study(db, study_id)
            history = [e for e in events(db, study_id) if e['sequence'] <= job['history_through_sequence']]
            source, plan = accepted_source(db, stored, history, request.source_optimizer_id)
        if any(job.get(k) != value for k, value in source.items()):
            raise HTTPException(409, 'Accepted training source, protocol or historical exposure differs')
        if calculate(source, plan) != job['result']:
            raise HTTPException(409, 'Mean-evidence replay differs from its accepted result')
        return dict(status='verified', request_id=request_id, candidate_series_verified=len(source['candidate_panel']),
            scope='Conditional diagnostic and training-equity reconciliation only; no prospective market validation or strategy execution replay',
            source='Accepted pre-outcome protocol, frozen training sources and historical cutoff; no providers, orders or new versions')
    except LedgerError as error:
        raise HTTPException(422, str(error)) from None
    finally:
        _slots.release()
