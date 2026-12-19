"""Render the goal task tracker without changing implementation/test claims.

Edit docs/strategy_lab_tasks.json after each task/subtask transition, update the
handoff/evidence where needed, then run this script. --check is read-only.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'docs'/'strategy_lab_tasks.json'
DESTINATION=ROOT/'PROGRESS.md'
HANDOFF=ROOT/'docs'/'STRATEGY_LAB_HANDOFF.md'
IMPL={'complete':1,'partial':.5,'pending':0,'blocked':0}
TEST={'verified':1,'partial':.5,'not_run':0,'blocked':0}


def status(task):
    if task.get('blocker') or task['implementation']=='blocked' or task['testing']=='blocked':return 'blocked'
    if task['implementation']=='complete' and task['testing']=='verified':return 'completed'
    if task['implementation']!='pending' or task['testing'] not in ('not_run','blocked'):return 'in-progress'
    return 'pending'


def escape(value):return str(value).replace('|','\\|').replace('\n','<br>')


def render(data):
    tasks=data['tasks'];groups=data['groups'];group_ids={g['id'] for g in groups};ids=set()
    if not {f'M{i:02}' for i in range(1,27)}<=group_ids:raise ValueError('All 26 modules must remain in the tracker')
    for task in tasks:
        if task['id'] in ids or task['group'] not in group_ids:raise ValueError('Duplicate/unknown task identity')
        ids.add(task['id'])
        if task['implementation'] not in IMPL or task['testing'] not in TEST or task['effort_points']<=0:raise ValueError('Invalid task state/weight')
        if task['testing']=='verified' and task['implementation'] not in ('complete','partial'):raise ValueError('Unimplemented feature cannot be marked verified')
        if status(task)=='completed' and not task.get('evidence'):raise ValueError('Completed task requires concrete evidence')
    counts=Counter(status(t) for t in tasks);weight=sum(t['effort_points'] for t in tasks)
    if data.get('goal_complete') and any(status(t)!='completed' for t in tasks):raise ValueError('Cannot claim goal completion while mandatory tasks remain open')
    implemented=sum(t['effort_points']*IMPL[t['implementation']] for t in tasks)
    tested=sum(t['effort_points']*TEST[t['testing']] for t in tasks)
    credited=sum(t['effort_points']*min(IMPL[t['implementation']],TEST[t['testing']]) for t in tasks)
    accepted=sum(t['effort_points'] for t in tasks if status(t)=='completed')
    remaining=weight-credited;low,high=data['workload_hours_per_remaining_point'];v=data['latest_verification']
    updated=datetime.fromisoformat(data['last_updated_utc'].replace('Z','+00:00'))
    local=updated.astimezone(timezone(timedelta(hours=5,minutes=30))).strftime('%Y-%m-%d %H:%M IST')
    lines=['# Strategy Lab — PROGRESS', '', f'Last updated: **{local}**.', '',
        f'**Goal: {data["goal_status"].upper()} / {"COMPLETE" if data.get("goal_complete") else "INCOMPLETE"}. Continue the existing implementation; do not restart or discard the worktree.**', '',
        f'**Estimated overall completion: {100*credited/weight:.1f}%** (planning estimate; partial scopes receive half credit).',
        f'Strictly completed and verified effort: **{100*accepted/weight:.1f}%**. Implementation coverage estimate: **{100*implemented/weight:.1f}%**; verification coverage estimate: **{100*tested/weight:.1f}%**.', '',
        f'Tracked scope: **26 modules + 5 cross-cutting workstreams, {len(tasks)} tasks/subtasks**.', '',
        '| Completed | In progress | Pending | Blocked |', '| ---: | ---: | ---: | ---: |',
        f'| {counts["completed"]} | {counts["in-progress"]} | {counts["pending"]} | {counts["blocked"]} |', '',
        '## Remaining workload estimate', '',
        f'- **{len(tasks)-counts["completed"]} open tasks/subtasks**, including partial and data-blocked work.',
        f'- **{remaining:g} remaining weighted effort points** out of {weight:g}. Weights reflect relative complexity, not file/line counts.',
        f'- Rough planning range: **{remaining*low:,.0f}–{remaining*high:,.0f} engineering-equivalent hours**, using the explicitly assumed {low}–{high} hours per remaining point. Confidence is low for advanced execution, data acquisition and production recovery.',
        '- This is **not an agent wall-clock ETA**. Model throughput, quota pauses, provider access, rework and acceptance failures can change it substantially. No finish time is promised.', '',
        '## Tracking rules and update procedure', '',
        '1. Completed means the named subtask is implemented **and** its stated scope is verified. An implemented-but-untested feature stays in progress.',
        '2. Partial means scoped functionality/evidence exists, while part of that requirement remains. It does not complete the whole parent module.',
        '3. Blocked rows name an external data dependency. They do not mean the entire goal is blocked; continue independent work.',
        '4. After **every completed task**, edit `docs/strategy_lab_tasks.json` with implementation/test states, evidence and any blocker change; update the handoff as needed; run `python scripts/update_progress.py`.',
        '5. Run `python scripts/update_progress.py --check` to verify the Markdown matches its task source. Do not change a test state to verified until its output was observed.',
        '6. Before marking the goal complete, every mandatory requirement and module acceptance gate must pass a current requirement-by-requirement audit. The percentage and green regression suite alone are not completion proof.', '',
        'Authoritative scope: [full specification](docs/STRATEGY_LAB_SPEC.md), [module acceptance criteria](docs/STRATEGY_LAB_ARCHITECTURE.md), [execution plan](docs/STRATEGY_LAB_EXECUTION_PLAN.md). Task source: [strategy_lab_tasks.json](docs/strategy_lab_tasks.json).', '',
        '## Latest observed verification', '',
        f'- Full regression: **{v["full_suite"]["passed"]} passed in {v["full_suite"]["seconds"]} seconds**.',
        f'- Walk-forward targeted tests: **{v["walk_forward_targeted"]["passed"]} passed in {v["walk_forward_targeted"]["seconds"]} seconds**.',
        f'- Walk-forward browser: **{v["walk_forward_browser"]["status"]}**, {v["walk_forward_browser"]["seconds"]} seconds; `{v["walk_forward_browser"]["artifact"]}`.',
        f'- Runtime checkpoint: {v["main_runtime"]}']
    if data.get('current_work'):
        checkpoint=data['current_work']
        resume=['## Resume from this checkpoint','',
            'Read this checkpoint first, then the task matrix and detailed handoff. Preserve the existing worktree and stored research data.','']
        for label,key in [('Current task','task'),('Implemented','implemented'),('Verified','verified'),
                          ('Still unverified','unverified'),('Next actions','next'),('Runtime and process state','runtime')]:
            resume.append(f'- **{label}:** {checkpoint[key]}')
        resume.append('')
        position=lines.index('## Remaining workload estimate')
        lines[position:position]=resume
    if v.get('optimizer_targeted'):
        check=v['optimizer_targeted'];lines.append(f'- Optimizer API: **{check["api_passed"]} passed in {check["api_seconds"]} seconds**; discrete generation: **{check["generation_passed"]} passed**.')
    for key,label in [('bayesian_core','Bayesian mathematical core'),('stability_core','Parameter-stability mathematical core'),('parameter_walk_forward_api','Per-fold parameter optimization API'),('scenario_core','Conditional scenario mathematical core'),('scenario_api','Conditional scenario API'),('stress_planning','Stress planning core'),('stress_regime_context_core','Original-baseline regime accounting'),('multiple_testing_core','Repeated-experiment mathematical core'),('multiple_testing_api','Repeated-experiment API initial targeted cases'),('multiple_testing_daily_api','Repeated-experiment daily execution positive-path test')]:
        if v.get(key):lines.append(f'- {label}: **{v[key]["passed"]} passed in {v[key]["seconds"]} seconds**.')
    if v.get('optimizer_browser'):
        check=v['optimizer_browser'];lines.append(f'- Last accepted optimizer browser: **{check["status"]}**; `{check.get("artifact","artifacts/strategy-optimizer/verification.json")}`.')
    if v.get('parameter_walk_forward_browser'):
        check=v['parameter_walk_forward_browser'];lines.append(f'- Per-fold optimization browser: **{check["status"]}**; `{check["artifact"]}`.')
    if v.get('scenario_browser'):
        check=v['scenario_browser'];lines.append(f'- Conditional scenario browser: **{check["status"]}**; `{check["artifact"]}`.')
    if v.get('stress_browser'):
        check=v['stress_browser'];lines.append(f'- Execution stress browser: **{check["status"]}**; `{check["artifact"]}`.')
    if v.get('multiple_testing_browser'):
        check=v['multiple_testing_browser'];lines.append(f'- Repeated-experiment browser: **{check["status"]}**; `{check["artifact"]}`.')
    if v.get('experiment_coverage_core'):
        check=v['experiment_coverage_core'];lines.append(f'- Whole-study coverage core: **{check["passed"]} passed in {check["seconds"]} seconds**.')
    if v.get('experiment_coverage_browser'):
        check=v['experiment_coverage_browser'];lines.append(f'- Whole-study coverage browser: **{check["status"]}**; `{check["artifact"]}`.')
    if v.get('mean_inference_core'):
        check=v['mean_inference_core'];lines.append(f'- Dependent-mean mathematical core: **{check["passed"]} passed in {check["seconds"]} seconds**.')
    if v.get('mean_inference_calibration'):
        check=v['mean_inference_calibration'];lines.append(f'- Original Normal/percentile calibration: **{check["status"]}**; `{check["artifact"]}`. Mathematical regression success does not establish calibration.')
    if v.get('studentized_mean_core'):
        check=v['studentized_mean_core'];lines.append(f'- ARCH-recipe studentized mathematical core: **{check["passed"]} passed in {check["seconds"]} seconds**.')
    if v.get('studentized_calibration'):
        check=v['studentized_calibration'];lines.append(f'- ARCH-recipe synthetic validation: **{check["status"]}**. Scope/certificate: `docs/studentized_mean_validation.json`; production/API/UI acceptance remains pending.')
    if v.get('inference_protocol'):
        check=v['inference_protocol'];lines.append(f'- Pre-outcome inference protocol: **{check["passed"]} passed in {check["seconds"]} seconds**. {check["scope"]}.')
    if v.get('mean_evidence_api'):
        check=v['mean_evidence_api'];lines.append(f'- Conditional mean evidence API: **{check["passed"]} passed in {check["seconds"]} seconds**; `{check["artifact"]}`.')
    if v.get('mean_evidence_browser'):
        check=v['mean_evidence_browser'];lines.append(f'- Conditional mean evidence browser: **{check["status"]}**; `{check["artifact"]}`. {check["scope"]}')
    if v.get('factor_targeted'):
        check=v['factor_targeted'];lines.append(f'- Factor model/report/API: **{check["passed"]} passed in {check["seconds"]} seconds**. {check["scope"]}.')
    if v.get('factor_browser'):
        check=v['factor_browser'];lines.append(f'- Factor Research browser: **{check["status"]}**; `{check["artifact"]}`. {check["scope"]}.')
    if v.get('factor_performance'):
        check=v['factor_performance'];lines.append(f'- Factor synthetic bounded-work measurement: **{check["work_units"]} work units, {check["calculation_seconds"]:.3f}s calculation, {check["response_bytes"]:,} research JSON bytes**; `{check["artifact"]}`. {check["scope"]}.')
    if v.get('active_acceptance'):lines.append('- Acceptance still running: '+v['active_acceptance'])
    lines+=['', '## Parent task summary', '',
        '| Task | Requirement/workstream | Completed / total subtasks | Estimated implementation | Estimated verification |',
        '| --- | --- | ---: | ---: | ---: |']
    for group in groups:
        children=[t for t in tasks if t['group']==group['id']];total=sum(t['effort_points'] for t in children)
        i=sum(t['effort_points']*IMPL[t['implementation']] for t in children);q=sum(t['effort_points']*TEST[t['testing']] for t in children)
        lines.append(f'| {group["id"]} | {escape(group["title"])} | {sum(status(t)=="completed" for t in children)} / {len(children)} | {100*i/total:.0f}% | {100*q/total:.0f}% |')
    lines+=['','## Individual tasks and subtasks','',
        'Implementation and testing are tracked separately. “Verified” applies to the named row scope, not every future market/product or the complete parent module. Full module acceptance is still required.','']
    for group in groups:
        extra_evidence=sorted({t['evidence'] for t in tasks if t['group']==group['id'] and t.get('evidence')!=group['evidence']})
        lines += [f'### {group["id"]} — {group["title"]}', '',f'Specification sections: {group["spec"]}. Evidence/source references: `{group["evidence"]}`.', '',
            *(['Current subtask evidence: '+ '; '.join(extra_evidence), ''] if extra_evidence else []),
            '| ID | Task/subtask | Status | Implemented | Tested | Effort |', '| --- | --- | --- | --- | --- | ---: |']
        for task in [t for t in tasks if t['group']==group['id']]:
            title=task['requirement']+((' — BLOCKER: '+task['blocker']) if task.get('blocker') else '')
            lines.append(f'| {task["id"]} | {escape(title)} | {status(task)} | {task["implementation"]} | {task["testing"].replace("_"," ")} | {task["effort_points"]} |')
        lines.append('')
    lines+=['## Continuation checkpoint and operational details','',
        'The task matrix above is the current tracker. The detailed handoff below preserves implementation context; inspect current files/runtime before acting on any older snapshot.','',
        HANDOFF.read_text(encoding='utf-8')]
    return '\n'.join(lines).rstrip()+'\n',dict(estimated_completion_pct=round(100*credited/weight,1),counts=dict(counts),remaining_effort_points=remaining)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');args=parser.parse_args()
    data=json.loads(SOURCE.read_text(encoding='utf-8'))
    if not args.check:data['last_updated_utc']=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    rendered,summary=render(data)
    if args.check:
        if not DESTINATION.exists() or DESTINATION.read_text(encoding='utf-8')!=rendered:raise SystemExit('PROGRESS.md is stale; update task states and rerun scripts/update_progress.py')
    else:
        for target,content in [(SOURCE,json.dumps(data,ensure_ascii=False,indent=2)+'\n'),(DESTINATION,rendered)]:
            temporary=target.with_name(target.name+'.tmp');temporary.write_text(content,encoding='utf-8');temporary.replace(target)
    print(json.dumps(dict(status='verified' if args.check else 'updated',**summary)))


if __name__=='__main__':main()
