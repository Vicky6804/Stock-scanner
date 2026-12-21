"""Decimal spot simulation ledger. Reservations are atomic; this never calls a broker."""
from contextlib import contextmanager
from decimal import Decimal,ROUND_FLOOR,localcontext
from functools import wraps
import hashlib
import json
from pathlib import Path
import re
import sqlite3

ZERO=Decimal(0)
EPS=Decimal('1e-24')
LEDGER_ENGINE='spot-portfolio-ledger/1'


class LedgerError(ValueError):pass


def decimal_math(function):
    @wraps(function)
    def wrapped(*args,**kwargs):
        with localcontext() as ctx:
            ctx.prec=50
            return function(*args,**kwargs)
    return wrapped


def amount(value,positive=False):
    if isinstance(value,(float,bool)) or not isinstance(value,(str,int,Decimal)):
        raise LedgerError('Financial values require decimal strings, integers or Decimal')
    try:value=Decimal(value)
    except Exception:raise LedgerError('Invalid decimal amount') from None
    if not value.is_finite() or value<0 or positive and value==0:
        raise LedgerError('Amount must be finite and nonnegative, or positive where required')
    if len(value.as_tuple().digits)>36 or value.as_tuple().exponent < -18 or value>Decimal('1e18'):
        raise LedgerError('Amount exceeds supported decimal input precision or range')
    return value


def text(value):
    if value==0:return '0'
    return format(value,'f').rstrip('0').rstrip('.') if '.' in format(value,'f') else format(value,'f')


def key(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}',value):raise LedgerError('Invalid ledger identifier')
    return value


def timestamp(value):
    if not isinstance(value,int) or isinstance(value,bool) or value<0:raise LedgerError('Event time must be nonnegative integer UTC milliseconds')
    return value


def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(value):return hashlib.sha256(encoded(value).encode()).hexdigest()


# Exchange-listed equities carry no quote suffix (NSE: RELIANCE is priced in INR); crypto pairs end with it (BTCUSDT).
SUFFIXLESS_QUOTES=frozenset({'INR'})
def quoted_in(symbol,quote_asset):return quote_asset in SUFFIXLESS_QUOTES or symbol.endswith(quote_asset)


def floor_step(value,step):
    with localcontext() as ctx:
        ctx.prec=50
        value,step=amount(value),amount(step,True)
        return (value/step).to_integral_value(rounding=ROUND_FLOOR)*step


def precision(filters):
    required={'tick_size','step_size','min_quantity','min_notional'}
    if not isinstance(filters,dict) or set(filters)!=required:raise LedgerError('Explicit tick, step, minimum quantity and notional filters are required')
    return {name:amount(value,name in ('tick_size','step_size')) for name,value in filters.items()}


class SpotPortfolioLedger:
    """Append-only fill/journal evidence with transactionally updated derived balances."""
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connection() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS sim_portfolios(id TEXT PRIMARY KEY, initial_cash TEXT NOT NULL,
              cash TEXT NOT NULL, realized TEXT NOT NULL, fees TEXT NOT NULL, limits TEXT NOT NULL, last_event INTEGER NOT NULL,quote_asset TEXT NOT NULL,engine TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sim_marks(portfolio TEXT NOT NULL,symbol TEXT NOT NULL,price TEXT NOT NULL,
              asof INTEGER NOT NULL,source TEXT NOT NULL,PRIMARY KEY(portfolio,symbol),FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TABLE IF NOT EXISTS sim_positions(portfolio TEXT NOT NULL,symbol TEXT NOT NULL,quantity TEXT NOT NULL,
              cost TEXT NOT NULL,PRIMARY KEY(portfolio,symbol),FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TABLE IF NOT EXISTS sim_orders(portfolio TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,
              payload_hash TEXT NOT NULL,status TEXT NOT NULL,remaining TEXT NOT NULL,reserved_quote TEXT NOT NULL,
              PRIMARY KEY(portfolio,id),FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TABLE IF NOT EXISTS sim_fills(portfolio TEXT NOT NULL,id TEXT NOT NULL,order_id TEXT NOT NULL,
              payload_hash TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(portfolio,id),
              FOREIGN KEY(portfolio,order_id) REFERENCES sim_orders(portfolio,id));
            CREATE TABLE IF NOT EXISTS sim_journal(portfolio TEXT NOT NULL,event_id TEXT NOT NULL,line INTEGER NOT NULL,
              account TEXT NOT NULL,amount TEXT NOT NULL,PRIMARY KEY(portfolio,event_id,line),FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TABLE IF NOT EXISTS sim_risk_policies(portfolio TEXT PRIMARY KEY,policy TEXT NOT NULL,policy_hash TEXT NOT NULL,
              FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TABLE IF NOT EXISTS sim_owned(portfolio TEXT NOT NULL,strategy_hash TEXT NOT NULL,symbol TEXT NOT NULL,quantity TEXT NOT NULL,
              PRIMARY KEY(portfolio,strategy_hash,symbol),FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TABLE IF NOT EXISTS sim_correlations(portfolio TEXT NOT NULL,asof INTEGER NOT NULL,snapshot_hash TEXT NOT NULL,payload TEXT NOT NULL,
              PRIMARY KEY(portfolio,asof),FOREIGN KEY(portfolio) REFERENCES sim_portfolios(id));
            CREATE TRIGGER IF NOT EXISTS immutable_sim_policy_update BEFORE UPDATE ON sim_risk_policies BEGIN SELECT RAISE(ABORT,'Risk policies are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_policy_delete BEFORE DELETE ON sim_risk_policies BEGIN SELECT RAISE(ABORT,'Risk policies are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_correlation_update BEFORE UPDATE ON sim_correlations BEGIN SELECT RAISE(ABORT,'Correlation evidence is immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_correlation_delete BEFORE DELETE ON sim_correlations BEGIN SELECT RAISE(ABORT,'Correlation evidence is immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_fill_update BEFORE UPDATE ON sim_fills BEGIN SELECT RAISE(ABORT,'Fills are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_fill_delete BEFORE DELETE ON sim_fills BEGIN SELECT RAISE(ABORT,'Fills are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_journal_update BEFORE UPDATE ON sim_journal BEGIN SELECT RAISE(ABORT,'Journal is immutable'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_sim_journal_delete BEFORE DELETE ON sim_journal BEGIN SELECT RAISE(ABORT,'Journal is immutable'); END;
            ''')

    @contextmanager
    def connection(self,write=False):
        db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA busy_timeout=10000');db.execute('PRAGMA foreign_keys=ON');db.execute('PRAGMA journal_mode=WAL')
            if write:db.execute('BEGIN IMMEDIATE')
            with localcontext() as ctx:
                ctx.prec=50
                yield db
            if write:db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()

    def _portfolio(self,db,identifier,now=None):
        row=db.execute('SELECT * FROM sim_portfolios WHERE id=?',(identifier,)).fetchone()
        if row is None:raise LedgerError('Portfolio not found')
        if row['engine']!=LEDGER_ENGINE:raise LedgerError('Portfolio requires its original ledger engine')
        if now is not None and timestamp(now)<row['last_event']:raise LedgerError('Portfolio events cannot move backward in time')
        return row

    def _post(self,db,portfolio,event,lines):
        if sum((value for _,value in lines),ZERO)!=0:raise LedgerError('Unbalanced journal event')
        for i,(account,value) in enumerate(lines):db.execute('INSERT INTO sim_journal VALUES(?,?,?,?,?)',(portfolio,event,i,account,text(value)))

    @decimal_math
    def create(self,identifier,initial_cash,now,max_positions=20,max_gross_pct='100',max_mark_age_ms=300000,quote_asset='USDT',risk_policy=None):
        key(identifier);timestamp(now);cash=amount(initial_cash,True);gross=amount(max_gross_pct,True)
        policy=None
        if risk_policy is not None:
            from app.quant.portfolio_risk import PortfolioRiskPolicy
            policy=encoded(PortfolioRiskPolicy.parse(risk_policy).dump())
        if not isinstance(max_positions,int) or isinstance(max_positions,bool) or not 1<=max_positions<=100:raise LedgerError('Invalid position limit')
        if gross>100 or not isinstance(max_mark_age_ms,int) or isinstance(max_mark_age_ms,bool) or max_mark_age_ms<1:raise LedgerError('Invalid unlevered spot limits')
        if not isinstance(quote_asset,str) or not re.fullmatch('[A-Z0-9]{2,15}',quote_asset):raise LedgerError('Explicit portfolio quote asset is required')
        limits=encoded(dict(max_positions=max_positions,max_gross_pct=text(gross),max_mark_age_ms=max_mark_age_ms))
        with self.connection(True) as db:
            existing=db.execute('SELECT initial_cash,limits,quote_asset FROM sim_portfolios WHERE id=?',(identifier,)).fetchone()
            if existing:
                stored=db.execute('SELECT policy FROM sim_risk_policies WHERE portfolio=?',(identifier,)).fetchone()
                if existing['initial_cash']!=text(cash) or existing['limits']!=limits or existing['quote_asset']!=quote_asset or (stored['policy'] if stored else None)!=policy:
                    raise LedgerError('Portfolio ID already has different initial settings')
                return self._snapshot(db,identifier,now)
            db.execute('INSERT INTO sim_portfolios VALUES(?,?,?,?,?,?,?,?,?)',(identifier,text(cash),text(cash),'0','0',limits,now,quote_asset,LEDGER_ENGINE))
            if policy is not None:db.execute('INSERT INTO sim_risk_policies VALUES(?,?,?)',(identifier,policy,digest(json.loads(policy))))
            self._post(db,identifier,'initial-capital',[('cash',cash),('capital',-cash)])
            return self._snapshot(db,identifier,now)

    def mark(self,portfolio,symbol,price,asof,now,source):
        key(symbol);price=amount(price,True);timestamp(asof);timestamp(now)
        if asof>now or not isinstance(source,str) or not source or len(source)>200:raise LedgerError('Mark must have available timestamp and explicit source')
        with self.connection(True) as db:
            account=self._portfolio(db,portfolio,now)
            if not re.fullmatch('[A-Z0-9]{2,30}',symbol) or not quoted_in(symbol,account['quote_asset']):raise LedgerError('Instrument does not match the portfolio quote asset')
            previous=db.execute('SELECT price,asof,source FROM sim_marks WHERE portfolio=? AND symbol=?',(portfolio,symbol)).fetchone()
            if previous and (asof<previous['asof'] or asof==previous['asof'] and (Decimal(previous['price'])!=price or previous['source']!=source)):
                raise LedgerError('Out-of-order or conflicting same-time mark')
            db.execute('INSERT INTO sim_marks VALUES(?,?,?,?,?) ON CONFLICT(portfolio,symbol) DO UPDATE SET price=excluded.price,asof=excluded.asof,source=excluded.source',(portfolio,symbol,text(price),asof,source))
            db.execute('UPDATE sim_portfolios SET last_event=? WHERE id=?',(now,portfolio))

    def _policy(self,db,portfolio):
        row=db.execute('SELECT policy FROM sim_risk_policies WHERE portfolio=?',(portfolio,)).fetchone()
        if row is None:return None
        from app.quant.portfolio_risk import PortfolioRiskPolicy
        stored=json.loads(row['policy']);stored.pop('engine')
        return PortfolioRiskPolicy.parse(stored)

    @decimal_math
    def publish_correlation(self,portfolio,histories,asof,now):
        """Compute and store immutable causal correlation evidence available at ``asof``."""
        from app.quant.portfolio_risk import correlation_snapshot,dump_snapshot
        timestamp(asof);timestamp(now)
        if asof>now:raise LedgerError('Correlation evidence cannot be published before it is available')
        with self.connection() as db:
            policy=self._policy(db,portfolio)
            if policy is None:raise LedgerError('Portfolio has no risk policy')
        # Calculate outside the write lock, then publish under a transaction.
        payload=dump_snapshot(correlation_snapshot(histories,policy.correlation,asof))
        payload['sources']={s:digest([[t,str(c)] for t,c in sorted(b) if t<=asof]) for s,b in sorted(histories.items())}
        identity=digest(payload)
        with self.connection(True) as db:
            self._portfolio(db,portfolio,now)
            existing=db.execute('SELECT snapshot_hash FROM sim_correlations WHERE portfolio=? AND asof=?',(portfolio,asof)).fetchone()
            if existing:
                if existing['snapshot_hash']!=identity:raise LedgerError('Conflicting correlation evidence for the same as-of time')
                return dict(asof=asof,snapshot_hash=identity,payload=payload)
            latest=db.execute('SELECT MAX(asof) m FROM sim_correlations WHERE portfolio=?',(portfolio,)).fetchone()['m']
            if latest is not None and asof<latest:raise LedgerError('Correlation evidence must be published chronologically')
            db.execute('INSERT INTO sim_correlations VALUES(?,?,?,?)',(portfolio,asof,identity,encoded(payload)))
            db.execute('UPDATE sim_portfolios SET last_event=? WHERE id=?',(now,portfolio))
            return dict(asof=asof,snapshot_hash=identity,payload=payload)

    def _risk_state(self,db,portfolio,now,policy):
        from app.quant.portfolio_risk import load_snapshot
        snapshot=self._snapshot(db,portfolio,now)
        marks={r['symbol']:Decimal(r['price']) for r in db.execute('SELECT symbol,price FROM sim_marks WHERE portfolio=?',(portfolio,))}
        holdings={}
        for r in db.execute('SELECT * FROM sim_owned WHERE portfolio=?',(portfolio,)):
            quantity=Decimal(r['quantity'])
            if quantity:holdings[(r['strategy_hash'],r['symbol'])]=text(quantity*marks[r['symbol']])
        pending=[]
        for o in self._orders(db,portfolio):
            plan=json.loads(o['payload'])
            if plan['side']=='buy':pending.append((plan['strategy_hash'],plan['symbol'],text(Decimal(o['remaining'])*Decimal(plan['reserve_price']))))
        start=now-policy.turnover_window_ms
        executions=[(f['time'],f['gross_quote']) for f in (json.loads(r['result']) for r in db.execute('SELECT result FROM sim_fills WHERE portfolio=?',(portfolio,))) if f['time']>start]
        row=db.execute('SELECT payload FROM sim_correlations WHERE portfolio=? AND asof<=? ORDER BY asof DESC LIMIT 1',(portfolio,now)).fetchone()
        correlation=None
        if row is not None:
            stored=json.loads(row['payload'])
            if now-stored['asof']<=policy.correlation.max_age_ms:correlation=load_snapshot(stored)
        return dict(equity=snapshot['equity'],initial_capital=snapshot['initial_cash'],now=now,holdings=holdings,
            pending_buys=pending,executions=executions,correlation=correlation),marks

    def _enforce_budget(self,db,portfolio,now,policy,order):
        from app.quant.portfolio_risk import evaluate_order
        state,_=self._risk_state(db,portfolio,now,policy)
        decision=evaluate_order(policy,state,order)
        if not decision['allowed']:raise LedgerError(decision['reason'])
        return decision

    def risk_report(self,portfolio,now):
        """Current budget usage for display; no order is evaluated beyond a zero-size recheck."""
        timestamp(now)
        with self.connection() as db,localcontext() as ctx:
            ctx.prec=50
            policy=self._policy(db,portfolio)
            if policy is None:return dict(enabled=False)
            from app.quant.portfolio_risk import evaluate_order
            state,_=self._risk_state(db,portfolio,now,policy)
            if state['equity'] is None:return dict(enabled=True,policy=policy.dump(),available=False,reason='Portfolio marks unavailable')
            symbols=sorted({s for (_,s) in state['holdings']}) or ['NONE']
            report=evaluate_order(policy,state,dict(strategy='',symbol=symbols[0],side='buy',notional='0',recheck=True))
            return dict(enabled=True,policy=policy.dump(),available=True,correlation_asof=state['correlation']['asof'] if state['correlation'] else None,**report)

    def _orders(self,db,portfolio):
        return db.execute("SELECT * FROM sim_orders WHERE portfolio=? AND status='open'",(portfolio,)).fetchall()

    def _snapshot(self,db,portfolio,now):
        row=self._portfolio(db,portfolio,now);limits=json.loads(row['limits']);orders=self._orders(db,portfolio)
        reserved=sum((Decimal(o['reserved_quote']) for o in orders),ZERO)
        positions=[];market_value=cost=ZERO;missing=[];stale=[]
        for p in db.execute('SELECT * FROM sim_positions WHERE portfolio=? ORDER BY symbol',(portfolio,)).fetchall():
            quantity=Decimal(p['quantity']);book_cost=Decimal(p['cost'])
            if not quantity:continue
            mark=db.execute('SELECT * FROM sim_marks WHERE portfolio=? AND symbol=?',(portfolio,p['symbol'])).fetchone()
            if mark is None or mark['asof']>now:missing.append(p['symbol']);value=None
            else:
                value=quantity*Decimal(mark['price']);market_value+=value
                if now-mark['asof']>limits['max_mark_age_ms']:stale.append(p['symbol'])
            reserved_base=sum((Decimal(o['remaining']) for o in orders if json.loads(o['payload'])['side']=='sell' and json.loads(o['payload'])['symbol']==p['symbol']),ZERO)
            positions.append(dict(symbol=p['symbol'],quantity=text(quantity),cost=text(book_cost),reserved_quantity=text(reserved_base),
                market_value=text(value) if value is not None else None,mark_asof=mark['asof'] if mark else None,
                unrealized_pnl=text(value-book_cost) if value is not None else None))
            cost+=book_cost
        cash=Decimal(row['cash']);realized=Decimal(row['realized']);equity=cash+market_value if not missing else None
        return dict(portfolio=portfolio,engine=row['engine'],quote_asset=row['quote_asset'],initial_cash=row['initial_cash'],cash=text(cash),reserved_quote=text(reserved),
            available_cash=text(cash-reserved),realized_pnl=text(realized),fees_quote=row['fees'],
            equity=text(equity) if equity is not None else None,
            unrealized_pnl=text(market_value-cost) if not missing else None,positions=positions,
            missing_marks=missing,stale_marks=stale,open_orders=len(orders),limits=limits,last_event=row['last_event'])

    def snapshot(self,portfolio,now):
        timestamp(now)
        with self.connection() as db:return self._snapshot(db,portfolio,now)

    def order(self,portfolio,order_id):
        with self.connection() as db:
            row=db.execute('SELECT * FROM sim_orders WHERE portfolio=? AND id=?',(portfolio,order_id)).fetchone()
            if row is None:raise LedgerError('Order not found')
            return dict(row)

    @decimal_math
    def submit(self,portfolio,order_id,strategy_hash,symbol,side,quantity,reserve_price,fee_bps,filters,now,limit_price=None,*,quote_asset=None):
        key(order_id);key(symbol);timestamp(now)
        if not isinstance(strategy_hash,str) or not re.fullmatch('[a-f0-9]{64}',strategy_hash):raise LedgerError('Saved strategy content hash is required')
        if side not in ('buy','sell'):raise LedgerError('Spot orders must buy or sell')
        if not isinstance(quote_asset,str) or not re.fullmatch('[A-Z0-9]{2,15}',quote_asset) or not re.fullmatch('[A-Z0-9]{2,30}',symbol) or not quoted_in(symbol,quote_asset):
            raise LedgerError('Explicit instrument quote asset must match the symbol')
        quantity,reserve_price,fee=amount(quantity,True),amount(reserve_price,True),amount(fee_bps)
        f=precision(filters);limit=amount(limit_price,True) if limit_price is not None else None
        if fee>200 or quantity%f['step_size'] or reserve_price%f['tick_size'] or limit is not None and limit%f['tick_size']:
            raise LedgerError('Invalid fee or exchange precision')
        if quantity<f['min_quantity'] or quantity*reserve_price<f['min_notional']:raise LedgerError('Order is below exchange minimums')
        if side=='buy' and limit is not None and reserve_price<limit:raise LedgerError('Buy reservation must cover its limit')
        payload=dict(strategy_hash=strategy_hash,symbol=symbol,quote_asset=quote_asset,side=side,quantity=text(quantity),reserve_price=text(reserve_price),
            fee_bps=text(fee),filters={k:text(v) for k,v in f.items()},created=now,limit_price=text(limit) if limit else None)
        identity=digest({k:v for k,v in payload.items() if k!='created'})
        with self.connection(True) as db:
            existing=db.execute('SELECT * FROM sim_orders WHERE portfolio=? AND id=?',(portfolio,order_id)).fetchone()
            if existing:
                if existing['payload_hash']!=identity:raise LedgerError('Idempotency key has different order contents')
                return dict(existing)
            account=self._portfolio(db,portfolio,now);snapshot=self._snapshot(db,portfolio,now);orders=self._orders(db,portfolio)
            if account['quote_asset']!=quote_asset:raise LedgerError('Cross-quote capital cannot be mixed without a conversion model')
            reserved=quantity*reserve_price*(1+fee/10000) if side=='buy' else ZERO
            if side=='buy':
                mark=db.execute('SELECT * FROM sim_marks WHERE portfolio=? AND symbol=?',(portfolio,symbol)).fetchone()
                limits=json.loads(account['limits'])
                if mark is None or mark['asof']>now or now-mark['asof']>limits['max_mark_age_ms'] or snapshot['missing_marks'] or snapshot['stale_marks']:
                    raise LedgerError('Fresh marks are required before increasing exposure')
                if reserved>Decimal(snapshot['available_cash']):raise LedgerError('Insufficient unreserved capital')
                held={p['symbol'] for p in snapshot['positions']}
                pending=[json.loads(o['payload']) for o in orders if json.loads(o['payload'])['side']=='buy']
                if len(held|{p['symbol'] for p in pending}|{symbol})>limits['max_positions']:raise LedgerError('Portfolio position limit')
                exposure=sum((Decimal(p['market_value']) for p in snapshot['positions']),ZERO)
                exposure+=sum((Decimal(o['remaining'])*Decimal(json.loads(o['payload'])['reserve_price']) for o in orders if json.loads(o['payload'])['side']=='buy'),ZERO)
                if exposure+quantity*reserve_price>Decimal(snapshot['equity'])*Decimal(limits['max_gross_pct'])/100:raise LedgerError('Portfolio gross exposure limit')
                policy=self._policy(db,portfolio)
                if policy is not None:
                    price=Decimal(mark['price'])
                    self._enforce_budget(db,portfolio,now,policy,dict(strategy=strategy_hash,symbol=symbol,side='buy',
                        notional=text(quantity*max(reserve_price,price)),fee=text(quantity*reserve_price*fee/10000),
                        adverse_gap=text(quantity*max(ZERO,reserve_price-price))))
            else:
                position=db.execute('SELECT quantity FROM sim_positions WHERE portfolio=? AND symbol=?',(portfolio,symbol)).fetchone()
                reserved_base=sum((Decimal(o['remaining']) for o in orders if json.loads(o['payload'])['side']=='sell' and json.loads(o['payload'])['symbol']==symbol),ZERO)
                if position is None or quantity>Decimal(position['quantity'])-reserved_base:raise LedgerError('Insufficient unreserved base quantity')
                if self._policy(db,portfolio) is not None:
                    # Under a policy, a strategy may only sell units it owns, never another strategy's holdings.
                    owned=db.execute('SELECT quantity FROM sim_owned WHERE portfolio=? AND strategy_hash=? AND symbol=?',(portfolio,strategy_hash,symbol)).fetchone()
                    owner_reserved=sum((Decimal(o['remaining']) for o in orders if (lambda p:p['side']=='sell' and p['symbol']==symbol and p['strategy_hash']==strategy_hash)(json.loads(o['payload']))),ZERO)
                    if owned is None or quantity>Decimal(owned['quantity'])-owner_reserved:raise LedgerError('Strategy has insufficient owned unreserved quantity')
            db.execute('INSERT INTO sim_orders VALUES(?,?,?,?,?,?,?)',(portfolio,order_id,encoded(payload),identity,'open',text(quantity),text(reserved)))
            db.execute('UPDATE sim_portfolios SET last_event=? WHERE id=?',(now,portfolio))
            return dict(db.execute('SELECT * FROM sim_orders WHERE portfolio=? AND id=?',(portfolio,order_id)).fetchone())

    def cancel(self,portfolio,order_id,now):
        with self.connection(True) as db:
            self._portfolio(db,portfolio,now)
            row=db.execute('SELECT * FROM sim_orders WHERE portfolio=? AND id=?',(portfolio,order_id)).fetchone()
            if row is None:raise LedgerError('Order not found')
            if row['status']=='open':
                db.execute("UPDATE sim_orders SET status='cancelled',reserved_quote='0' WHERE portfolio=? AND id=?",(portfolio,order_id))
                db.execute('UPDATE sim_portfolios SET last_event=? WHERE id=?',(now,portfolio))
            return dict(db.execute('SELECT * FROM sim_orders WHERE portfolio=? AND id=?',(portfolio,order_id)).fetchone())

    def fill(self,portfolio,fill_id,order_id,quantity,price,now):
        key(fill_id);timestamp(now);quantity,price=amount(quantity,True),amount(price,True)
        payload=dict(order_id=order_id,quantity=text(quantity),price=text(price),time=now);identity=digest(payload)
        with self.connection(True) as db:
            existing=db.execute('SELECT payload_hash,result FROM sim_fills WHERE portfolio=? AND id=?',(portfolio,fill_id)).fetchone()
            if existing:
                if existing['payload_hash']!=identity:raise LedgerError('Idempotency key has different fill contents')
                return json.loads(existing['result'])
            account=self._portfolio(db,portfolio,now)
            order=db.execute('SELECT * FROM sim_orders WHERE portfolio=? AND id=?',(portfolio,order_id)).fetchone()
            if order is None or order['status']!='open':raise LedgerError('Fill requires an open order')
            plan=json.loads(order['payload']);f={k:Decimal(v) for k,v in plan['filters'].items()};remaining=Decimal(order['remaining'])
            if quantity>remaining or quantity%f['step_size'] or price%f['tick_size']:raise LedgerError('Fill exceeds remaining quantity or exchange precision')
            if plan['side']=='buy' and price>Decimal(plan['reserve_price']):raise LedgerError('Buy fill exceeds reserved cap')
            limit=Decimal(plan['limit_price']) if plan['limit_price'] is not None else None
            if limit is not None and (plan['side']=='buy' and price>limit or plan['side']=='sell' and price<limit):raise LedgerError('Fill violates order limit')
            position=db.execute('SELECT quantity,cost FROM sim_positions WHERE portfolio=? AND symbol=?',(portfolio,plan['symbol'])).fetchone()
            old_quantity=Decimal(position['quantity']) if position else ZERO;old_cost=Decimal(position['cost']) if position else ZERO
            gross=quantity*price;fee=gross*Decimal(plan['fee_bps'])/10000;realized=ZERO
            if plan['side']=='buy':
                cash_delta=-gross-fee;cost_delta=gross+fee;new_quantity=old_quantity+quantity;new_cost=old_cost+cost_delta
            else:
                if quantity>old_quantity:raise LedgerError('Sell fill would create a short position')
                allocated=old_cost if quantity==old_quantity else old_cost*quantity/old_quantity
                cash_delta=gross-fee;cost_delta=-allocated;realized=cash_delta-allocated
                new_quantity=old_quantity-quantity;new_cost=old_cost-allocated
            cash=Decimal(account['cash'])+cash_delta
            if cash<0:raise LedgerError('Fill would overdraw capital')
            remaining-=quantity
            reserve=remaining*Decimal(plan['reserve_price'])*(1+Decimal(plan['fee_bps'])/10000) if plan['side']=='buy' else ZERO
            db.execute('UPDATE sim_orders SET remaining=?,reserved_quote=?,status=? WHERE portfolio=? AND id=?',
                (text(remaining),text(reserve),'filled' if remaining==0 else 'open',portfolio,order_id))
            db.execute('INSERT INTO sim_positions VALUES(?,?,?,?) ON CONFLICT(portfolio,symbol) DO UPDATE SET quantity=excluded.quantity,cost=excluded.cost',
                (portfolio,plan['symbol'],text(new_quantity),text(new_cost)))
            db.execute('UPDATE sim_portfolios SET cash=?,realized=?,fees=?,last_event=? WHERE id=?',
                (text(cash),text(Decimal(account['realized'])+realized),text(Decimal(account['fees'])+fee),now,portfolio))
            if plan['side']=='buy':
                state=self._snapshot(db,portfolio,now)
                if state['missing_marks'] or state['stale_marks']:raise LedgerError('Fresh marks required at exposure-increasing fill')
                exposure=sum((Decimal(p['market_value']) for p in state['positions']),ZERO)
                exposure+=sum((Decimal(o['remaining'])*Decimal(json.loads(o['payload'])['reserve_price']) for o in self._orders(db,portfolio) if json.loads(o['payload'])['side']=='buy'),ZERO)
                if exposure>Decimal(state['equity'])*Decimal(state['limits']['max_gross_pct'])/100:
                    raise LedgerError('Fill would exceed current portfolio gross exposure limit')
            policy=self._policy(db,portfolio)
            if policy is not None:
                row=db.execute('SELECT quantity FROM sim_owned WHERE portfolio=? AND strategy_hash=? AND symbol=?',(portfolio,plan['strategy_hash'],plan['symbol'])).fetchone()
                owned=(Decimal(row['quantity']) if row else ZERO)+(quantity if plan['side']=='buy' else -quantity)
                if owned<0:raise LedgerError('Sell fill exceeds the strategy-owned quantity')
                db.execute('INSERT INTO sim_owned VALUES(?,?,?,?) ON CONFLICT(portfolio,strategy_hash,symbol) DO UPDATE SET quantity=excluded.quantity',
                    (portfolio,plan['strategy_hash'],plan['symbol'],text(owned)))
            self._post(db,portfolio,'fill:'+fill_id,[('cash',cash_delta),('asset_cost:'+plan['symbol'],cost_delta),('realized_pnl',-realized)])
            result=dict(fill_id=fill_id,order_id=order_id,symbol=plan['symbol'],side=plan['side'],quantity=text(quantity),price=text(price),
                gross_quote=text(gross),fee_quote=text(fee),realized_pnl=text(realized),cash_after=text(cash),
                position_quantity_after=text(new_quantity),position_cost_after=text(new_cost),remaining_quantity=text(remaining),time=now)
            db.execute('INSERT INTO sim_fills VALUES(?,?,?,?,?)',(portfolio,fill_id,order_id,identity,encoded(result)))
            if policy is not None and plan['side']=='buy':
                # Recheck against the mutated state (fill counted in turnover); a breach rolls back the whole fill.
                self._enforce_budget(db,portfolio,now,policy,dict(strategy=plan['strategy_hash'],symbol=plan['symbol'],side='buy',notional='0',recheck=True))
            self._assert(db,portfolio,now)
            return result

    def _assert(self,db,portfolio,now):
        snapshot=self._snapshot(db,portfolio,now)
        if Decimal(snapshot['available_cash'])<0:raise LedgerError('Reservation invariant violated')
        for position in snapshot['positions']:
            if Decimal(position['reserved_quantity'])>Decimal(position['quantity']):raise LedgerError('Base reservation invariant violated')
        if snapshot['equity'] is not None:
            difference=Decimal(snapshot['equity'])-Decimal(snapshot['initial_cash'])-Decimal(snapshot['realized_pnl'])-Decimal(snapshot['unrealized_pnl'])
            if abs(difference)>EPS:raise LedgerError('Equity/PnL conservation invariant violated')

    def audit(self,portfolio,now):
        with self.connection() as db:
            self._assert(db,portfolio,now)
            totals={};accounts={}
            for row in db.execute('SELECT * FROM sim_journal WHERE portfolio=? ORDER BY event_id,line',(portfolio,)):
                totals[row['event_id']]=totals.get(row['event_id'],ZERO)+Decimal(row['amount'])
                accounts[row['account']]=accounts.get(row['account'],ZERO)+Decimal(row['amount'])
            if any(value!=0 for value in totals.values()):raise LedgerError('Journal event is unbalanced')
            state=self._snapshot(db,portfolio,now)
            if abs(accounts.get('cash',ZERO)-Decimal(state['cash']))>EPS:raise LedgerError('Cash does not reconcile to journal')
            if abs(accounts.get('realized_pnl',ZERO)+Decimal(state['realized_pnl']))>EPS:raise LedgerError('Realized PnL does not reconcile to journal')
            if accounts.get('capital',ZERO)!=-Decimal(state['initial_cash']):raise LedgerError('Initial capital does not reconcile to journal')
            quantities={};fees=ZERO
            for receipt in db.execute('SELECT result FROM sim_fills WHERE portfolio=?',(portfolio,)):
                fill=json.loads(receipt['result']);fees+=Decimal(fill['fee_quote'])
                quantities[fill['symbol']]=quantities.get(fill['symbol'],ZERO)+Decimal(fill['quantity'])*(1 if fill['side']=='buy' else -1)
            positions={row['symbol']:row for row in db.execute('SELECT * FROM sim_positions WHERE portfolio=?',(portfolio,))}
            for symbol in quantities.keys()|positions.keys():
                quantity=Decimal(positions[symbol]['quantity']) if symbol in positions else ZERO
                if quantity!=quantities.get(symbol,ZERO):raise LedgerError('Position quantity does not reconcile to fills')
            for position in positions.values():
                if Decimal(position['quantity'])<0 or Decimal(position['cost'])<0 or not Decimal(position['quantity']) and Decimal(position['cost']):raise LedgerError('Invalid position quantity/cost')
                if abs(accounts.get('asset_cost:'+position['symbol'],ZERO)-Decimal(position['cost']))>EPS:raise LedgerError('Position cost does not reconcile to journal')
            if abs(fees-Decimal(state['fees_quote']))>EPS:raise LedgerError('Fees do not reconcile to fills')
            if self._policy(db,portfolio) is not None:
                # Independently rebuild strategy ownership from immutable fills joined to their orders.
                owned={}
                for r in db.execute('SELECT f.result,o.payload FROM sim_fills f JOIN sim_orders o ON o.portfolio=f.portfolio AND o.id=f.order_id WHERE f.portfolio=?',(portfolio,)):
                    fill=json.loads(r['result']);owner=json.loads(r['payload'])['strategy_hash']
                    k=(owner,fill['symbol']);owned[k]=owned.get(k,ZERO)+Decimal(fill['quantity'])*(1 if fill['side']=='buy' else -1)
                cache={(r['strategy_hash'],r['symbol']):Decimal(r['quantity']) for r in db.execute('SELECT * FROM sim_owned WHERE portfolio=?',(portfolio,))}
                for k in owned.keys()|cache.keys():
                    if owned.get(k,ZERO)!=cache.get(k,ZERO):raise LedgerError('Strategy-owned quantity does not reconcile to fills')
                for symbol in quantities:
                    if sum((v for (_,s),v in cache.items() if s==symbol),ZERO)!=quantities[symbol]:raise LedgerError('Owned quantities do not sum to holdings')
            return dict(status='verified',events=len(totals),accounts={k:text(v) for k,v in accounts.items()},snapshot=state)
