"""Bounded saved-strategy simulations with immutable results and offline replay."""
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import json
import tempfile
import statsmodels

from fastapi import HTTPException
from typing import Any

from pydantic import Field,model_serializer,model_validator

from app.quant.api import quant_router,candles,service
from app.quant.backtest_runner import run_backtest
from app.quant.execution_model import TradingCosts,LiquidityBudget
from app.quant.labs_api import _slots,RESEARCH_ENGINE_VERSION
from app.quant.market_data import Candle,CandleQuery,INTERVAL_MS,bucket_start,expected_bars,utc_ms,encoded
from app.quant.portfolio_ledger import LedgerError
from app.quant.strategy_preview import required_fields,strategy_observations
from app.quant.strategy_registry import get_version
from app.quant.strategy_rules import StrictModel,StrategyDefinition,RuleEvaluator


class InstrumentAssumption(StrictModel):
    tick_size:Decimal=Field(gt=0,le=Decimal('1e9'))
    step_size:Decimal=Field(gt=0,le=Decimal('1e9'))
    min_quantity:Decimal=Field(gt=0,le=Decimal('1e9'))
    min_notional:Decimal=Field(gt=0,le=Decimal('1e12'))
    buy_capacity_base:Decimal=Field(ge=0,le=Decimal('1e15'))
    sell_capacity_base:Decimal=Field(ge=0,le=Decimal('1e15'))


class BacktestRequest(StrictModel):
    dataset:CandleQuery=Field(default_factory=CandleQuery)
    initial_cash:Decimal=Field(default=Decimal('10000'),gt=0,le=Decimal('1e12'))
    quote_asset:str=Field(default='USDT',pattern=r'^[A-Z0-9]{2,15}$')
    spread_bps:Decimal=Field(default=Decimal('10'),ge=0,le=1000)
    market_gap_cap_bps:Decimal=Field(default=Decimal('100'),ge=0,le=1000)
    assumption_source:str=Field(min_length=10,max_length=200)
    instruments:dict[str,InstrumentAssumption]=Field(min_length=1,max_length=10)
    # Optional central risk budget. Omitted from canonical dumps when absent so legacy
    # request identities, run hashes and replays stay byte-identical.
    portfolio_risk:dict[str,Any]|None=None

    @model_serializer(mode='wrap')
    def canonical(self,handler):
        data=handler(self)
        if data.get('portfolio_risk') is None:data.pop('portfolio_risk',None)
        return data

    @model_validator(mode='after')
    def bounded(self):
        if self.portfolio_risk is not None:
            from app.quant.portfolio_risk import PortfolioRiskPolicy
            try:PortfolioRiskPolicy.parse(self.portfolio_risk)
            except LedgerError as error:raise ValueError(str(error)) from None
        if not self.dataset.closed_only or not 2<=self.dataset.limit<=1000:raise ValueError('Backtests require 2 to 1000 closed primary candles')
        if self.dataset.limit*len(self.instruments)>4000:raise ValueError('Backtest panel exceeds 4000 symbol-bars')
        return self


def results_db():
    db=service().store.connect()
    db.executescript('''CREATE TABLE IF NOT EXISTS quant_backtests (
        run_hash TEXT PRIMARY KEY, strategy_id TEXT NOT NULL, version INTEGER NOT NULL,
        created INTEGER NOT NULL, result TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS immutable_backtest_update BEFORE UPDATE ON quant_backtests
        BEGIN SELECT RAISE(ABORT,'Backtests are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_backtest_delete BEFORE DELETE ON quant_backtests
        BEGIN SELECT RAISE(ABORT,'Backtests are immutable'); END;''')
    return db


def feature_identity():
    return dict(feature_engine=RESEARCH_ENGINE_VERSION,statistical_backend='statsmodels/'+statsmodels.__version__)


def execute_frozen(definition,strategy_hash,request,datasets,strategy_reference,execution_window=None):
    primary={s:datasets[s][definition.timeframe] for s in definition.symbols}
    observations={s:strategy_observations(definition,datasets[s]) for s in definition.symbols}
    evaluators={s:RuleEvaluator(rows,definition.blocks) for s,rows in observations.items()}
    bars={s:[Candle.model_validate(b) for b in data['bars']] for s,data in primary.items()}
    history=bars
    if execution_window is not None:
        start,end=execution_window
        bars={s:[b for b in series if start<=b.open_time and b.end_time<=end] for s,series in bars.items()}
    instruments={s:{k:getattr(f,k) for k in ('tick_size','step_size','min_quantity','min_notional')} for s,f in request.instruments.items()}
    capacities={b.open_time:{s:LiquidityBudget(f.buy_capacity_base,f.sell_capacity_base,b.open_time,
        request.assumption_source,'explicit_assumption',1) for s,f in request.instruments.items()}
        for b in next(iter(bars.values()))}
    volatility={s:{r['end_time']:str(r['realized_volatility_pct']) for r in rows[definition.timeframe]
        if r.get('realized_volatility_pct') is not None and r['realized_volatility_pct']>0} for s,rows in observations.items()}
    atr=None
    if definition.sizing.method=='atr_risk':
        atr={s:{r['end_time']:str(r['atr']) for r in rows[definition.timeframe] if r.get('atr') is not None and r['atr']>0} for s,rows in observations.items()}
    costs=TradingCosts(request.spread_bps,definition.execution.slippage_bps_per_side,request.assumption_source)
    with tempfile.TemporaryDirectory(prefix='strategy-backtest-') as directory:
        return run_backtest(Path(directory)/'ledger.sqlite3',definition,strategy_hash,bars,evaluators,instruments,costs,capacities,
            initial_cash=request.initial_cash,quote_asset=request.quote_asset,market_gap_cap_bps=request.market_gap_cap_bps,
            volatility=volatility,strategy_reference=strategy_reference,
            **(dict(portfolio_risk=request.portfolio_risk,risk_history=history) if request.portfolio_risk is not None else {}),
            **(dict(atr=atr) if atr is not None else {}),feature_identity=dict(**feature_identity(),
                dataset_hashes={s:{f:d['dataset_hash'] for f,d in frames.items()} for s,frames in datasets.items()}))


def collect_strategy_datasets(definition,query):
    """Collect one frozen universe/window; caller owns the bounded study slot."""
    datasets={};p=definition.parameters
    warmup=max(250,p.volatility_window+p.percentile_lookback+5,p.mr_window+5,p.volume_profile_window+5,p.lookback+p.retest_bars+5)
    frozen=None
    for symbol in sorted(definition.symbols):
        primary=candles(query.model_copy(update={'symbol':symbol}))
        if len(primary['bars'])>1000:raise LedgerError('Backtest exceeds 1000 primary candles')
        if frozen is None:frozen=(primary['start'],primary['end'])
        if (primary['start'],primary['end'])!=frozen:raise LedgerError('Dataset windows differ across the fixed universe')
        datasets[symbol]={definition.timeframe:primary}
        for frame in required_fields(definition):
            if frame==definition.timeframe:continue
            start=bucket_start(max(0,primary['start']-warmup*INTERVAL_MS[frame]),frame)
            datasets[symbol][frame]=candles(CandleQuery(product=definition.product,symbol=symbol,interval=frame,
                start=start,end=primary['end'],limit=5000,closed_only=True,refresh=query.refresh))
    if sum(len(frames[definition.timeframe]['bars']) for frames in datasets.values())>4000:raise LedgerError('Backtest panel exceeds 4000 symbol-bars')
    return datasets,frozen


@quant_router.post('/strategies/{strategy_id}/versions/{version}/backtests')
def create_backtest(strategy_id:str,version:int,request:BacktestRequest):
    stored=get_version(strategy_id,version);definition=StrategyDefinition.model_validate(stored['definition']);query=request.dataset
    if definition.product not in ('spot','nse') or definition.direction!='long':raise HTTPException(422,'This backtest engine requires an unlevered long spot or NSE cash strategy')
    if (definition.product=='nse')!=(request.quote_asset=='INR'):raise HTTPException(422,'NSE backtests are denominated in INR; crypto spot backtests are not')
    if set(request.instruments)!=set(definition.symbols):raise HTTPException(422,'Provide instrument and capacity assumptions for the complete saved universe')
    if query.product!=definition.product or query.interval!=definition.timeframe or query.symbol not in definition.symbols:
        raise HTTPException(422,'Dataset must match the saved strategy product, primary timeframe and universe')
    if query.end is None:
        start,end=query.bounds(utc_ms());end=bucket_start(end,query.interval)
        query=query.model_copy(update={'start':start,'end':end})
    if query.start is not None and expected_bars(query.product,query.interval,query.start,query.end)>1001:
        raise HTTPException(422,'Backtest exceeds 1000 primary candles')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        datasets,frozen=collect_strategy_datasets(definition,query)
        result=execute_frozen(definition,stored['content_hash'],request,datasets,dict(strategy_id=strategy_id,version=version))
        result.update(strategy_id=strategy_id,version=version,created=utc_ms(),datasets=datasets,
            request=request.model_dump(mode='json'),dataset_hashes={s:{f:d['dataset_hash'] for f,d in frames.items()} for s,frames in datasets.items()})
        result['request']['dataset'].update(start=frozen[0],end=frozen[1],refresh=False)
        with closing(results_db()) as db:
            db.execute('INSERT OR IGNORE INTO quant_backtests VALUES(?,?,?,?,?)',
                (result['run_hash'],strategy_id,version,result['created'],encoded(result)));db.commit()
            # Identical replay retains the original immutable collection evidence.
            row=db.execute('SELECT result FROM quant_backtests WHERE run_hash=?',(result['run_hash'],)).fetchone()
        return json.loads(row[0])
    except (ValueError,LedgerError) as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


@quant_router.get('/backtests')
def list_backtests():
    with closing(results_db()) as db:
        rows=db.execute("SELECT run_hash,strategy_id,version,created,json_extract(result,'$.portfolio.equity'),json_extract(result,'$.portfolio.initial_cash') FROM quant_backtests ORDER BY created DESC LIMIT 100").fetchall()
    return dict(backtests=[dict(run_hash=r[0],strategy_id=r[1],version=r[2],created=r[3],final_equity=r[4],initial_cash=r[5]) for r in rows])


@quant_router.get('/backtests/{run_hash}')
def get_backtest(run_hash:str):
    with closing(results_db()) as db:row=db.execute('SELECT result FROM quant_backtests WHERE run_hash=?',(run_hash,)).fetchone()
    if row is None:raise HTTPException(404,'Backtest not found')
    return json.loads(row[0])


@quant_router.post('/backtests/{run_hash}/replay')
def replay_backtest(run_hash:str):
    original=get_backtest(run_hash)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        if any(original['settings']['feature_identity'].get(k)!=v for k,v in feature_identity().items()):raise HTTPException(409,'Feature engine changed; create a new experiment instead')
        replay=execute_frozen(StrategyDefinition.model_validate(original['settings']['definition']),original['settings']['strategy_hash'],
            BacktestRequest.model_validate(original['request']),original['datasets'],original['settings'].get('strategy_reference'))
        for key in ('run_hash','portfolio','equity_curve','decisions','execution_groups','order_events','positions','risk_events','audit','reconciliation'):
            if replay[key]!=original[key]:raise HTTPException(409,'Replay differs from immutable evidence: '+key)
        return dict(status='verified',run_hash=run_hash,verified_at=utc_ms(),source='Stored frozen datasets; no market provider calls',
            checks=['Run identity','Every decision and fill','Equity curve','Financial ledger audit','Position reconciliation'])
    except ValueError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()
