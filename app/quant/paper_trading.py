"""Paper trading for saved Strategy Lab versions: forward replay through the backtest engine.

A paper session never contacts an exchange account. Each tick collects the latest completed
candles and re-executes the *same* frozen engine used by backtests (``execute_frozen``) over
the window from the session start to the latest completed bar. Backtest and paper therefore
share rule definitions, sizing, ledger, risk circuits and execution timing by construction.

Integrity controls:
* Ticks are idempotent per latest completed bar; immutable tick evidence is append-only.
* Every tick verifies that all decisions and fills at or before the previous tick are
  unchanged. A revision (repainting or provider data change) halts the session as diverged.
* Stale data (no completed bar within two intervals of the clock) blocks the tick.
* Emergency stop is a terminal state; stopped sessions never tick again.
"""
from contextlib import closing
import hashlib
import json
import logging
from typing import Literal
import uuid

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field

from app.quant.api import quant_router
from app.quant.backtest_api import BacktestRequest,collect_strategy_datasets,execute_frozen,results_db
from app.quant.market_data import INTERVAL_MS,ProviderError,bucket_start,encoded,utc_ms
from app.quant.portfolio_ledger import LedgerError
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import StrategyDefinition

ENGINE='forward-replay-paper/1'
MAX_BARS=1000
PANEL_BARS=4000   # shared symbol-bar budget of the frozen backtest engine
MIN_HORIZON=20


def replay_budget(symbol_count):
    """Per-symbol bars, fixed warm-up and replay horizon for a universe of ``symbol_count``.

    The 4000 symbol-bar panel is split evenly. The warm-up is fixed for the life of a session so
    every tick replays from the same first bar and earlier evidence cannot shift. Universes of up
    to four symbols keep the original 1000 bars / 300 warm-up / 700-bar horizon.
    """
    per_symbol=min(MAX_BARS,PANEL_BARS//max(1,symbol_count));warmup=min(300,per_symbol//2)
    return dict(per_symbol=per_symbol,warmup=warmup,horizon=per_symbol-warmup)


def paper_db():
    db=results_db()
    db.executescript('''CREATE TABLE IF NOT EXISTS paper_sessions(id TEXT PRIMARY KEY,strategy_id TEXT NOT NULL,version INTEGER NOT NULL,
          strategy_hash TEXT NOT NULL,request TEXT NOT NULL,start INTEGER NOT NULL,created INTEGER NOT NULL,status TEXT NOT NULL,reason TEXT);
        CREATE TABLE IF NOT EXISTS paper_ticks(session TEXT NOT NULL,end_time INTEGER NOT NULL,created INTEGER NOT NULL,run_hash TEXT NOT NULL,
          evidence_hash TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(session,end_time),FOREIGN KEY(session) REFERENCES paper_sessions(id));
        CREATE TRIGGER IF NOT EXISTS immutable_paper_tick_update BEFORE UPDATE ON paper_ticks BEGIN SELECT RAISE(ABORT,'Paper ticks are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_paper_tick_delete BEFORE DELETE ON paper_ticks BEGIN SELECT RAISE(ABORT,'Paper ticks are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS terminal_paper_status BEFORE UPDATE OF status ON paper_sessions
          WHEN OLD.status IN ('stopped','diverged') BEGIN SELECT RAISE(ABORT,'Terminal paper session status is final'); END;
        CREATE TABLE IF NOT EXISTS paper_schedules(session TEXT PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),updated INTEGER NOT NULL,
          FOREIGN KEY(session) REFERENCES paper_sessions(id));
        CREATE TABLE IF NOT EXISTS kill_switch_events(sequence INTEGER PRIMARY KEY AUTOINCREMENT,created INTEGER NOT NULL,
          engaged INTEGER NOT NULL CHECK(engaged IN (0,1)),reason TEXT NOT NULL,halted TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS immutable_kill_update BEFORE UPDATE ON kill_switch_events BEGIN SELECT RAISE(ABORT,'Kill-switch events are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_kill_delete BEFORE DELETE ON kill_switch_events BEGIN SELECT RAISE(ABORT,'Kill-switch events are append-only'); END;''')
    return db


def evidence(result,until):
    """Decision/fill evidence used to detect retroactive revisions.

    Decisions strictly before ``until`` are final; the decision at ``until`` itself is the
    sample-end bar whose status legitimately changes once the next bar exists. Fills strictly
    before ``until`` are final: a fill at exactly ``until`` is the next-open execution of that
    sample-end decision and cannot exist until the following bar does.
    """
    decisions=[dict(time=d['time'],symbol=d['symbol'],status=d['status'],action=d['proposal'].get('action'),
        decision=d['decision']) for d in result['decisions'] if d['time']<until]
    fills=[dict(time=r['time'],order=r.get('order_id'),receipt=r['receipt']) for g in result['execution_groups'] for r in g['records']
        if r['status']=='fill' and r['time']<until]
    return dict(decisions=decisions,fills=fills)


def digest(value):return hashlib.sha256(encoded(value).encode()).hexdigest()


def summarize(result):
    p=result['portfolio']
    return dict(cash=p['cash'],equity=p['equity'],realized_pnl=p['realized_pnl'],unrealized_pnl=p['unrealized_pnl'],fees_quote=p['fees_quote'],
        positions=p['positions'],open_orders=p['open_orders'],risk_events=result['risk_events'],
        decisions=result['decisions'][-200:],fills=[r for g in result['execution_groups'] for r in g['records'] if r['status']=='fill'],
        order_events=result['order_events'][-200:],equity_curve=result['equity_curve'],audit_status=result['audit']['status'],
        reconciliation=result['reconciliation'],limitations=result['limitations'])


def kill_state(db):
    row=db.execute('SELECT sequence,created,engaged,reason,halted FROM kill_switch_events ORDER BY sequence DESC LIMIT 1').fetchone()
    return dict(engaged=bool(row and row[2]),sequence=row[0] if row else None,changed=row[1] if row else None,reason=row[3] if row else None,
        halted_sessions=json.loads(row[4]) if row else [])


def engage_kill_switch(db,reason,now):
    """Emergency kill switch: halts every active session (terminal) and blocks new sessions and ticks.

    Liquidation policy: paper positions are frozen at their last evidenced state; no closing orders
    are simulated, because a forced exit price would be fabricated. Nothing is sent to any venue.
    """
    db.execute('BEGIN IMMEDIATE')
    try:
        active=[r[0] for r in db.execute("SELECT id FROM paper_sessions WHERE status='active' ORDER BY id")]
        for sid in active:db.execute("UPDATE paper_sessions SET status='stopped',reason=? WHERE id=?",('Halted by emergency kill switch: '+reason,sid))
        db.execute('UPDATE paper_schedules SET enabled=0,updated=? WHERE enabled=1',(now,))
        db.execute('INSERT INTO kill_switch_events(created,engaged,reason,halted) VALUES(?,?,?,?)',(now,1,reason,json.dumps(active)));db.commit()
    except Exception:db.rollback();raise
    from app.quant.notify import safe_notify
    safe_notify(f'kill-switch:{now}','critical','Emergency kill switch engaged',f'{reason}. Halted {len(active)} paper session(s).',cooldown_ms=0)
    return kill_state(db)


def release_kill_switch(db,reason,acknowledgement,now):
    if acknowledgement!='I reviewed the halted sessions':raise HTTPException(422,'Release requires the exact acknowledgement "I reviewed the halted sessions"')
    if not kill_state(db)['engaged']:raise HTTPException(409,'Kill switch is not engaged')
    db.execute('INSERT INTO kill_switch_events(created,engaged,reason,halted) VALUES(?,?,?,?)',(now,0,reason,'[]'));db.commit()
    return kill_state(db)


def tick_session(db,session,now,collect=collect_strategy_datasets,execute=execute_frozen):
    """One idempotent forward-replay step. Returns the stored tick payload."""
    if kill_state(db)['engaged']:raise HTTPException(423,'Emergency kill switch is engaged; ticks are blocked')
    if session['status']!='active':raise HTTPException(409,f"Paper session is {session['status']}; it cannot tick")
    stored=get_version(session['strategy_id'],session['version'])
    if stored['content_hash']!=session['strategy_hash']:raise HTTPException(409,'Saved strategy content no longer matches the session')
    definition=StrategyDefinition.model_validate(stored['definition']);request=BacktestRequest.model_validate(json.loads(session['request']))
    duration=INTERVAL_MS[definition.timeframe];end=bucket_start(now,definition.timeframe)
    if end<=session['start']+duration:raise HTTPException(409,'At least two completed bars since the session start are required before the first tick')
    bars=(end-session['start'])//duration;budget=replay_budget(len(definition.symbols))
    if bars>budget['horizon']:raise HTTPException(409,f"Session exceeded its {budget['horizon']}-bar replay horizon for {len(definition.symbols)} symbols; start a new session")
    previous=db.execute('SELECT end_time,result FROM paper_ticks WHERE session=? ORDER BY end_time DESC LIMIT 1',(session['id'],)).fetchone()
    if previous and previous[0]==end:return json.loads(previous[1])
    # Warm-up: indicators see earlier completed bars; execution starts at the session start.
    query=request.dataset.model_copy(update=dict(symbol=definition.symbols[0],interval=definition.timeframe,start=None,end=end,
        limit=min(budget['per_symbol'],bars+budget['warmup']),closed_only=True,refresh=True))
    try:
        datasets,frozen=collect(definition,query)
        if frozen[1]<end-duration:raise HTTPException(409,'Latest completed candle is stale; tick blocked')
        result=execute(definition,session['strategy_hash'],request,datasets,dict(strategy_id=session['strategy_id'],version=session['version'],paper_session=session['id']),
            execution_window=(session['start'],end))
    except (ValueError,LedgerError) as error:raise HTTPException(422,str(error)) from None
    payload=dict(engine=ENGINE,session=session['id'],end_time=end,created=utc_ms(),run_hash=result['run_hash'],summary=summarize(result),
        dataset_hashes={s:{f:d['dataset_hash'] for f,d in frames.items()} for s,frames in datasets.items()})
    if previous:
        prior=json.loads(previous[1])
        if digest(evidence(result,prior['end_time']))!=prior['evidence_hash_at_end']:
            db.execute("UPDATE paper_sessions SET status='diverged',reason=? WHERE id=?",
                ('Earlier decisions or fills changed on replay (provider revision or repainting); session halted',session['id']));db.commit()
            from app.quant.notify import safe_notify
            safe_notify(f"paper:diverged:{session['id']}",'critical',f"Paper session halted: {session['strategy_id']} v{session['version']}",
                'Earlier decisions or fills changed on replay (provider revision or repainting); the session was halted.')
            raise HTTPException(409,'Paper session diverged: earlier evidence changed; halted')
    payload['evidence_hash_at_end']=digest(evidence(result,end))
    db.execute('INSERT INTO paper_ticks VALUES(?,?,?,?,?,?)',(session['id'],end,payload['created'],result['run_hash'],payload['evidence_hash_at_end'],encoded(payload)))
    db.commit()
    known={f['receipt']['fill_id'] for f in json.loads(previous[1])['summary']['fills']} if previous else set()
    fresh=[f['receipt'] for f in payload['summary']['fills'] if f['receipt']['fill_id'] not in known]
    if fresh:
        from app.quant.notify import safe_notify
        lines=[f"{r['side'].upper()} {r['quantity']} {r['symbol']} @ {r['price']} (fee {r['fee_quote']})" for r in fresh[:10]]
        safe_notify(f"paper:fills:{session['id']}:{end}",'info',f"Paper fills: {session['strategy_id']} v{session['version']}",
            '\n'.join(lines)+f"\nEquity {payload['summary']['equity']}",cooldown_ms=0)
    return payload


class PaperSessionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    strategy_id:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')
    version:int=Field(ge=1)
    execution:BacktestRequest


def row_dict(row):return dict(id=row[0],strategy_id=row[1],version=row[2],strategy_hash=row[3],request=row[4],start=row[5],created=row[6],status=row[7],reason=row[8])


def load_session(db,session_id):
    row=db.execute('SELECT * FROM paper_sessions WHERE id=?',(session_id,)).fetchone()
    if row is None:raise HTTPException(404,'Paper session not found')
    return row_dict(row)


@quant_router.post('/paper/sessions')
def create_session(request:PaperSessionRequest):
    stored=get_version(request.strategy_id,request.version);definition=StrategyDefinition.model_validate(stored['definition'])
    if definition.product!='spot' or definition.direction!='long':raise HTTPException(422,'Paper trading currently supports the unlevered spot long engine')
    if set(request.execution.instruments)!=set(definition.symbols):raise HTTPException(422,'Provide instrument and capacity assumptions for the complete saved universe')
    budget=replay_budget(len(definition.symbols))
    if budget['horizon']<MIN_HORIZON:raise HTTPException(422,f"{len(definition.symbols)} symbols leave only {budget['horizon']} replay bars; reduce the universe")
    now=utc_ms();start=bucket_start(now,definition.timeframe)
    identifier='paper-'+uuid.uuid4().hex[:16]
    with closing(paper_db()) as db:
        if kill_state(db)['engaged']:raise HTTPException(423,'Emergency kill switch is engaged; new sessions are blocked')
        db.execute('INSERT INTO paper_sessions VALUES(?,?,?,?,?,?,?,?,?)',(identifier,request.strategy_id,request.version,stored['content_hash'],
            encoded(request.execution.model_dump(mode='json')),start,now,'active',None));db.commit()
        return dict(load_session(db,identifier),engine=ENGINE,symbols=sorted(definition.symbols),replay=budget)


@quant_router.get('/paper/sessions')
def list_sessions():
    with closing(paper_db()) as db:
        rows=db.execute('SELECT * FROM paper_sessions ORDER BY created DESC LIMIT 100').fetchall()
        out=[]
        for row in rows:
            s=row_dict(row);last=db.execute('SELECT end_time,json_extract(result,"$.summary.equity") FROM paper_ticks WHERE session=? ORDER BY end_time DESC LIMIT 1',(s['id'],)).fetchone()
            out.append(dict(s,last_tick=last[0] if last else None,equity=last[1] if last else None))
    return dict(sessions=out)


@quant_router.get('/paper/sessions/{session_id}')
def get_session(session_id:str):
    with closing(paper_db()) as db:
        s=load_session(db,session_id)
        last=db.execute('SELECT result FROM paper_ticks WHERE session=? ORDER BY end_time DESC LIMIT 1',(session_id,)).fetchone()
        ticks=db.execute('SELECT end_time,created,run_hash FROM paper_ticks WHERE session=? ORDER BY end_time',(session_id,)).fetchall()
    symbols=sorted(StrategyDefinition.model_validate(get_version(s['strategy_id'],s['version'])['definition']).symbols)
    return dict(s,symbols=symbols,replay=replay_budget(len(symbols)),latest=json.loads(last[0]) if last else None,ticks=[dict(end_time=t[0],created=t[1],run_hash=t[2]) for t in ticks])


@quant_router.post('/paper/sessions/{session_id}/tick')
def tick(session_id:str):
    with closing(paper_db()) as db:
        return tick_session(db,load_session(db,session_id),utc_ms())


@quant_router.post('/paper/sessions/{session_id}/stop')
def stop(session_id:str):
    """Emergency stop: terminal. Paper positions stay as last evidenced; no orders are sent anywhere."""
    with closing(paper_db()) as db:
        s=load_session(db,session_id)
        if s['status']=='active':
            db.execute("UPDATE paper_sessions SET status='stopped',reason=? WHERE id=?",('Stopped by user (emergency stop)',session_id))
            db.execute('UPDATE paper_schedules SET enabled=0,updated=? WHERE session=?',(utc_ms(),session_id));db.commit()
        return load_session(db,session_id)


class KillSwitchRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    engaged:bool
    reason:str=Field(min_length=5,max_length=300)
    acknowledgement:str|None=Field(default=None,max_length=100)


@quant_router.get('/paper/kill-switch')
def kill_switch_status():
    with closing(paper_db()) as db:
        history=db.execute('SELECT sequence,created,engaged,reason,halted FROM kill_switch_events ORDER BY sequence DESC LIMIT 20').fetchall()
        return dict(kill_state(db),history=[dict(sequence=h[0],created=h[1],engaged=bool(h[2]),reason=h[3],halted=json.loads(h[4])) for h in history])


@quant_router.post('/paper/kill-switch')
def kill_switch(request:KillSwitchRequest):
    with closing(paper_db()) as db:
        if request.engaged:return engage_kill_switch(db,request.reason,utc_ms())
        return release_kill_switch(db,request.reason,request.acknowledgement,utc_ms())


# ---------------------------------------------------------------- server-side tick scheduler (M22.03)
BACKOFF_BASE_S=30
BACKOFF_MAX_S=900
RETRYABLE={409,422,429,503}  # stale data, transient validation of provider data, busy, provider unavailable
_backoff={}


def backoff_after(failures,retry_after=None):
    delay=min(BACKOFF_MAX_S,BACKOFF_BASE_S*2**max(0,failures-1))
    return max(delay,retry_after or 0)


def due_sessions(db,now):
    """Scheduled active sessions with a newly completed bar beyond their last tick, outside backoff."""
    out=[]
    rows=db.execute('''SELECT s.id,s.request,(SELECT MAX(end_time) FROM paper_ticks t WHERE t.session=s.id),s.strategy_id,s.version FROM paper_sessions s
        JOIN paper_schedules c ON c.session=s.id WHERE c.enabled=1 AND s.status='active' ''').fetchall()
    for sid,request,last,strategy_id,version in rows:
        state=_backoff.get(sid)
        if state and state['next_attempt']>now:continue
        try:interval=StrategyDefinition.model_validate(get_version(strategy_id,version)['definition']).timeframe
        except Exception:
            logging.getLogger(__name__).warning('Paper session %s skipped: strategy %s v%s unreadable',sid,strategy_id,version,exc_info=True);continue
        if last is None or bucket_start(now,interval)>last:out.append(sid)
    return out


def _defer(sid,now,message,retry_after=None):
    failures=_backoff.get(sid,{}).get('failures',0)+1;delay=backoff_after(failures,retry_after)
    _backoff[sid]=dict(failures=failures,next_attempt=now+delay*1000,last_error=message[:300])
    return dict(status='backoff',failures=failures,retry_in_s=delay,error=message[:300])


def run_due(now,tick=None):
    """One scheduler pass; returns per-session outcomes. Terminal errors disable the schedule."""
    outcomes={}
    with closing(paper_db()) as db:
        if kill_state(db)['engaged']:return dict(skipped='kill switch engaged')
        for sid in due_sessions(db,now):
            try:
                payload=(tick or (lambda d,s,n:tick_session(d,s,n)))(db,load_session(db,sid),now)
                _backoff.pop(sid,None);outcomes[sid]=dict(status='ticked',end_time=payload['end_time'])
            except HTTPException as error:
                status=load_session(db,sid)['status']
                if status!='active' or error.status_code not in RETRYABLE:
                    db.execute('UPDATE paper_schedules SET enabled=0,updated=? WHERE session=?',(now,sid));db.commit();_backoff.pop(sid,None)
                    outcomes[sid]=dict(status='schedule_disabled',error=str(error.detail),session_status=status)
                else:outcomes[sid]=_defer(sid,now,str(error.detail))
            except ProviderError as error:outcomes[sid]=_defer(sid,now,str(error),error.retry_after)
    return outcomes


async def scheduler(interval_s=15):
    import asyncio,logging
    log=logging.getLogger(__name__)
    while True:
        try:
            outcomes=await asyncio.to_thread(run_due,utc_ms())
            if outcomes and outcomes.get('skipped') is None:log.info('Paper scheduler: %s',outcomes)
        except Exception:log.exception('Paper scheduler pass failed')
        await asyncio.sleep(interval_s)


class ScheduleRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    enabled:bool


@quant_router.post('/paper/sessions/{session_id}/schedule')
def set_schedule(session_id:str,request:ScheduleRequest):
    with closing(paper_db()) as db:
        s=load_session(db,session_id)
        if request.enabled and s['status']!='active':raise HTTPException(409,'Only active sessions can be scheduled')
        db.execute('INSERT INTO paper_schedules VALUES(?,?,?) ON CONFLICT(session) DO UPDATE SET enabled=excluded.enabled,updated=excluded.updated',
            (session_id,int(request.enabled),utc_ms()));db.commit();_backoff.pop(session_id,None)
        return schedule_state(db,session_id)


def schedule_state(db,session_id):
    row=db.execute('SELECT enabled,updated FROM paper_schedules WHERE session=?',(session_id,)).fetchone()
    return dict(session=session_id,enabled=bool(row and row[0]),updated=row[1] if row else None,backoff=_backoff.get(session_id))


@quant_router.get('/paper/sessions/{session_id}/schedule')
def get_schedule(session_id:str):
    with closing(paper_db()) as db:load_session(db,session_id);return schedule_state(db,session_id)


# ---------------------------------------------------------------- live trading gate (M23)
LIVE_PREREQUISITES=[
    'An active paper session for the same immutable strategy version with at least 7 days of non-diverged ticks.',
    'An explicit central portfolio risk policy and loss circuits configured for the live account.',
    'Manual approval of every live order; optimizer results are never deployed automatically.',
    'Server-only exchange credentials, account permissions and jurisdiction eligibility verified.',
    'An exchange order adapter with idempotent client IDs, reconciliation, rate-limit and reconnect handling.']


@quant_router.get('/live/status')
def live_status():
    """Live execution is disabled by default and no exchange order adapter exists in this build."""
    import os
    requested=os.environ.get('STRATEGY_LAB_LIVE_ENABLED')=='1'
    return dict(enabled=False,requested_by_environment=requested,order_adapter='not implemented',
        reason='Live trading is disabled: this build contains no exchange order adapter and never sends orders. '
            +('The environment flag is set, but prerequisites are not implemented.' if requested else 'The environment flag is not set.'),
        prerequisites=LIVE_PREREQUISITES,credentials_exposed=False)
