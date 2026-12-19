"""Pure, causal portfolio risk-budget calculations (M20.04 calculation layer).

This module only evaluates budgets. It holds no state and touches no database, so the
ledger can call it inside its own write transaction with freshly read holdings.

Conventions (see docs/STRATEGY_LAB_PORTFOLIO_RISK_PLAN.md):

* Exposure is long spot notional at the latest fresh mark. The exposure denominator is the
  conservative *projected* equity after the candidate order: current equity minus the
  candidate fee and minus any adverse gap between the reserved price and the mark. Price
  improvement is never credited.
* Turnover is executed buy plus sell notional in the half-open window ``(now - window, now]``
  plus outstanding buy commitments (including the candidate), divided by immutable
  initial capital.
* Correlation uses native close-to-close simple returns from completed bars with
  ``end_time <= asof``. Constant, short, gapped or stale windows are *undefined*, never
  zero. With two or more active symbols, an undefined pair blocks increases.
* Clusters are connected components of pairs whose correlation exceeds the threshold
  (``positive`` mode uses rho, ``absolute`` uses abs(rho)). This is a disclosed transitive
  convention, not a covariance risk decomposition, and grants no hedge credit.
* Reducing orders (sells of held units) are always permitted. They still count toward
  turnover, so later buys are constrained correctly.
"""
from dataclasses import dataclass,field
from decimal import Decimal

from app.quant.portfolio_ledger import LedgerError,amount,decimal_math,text,timestamp

RISK_BUDGET_ENGINE='portfolio-risk-budget/1'
CORRELATION_ENGINE='causal-pearson-close/1'
MODES=('positive','absolute')


def _pct(value,name):
    value=amount(value,True)
    if value>100:raise LedgerError(f'{name} cannot exceed 100 percent')
    return value


@dataclass(frozen=True)
class CorrelationSettings:
    window:int=30
    min_observations:int=20
    threshold:Decimal=Decimal('0.7')
    mode:str='positive'
    max_age_ms:int=86400000
    interval_ms:int=3600000

    @classmethod
    def parse(cls,raw):
        if not isinstance(raw,dict):raise LedgerError('Correlation settings must be an object')
        unknown=set(raw)-{'window','min_observations','threshold','mode','max_age_ms','interval_ms'}
        if unknown:raise LedgerError(f'Unknown correlation settings: {sorted(unknown)}')
        values={**cls().__dict__,**raw}
        for name in ('window','min_observations','max_age_ms','interval_ms'):
            if not isinstance(values[name],int) or isinstance(values[name],bool) or values[name]<1:
                raise LedgerError(f'Correlation {name} must be a positive integer')
        if values['min_observations']<3 or values['min_observations']>values['window']:
            raise LedgerError('Correlation minimum observations must be between 3 and the window')
        threshold=values['threshold']
        threshold=amount(threshold if isinstance(threshold,Decimal) else str(threshold) if isinstance(threshold,int) else threshold,True)
        if threshold>1:raise LedgerError('Correlation threshold must be in (0, 1]')
        if values['mode'] not in MODES:raise LedgerError(f'Correlation mode must be one of {MODES}')
        return cls(values['window'],values['min_observations'],threshold,values['mode'],values['max_age_ms'],values['interval_ms'])

    def dump(self):
        return dict(window=self.window,min_observations=self.min_observations,threshold=text(self.threshold),
            mode=self.mode,max_age_ms=self.max_age_ms,interval_ms=self.interval_ms)


@dataclass(frozen=True)
class PortfolioRiskPolicy:
    """Versioned risk budget, independent of strategy definitions and their hashes."""
    max_portfolio_exposure_pct:Decimal
    max_symbol_exposure_pct:Decimal
    max_strategy_exposure_pct:Decimal
    max_cluster_exposure_pct:Decimal
    turnover_window_ms:int
    max_turnover_pct:Decimal
    correlation:CorrelationSettings=field(default_factory=CorrelationSettings)
    strategy_overrides:tuple=()

    FIELDS=('max_portfolio_exposure_pct','max_symbol_exposure_pct','max_strategy_exposure_pct',
        'max_cluster_exposure_pct','turnover_window_ms','max_turnover_pct','correlation','strategy_overrides')

    @classmethod
    def parse(cls,raw):
        if not isinstance(raw,dict):raise LedgerError('Portfolio risk policy must be an object')
        missing=set(cls.FIELDS[:6])-set(raw);unknown=set(raw)-set(cls.FIELDS)
        if missing:raise LedgerError(f'Portfolio risk policy requires explicit {sorted(missing)}')
        if unknown:raise LedgerError(f'Unknown portfolio risk policy fields: {sorted(unknown)}')
        window=raw['turnover_window_ms']
        if not isinstance(window,int) or isinstance(window,bool) or window<1:raise LedgerError('Turnover window must be a positive integer of milliseconds')
        turnover=amount(raw['max_turnover_pct'],True)
        overrides=raw.get('strategy_overrides',{})
        if not isinstance(overrides,dict):raise LedgerError('Strategy overrides must map strategy hashes to percentages')
        parsed=tuple(sorted((str(k),_pct(v,'Strategy override')) for k,v in overrides.items()))
        policy=cls(*(_pct(raw[name],name) for name in cls.FIELDS[:4]),window,turnover,
            CorrelationSettings.parse(raw.get('correlation',{})),parsed)
        if policy.max_symbol_exposure_pct>policy.max_portfolio_exposure_pct:
            raise LedgerError('Per-symbol exposure cannot exceed portfolio exposure')
        return policy

    def strategy_limit(self,strategy_hash):
        return dict(self.strategy_overrides).get(strategy_hash,self.max_strategy_exposure_pct)

    def dump(self):
        return dict(engine=RISK_BUDGET_ENGINE,**{name:text(getattr(self,name)) for name in self.FIELDS[:4]},
            turnover_window_ms=self.turnover_window_ms,max_turnover_pct=text(self.max_turnover_pct),
            correlation=self.correlation.dump(),strategy_overrides={k:text(v) for k,v in self.strategy_overrides})


@decimal_math
def pearson(xs,ys):
    """Exact Decimal Pearson correlation; None when either series has zero variance."""
    if len(xs)!=len(ys) or len(xs)<2:raise LedgerError('Correlation series must be equal length with at least two values')
    n=len(xs);mx=sum(xs)/n;my=sum(ys)/n
    sxy=sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    sxx=sum((x-mx)**2 for x in xs);syy=sum((y-my)**2 for y in ys)
    if sxx==0 or syy==0:return None
    rho=sxy/(sxx*syy).sqrt()
    return max(Decimal(-1),min(Decimal(1),rho))


def _returns(bars,settings,asof):
    """Map end_time -> simple return using completed, gap-free consecutive bars only."""
    usable=sorted((timestamp(t),amount(c,True)) for t,c in bars if t<=asof)
    if usable and len({t for t,_ in usable})!=len(usable):raise LedgerError('Duplicate bar end times in correlation evidence')
    out={}
    for (t0,c0),(t1,c1) in zip(usable,usable[1:]):
        if t1-t0==settings.interval_ms:out[t1]=c1/c0-1
    return out,(usable[-1][0] if usable else None)


@decimal_math
def correlation_snapshot(histories,settings,asof):
    """Pairwise causal correlations as of ``asof``; undefined pairs carry a reason."""
    timestamp(asof)
    series={};latest={}
    for symbol,bars in sorted(histories.items()):
        series[symbol],latest[symbol]=_returns(bars,settings,asof)
    pairs={}
    symbols=sorted(series)
    for i,a in enumerate(symbols):
        for b in symbols[i+1:]:
            stale=[s for s in (a,b) if latest[s] is None or asof-latest[s]>settings.max_age_ms]
            common=sorted(set(series[a])&set(series[b]))[-settings.window:]
            if stale:value,reason=None,f'Stale or missing prices: {", ".join(stale)}'
            elif len(common)<settings.min_observations:value,reason=None,f'{len(common)} aligned returns; {settings.min_observations} required'
            else:
                value=pearson([series[a][t] for t in common],[series[b][t] for t in common])
                reason=None if value is not None else 'Constant returns; correlation undefined'
            pairs[(a,b)]=dict(value=value,observations=len(common),reason=reason)
    return dict(engine=CORRELATION_ENGINE,asof=asof,settings=settings.dump(),pairs=pairs)


def clusters(symbols,snapshot,settings):
    """Connected components of correlated symbols, or the undefined pairs that block them."""
    symbols=sorted(set(symbols));parent={s:s for s in symbols};undefined=[]
    def root(s):
        while parent[s]!=s:parent[s]=parent[parent[s]];s=parent[s]
        return s
    for i,a in enumerate(symbols):
        for b in symbols[i+1:]:
            pair=snapshot['pairs'].get((a,b))
            if pair is None or pair['value'] is None:
                undefined.append(dict(pair=[a,b],reason=pair['reason'] if pair else 'No correlation evidence'));continue
            rho=pair['value'] if settings.mode=='positive' else abs(pair['value'])
            if rho>settings.threshold:parent[root(a)]=root(b)
    groups={}
    for s in symbols:groups.setdefault(root(s),[]).append(s)
    return sorted(groups.values()),undefined


@decimal_math
def turnover_pct(executions,pending_buy_notional,now,window_ms,initial_capital):
    """Rolling gross turnover over (now - window, now] plus pending buys, in percent of initial capital."""
    initial=amount(initial_capital,True);start=timestamp(now)-window_ms
    executed=sum((amount(n) for t,n in executions if start<timestamp(t)<=now),Decimal(0))
    return 100*(executed+amount(pending_buy_notional))/initial


@decimal_math
def evaluate_order(policy,state,order):
    """Decide whether an order fits the budget.

    ``state``: equity, initial_capital, now, holdings {(strategy, symbol): notional},
    pending_buys [(strategy, symbol, notional)], executions [(time, notional)],
    correlation snapshot (or None).
    ``order``: strategy, symbol, side, notional (conservative cap or mark, the larger),
    fee, adverse_gap (reserve minus mark, floored at zero).
    """
    side=order['side']
    if side not in ('buy','sell'):raise LedgerError('Order side must be buy or sell')
    # recheck=True evaluates the already-mutated state after a fill, with no new notional.
    notional=amount(order['notional'],not order.get('recheck'))
    if side=='sell':
        return dict(engine=RISK_BUDGET_ENGINE,allowed=True,reason=None,reducing=True,
            note='Reducing orders are always permitted; executed notional still counts toward turnover')
    fee=amount(order.get('fee','0'));gap=amount(order.get('adverse_gap','0'))
    equity=amount(state['equity'])-fee-gap
    breaches=[];metrics={}
    if equity<=0:
        return dict(engine=RISK_BUDGET_ENGINE,allowed=False,reason='Projected equity is not positive',breaches=['equity'],metrics={})
    exposure={}
    for (strategy,symbol),value in state['holdings'].items():
        exposure[(strategy,symbol)]=exposure.get((strategy,symbol),Decimal(0))+amount(value)
    for strategy,symbol,value in state['pending_buys']:
        exposure[(strategy,symbol)]=exposure.get((strategy,symbol),Decimal(0))+amount(value)
    target=(order['strategy'],order['symbol'])
    exposure[target]=exposure.get(target,Decimal(0))+notional
    pct=lambda value:100*value/equity
    by_symbol={};by_strategy={}
    for (strategy,symbol),value in exposure.items():
        by_symbol[symbol]=by_symbol.get(symbol,Decimal(0))+value
        by_strategy[strategy]=by_strategy.get(strategy,Decimal(0))+value
    checks=[('portfolio',pct(sum(exposure.values(),Decimal(0))),policy.max_portfolio_exposure_pct),
        ('symbol',pct(by_symbol[order['symbol']]),policy.max_symbol_exposure_pct),
        ('strategy',pct(by_strategy[order['strategy']]),policy.strategy_limit(order['strategy']))]
    active=[s for s,v in by_symbol.items() if v>0]
    if len(active)>1:
        if state.get('correlation') is None:
            breaches.append('correlation_evidence');metrics['undefined_pairs']=[dict(pair=active,reason='No correlation snapshot')]
        else:
            groups,undefined=clusters(active,state['correlation'],policy.correlation)
            if undefined:breaches.append('correlation_evidence');metrics['undefined_pairs']=undefined
            group=next(g for g in groups if order['symbol'] in g)
            metrics['cluster']=group
            checks.append(('cluster',pct(sum(by_symbol[s] for s in group)),policy.max_cluster_exposure_pct))
    else:
        metrics['cluster']=[order['symbol']]
        checks.append(('cluster',pct(by_symbol[order['symbol']]),policy.max_cluster_exposure_pct))
    pending=sum((amount(v) for _,_,v in state['pending_buys']),Decimal(0))+notional
    checks.append(('turnover',turnover_pct(state['executions'],pending,state['now'],policy.turnover_window_ms,state['initial_capital']),policy.max_turnover_pct))
    for name,value,limit in checks:
        metrics[f'{name}_pct']=text(value);metrics[f'{name}_limit_pct']=text(limit)
        if value>limit:breaches.append(name)
    reason=None if not breaches else 'Risk budget breached: '+', '.join(breaches)
    return dict(engine=RISK_BUDGET_ENGINE,allowed=not breaches,reason=reason,reducing=False,
        breaches=breaches,projected_equity=text(equity),metrics=metrics)


def dump_snapshot(snapshot):
    """JSON-safe immutable form of a correlation snapshot."""
    return dict(engine=snapshot['engine'],asof=snapshot['asof'],settings=snapshot['settings'],
        pairs={f'{a}|{b}':dict(value=text(p['value']) if p['value'] is not None else None,observations=p['observations'],reason=p['reason'])
            for (a,b),p in sorted(snapshot['pairs'].items())})


def load_snapshot(stored):
    return dict(engine=stored['engine'],asof=stored['asof'],settings=stored['settings'],
        pairs={tuple(k.split('|')):dict(value=Decimal(p['value']) if p['value'] is not None else None,observations=p['observations'],reason=p['reason'])
            for k,p in stored['pairs'].items()})
