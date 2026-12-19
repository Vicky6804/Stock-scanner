"""Read-only frozen-run performance reports and explicitly scoped comparisons."""
from decimal import Decimal

from fastapi import HTTPException,Query
from pydantic import Field

from app.quant.api import quant_router
from app.quant.backtest_api import get_backtest
from app.quant.labs_api import _slots
from app.quant.market_data import utc_ms
from app.quant.performance import performance_report
from app.quant.portfolio_ledger import LedgerError,digest
from app.quant.strategy_rules import StrictModel


@quant_router.get('/backtests/{run_hash}/performance')
def get_performance(run_hash:str,risk_free_pct:Decimal=Query(default=Decimal('0'),ge=-50,le=100),
                    benchmark:str=Query(default='equal_weight',min_length=3,max_length=30)):
    source=get_backtest(run_hash)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        report=performance_report(source,risk_free_pct,benchmark)
        report.update(calculated_at=utc_ms(),dataset_hashes=source['dataset_hashes'],source_created=source['created'],
            data_sources={s:{f:{key:d.get(key) for key in ('product','source','start','end','fetched_at','exchange_time')}
                for f,d in frames.items()} for s,frames in source['datasets'].items()})
        return report
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()


class PerformanceComparison(StrictModel):
    run_hashes:list[str]=Field(min_length=2,max_length=5)
    risk_free_pct:Decimal=Field(default=Decimal('0'),ge=-50,le=100)
    benchmark:str=Field(default='equal_weight',min_length=3,max_length=30)


@quant_router.post('/performance/compare')
def compare_performance(request:PerformanceComparison):
    if len(set(request.run_hashes))!=len(request.run_hashes):raise HTTPException(422,'Choose distinct experiments for comparison')
    sources=[get_backtest(key) for key in request.run_hashes]
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        rows=[];contexts=[]
        for source in sources:
            report=performance_report(source,request.risk_free_pct,request.benchmark)
            settings=source['settings'];frame=settings['definition']['timeframe']
            context=dict(interval=frame,bars_hash=digest(settings['bars']),symbols=sorted(settings['bars']))
            contexts.append(context)
            rows.append(dict(run_hash=source['run_hash'],strategy_id=source['strategy_id'],version=source['version'],
                analytics_hash=report['analytics_hash'],summary=report['summary'],trades=report['trades'],execution=report['execution'],
                benchmark_analysis={k:v for k,v in report['benchmark_analysis'].items() if k!='curve'},context=context,
                initial_cash=source['portfolio']['initial_cash'],costs=settings['costs']))
        matched=all(c==contexts[0] for c in contexts[1:])
        return dict(calculated_at=utc_ms(),same_market_sample=matched,experiments=rows,
            interpretation='Same fixed universe, timeframe and exact candle panel; inspect differing capital/rules/cost assumptions.' if matched else
                'Market samples differ. Returns are descriptive and cannot be treated as a controlled strategy ranking.',
            limitation='In-sample comparison is not independent validation. No strategy is selected or deployed.')
    except LedgerError as error:raise HTTPException(422,str(error)) from None
    finally:_slots.release()
