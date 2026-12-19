"""Append-only study manifests and accepted trial/selection/reveal events."""
from contextlib import closing
import json

from fastapi import HTTPException

from app.quant.api import service
from app.quant.market_data import encoded,utc_ms,INTERVAL_MS


def validation_db():
    db=service().store.connect()
    db.executescript('''CREATE TABLE IF NOT EXISTS quant_validation_studies (
        study_id TEXT PRIMARY KEY, created INTEGER NOT NULL, request_hash TEXT NOT NULL,
        manifest TEXT NOT NULL, private_data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS quant_validation_events (
        study_id TEXT NOT NULL, sequence INTEGER NOT NULL, event_key TEXT NOT NULL,
        kind TEXT NOT NULL, created INTEGER NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(study_id,sequence), UNIQUE(study_id,event_key));
        CREATE TABLE IF NOT EXISTS quant_validation_results (
        study_id TEXT NOT NULL, request_id TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(study_id,request_id));
        CREATE TRIGGER IF NOT EXISTS immutable_validation_study_update BEFORE UPDATE ON quant_validation_studies
        BEGIN SELECT RAISE(ABORT,'Validation studies are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_validation_study_delete BEFORE DELETE ON quant_validation_studies
        BEGIN SELECT RAISE(ABORT,'Validation studies are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_validation_event_update BEFORE UPDATE ON quant_validation_events
        BEGIN SELECT RAISE(ABORT,'Validation events are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_validation_event_delete BEFORE DELETE ON quant_validation_events
        BEGIN SELECT RAISE(ABORT,'Validation events are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_validation_result_update BEFORE UPDATE ON quant_validation_results
        BEGIN SELECT RAISE(ABORT,'Validation results are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_validation_result_delete BEFORE DELETE ON quant_validation_results
        BEGIN SELECT RAISE(ABORT,'Validation results are immutable'); END;''')
    return db


def stored_study(db,study_id):
    row=db.execute('SELECT * FROM quant_validation_studies WHERE study_id=?',(study_id,)).fetchone()
    if row is None:raise HTTPException(404,'Validation study not found')
    return dict(study_id=row[0],created=row[1],request_hash=row[2],manifest=json.loads(row[3]),private=json.loads(row[4]))


def events(db,study_id):
    return [dict(sequence=r[0],event_key=r[1],kind=r[2],created=r[3],payload=json.loads(r[4])) for r in
        db.execute('SELECT sequence,event_key,kind,created,payload FROM quant_validation_events WHERE study_id=? ORDER BY sequence',(study_id,))]


def append_event(db,study_id,event_key,kind,payload):
    sequence=db.execute('SELECT COALESCE(MAX(sequence),0)+1 FROM quant_validation_events WHERE study_id=?',(study_id,)).fetchone()[0]
    db.execute('INSERT INTO quant_validation_events VALUES(?,?,?,?,?,?)',(study_id,sequence,event_key,kind,utc_ms(),encoded(payload)))


def trial_states(history):
    trials={}
    for event in history:
        if event['kind'] in ('trial_started','holdout_started'):
            payload=event['payload'];trials[payload['request_id']]=dict(**payload,status='running',created=event['created'])
        elif event['kind'] in ('trial_finished','holdout_finished'):
            payload=event['payload'];trials[payload['request_id']].update(payload,completed=event['created'])
    return list(trials.values())


def walk_forward_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='walkforward_started':jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'])
        elif event['kind']=='walkforward_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


def optimizer_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='optimizer_started':
            jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'])
            if payload['search']['method']=='bayesian':jobs[payload['request_id']]['proposals']=[]
        elif event['kind']=='optimizer_proposed':
            jobs[payload['request_id']]['proposals'].append(dict(**payload,sequence=event['sequence'],created=event['created']))
        elif event['kind']=='optimizer_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


def parameter_walk_forward_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='parameter_walkforward_started':
            jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'],selections=[])
        elif event['kind']=='parameter_walkforward_selection':
            jobs[payload['parent_job']]['selections'].append(dict(**payload,sequence=event['sequence'],created=event['created']))
        elif event['kind']=='parameter_walkforward_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


def scenario_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='scenario_started':jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'])
        elif event['kind']=='scenario_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


def stress_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='stress_started':jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'])
        elif event['kind']=='stress_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


TERMINAL_KINDS={'trial_started':'trial_finished','holdout_started':'holdout_finished','walkforward_started':'walkforward_finished',
    'optimizer_started':'optimizer_finished','parameter_walkforward_started':'parameter_walkforward_finished','scenario_started':'scenario_finished',
    'stress_started':'stress_finished','mean_evidence_started':'mean_evidence_finished','multiple_testing_started':'multiple_testing_finished'}
INTERRUPTED='Interrupted: the server stopped before this job finished; no result was recorded. Submit a new request ID to retry.'


def reconcile_interrupted(db):
    """Close jobs left unresolved by a stopped process with an append-only 'failed' terminal event.

    Must run only at process start, before requests are served: these jobs execute inside a
    request, so none can still be running. Assumes a single API process per database.
    """
    closed=[]
    db.execute('BEGIN IMMEDIATE')
    try:
        for (study_id,) in db.execute('SELECT study_id FROM quant_validation_studies ORDER BY study_id').fetchall():
            history=events(db,study_id);open_jobs={}
            for event in history:
                kind=event['kind'];request_id=event['payload'].get('request_id')
                if kind in TERMINAL_KINDS:open_jobs[(TERMINAL_KINDS[kind],request_id)]=event
                elif (kind,request_id) in open_jobs:del open_jobs[(kind,request_id)]
            for (finished,request_id),started in open_jobs.items():
                append_event(db,study_id,f'{finished}_{request_id}_interrupted',finished,dict(request_id=request_id,status='failed',error=INTERRUPTED,interrupted=True))
                closed.append(dict(study_id=study_id,kind=finished,request_id=request_id,started=started['created']))
        db.commit()
    except Exception:db.rollback();raise
    return closed


def research_is_running(history):
    return any(s['status']=='running' for s in trial_states(history)+walk_forward_jobs(history)+optimizer_jobs(history)+parameter_walk_forward_jobs(history)+scenario_jobs(history)+stress_jobs(history)+multiple_testing_jobs(history)+mean_evidence_jobs(history))


def mean_evidence_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='mean_evidence_started':jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'])
        elif event['kind']=='mean_evidence_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


def multiple_testing_jobs(history):
    jobs={}
    for event in history:
        payload=event['payload']
        if event['kind']=='multiple_testing_started':jobs[payload['request_id']]=dict(**payload,status='running',created=event['created'])
        elif event['kind']=='multiple_testing_finished':jobs[payload['request_id']].update(payload,completed=event['created'])
    return list(jobs.values())


def public_study(stored,history):
    trials=[]
    for trial in trial_states(history):
        row={k:v for k,v in trial.items() if k!='result'}
        if trial.get('result'):
            report=trial['result']['performance'];row.update(summary=report['summary'],trades=report['trades'],run_hash=report['run_hash'])
        trials.append(row)
    selected=next((e['payload'] for e in history if e['kind']=='selection_locked'),None)
    exposed=any(e['kind']=='holdout_started' for e in history)
    return dict(study_id=stored['study_id'],created=stored['created'],manifest=stored['manifest'],selection=selected,
        holdout_state='exposed' if exposed else 'locked_candidate_not_revealed' if selected else 'sealed',trials=trials,
        mean_evidence_jobs=[dict(request_id=j['request_id'],status=j['status'],created=j['created'],engine=j['engine'],
            source_optimizer_id=j['source_optimizer_id'],protocol_hash=j['inference_protocol']['protocol_hash'],error=j.get('error')) for j in mean_evidence_jobs(history)],
        multiple_testing_jobs=[dict(request_id=j['request_id'],status=j['status'],created=j['created'],engine=j['engine'],
            source_optimizer_id=j['source_optimizer_id'],source_scope=j.get('source_scope','optimizer'),error=j.get('error')) for j in multiple_testing_jobs(history)],
        stress_jobs=[dict(request_id=j['request_id'],status=j['status'],created=j['created'],engine=j['engine'],source_trial_id=j['source_trial_id'],
            planned_cases=j['generated']['planned_cases'],verified_cases=j.get('result',{}).get('verified_cases'),
            baseline_reproduced=j.get('result',{}).get('baseline_reproduced'),error=j.get('error')) for j in stress_jobs(history)],
        scenario_jobs=[dict(request_id=j['request_id'],status=j['status'],created=j['created'],engine=j['engine'],source_trial_id=j['source_trial_id'],
            method_states=[dict(method=m['method'],status=m['status'],reason=m['reason']) for m in j.get('result',{}).get('methods',[])],error=j.get('error')) for j in scenario_jobs(history)],
        parameter_walk_forward_jobs=[dict(request_id=j['request_id'],status=j['status'],created=j['created'],engine=j['engine'],
            method=j['search']['method'],folds=j['window_plan']['folds'],verified_forward_folds=j.get('result',{}).get('verified_forward_folds'),
            error=j.get('error')) for j in parameter_walk_forward_jobs(history)],
        walk_forward_jobs=walk_forward_jobs(history),optimizer_jobs=[dict(
            request_id=j['request_id'],status=j['status'],created=j['created'],engine=j['engine'],base_strategy=j['base_strategy'],
            method=j['search']['method'],planned_candidates=j['search']['planned_candidates'],
            verified_configurations=j.get('result',{}).get('verified_configurations'),
            selected=j.get('result',{}).get('selection',{}).get('selected'),error=j.get('error')) for j in optimizer_jobs(history)])


def read_public_study(study_id):
    with closing(validation_db()) as db:
        stored=stored_study(db,study_id);return public_study(stored,events(db,study_id))


def known_outcome_overlap(db,manifest):
    """Evidence of prior evaluated outcomes, never proof that other data was unseen."""
    rows=[];frame=manifest['timeframe'];duration=INTERVAL_MS[frame]
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_backtests'").fetchone():
        rows.extend(db.execute("SELECT run_hash,json_extract(result,'$.settings.definition.symbols'),json_extract(result,'$.equity_curve[0].time'),json_extract(result,'$.equity_curve[#-1].time') FROM quant_backtests WHERE json_extract(result,'$.settings.definition.product')=? AND json_extract(result,'$.settings.definition.timeframe')=? ORDER BY created DESC LIMIT 500",(manifest['product'],frame)).fetchall())
    rows.extend(db.execute("SELECT request_id,json_extract(result,'$.run.settings.definition.symbols'),json_extract(result,'$.run.equity_curve[0].time'),json_extract(result,'$.run.equity_curve[#-1].time') FROM quant_validation_results WHERE json_extract(result,'$.run.settings.definition.product')=? AND json_extract(result,'$.run.settings.definition.timeframe')=? LIMIT 500",(manifest['product'],frame)).fetchall())
    bounds=manifest['partitions']['holdout'];overlaps=[]
    for reference,symbols,first_end,last_end in rows:
        if first_end is not None and last_end is not None and first_end-duration<bounds['end'] and last_end>bounds['start'] and set(json.loads(symbols))&set(manifest['symbols']):
            overlaps.append(reference)
    return dict(known_overlapping_evaluations=len(overlaps),examples=overlaps[:20],
        coverage='Latest 500 matching backtests and up to 500 stored validation outcomes with the same product/frame; public charts, other frames and external viewing are not audited')
