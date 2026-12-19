"""Versioned descriptive analytics from frozen execution evidence; no provider calls."""
from bisect import bisect_right
from datetime import datetime,timezone
from decimal import Decimal

from app.quant.market_data import INTERVAL_MS
from app.quant.portfolio_ledger import decimal_math,text,digest,LedgerError,EPS,timestamp

ANALYTICS_ENGINE='spot-performance-analytics/2'
DAY=86400000;YEAR=365*DAY
ZERO=Decimal(0);ONE=Decimal(1)


def number(value):
    if isinstance(value,(float,bool)):raise LedgerError('Analytics amounts require exact decimal values')
    try:value=Decimal(value)
    except Exception:raise LedgerError('Invalid analytics amount') from None
    if not value.is_finite():raise LedgerError('Non-finite analytics amount')
    return value


def ratio(numerator,denominator):
    return text(numerator/denominator) if denominator else None


def average(values):return sum(values,ZERO)/len(values) if values else None


def variance(values):
    mean=average(values)
    return sum(((v-mean)**2 for v in values),ZERO)/(len(values)-1) if len(values)>1 else None


def metric(value,reason=None):return dict(value=text(value) if value is not None else None,reason=reason if value is None else None)


@decimal_math
def equity_statistics(points,interval,risk_free_pct='0'):
    duration=INTERVAL_MS[interval];rf=number(risk_free_pct)
    if not -50<=rf<=100:raise LedgerError('Annual risk-free percentage must be between -50 and 100')
    if len(points)<3:raise LedgerError('Analytics require initial equity and at least two native observations')
    times=[p['time'] for p in points];equities=[number(p['equity']) for p in points]
    for time in times:timestamp(time)
    if any(b-a!=duration for a,b in zip(times,times[1:])) or any(e<=0 for e in equities):raise LedgerError('Equity observations must be positive and natively contiguous')
    returns=[b/a-1 for a,b in zip(equities,equities[1:])];elapsed=times[-1]-times[0]
    peak=equities[0];peak_time=times[0];drawdown=[];episodes=[];episode=None
    maximum=maximum_quote=ZERO;worst=None
    for time,equity in zip(times,equities):
        if equity>=peak:
            if episode is not None:
                episode.update(recovery_time=time,duration_ms=time-episode['peak_time'],unrecovered=False);episodes.append(episode);episode=None
            peak=equity;peak_time=time
        loss=peak-equity;fraction=loss/peak
        if fraction>0 and episode is None:episode=dict(peak_time=peak_time,trough_time=time,max_drawdown_pct=text(100*fraction),recovery_time=None,unrecovered=True)
        if episode is not None and fraction>number(episode['max_drawdown_pct'])/100:episode.update(trough_time=time,max_drawdown_pct=text(100*fraction))
        if fraction>maximum:maximum=fraction;worst=dict(peak_time=peak_time,trough_time=time)
        maximum_quote=max(maximum_quote,loss)
        drawdown.append(dict(time=time,equity=text(equity),peak_equity=text(peak),drawdown_pct=text(-100*fraction),drawdown_quote=text(-loss)))
    if episode is not None:episode['duration_ms']=times[-1]-episode['peak_time'];episodes.append(episode)
    annual=Decimal(YEAR)/duration;target=(1+rf/100)**(ONE/annual)-1
    mean=average(returns);var=variance(returns);std=var.sqrt() if var is not None else None
    downside=(sum((min(r-target,ZERO)**2 for r in returns),ZERO)/len(returns)).sqrt()
    adequate=len(returns)>=30 and elapsed>=30*DAY
    gate='Requires at least 30 native returns spanning 30 calendar days'
    sharpe=(mean-target)/std*annual.sqrt() if adequate and std else None
    sortino=(mean-target)/downside*annual.sqrt() if adequate and downside else None
    cagr=(equities[-1]/equities[0])**(Decimal(YEAR)/elapsed)-1 if elapsed>=YEAR else None
    tail_gate=len(returns)>=100 and elapsed>=30*DAY
    ordered=sorted(returns);position=Decimal(len(ordered)-1)*Decimal('.05');index=int(position);weight=position-index
    quantile=ordered[index]*(1-weight)+ordered[min(index+1,len(ordered)-1)]*weight
    count=Decimal(len(ordered))*Decimal('.05');whole=int(count);fraction=count-whole
    tail_sum=sum(ordered[:whole],ZERO)+(ordered[whole]*fraction if fraction else ZERO)
    tail_mean=tail_sum/count
    summary=dict(initial_equity=text(equities[0]),final_equity=text(equities[-1]),net_profit_quote=text(equities[-1]-equities[0]),
        total_return_pct=text(100*(equities[-1]/equities[0]-1)),max_drawdown_pct=text(100*maximum),max_drawdown_quote=text(maximum_quote),
        max_drawdown_duration_ms=max((e['duration_ms'] for e in episodes),default=0),worst_drawdown=worst,
        recovery_factor=metric((equities[-1]-equities[0])/maximum_quote if maximum_quote else None,'No observed drawdown denominator'),
        annualized_return_pct=metric(100*cagr if cagr is not None else None,'CAGR requires at least 365 elapsed days'),
        annualized_volatility_pct=metric(100*std*annual.sqrt() if adequate and std is not None else None,gate),
        sharpe=metric(sharpe,gate if not adequate else 'Zero observed return standard deviation'),
        sortino=metric(sortino,gate if not adequate else 'No observed downside deviation below the per-bar target'),
        calmar=metric(cagr/maximum if cagr is not None and maximum else None,'Requires 365 elapsed days and a positive maximum drawdown'),
        value_at_risk_95_pct=metric(100*max(ZERO,-quantile) if tail_gate else None,'Requires 100 native returns spanning 30 calendar days'),
        expected_shortfall_95_pct=metric(100*max(ZERO,-tail_mean) if tail_gate else None,'Requires 100 native returns spanning 30 calendar days'),
        mean_native_return_pct=text(100*mean),native_return_std_pct=text(100*std) if std is not None else None)
    return dict(summary=summary,drawdown=drawdown,drawdown_episodes=episodes,
        returns=[dict(time=t,return_pct=text(100*r)) for t,r in zip(times[1:],returns)],
        conventions=dict(interval=interval,annual_periods=text(annual),annual_days=365,risk_free_annual_pct=text(rf),
            per_bar_target_pct=text(100*target),sample_returns=len(returns),elapsed_ms=elapsed,
            volatility='Sample standard deviation, n-1 denominator',sortino='Root mean squared negative target shortfall over all observations',
            tails='Native-period losses; linear type-7 empirical 5th percentile and fractional worst-5% mean',
            drawdown='Observed completed-close equity, with initial cash baseline; no inferred intrabar portfolio path'))


@decimal_math
def trade_statistics(campaigns):
    pnl=[number(c['realized_pnl']) for c in campaigns];wins=[v for v in pnl if v>0];losses=[v for v in pnl if v<0]
    gross_win=sum(wins,ZERO);gross_loss=-sum(losses,ZERO)
    streak_win=streak_loss=max_win=max_loss=0
    for value in pnl:
        streak_win=streak_win+1 if value>0 else 0;streak_loss=streak_loss+1 if value<0 else 0
        max_win=max(max_win,streak_win);max_loss=max(max_loss,streak_loss)
    durations=[Decimal(c['exit_time']-c['entry_time']) for c in campaigns]
    if any(v<0 for v in durations):raise LedgerError('Campaign exit precedes entry')
    avgwin=average(wins);avgloss=average(losses)
    return dict(closed_campaigns=len(pnl),winning_campaigns=len(wins),losing_campaigns=len(losses),breakeven_campaigns=len(pnl)-len(wins)-len(losses),
        realized_pnl_quote=text(sum(pnl,ZERO)),gross_winning_pnl_quote=text(gross_win),gross_losing_pnl_quote=text(gross_loss),
        win_rate_pct=metric(Decimal(100)*len(wins)/len(pnl) if pnl else None,'No closed campaigns'),
        profit_factor=metric(gross_win/gross_loss if gross_loss else None,'No losing closed-campaign PnL denominator'),
        expectancy_quote=metric(average(pnl),'No closed campaigns'),average_win_quote=metric(avgwin,'No winning closed campaigns'),
        average_loss_quote=metric(avgloss,'No losing closed campaigns'),
        payoff_ratio=metric(avgwin/-avgloss if avgwin is not None and avgloss is not None else None,'Requires both winning and losing closed campaigns'),
        max_consecutive_wins=max_win,max_consecutive_losses=max_loss,average_holding_ms=metric(average(durations),'No closed campaigns'))


@decimal_math
def monthly_returns(points,interval):
    if INTERVAL_MS[interval]>DAY:return dict(available=False,reason='Native candles cross daily/monthly boundaries; exact monthly marks are unavailable',months=[])
    months={}
    for before,after in zip(points,points[1:]):
        stamp=datetime.fromtimestamp((after['time']-1)/1000,timezone.utc);key=stamp.strftime('%Y-%m')
        if key not in months:months[key]=dict(month=key,start=before['time'],end=after['time'],start_equity=before['equity'],end_equity=after['equity'])
        else:months[key].update(end=after['time'],end_equity=after['equity'])
    for entry in months.values():
        year,month=map(int,entry['month'].split('-'));start=int(datetime(year,month,1,tzinfo=timezone.utc).timestamp()*1000)
        end=int(datetime(year+int(month==12),1 if month==12 else month+1,1,tzinfo=timezone.utc).timestamp()*1000)
        entry.update(return_pct=text(100*(number(entry['end_equity'])/number(entry['start_equity'])-1)),partial=entry['start']!=start or entry['end']!=end)
    return dict(available=True,reason=None,months=list(months.values()))


@decimal_math
def benchmark_statistics(result,points,benchmark):
    symbols=sorted(result['settings']['bars']) if benchmark=='equal_weight' else [benchmark]
    if any(s not in result['settings']['bars'] for s in symbols):raise LedgerError('Benchmark must be equal_weight or a symbol in this frozen universe')
    initial=number(points[0]['equity']);curves=[];basis={s:number(result['settings']['bars'][s][0]['open']) for s in symbols}
    values=[initial]
    for index,point in enumerate(points[1:]):
        value=initial*sum((number(result['settings']['bars'][s][index]['close'])/basis[s] for s in symbols),ZERO)/len(symbols)
        values.append(value);curves.append(dict(time=point['time'],equity=text(value)))
    portfolio_returns=[number(b['equity'])/number(a['equity'])-1 for a,b in zip(points,points[1:])]
    reference_returns=[b/a-1 for a,b in zip(values,values[1:])];n=len(reference_returns)
    var=variance(reference_returns);own_var=variance(portfolio_returns)
    own_mean=average(portfolio_returns);reference_mean=average(reference_returns)
    covariance=sum(((a-own_mean)*(b-reference_mean) for a,b in zip(portfolio_returns,reference_returns)),ZERO)/(n-1) if n>1 else None
    beta=covariance/var if n>=3 and var else None
    correlation=covariance/(var*own_var).sqrt() if n>=3 and var and own_var else None
    if correlation is not None:correlation=max(-ONE,min(ONE,correlation))
    growth=values[-1]/initial;own=number(points[-1]['equity'])/initial
    return dict(name=benchmark,symbols=symbols,gross_return_pct=text(100*(growth-1)),
        net_strategy_minus_gross_benchmark_pp=text(100*(own-growth)),relative_growth_pct=text(100*(own/growth-1)),
        beta=metric(beta,'Requires three aligned returns and nonzero benchmark variance'),
        correlation=metric(correlation,'Requires three aligned returns and nonzero variance in both series'),curve=curves,
        methodology='Initial equal quote allocations held without rebalancing from first sample open. Gross price-only benchmark; no fees, execution capacity or slippage charged.')


@decimal_math
def execution_statistics(result,points):
    events=result.get('order_events') or [e for group in result['execution_groups'] for e in group['records']]
    fills=[e for e in events if e['status']=='fill'];seen=set();cash=number(result['portfolio']['initial_cash']);fees=turnover=opening_cost=spread_cost=slippage_cost=ZERO;intrabar_limits=0
    quantities={s:ZERO for s in result['settings']['bars']};costs=dict(quantities);realized=ZERO
    for event in fills:
        fill=event['receipt'];identifier=fill['fill_id']
        if identifier in seen:raise LedgerError('Duplicate financial fill in analytics evidence')
        seen.add(identifier);quantity=number(fill['quantity']);price=number(fill['price']);fee=number(fill['fee_quote'])
        if quantity<=0 or price<=0 or fee<0:raise LedgerError('Invalid financial fill evidence')
        side=1 if fill['side']=='buy' else -1 if fill['side']=='sell' else None
        if side is None:raise LedgerError('Unsupported fill side')
        symbol=fill['symbol'];old_quantity=quantities[symbol];gross=quantity*price
        if side==1:
            costs[symbol]+=gross+fee;fill_realized=ZERO
        else:
            if quantity>old_quantity:raise LedgerError('Analytics evidence sells unowned base quantity')
            allocated=costs[symbol] if quantity==old_quantity else costs[symbol]*quantity/old_quantity
            costs[symbol]-=allocated;fill_realized=gross-fee-allocated;realized+=fill_realized
        cash-=side*gross+fee;fees+=fee;turnover+=gross;quantities[symbol]+=side*quantity
        if cash<0 or abs(cash-number(fill['cash_after']))>EPS:raise LedgerError('Analytics per-fill cash does not reconcile')
        if quantities[symbol]!=number(fill['position_quantity_after']) or abs(costs[symbol]-number(fill['position_cost_after']))>EPS:raise LedgerError('Analytics per-fill position/cost does not reconcile')
        if abs(fill_realized-number(fill['realized_pnl']))>EPS:raise LedgerError('Analytics per-fill realized PnL does not reconcile')
        if abs(fee-gross*number(result['settings']['definition']['execution']['fee_bps_per_side'])/10000)>EPS:raise LedgerError('Fill fee differs from saved strategy assumptions')
        candidate=event['candidate']
        # For resting intrabar limits, candidate.reference is the candle extreme
        # used for eligibility, not a contemporaneous executable midpoint.
        if candidate.get('phase')=='open' or candidate.get('side')=='sell' and candidate.get('reason') in ('stop','stop_first','target'):
            reference=number(candidate['reference']);opening_cost+=side*quantity*(price-reference)
            spread_cost+=quantity*reference*number(result['settings']['costs']['spread_bps'])/20000
            slippage_cost+=quantity*reference*number(result['settings']['costs']['slippage_bps'])/10000
        else:intrabar_limits+=1
    final=result['portfolio']
    if abs(cash-number(final['cash']))>EPS or abs(fees-number(final['fees_quote']))>EPS:raise LedgerError('Analytics fill cash/fees do not reconcile')
    held={p['symbol']:number(p['quantity']) for p in final['positions']}
    if any(q!=held.get(s,ZERO) for s,q in quantities.items()) or set(held)-set(quantities):raise LedgerError('Analytics fill quantities do not reconcile')
    marked=sum((q*number(result['settings']['bars'][s][-1]['close']) for s,q in quantities.items()),ZERO)
    if abs(cash+marked-number(final['equity']))>EPS:raise LedgerError('Analytics final marked equity does not reconcile')
    if abs(realized-number(final['realized_pnl']))>EPS or abs(marked-sum(costs.values(),ZERO)-number(final['unrealized_pnl']))>EPS:raise LedgerError('Analytics realized/unrealized PnL does not reconcile')
    exposures=[];utilization=[]
    for point,group in zip(points[1:],result['execution_groups']):
        state=group['portfolio'];equity=number(point['equity']);exposure=number(point['exposure_quote'])
        if abs(number(point['cash'])+exposure-equity)>EPS:raise LedgerError('Equity point cash and exposure do not reconcile')
        exposures.append(100*exposure/equity);utilization.append(100*(exposure+number(state['reserved_quote']))/equity)
    mean_equity=average([number(p['equity']) for p in points[:-1]])
    return dict(fills=len(fills),fees_quote=text(fees),funding_quote='0',funding_status='Unlevered spot simulation; funding is not applicable',
        turnover_quote=text(turnover),two_sided_turnover_multiple=text(turnover/mean_equity),
        average_close_exposure_pct=text(average(exposures)),max_close_exposure_pct=text(max(exposures,default=ZERO)),
        average_close_capital_utilization_pct=text(average(utilization)),
        observed_adverse_price_cost_quote=text(opening_cost),modeled_spread_component_quote=text(spread_cost),
        modeled_slippage_component_quote=text(slippage_cost),adverse_tick_rounding_component_quote=text(opening_cost-spread_cost-slippage_cost),
        excluded_intrabar_limit_fills=intrabar_limits,
        price_cost_method='Fill versus opening/trigger reference, including spread, modeled slippage and adverse tick rounding. Resting intrabar limits excluded; not a separate PnL charge.',
        accounting_check='Cash, fees, base quantities, average cost, realized/unrealized PnL and final equity independently reconstructed from fills')


def regime_key(result,campaign):
    first=next((f for f in campaign['fills'] if f['side']=='buy'),None)
    decision=next((d for d in result['decisions'] if first and d.get('order_id')==first['order_id']),None)
    if decision is None:return 'unavailable'
    frame=result['settings']['definition']['timeframe'];rows=result['settings']['observations'][campaign['symbol']][frame]
    ends=[r['end_time'] for r in rows];index=bisect_right(ends,decision['time'])-1
    if index<0 or decision['time']-ends[index]>=INTERVAL_MS[frame]:return 'unavailable'
    row=rows[index];names=['direction','trend','volatility','volatility_motion','liquidity']
    if not any('regime_'+name in row for name in names):return 'unavailable'
    return ', '.join(name+'='+str(row.get('regime_'+name) if row.get('regime_'+name) is not None else 'unknown') for name in names)


@decimal_math
def tranche_excursions(result):
    """Observed gross-price bounds for actual entry fills, never pre-entry highs."""
    tranches={};orders={};events=result.get('order_events') or [e for g in result['execution_groups'] for e in g['records']]
    for event in events:
        if event['status']!='fill':continue
        fill=event['receipt'];candidate=event['candidate'];quantity=number(fill['quantity'])
        if fill['side']=='buy':
            tranches[fill['fill_id']]=dict(fill_id=fill['fill_id'],symbol=fill['symbol'],entry_time=fill['time'],
                entry_phase=candidate['phase'],entry_bar_open=candidate['bar_open'],entry_price=number(fill['price']),
                quantity=quantity,remaining=quantity,exits=[])
        else:
            if fill['order_id'] not in orders:
                intent=result['positions']['orders'][fill['order_id']]['intent']
                orders[fill['order_id']]={identifier:number(q) for identifier,q in intent['allocations'].items()}
            allocations=orders[fill['order_id']];remaining=quantity
            for identifier in sorted(allocations,key=lambda i:(tranches[i]['entry_time'],i)):
                take=min(remaining,allocations[identifier])
                if take:
                    tranches[identifier]['remaining']-=take;allocations[identifier]-=take;remaining-=take
                    if tranches[identifier]['remaining']<0:raise LedgerError('Excursion reconstruction overallocated a tranche')
                    tranches[identifier]['exits'].append(dict(time=fill['time'],quantity=take,price=number(fill['price']),phase=candidate['phase']))
                if not remaining:break
            if remaining:raise LedgerError('Excursion reconstruction could not allocate exit fill')
    output=[]
    for tranche in tranches.values():
        price=tranche['entry_price'];observed=[price]+[e['price'] for e in tranche['exits']]
        full=partial=0;quantity=tranche['quantity'];exits=tranche['exits']
        for bar in result['settings']['bars'][tranche['symbol']]:
            opened=bar['open_time'];ended=bar['end_time']
            if opened<tranche['entry_bar_open']:continue
            # Exit prices always belong to exposure. Opening prints are known
            # before opening reductions; a fully opening exit cannot see highs.
            if quantity<=0:break
            opening_entry=opened==tranche['entry_bar_open'] and tranche['entry_phase']=='open'
            existed_before=opened>tranche['entry_bar_open']
            if opening_entry or existed_before:observed.append(number(bar['open']))
            bar_exits=[e for e in exits if opened<=e['time']<ended]
            after=quantity-sum((e['quantity'] for e in bar_exits),ZERO)
            if (opening_entry or existed_before) and after>0:
                observed.extend([number(bar['high']),number(bar['low']),number(bar['close'])]);full+=1
            elif after>0:
                # The intrabar entry's earlier high/low are not admissible.
                observed.append(number(bar['close']));partial+=1
            elif any(e['phase']=='intrabar_assumed' for e in bar_exits):partial+=1
            quantity=after
        maximum=max(observed);minimum=min(observed)
        output.append(dict(fill_id=tranche['fill_id'],symbol=tranche['symbol'],entry_time=tranche['entry_time'],
            entry_price=text(price),entry_quantity=text(tranche['quantity']),remaining_quantity=text(tranche['remaining']),
            observed_mfe_pct=text(max(ZERO,100*(maximum/price-1))),observed_mae_pct=text(min(ZERO,100*(minimum/price-1))),
            fully_exposed_candles=full,ambiguous_boundary_candles=partial,
            coverage='Conservative observed-price bounds; entry/exit candle extremes withheld when chronology is unknown'))
    return output


@decimal_math
def performance_report(result,risk_free_pct='0',benchmark='equal_weight'):
    settings=result['settings'];interval=settings['definition']['timeframe'];curve=result['equity_curve']
    if settings['definition']['product']!='spot' or settings['definition']['direction']!='long':raise LedgerError('Analytics currently require the spot long evidence contract')
    if not curve or len(curve)!=len(result['execution_groups']):raise LedgerError('Analytics equity/execution coverage differs')
    started=min(b[0]['open_time'] for b in settings['bars'].values());initial=result['portfolio']['initial_cash']
    points=[dict(time=started,equity=initial)]+curve
    if number(curve[-1]['equity'])!=number(result['portfolio']['equity']):raise LedgerError('Final equity does not match stored curve')
    equity=equity_statistics(points,interval,risk_free_pct);execution=execution_statistics(result,points)
    closed=sorted(result['positions']['closed'],key=lambda c:(c['exit_time'],c['symbol'],c['campaign_id']))
    trades=trade_statistics(closed);elapsed=points[-1]['time']-started
    net=number(equity['summary']['net_profit_quote']);fees=number(execution['fees_quote'])
    equity['summary'].update(gross_profit_before_fees_quote=text(net+fees),realized_pnl_quote=result['portfolio']['realized_pnl'],
        unrealized_pnl_quote=result['portfolio']['unrealized_pnl'])
    if abs(net-number(result['portfolio']['realized_pnl'])-number(result['portfolio']['unrealized_pnl']))>EPS:raise LedgerError('Portfolio PnL components do not reconcile')
    breakdowns={}
    for dimension,key in [('symbol',lambda c:c['symbol']),('direction',lambda c:'long'),('timeframe',lambda c:interval),('entry_regime',lambda c:regime_key(result,c))]:
        groups={}
        for campaign in closed:groups.setdefault(key(campaign),[]).append(campaign)
        breakdowns[dimension]=[dict(group=name,**trade_statistics(campaigns)) for name,campaigns in sorted(groups.items())]
    all_campaigns=closed+list(result['positions']['positions'].values())
    campaign_pnl=sum((number(c['realized_pnl']) for c in closed),ZERO)+sum((number(c['realized']) for c in result['positions']['positions'].values()),ZERO)
    campaign_fees=sum((number(c['fees_quote']) for c in closed),ZERO)+sum((number(c['fees']) for c in result['positions']['positions'].values()),ZERO)
    if abs(campaign_pnl-number(result['portfolio']['realized_pnl']))>EPS or abs(campaign_fees-fees)>EPS:raise LedgerError('Campaign PnL/fees do not reconcile to portfolio')
    holding=[dict(symbol=c['symbol'],entry_time=c['entry_time'],exit_time=c['exit_time'],holding_ms=c['exit_time']-c['entry_time'],realized_pnl=c['realized_pnl']) for c in closed]
    source_hash=digest(dict(**{key:result[key] for key in ('settings','portfolio','equity_curve','execution_groups','positions','decisions')},order_events=result.get('order_events')))
    identity=dict(engine=ANALYTICS_ENGINE,run_hash=result['run_hash'],source_evidence_hash=source_hash,risk_free_pct=text(number(risk_free_pct)),benchmark=benchmark)
    return dict(**identity,analytics_hash=digest(identity),strategy_id=result.get('strategy_id'),version=result.get('version'),
        calculated_from='Frozen stored backtest; no provider calls',summary=equity['summary'],trades=trades,
        trade_frequency_per_day=text(Decimal(len(all_campaigns))*DAY/elapsed),execution=execution,
        equity_curve=points,drawdown=equity['drawdown'],drawdown_episodes=equity['drawdown_episodes'],returns=equity['returns'],
        monthly=monthly_returns(points,interval),benchmark_analysis=benchmark_statistics(result,points,benchmark),
        holding_periods=holding,tranche_excursions=tranche_excursions(result),breakdowns=breakdowns,conventions=equity['conventions'],
        limitations=['Descriptive in-sample analytics do not establish a profitable strategy or independent observations.',
            'Closed-campaign statistics exclude open campaigns; portfolio returns include marked open positions.',
            'Tied campaign exits are ordered by symbol and campaign ID for streaks; concurrent trades are not independent.',
            'Annualized ratios use native simple returns and 365 calendar days; Sharpe scaling assumes a stability/independence approximation.',
            'CAGR requires 365 elapsed days; annualized ratios require 30 returns across 30 days; tail metrics require 100 returns across 30 days.',
            'Observed drawdown and exposure are sampled at completed closes; an intrabar portfolio path is unavailable.',
            'Benchmark is gross buy-and-hold price performance; strategy is net of modeled execution costs.',
            'Regime breakdowns use only retained signal-time labels; missing labels remain unavailable.',
            'Net trade excursions and exact within-entry/exit-bar highs/lows require additional execution evidence.'])
