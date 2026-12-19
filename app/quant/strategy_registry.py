"""Append-only strategy versions with optimistic concurrency and content identity."""
from contextlib import closing
import hashlib
import json

from fastapi import HTTPException
from pydantic import Field

from app.quant.api import quant_router,service
from app.quant.market_data import encoded,utc_ms,INTERVAL_MS
from app.quant.strategy_rules import (StrategyDefinition,StrictModel,Predicate,RuleGroup,
                                      RULE_ENGINE,FIELDS)


def registry_db():
    db=service().store.connect()
    db.executescript('''CREATE TABLE IF NOT EXISTS strategy_versions (
        strategy_id TEXT NOT NULL, version INTEGER NOT NULL, content_hash TEXT NOT NULL,
        rule_engine TEXT NOT NULL, definition TEXT NOT NULL, created INTEGER NOT NULL,
        parent_hash TEXT, PRIMARY KEY(strategy_id,version), UNIQUE(strategy_id,content_hash));
        CREATE TRIGGER IF NOT EXISTS immutable_strategy_update BEFORE UPDATE ON strategy_versions
        BEGIN SELECT RAISE(ABORT,'Strategy versions are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_strategy_delete BEFORE DELETE ON strategy_versions
        BEGIN SELECT RAISE(ABORT,'Strategy versions are immutable'); END;''')
    return db


class SaveVersion(StrictModel):
    strategy_id:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')
    expected_parent_hash:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    definition:StrategyDefinition


def unpack(row):
    return dict(strategy_id=row[0],version=row[1],content_hash=row[2],rule_engine=row[3],
                definition=json.loads(row[4]),created=row[5],parent_hash=row[6])


@quant_router.post('/strategies/versions')
def save_version(request:SaveVersion):
    body=request.definition.model_dump(mode='json')
    fingerprint=hashlib.sha256(encoded(dict(engine=RULE_ENGINE,definition=body)).encode()).hexdigest()
    with closing(registry_db()) as db:
        db.execute('BEGIN IMMEDIATE')
        existing=db.execute('SELECT * FROM strategy_versions WHERE strategy_id=? AND content_hash=?',
                            (request.strategy_id,fingerprint)).fetchone()
        if existing:
            db.rollback();return dict(unpack(existing),idempotent=True)
        latest=db.execute('SELECT version,content_hash FROM strategy_versions WHERE strategy_id=? ORDER BY version DESC LIMIT 1',
                          (request.strategy_id,)).fetchone()
        parent=latest[1] if latest else None
        if request.expected_parent_hash!=parent:
            db.rollback();raise HTTPException(409,dict(message='Strategy head changed; load the current version before saving',current_parent_hash=parent))
        number=latest[0]+1 if latest else 1
        now=utc_ms()
        db.execute('INSERT INTO strategy_versions VALUES(?,?,?,?,?,?,?)',
            (request.strategy_id,number,fingerprint,RULE_ENGINE,encoded(body),now,parent))
        db.commit()
        return dict(strategy_id=request.strategy_id,version=number,content_hash=fingerprint,rule_engine=RULE_ENGINE,
                    definition=body,created=now,parent_hash=parent,idempotent=False)


@quant_router.get('/strategies')
def list_strategies():
    with closing(registry_db()) as db:
        rows=db.execute('SELECT s.* FROM strategy_versions s JOIN (SELECT strategy_id,MAX(version) v FROM strategy_versions GROUP BY strategy_id) h ON s.strategy_id=h.strategy_id AND s.version=h.v ORDER BY s.created DESC LIMIT 100').fetchall()
    return dict(strategies=[unpack(row) for row in rows])


@quant_router.get('/strategies/{strategy_id}/versions')
def list_versions(strategy_id:str):
    with closing(registry_db()) as db:
        rows=db.execute('SELECT * FROM strategy_versions WHERE strategy_id=? ORDER BY version DESC LIMIT 100',(strategy_id,)).fetchall()
    return dict(versions=[unpack(row) for row in rows])


@quant_router.get('/strategies/{strategy_id}/versions/{version}')
def get_version(strategy_id:str,version:int):
    with closing(registry_db()) as db:
        row=db.execute('SELECT * FROM strategy_versions WHERE strategy_id=? AND version=?',(strategy_id,version)).fetchone()
    if row is None:raise HTTPException(404,'Strategy version not found')
    return unpack(row)


def templates():
    base=dict(symbols=['BTCUSDT'],assumptions=['Completed candle decisions, earliest modeled entry next open.',
        'Fixed selected universe; no historical membership reconstruction.'],
        failure_scenarios=['Whipsaws, trading costs and liquidity failures may overwhelm any observed edge.'])
    def condition(field,operator='gt',value=0,**extra):
        return Predicate(field=field,operator=operator,value=value,**extra)
    definitions={
        'ema_crossover':StrategyDefinition(**base,name='EMA crossover research',
            hypothesis='A completed EMA20 cross above EMA50 may precede persistent price strength.',
            entry=condition('ema_20','crossabove',None,rhs_field='ema_50'),
            exit=condition('ema_20','crossbelow',None,rhs_field='ema_50')),
        'higher_timeframe_trend':StrategyDefinition(**base,name='Multi-timeframe trend research',
            hypothesis='Primary momentum during a completed higher-timeframe trend may persist.',
            entry=condition('roc_10_pct'),confirmation=condition('trend_direction',timeframe='4h'),
            exit=condition('roc_10_pct','lt')),
        'donchian_breakout':StrategyDefinition(**base,name='Donchian breakout research',
            hypothesis='A completed close above the prior range with quote participation may continue.',
            entry=RuleGroup(children=[condition('breakout_up','gt',.5),condition('quote_rvol','gte',2)]),
            exit=condition('breakout_down','gt',.5)),
        'bollinger_reversion':StrategyDefinition(**base,name='Bollinger reversion research',
            hypothesis='A negative price deviation in a weak directional market may revert toward its mean.',
            entry=condition('price_zscore','lt',-2),confirmation=condition('adx','lte',20),
            exit=condition('price_zscore','gte',0),
            invalidation_exit=condition('adx','gt',30)),
    }
    return {key:value.model_dump(mode='json') for key,value in definitions.items()}


@quant_router.get('/strategies/schema')
def strategy_schema():
    return dict(rule_engine=RULE_ENGINE,schema=StrategyDefinition.model_json_schema(),fields=sorted(FIELDS),
                timeframes=list(INTERVAL_MS),templates=templates(),
                limitations=['Definitions and rule evaluation do not place orders or establish executable portfolio performance.',
                             'Legacy paper sessions retain their original engine; these versions are not silently substituted.'])


@quant_router.post('/strategies/validate')
def validate_definition(definition:StrategyDefinition):
    return dict(rule_engine=RULE_ENGINE,definition=definition.model_dump(mode='json'),
                status='valid draft; not saved or executed')
