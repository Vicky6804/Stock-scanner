"""Untouched prospective holdouts for saved strategy versions.

Registration freezes a strategy version (content hash), its execution assumptions and a lock
time equal to the *next* bar boundary, so no data used for evaluation exists when the holdout is
created. Evaluation is refused until a declared minimum of completed post-lock bars exists; each
evaluation runs the same frozen event engine over [lock, latest completed bar] and is stored
append-only. Registrations and evaluations are immutable; a strategy whose content changed is
rejected. Results are a single out-of-sample observation, not evidence of a durable edge.
"""
from contextlib import closing
import hashlib
import json
import uuid

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field

from app.quant.api import quant_router
from app.quant.backtest_api import BacktestRequest,collect_strategy_datasets,execute_frozen,results_db
from app.quant.market_data import INTERVAL_MS,bucket_start,encoded,utc_ms
from app.quant.portfolio_ledger import LedgerError
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import StrategyDefinition

ENGINE='prospective-holdout/1'
WARMUP=300


def holdout_db():
    db=results_db()
    db.executescript('''CREATE TABLE IF NOT EXISTS prospective_holdouts(id TEXT PRIMARY KEY,strategy_id TEXT NOT NULL,version INTEGER NOT NULL,
          strategy_hash TEXT NOT NULL,request TEXT NOT NULL,lock_time INTEGER NOT NULL,min_bars INTEGER NOT NULL,created INTEGER NOT NULL,registration_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS prospective_evaluations(holdout TEXT NOT NULL,end_time INTEGER NOT NULL,created INTEGER NOT NULL,run_hash TEXT NOT NULL,
          summary TEXT NOT NULL,PRIMARY KEY(holdout,end_time),FOREIGN KEY(holdout) REFERENCES prospective_holdouts(id));
        CREATE TRIGGER IF NOT EXISTS immutable_holdout_update BEFORE UPDATE ON prospective_holdouts BEGIN SELECT RAISE(ABORT,'Holdouts are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_holdout_delete BEFORE DELETE ON prospective_holdouts BEGIN SELECT RAISE(ABORT,'Holdouts are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_holdout_eval_update BEFORE UPDATE ON prospective_evaluations BEGIN SELECT RAISE(ABORT,'Evaluations are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_holdout_eval_delete BEFORE DELETE ON prospective_evaluations BEGIN SELECT RAISE(ABORT,'Evaluations are immutable'); END;''')
    return db


class HoldoutRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    strategy_id:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')
    version:int=Field(ge=1)
    min_bars:int=Field(default=24,ge=2,le=600,strict=True)
    execution:BacktestRequest


def row_dict(r):return dict(id=r[0],strategy_id=r[1],version=r[2],strategy_hash=r[3],request=json.loads(r[4]),lock_time=r[5],min_bars=r[6],created=r[7],registration_hash=r[8])


def load(db,identifier):
    r=db.execute('SELECT * FROM prospective_holdouts WHERE id=?',(identifier,)).fetchone()
    if r is None:raise HTTPException(404,'Holdout not found')
    return row_dict(r)


def register(db,request,now):
    stored=get_version(request.strategy_id,request.version);definition=StrategyDefinition.model_validate(stored['definition'])
    if definition.product!='spot' or definition.direction!='long':raise HTTPException(422,'Prospective holdouts currently use the spot long event engine')
    if set(request.execution.instruments)!=set(definition.symbols):raise HTTPException(422,'Provide instrument and capacity assumptions for the complete saved universe')
    duration=INTERVAL_MS[definition.timeframe];lock=bucket_start(now,definition.timeframe)+duration  # next boundary: no evaluated bar exists yet
    body=dict(engine=ENGINE,strategy_hash=stored['content_hash'],request=request.execution.model_dump(mode='json'),lock_time=lock,min_bars=request.min_bars)
    registration=hashlib.sha256(encoded(body).encode()).hexdigest();identifier='holdout-'+uuid.uuid4().hex[:16]
    db.execute('INSERT INTO prospective_holdouts VALUES(?,?,?,?,?,?,?,?,?)',(identifier,request.strategy_id,request.version,stored['content_hash'],
        encoded(body['request']),lock,request.min_bars,now,registration));db.commit()
    return load(db,identifier)


def evaluate(db,holdout,now,collect=collect_strategy_datasets,execute=execute_frozen):
    stored=get_version(holdout['strategy_id'],holdout['version'])
    if stored['content_hash']!=holdout['strategy_hash']:raise HTTPException(409,'Saved strategy content no longer matches the holdout registration')
    definition=StrategyDefinition.model_validate(stored['definition']);request=BacktestRequest.model_validate(holdout['request'])
    duration=INTERVAL_MS[definition.timeframe];end=bucket_start(now,definition.timeframe);bars=(end-holdout['lock_time'])//duration
    if bars<holdout['min_bars']:
        raise HTTPException(409,f"Holdout has {max(0,bars)} of {holdout['min_bars']} required post-lock bars; earliest evaluation {holdout['lock_time']+holdout['min_bars']*duration}")
    if bars+WARMUP>1000:raise HTTPException(409,'Holdout exceeds the bounded evaluation horizon')
    previous=db.execute('SELECT summary FROM prospective_evaluations WHERE holdout=? AND end_time=?',(holdout['id'],end)).fetchone()
    if previous:return json.loads(previous[0])
    query=request.dataset.model_copy(update=dict(symbol=definition.symbols[0],interval=definition.timeframe,start=None,end=end,limit=bars+WARMUP,closed_only=True,refresh=True))
    try:
        datasets,frozen=collect(definition,query)
        if frozen[1]<end-duration:raise HTTPException(409,'Latest completed candle is stale; evaluation blocked')
        result=execute(definition,holdout['strategy_hash'],request,datasets,dict(strategy_id=holdout['strategy_id'],version=holdout['version'],holdout=holdout['id']),
            execution_window=(holdout['lock_time'],end))
    except (ValueError,LedgerError) as error:raise HTTPException(422,str(error)) from None
    p=result['portfolio']
    summary=dict(engine=ENGINE,holdout=holdout['id'],registration_hash=holdout['registration_hash'],lock_time=holdout['lock_time'],end_time=end,bars=bars,
        run_hash=result['run_hash'],equity=p['equity'],initial_cash=p['initial_cash'],realized_pnl=p['realized_pnl'],fees_quote=p['fees_quote'],
        closed_campaigns=len(result['positions']['closed']),open_positions=len(p['positions']),audit=result['audit']['status'],
        limitation='One prospective out-of-sample window; not evidence of a durable edge. Overlapping repeated evaluations are cumulative, not independent.')
    db.execute('INSERT INTO prospective_evaluations VALUES(?,?,?,?,?)',(holdout['id'],end,utc_ms(),result['run_hash'],encoded(summary)));db.commit()
    return summary


@quant_router.post('/holdouts')
def create_holdout(request:HoldoutRequest):
    with closing(holdout_db()) as db:return register(db,request,utc_ms())


@quant_router.get('/holdouts')
def list_holdouts():
    with closing(holdout_db()) as db:
        return dict(holdouts=[row_dict(r) for r in db.execute('SELECT * FROM prospective_holdouts ORDER BY created DESC LIMIT 100')])


@quant_router.get('/holdouts/{identifier}')
def get_holdout(identifier:str):
    with closing(holdout_db()) as db:
        h=load(db,identifier)
        return dict(h,evaluations=[json.loads(r[0]) for r in db.execute('SELECT summary FROM prospective_evaluations WHERE holdout=? ORDER BY end_time',(identifier,))])


@quant_router.post('/holdouts/{identifier}/evaluate')
def evaluate_holdout(identifier:str):
    with closing(holdout_db()) as db:return evaluate(db,load(db,identifier),utc_ms())
