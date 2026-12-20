"""Single-symbol USD-M perpetual backtest: long or short, leverage, funding and liquidation.

Decisions come from the saved strategy's rules on completed candles; orders execute at the
next open. Each bar is processed conservatively:

1. Pending entry/exit at the open (adverse slippage, fee per side, pre-trade margin checks).
2. Funding settlements inside the bar are charged at the bar open price (mark proxy).
3. Liquidation if the open already breaches the liquidation price, else protective stop if
   touched (stop fills at the worse of stop and open), else liquidation if the adverse
   extreme reaches it. A stop between entry and liquidation is reached first on a
   continuous path; gaps through both are liquidations.
4. Signals at the close schedule the next open.

On liquidation the whole isolated margin is lost (conservative; exchanges may return a
residual). Last-trade OHLC is used as a proxy for mark price, which can differ.
"""
from decimal import Decimal,localcontext
import hashlib

from fastapi import HTTPException
from typing import Literal

from pydantic import BaseModel,ConfigDict,Field

from app.quant.api import quant_router
from app.quant.market_data import Candle,CandleQuery,INTERVAL_MS,bucket_start,encoded,utc_ms
from app.quant.perp_margin import funding_payment,liquidation_price,pretrade_check,MARGIN_ENGINE
from app.quant.portfolio_ledger import LedgerError

ENGINE='perpetual-isolated-backtest/2'  # v2: half-spread cost, spread and liquidity entry limits


def simulate_perp(bars,signals,funding,settings):
    """``signals[i]`` known at bars[i] close: dict(entry, exit) for a single-direction strategy, or
    dict(long_entry, long_exit, short_entry, short_exit) when ``settings['side']=='both'``.

    Direction both: one position at a time. Simultaneous long and short entries are a conflict and
    neither is taken. An opposite-side entry while positioned closes the position at the next open
    (reversal exit); a new position needs a later entry signal, so there is no same-bar flip.
    """
    with localcontext() as ctx:
        ctx.prec=50
        mode=settings['side'];side=mode if mode!='both' else None;s=1 if side=='long' else -1
        cross=settings.get('margin_mode','isolated')=='cross'
        lev=Decimal(settings['leverage']);mmr=Decimal(settings['mmr']);cum=Decimal(settings.get('cum','0'))
        fee_rate=Decimal(settings['fee_bps'])/10000;spread=Decimal(settings.get('spread_bps','0'))
        slip=(Decimal(settings['slippage_bps'])+spread/2)/10000  # adverse slippage plus half the assumed spread per side
        max_spread=Decimal(settings['max_spread_bps']) if settings.get('max_spread_bps') is not None else None
        min_quote=Decimal(settings.get('min_quote_volume','0'))
        stop_pct=Decimal(settings['stop_loss_pct'])/100;margin_per_trade=Decimal(settings['margin_per_trade'])
        wallet=Decimal(settings['initial_wallet']);position=None;pending=None
        trades=[];events=[];curve=[];funding_total=Decimal(0);fees_total=Decimal(0)
        fill=lambda price,buy:price*(1+slip) if buy else price*(1-slip)
        def close(price,time,reason,liquidated=False):
            nonlocal wallet,position,fees_total
            p=position;side=p['side'];s=1 if side=='long' else -1
            forfeited_wallet=wallet if liquidated and cross else Decimal(0)  # cross: every free balance backs the position
            fee=Decimal(0) if liquidated else p['qty']*price*fee_rate
            pnl=-p['margin'] if liquidated else s*p['qty']*(price-p['entry'])-fee
            wallet+=-forfeited_wallet if liquidated else p['margin']+s*p['qty']*(price-p['entry'])-fee
            fees_total+=fee
            trades.append(dict(side=side,entry_time=p['time'],exit_time=time,entry_price=str(p['entry']),exit_price=str(price),quantity=str(p['qty']),
                margin=str(p['opening_margin']),funding=str(p['funding']),fees=str(p['fee']+fee),net_pnl=str(pnl+p['funding']-p['fee']) if not liquidated else str(-p['opening_margin']-forfeited_wallet-p['fee']),
                exit_reason=reason,liquidated=liquidated,bars=p['bars']))
            position=None
        for i,bar in enumerate(bars):
            o,h,l,c=Decimal(bar.open),Decimal(bar.high),Decimal(bar.low),Decimal(bar.close)
            if position:side=position['side'];s=1 if side=='long' else -1
            if pending=='exit' and position:close(fill(o,s<0),bar.open_time,position.pop('exit_reason','signal exit'))
            elif pending in ('long','short') and position is None:
                side=pending;s=1 if side=='long' else -1
                price=fill(o,s>0);qty=margin_per_trade*lev/price
                stop=price*(1-s*stop_pct)
                qty=qty.quantize(Decimal('1e-12'))
                check=pretrade_check(side,qty,price,lev,max(wallet,Decimal(0)),Decimal(settings['fee_bps']),mmr,cum,
                    max_leverage=Decimal(settings['max_leverage']),min_liquidation_distance_pct=Decimal(settings['min_liquidation_distance_pct']),stop_price=stop)
                if check['allowed']:
                    fee=qty*price*fee_rate;margin=qty*price/lev;wallet-=margin+fee;fees_total+=fee
                    position=dict(side=side,qty=qty,entry=price,margin=margin,opening_margin=margin,fee=fee,funding=Decimal(0),time=bar.open_time,stop=stop,bars=0)
                    events.append(dict(time=bar.open_time,event='open',**({'side':side} if mode=='both' else {}),margin_check=check))
                else:events.append(dict(time=bar.open_time,event='entry_rejected',reasons=check['reasons']))
            pending=None
            if position:
                side=position['side'];s=1 if side=='long' else -1
                position['bars']+=1
                for ft,rate in funding:
                    if bar.open_time<=ft<bar.end_time:
                        pay=funding_payment(side,position['qty'],o,rate)
                        position['margin']+=pay;position['funding']+=pay;funding_total+=pay
                        events.append(dict(time=ft,event='funding',rate=str(rate),payment=str(pay)))
                collateral=position['margin']+(max(wallet,Decimal(0)) if cross else 0)
                liq=liquidation_price(side,position['qty'],position['entry'],max(collateral,Decimal(0)),mmr,cum) if collateral>0 else position['entry']
                adverse=l if s>0 else h
                gapped=liq is not None and (o<=liq if s>0 else o>=liq)
                stop_hit=(l<=position['stop']) if s>0 else (h>=position['stop'])
                if gapped:close(liq,bar.open_time,'liquidation (gap through liquidation price)',True)
                elif stop_hit:
                    raw=min(o,position['stop']) if s>0 else max(o,position['stop'])
                    close(fill(raw,s<0),bar.open_time,'protective stop')
                elif liq is not None and (adverse<=liq if s>0 else adverse>=liq):close(liq,bar.open_time,'liquidation',True)
            if i<len(bars)-1:
                sig=signals[i]
                if mode=='both':
                    wants=[x for x in ('long','short') if sig.get(x+'_entry')]
                    exit_now=bool(position and (sig.get(position['side']+'_exit') or sig.get(('short' if position['side']=='long' else 'long')+'_entry')))
                    reason=('reversal exit' if position and sig.get(('short' if position['side']=='long' else 'long')+'_entry') and not sig.get(position['side']+'_exit') else 'signal exit')
                else:
                    wants=[side] if sig.get('entry') else [];exit_now=bool(sig.get('exit'));reason='signal exit'
                if position is None and len(wants)>1:events.append(dict(time=bar.end_time,event='entry_rejected',reasons=['Long and short entries both passed; conflicting signal skipped']))
                elif position is None and wants:
                    blocked=[]
                    if max_spread is not None and spread>max_spread:blocked.append('Assumed spread exceeds strategy entry limit')
                    if Decimal(bar.quote_volume)<min_quote:blocked.append('Signal candle quote volume below strategy minimum')
                    if blocked:events.append(dict(time=bar.end_time,event='entry_rejected',reasons=blocked))
                    else:pending=wants[0]
                elif position and (exit_now or position['bars']>=settings['max_holding_bars']):
                    pending='exit';position['exit_reason']=reason if exit_now else 'maximum holding'
            ps=(1 if position['side']=='long' else -1) if position else 0
            equity=wallet+(position['margin']+ps*position['qty']*(c-position['entry']) if position else 0)
            curve.append(dict(time=bar.end_time,equity=str(equity),open_position=position is not None))
        realized=[Decimal(t['net_pnl']) for t in trades]
        return dict(trades=trades,events=events,equity_curve=curve,open_position_at_end=position is not None,
            summary=dict(initial_wallet=str(settings['initial_wallet']),final_equity=curve[-1]['equity'] if curve else str(wallet),
                closed_trades=len(trades),liquidations=sum(1 for t in trades if t['liquidated']),net_closed_pnl=str(sum(realized,Decimal(0))),
                funding_total=str(funding_total),fees_total=str(fees_total),wins=sum(1 for x in realized if x>0)))


class PerpBacktestRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    limit:int=Field(default=500,ge=50,le=1000,strict=True)
    end:int|None=Field(default=None,gt=0)
    leverage:Decimal=Field(default=Decimal('3'),ge=1,le=125)
    max_leverage:Decimal=Field(default=Decimal('10'),ge=1,le=125)
    maintenance_margin_rate:Decimal=Field(default=Decimal('0.004'),gt=0,lt=Decimal('0.5'))
    maintenance_amount:Decimal=Field(default=Decimal('0'),ge=0)
    min_liquidation_distance_pct:Decimal=Field(default=Decimal('5'),ge=0,le=100)
    initial_wallet:Decimal=Field(default=Decimal('10000'),gt=0,le=Decimal('1e12'))
    margin_per_trade:Decimal=Field(default=Decimal('500'),gt=0,le=Decimal('1e12'))
    assumption_source:str=Field(min_length=10,max_length=200)
    spread_bps:Decimal=Field(default=Decimal('2'),ge=0,le=1000)
    margin_mode:Literal['isolated','cross']='isolated'


@quant_router.post('/strategies/{strategy_id}/versions/{version}/perp-backtests')
def perp_backtest(strategy_id:str,version:int,request:PerpBacktestRequest):
    from app.quant.backtest_api import collect_strategy_datasets
    from app.quant.derivatives import FuturesData
    from app.quant.labs_api import _slots
    from app.quant.market_data import ProviderError
    from app.quant.strategy_preview import strategy_observations
    from app.quant.strategy_registry import get_version
    from app.quant.strategy_rules import RuleEvaluator,StrategyDefinition
    stored=get_version(strategy_id,version);definition=StrategyDefinition.model_validate(stored['definition'])
    if definition.product!='perpetual' or len(definition.symbols)!=1:
        raise HTTPException(422,'Perpetual backtests require a saved single-symbol perpetual strategy')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        symbol=definition.symbols[0];duration=INTERVAL_MS[definition.timeframe]
        end=request.end or bucket_start(utc_ms(),definition.timeframe)
        query=CandleQuery(product='perpetual',symbol=symbol,interval=definition.timeframe,end=end,limit=request.limit,closed_only=True)
        try:
            datasets,frozen=collect_strategy_datasets(definition,query)
            funding=FuturesData().funding(symbol,frozen[0],frozen[1])
        except ProviderError as error:raise HTTPException(503,str(error)) from None
        except (ValueError,LedgerError) as error:raise HTTPException(422,str(error)) from None
        bars=[Candle.model_validate(b) for b in datasets[symbol][definition.timeframe]['bars']]
        evaluator=RuleEvaluator(strategy_observations(definition,datasets[symbol]),definition.blocks)
        signals=[]
        for bar in bars:
            d=evaluator.decision(definition,bar.end_time)
            if definition.direction=='both':
                signals.append(dict(long_entry=bool(d.get('entry_passed')),long_exit=bool(d.get('exit_passed')),
                    short_entry=bool(d.get('short_entry_passed')),short_exit=bool(d.get('short_exit_passed'))))
            else:signals.append(dict(entry=bool(d.get('entry_passed')),exit=bool(d.get('exit_passed'))))
        settings=dict(side=definition.direction,leverage=str(request.leverage),mmr=str(request.maintenance_margin_rate),cum=str(request.maintenance_amount),
            fee_bps=str(definition.execution.fee_bps_per_side),slippage_bps=str(definition.execution.slippage_bps_per_side),
            stop_loss_pct=str(definition.risk.stop_loss_pct),max_holding_bars=definition.risk.max_holding_bars or 10**9,
            margin_per_trade=str(request.margin_per_trade),initial_wallet=str(request.initial_wallet),
            max_leverage=str(request.max_leverage),min_liquidation_distance_pct=str(request.min_liquidation_distance_pct),
            spread_bps=str(request.spread_bps),max_spread_bps=str(definition.risk.max_spread_bps),min_quote_volume=str(definition.risk.min_quote_volume),
            **({'margin_mode':'cross'} if request.margin_mode=='cross' else {}))
        try:result=simulate_perp(bars,signals,[(f['time'],f['rate']) for f in funding],settings)
        except LedgerError as error:raise HTTPException(422,str(error)) from None
        identity=dict(engine=ENGINE,strategy_hash=stored['content_hash'],settings=settings,window=frozen,
            datasets={f:d['dataset_hash'] for f,d in datasets[symbol].items()},funding=funding)
        output=dict(engine=ENGINE,margin_engine=MARGIN_ENGINE,run_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),request=dict(request.model_dump(mode='json'),end=frozen[1]),
            strategy_id=strategy_id,version=version,symbol=symbol,window=dict(start=frozen[0],end=frozen[1]),settings=settings,
            assumption_source=request.assumption_source,funding_settlements=len(funding),result=result,limitations=[
                ('Cross margin: the whole wallet backs the position, so liquidation is further away but forfeits every free balance.' if request.margin_mode=='cross' else 'Isolated margin.')+' One position, linear USDT contract. Maintenance margin rate and amount are declared assumptions, not your account bracket.',
                'Funding uses historical settlement rates charged at the bar open price as a mark-price proxy.',
                'Liquidation uses last-trade OHLC as a mark proxy and forfeits the whole '+('wallet' if request.margin_mode=='cross' else 'isolated margin')+'; real liquidation uses mark price and may return a residual.',
                'Signals at a completed close execute at the next open with declared slippage and fee per side. No partial fills or order-book depth.',
                'Single symbol only; multi-asset cross-margin netting is not modeled. Pre-trade checks use the stricter isolated liquidation price in both modes.',
                *(['Direction both: one position at a time; simultaneous long and short entries are skipped as conflicts, and an opposite entry closes the position at the next open without a same-bar reversal.'] if definition.direction=='both' else [])])
        store(output)
        return output
    finally:_slots.release()


def perp_db():
    from app.quant.backtest_api import results_db
    db=results_db()
    db.executescript('''CREATE TABLE IF NOT EXISTS perp_backtests(run_hash TEXT PRIMARY KEY,strategy_id TEXT NOT NULL,version INTEGER NOT NULL,created INTEGER NOT NULL,result TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS immutable_perp_update BEFORE UPDATE ON perp_backtests BEGIN SELECT RAISE(ABORT,'Perpetual backtests are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_perp_delete BEFORE DELETE ON perp_backtests BEGIN SELECT RAISE(ABORT,'Perpetual backtests are immutable'); END;''')
    return db


def store(output):
    from contextlib import closing
    with closing(perp_db()) as db:
        db.execute('INSERT OR IGNORE INTO perp_backtests VALUES(?,?,?,?,?)',(output['run_hash'],output['strategy_id'],output['version'],utc_ms(),encoded(output)));db.commit()


def load_perp(run_hash):
    import json
    from contextlib import closing
    with closing(perp_db()) as db:row=db.execute('SELECT result FROM perp_backtests WHERE run_hash=?',(run_hash,)).fetchone()
    if row is None:raise HTTPException(404,'Perpetual backtest not found')
    return json.loads(row[0])


@quant_router.get('/perp-backtests')
def list_perp_backtests():
    from contextlib import closing
    with closing(perp_db()) as db:
        rows=db.execute("SELECT run_hash,strategy_id,version,created,json_extract(result,'$.symbol'),json_extract(result,'$.result.summary') FROM perp_backtests ORDER BY created DESC LIMIT 100").fetchall()
    import json
    return dict(backtests=[dict(run_hash=r[0],strategy_id=r[1],version=r[2],created=r[3],symbol=r[4],summary=json.loads(r[5])) for r in rows])


@quant_router.get('/perp-backtests/{run_hash}')
def get_perp_backtest(run_hash:str):return load_perp(run_hash)


@quant_router.post('/perp-backtests/{run_hash}/replay')
def replay_perp_backtest(run_hash:str):
    """Re-collect the frozen window and re-run; reports whether hash and result match exactly."""
    stored=load_perp(run_hash)
    rerun=perp_backtest(stored['strategy_id'],stored['version'],PerpBacktestRequest.model_validate(stored['request']))
    return dict(run_hash=run_hash,replay_hash=rerun['run_hash'],status='matched' if rerun['run_hash']==run_hash and rerun['result']==stored['result'] else 'mismatch')
