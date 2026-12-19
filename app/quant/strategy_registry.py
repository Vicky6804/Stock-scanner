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
        'momentum_continuation':StrategyDefinition(**{**base,'failure_scenarios':['Momentum reversals after crowded moves; late entries near exhaustion; costs on frequent signals.']},
            name='Momentum continuation research',
            hypothesis='Positive 20-bar momentum with a rising trend and participation may continue over the next bars.',
            required_data=['Completed primary OHLCV','Quote relative volume'],
            entry=RuleGroup(children=[condition('roc_20_pct','gt',0),condition('trend_direction','gt',0),condition('quote_rvol','gte',1)]),
            exit=condition('roc_10_pct','lt',0)),
        'momentum_acceleration':StrategyDefinition(**{**base,'failure_scenarios':['Acceleration spikes on news often mean-revert; noisy short horizons amplify whipsaws.']},
            name='Momentum acceleration research',
            hypothesis='Momentum that is accelerating (short-horizon ROC above longer-horizon pace) may precede further strength.',
            required_data=['Completed primary OHLCV'],
            entry=RuleGroup(children=[condition('momentum_acceleration_10_5_pp','gt',0),condition('roc_5_pct','gt',0)]),
            exit=condition('momentum_acceleration_10_5_pp','lt',0)),
        'trend_pullback':StrategyDefinition(**{**base,'failure_scenarios':['A pullback can be the start of a trend failure; oversold can stay oversold.']},
            name='Trend pullback research',
            hypothesis='In an established uptrend, a short-term RSI pullback may offer entry before trend resumption.',
            required_data=['Completed primary OHLCV','Completed 4h trend context'],
            entry=RuleGroup(children=[condition('rsi','lt',40),condition('ema_50','gt',None,rhs_field='ema_200')]),
            confirmation=condition('trend_direction',timeframe='4h'),
            exit=condition('rsi','gt',60),invalidation_exit=condition('close','lt',None,rhs_field='ema_200')),
        'volatility_squeeze_breakout':StrategyDefinition(**{**base,'failure_scenarios':['Squeeze releases can break in either direction; false breakouts retrace into the range.']},
            name='Volatility squeeze breakout research',
            hypothesis='Release from a Bollinger-inside-Keltner squeeze with an upside breakout may start an expansion move.',
            required_data=['Completed primary OHLCV'],
            entry=RuleGroup(children=[condition('squeeze_release','gt',.5),condition('breakout_up','gt',.5)]),
            exit=condition('breakout_failure_up','gt',.5)),
        'relative_volume_breakout':StrategyDefinition(**{**base,'failure_scenarios':['High relative volume can mark climactic exhaustion; thin books distort quote volume.']},
            name='Relative volume breakout research',
            hypothesis='A breakout confirmed by unusually high quote volume may carry more continuation than one without.',
            required_data=['Completed primary OHLCV','Quote relative volume history'],
            entry=RuleGroup(children=[condition('breakout_up','gt',.5),condition('breakout_volume_confirmed','gt',.5),condition('quote_rvol','gte',2)]),
            exit=condition('breakout_down','gt',.5)),
        'zscore_reversion':StrategyDefinition(**{**base,'failure_scenarios':['Trending markets keep extreme z-scores; stationarity can break; a deeply negative z is not a guarantee of recovery.']},
            name='Statistical Z-score reversion research',
            hypothesis='A large negative price z-score in a series with rejected unit root and a guard against strong trends may revert.',
            required_data=['Completed primary OHLCV','Mean-reversion statistics window'],
            entry=RuleGroup(children=[condition('mr_price_zscore','lt',-2),condition('mr_stationarity_rejected','gt',.5),condition('mr_trend_guard','gt',.5)]),
            exit=condition('mr_price_zscore','gte',0),invalidation_exit=condition('adx','gt',30)),
        'vwap_reversion':StrategyDefinition(**{**base,'failure_scenarios':['VWAP anchors reset by session; trending sessions never revert; thin sessions distort VWAP.']},
            name='VWAP reversion research',
            hypothesis='Price far below session VWAP in a non-trending regime may revert toward VWAP.',
            required_data=['Completed primary OHLCV','Session VWAP (candle-approximated)'],
            entry=RuleGroup(children=[condition('mr_distance_vwap_pct','lt',-1.5),condition('adx','lte',20)]),
            exit=condition('mr_distance_vwap_pct','gte',0)),
    }
    return {key:value.model_dump(mode='json') for key,value in definitions.items()}


def research_templates():
    """Multi-asset or derivatives templates that the single-symbol spot rule engine cannot execute.

    Each points at the lab that studies it and, where one exists, the dedicated multi-asset engine that
    simulates it (``engine``); they are never single-symbol rule-engine strategies.
    """
    return {
        'relative_strength_rotation':dict(name='Relative strength rotation research',lab='#relative',engine=dict(endpoint='POST /api/quant/labs/rotation',mode='relative_strength'),
            hypothesis='Assets ranking highest on benchmark-relative return over several lookbacks may keep outperforming over the next horizon.',
            required_data=['Aligned completed candles for a fixed universe and benchmark','Quote volume for capacity gates'],
            entry_rules=['Rank the universe on equal-weight benchmark-relative returns at each completed close','Hold the top N; rebalance at the next contiguous open'],
            exit_rules=['Exit when an asset drops out of the top N at a rebalance'],
            assumptions=['Fixed user-selected universe; current membership introduces survivorship bias','Explicit fees and slippage per side'],
            risk_conditions=['Capacity gate on participation of bar quote volume','Concentration in correlated assets'],
            failure_scenarios=['Momentum crashes at regime turns','Rotation costs exceed the ranking edge']),
        'cross_sectional_momentum':dict(name='Cross-sectional momentum research',lab='#relative',engine=dict(endpoint='POST /api/quant/labs/rotation',mode='cross_sectional'),
            hypothesis='Past winners within a universe may outperform past losers over the next horizon.',
            required_data=['Aligned completed candles for a fixed universe'],
            entry_rules=['Rank trailing momentum at each completed close','Long top group; compare to bottom group descriptively'],
            exit_rules=['Fixed horizon or next rebalance'],
            assumptions=['Short leg is descriptive only unless shorting/borrow is modeled'],
            risk_conditions=['Top/bottom ties expand groups','Overlapping outcome windows'],
            failure_scenarios=['Sharp reversals in crowded winners','Small universes make ranks noisy']),
        'pairs_trading':dict(name='Pairs trading research',lab='#pairs',engine=dict(endpoint='POST /api/quant/labs/pairs'),
            hypothesis='Two cointegrated assets whose spread deviates by more than k standard deviations may revert toward the equilibrium.',
            required_data=['Aligned contiguous completed candles for both legs','Quote volume per leg for capacity'],
            entry_rules=['Formation segment: Engle-Granger test with multiple-testing adjustment','Trailing hedge ratio and spread z-score at each close','Enter when |z| >= entry; long the cheap leg, short the rich leg, both at next open'],
            exit_rules=['|z| <= exit','|z| >= stop (relationship break)','Maximum holding bars'],
            assumptions=['Short leg requires borrow or a perpetual; borrow fees and funding are not modeled','Per-leg fee, slippage and half spread'],
            risk_conditions=['Both legs scale to the smaller capacity','Legging risk scenario: second leg at bar close'],
            failure_scenarios=['Cointegration breaks out of sample','Hedge ratio drift','One-leg fills leave unhedged exposure']),
        'funding_basis':dict(name='Funding and basis research',lab='#derivatives',engine=dict(endpoint='POST /api/quant/labs/funding-carry'),
            hypothesis='Extreme perpetual funding and basis, together with rising open interest, may indicate crowded leverage that later unwinds.',
            required_data=['Perpetual and spot completed candles','Funding settlement history','Open interest history (about 30 days at Binance)','Mark and index price candles'],
            entry_rules=['Funding percentile and z-score vs prior settlements','Basis and premium in bps at identical closes','Crowding heuristic requires funding, OI-change and positioning percentiles'],
            exit_rules=['Funding normalizes toward its median','Basis converges'],
            assumptions=['Venue-specific positioning is not global positioning','Carry engine simulates funding payments and basis on a long-spot/short-perpetual pair; margin and liquidation are not simulated'],
            risk_conditions=['Liquidation history unavailable','Short history window for OI and ratios'],
            failure_scenarios=['Funding can stay extreme through strong trends','Basis trades need both legs and margin']),
        'order_flow_imbalance':dict(name='Order-flow imbalance research',lab='#orderflow',engine=dict(endpoint='POST /api/quant/labs/orderflow-imbalance'),
            hypothesis='Persistent aggressive buying or order-book imbalance may precede short-horizon price moves.',
            required_data=['Completed klines with exchange taker-buy volume (available)','Synchronized historical order-book depth (not stored; book-imbalance variants stay blocked)'],
            entry_rules=['Delta z-score of a completed bar versus the prior window at or beyond the threshold; enter in its direction at the next open'],
            exit_rules=['Fixed holding bars, exit at the open'],
            assumptions=['Kline taker volume only; queue position and latency are not modeled'],
            risk_conditions=['Book-imbalance backtests are blocked until synchronized historical book data exists'],
            failure_scenarios=['Spoofed or fleeting depth','Latency and queue position dominate small edges']),
    }


@quant_router.get('/strategies/schema')
def strategy_schema():
    return dict(rule_engine=RULE_ENGINE,schema=StrategyDefinition.model_json_schema(),fields=sorted(FIELDS),
                timeframes=list(INTERVAL_MS),templates=templates(),research_templates=research_templates(),
                limitations=['Definitions and rule evaluation do not place orders or establish executable portfolio performance.',
                             'Legacy paper sessions retain their original engine; these versions are not silently substituted.'])


@quant_router.post('/strategies/validate')
def validate_definition(definition:StrategyDefinition):
    return dict(rule_engine=RULE_ENGINE,definition=definition.model_dump(mode='json'),
                status='valid draft; not saved or executed')
