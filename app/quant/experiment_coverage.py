"""Whole-study training census; metadata-only access to later outcomes.

No researcher-picked subset or intersected time window can make the census
complete. Repeated executions count as aliases only after exact reconciliation.
"""
from app.quant.multiple_testing import return_moments
from app.quant.bayesian_search import BAYESIAN_ENGINE
from app.quant.parameter_search import SEARCH_ENGINE
from app.quant.performance import number
from app.quant.portfolio_ledger import decimal_math, digest
from app.quant.scenario_api import training_source
from app.quant.validation_registry import (mean_evidence_jobs, multiple_testing_jobs, optimizer_jobs, parameter_walk_forward_jobs,
                                           scenario_jobs, stress_jobs, trial_states, walk_forward_jobs)

COVERAGE_ENGINE = 'study-training-experiment-census/1'
TRAINING = {'train', 'optimizer_train', 'walkforward_train'}


def search_slots(job, trials):
    """Include accepted but unfinished plans, even if their parent later failed."""
    rows = job.get('result', {}).get('configurations')
    if rows is None:
        rows = ([p['configuration'] for p in job.get('proposals', [])]
                if job['search']['method'] == 'bayesian' else job['search']['candidates'])
        owned = {t['configuration_index']:t for t in trials
                 if t.get('parent_job') == job['request_id'] and t['partition'] == 'optimizer_train'}
        recovered = []
        for row in rows:
            row = dict(row)
            if row['status'] == 'valid':
                trial = owned.get(row['index'])
                row.update(status=trial['status'] if trial else 'not_executed')
                if trial:
                    row.update(request_id=trial['request_id'], error=trial.get('error'))
            recovered.append(row)
        rows = recovered
    return [dict(origin='optimizer', parent_job=job['request_id'], **{
        k:row[k] for k in ('index', 'status', 'request_id', 'content_hash', 'duplicate_of', 'error') if k in row}) for row in rows]


@decimal_math
def source_moments(source):
    values = [number(p['equity']) for p in source['source_equity']]
    return return_moments([b / a - 1 for a, b in zip(values, values[1:])])


def study_training_source(db, stored, history):
    trials = trial_states(history)
    searches = optimizer_jobs(history)
    eligible = [t for t in trials if t['partition'] in TRAINING]
    auxiliary = [t for t in trials if t['partition'] == 'stress_train']
    attempts = []
    search_audit = []
    search_complete = True
    for job in searches:
        slots = search_slots(job, trials)
        attempts.extend(slots)
        supported = job['engine'] == (BAYESIAN_ENGINE if job['search']['method'] == 'bayesian' else SEARCH_ENGINE)
        complete = (supported and job['status'] == 'completed' and len(slots) == job['search']['planned_candidates']
                    and all(row['status'] == 'completed' for row in slots))
        search_complete = search_complete and complete
        search_audit.append(dict(request_id=job['request_id'], method=job['search']['method'], status=job['status'],
                                 planned_slots=job['search']['planned_candidates'], recorded_outcomes=slots,
                                 all_slots_verified=complete, engine_supported=supported))
    optimizer_ids = {j['request_id'] for j in searches}
    for t in eligible + auxiliary:
        if t['partition'] == 'optimizer_train' and t.get('parent_job') in optimizer_ids:
            continue  # The execution remains in the trial ledger; do not count its planned slot twice.
        attempts.append(dict(origin=t['partition'], index=len(attempts) + 1, request_id=t['request_id'],
                             status=t['status'], content_hash=t['candidate']['content_hash'],
                             parent_job=t.get('parent_job'), error=t.get('error')))
    sources = []
    groups = {}
    conflicts = []
    for trial in eligible:
        if trial['status'] != 'completed':
            continue
        # Authorize training metadata before any immutable result read. This
        # independently checks raw marks against performance and initial cash.
        source = training_source(db, stored, history, trial['request_id'])
        sources.append(source)
        context = dict(window=source['source_execution_window'], interval=source['interval'],
                       dataset_hashes=source['source_dataset_hashes'], engines=source['source_engines'],
                       initial_equity=source['source_equity'][0]['equity'])
        context_id = digest(context)
        group = groups.setdefault(context_id, dict(context_id=context_id, **context, candidates={}))
        content = source['source_candidate']['content_hash']
        alias = dict(request_id=trial['request_id'], source_role=trial['partition'],
                     candidate=source['source_candidate'], run_hash=source['source_run_hash'])
        if content not in group['candidates']:
            group['candidates'][content] = dict(candidate_id=content, equity=source['source_equity'],
                                               moments=source_moments(source), aliases=[alias])
        else:
            first = group['candidates'][content]
            if first['equity'] != source['source_equity']:
                conflicts.append(dict(context_id=context_id, content_hash=content,
                                      first_request_id=first['aliases'][0]['request_id'], request_id=trial['request_id']))
            first['aliases'].append(alias)
    ordered_groups = []
    for key in sorted(groups):
        group = groups[key]
        candidates = [group['candidates'][k] for k in sorted(group['candidates'])]
        ordered_groups.append(dict(**{k:v for k, v in group.items() if k != 'candidates'},
                                   candidates=candidates, unique_candidates=len(candidates),
                                   verified_executions=sum(len(c['aliases']) for c in candidates)))
    complete = bool(eligible) and search_complete and not auxiliary and not conflicts and all(t['status'] == 'completed' for t in eligible)
    parents = {t.get('parent_job') for t in eligible}
    owner = next((j for j in searches if parents == {j['request_id']}), None)
    fixed = (bool(eligible) and all(t['partition'] == 'optimizer_train' for t in eligible) and owner is not None
             and owner['engine'] == SEARCH_ENGINE and owner['status'] == 'completed' and owner['search']['method'] in ('grid', 'random'))
    pool_reason = None
    if len(ordered_groups) > 1:
        pool_reason = 'Training executions use different windows or frozen financial contexts; no intersection, concatenation or favorable subgroup is pooled'
    elif conflicts:
        pool_reason = 'Repeated executions of the same hypothesis/context have conflicting net equity; aliases are not certified'
    panel = ([dict(candidate_id=c['candidate_id'], equity=c['equity']) for c in ordered_groups[0]['candidates']]
             if len(ordered_groups) == 1 and not conflicts else [])
    audit = [dict(request_id=t['request_id'], partition=t['partition'], status=t['status'], candidate=t['candidate'],
                  parent_job=t.get('parent_job'), financial_use='audited_training_equity' if t['partition'] in TRAINING
                  else 'auxiliary_stress_not_pooled' if t['partition'] == 'stress_train' else 'metadata_only_non_training') for t in trials]
    jobs = []
    for kind, parse in [('walk_forward', walk_forward_jobs), ('parameter_walk_forward', parameter_walk_forward_jobs),
                        ('scenarios', scenario_jobs), ('stress', stress_jobs), ('multiple_testing', multiple_testing_jobs),
                        ('mean_evidence', mean_evidence_jobs)]:
        jobs.extend(dict(kind=kind, request_id=j['request_id'], status=j['status']) for j in parse(history))
    evidence = dict(attempts=attempts, context_groups=ordered_groups, conflicts=conflicts,
                    recorded_trial_audit=audit, recorded_search_audit=search_audit, recorded_research_jobs=jobs)
    return dict(source_scope='study_training', coverage_engine=COVERAGE_ENGINE, source_optimizer_id=None,
                source_method='study_training', source_evidence_hash=digest(evidence),
                interval=stored['manifest']['timeframe'], source_candidates=sources, candidate_panel=panel,
                complete_recorded_family=complete, fixed_family=fixed, pool_unavailable_reason=pool_reason,
                inference_unavailable_reason=None if fixed else 'Manual or sequential research history has no jointly predeclared fixed candidate family; fixed-family DSR/CSCV inference is unavailable',
                counts=dict(accepted_training_trials=len(eligible), verified_training_executions=len(sources),
                            unique_hypothesis_contexts=sum(g['unique_candidates'] for g in ordered_groups),
                            execution_aliases=len(sources) - sum(g['unique_candidates'] for g in ordered_groups),
                            financial_contexts=len(ordered_groups), optimizer_planned_slots=sum(j['search']['planned_candidates'] for j in searches),
                            optimizer_recorded_slots=sum(len(j['recorded_outcomes']) for j in search_audit),
                            auxiliary_stress_trials=len(auxiliary), metadata_only_later_trials=sum(t['partition'] not in TRAINING | {'stress_train'} for t in trials)),
                prior_exposure=stored['manifest']['prior_data_exposure'],
                prior_application_outcomes=stored['manifest'].get('prior_application_outcomes'),
                coverage_scope='Every accepted training execution and optimizer slot in this study through the accepted event cutoff; later outcomes are metadata only. Reconciled duplicate executions are aliases, not additional independent hypotheses. Other studies and external research are not certified complete.',
                **evidence)
