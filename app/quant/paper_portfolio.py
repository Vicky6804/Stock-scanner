"""Paper portfolios: several saved strategy versions trading forward together on separate capital sleeves.

A portfolio groups existing paper sessions; each session keeps its own immutable strategy version,
sleeve capital, ledger and tick evidence, so attribution is exact by construction. The portfolio
adds a combined view (equity, cash, PnL, fees), per-strategy contribution, and net exposure where
several strategies hold the same symbol. Netting is reported, never executed: sleeves do not
transfer cash or offset orders, so the combined figures equal the sum of the sleeves exactly.
"""
from contextlib import closing
from decimal import Decimal
import json
import uuid

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field

from app.quant.api import quant_router
from app.quant.market_data import encoded,utc_ms
from app.quant.paper_trading import load_session,paper_db,tick_session

ENGINE='paper-portfolio/1'


def portfolio_db():
    db=paper_db()
    db.executescript('''CREATE TABLE IF NOT EXISTS paper_portfolios(id TEXT PRIMARY KEY,name TEXT NOT NULL,created INTEGER NOT NULL,members TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS immutable_paper_portfolio_update BEFORE UPDATE ON paper_portfolios BEGIN SELECT RAISE(ABORT,'Paper portfolios are immutable'); END;''')
    return db


class PaperPortfolioRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=1,max_length=80)
    sessions:list[str]=Field(min_length=2,max_length=10)


def latest_summary(db,session_id):
    row=db.execute('SELECT end_time,result FROM paper_ticks WHERE session=? ORDER BY end_time DESC LIMIT 1',(session_id,)).fetchone()
    return (row[0],json.loads(row[1])['summary']) if row else (None,None)


def combine(db,members):
    """Exact sum of sleeves plus shared-symbol net exposure. Sleeves without a tick count at initial cash."""
    totals={k:Decimal(0) for k in ('initial_cash','equity','cash','realized_pnl','unrealized_pnl','fees_quote')}
    sleeves=[];exposure={}
    for sid in members:
        s=load_session(db,sid);initial=Decimal(str(json.loads(s['request']).get('initial_cash','0')))
        end,summary=latest_summary(db,sid)
        values=dict(initial_cash=initial,equity=initial,cash=initial,realized_pnl=Decimal(0),unrealized_pnl=Decimal(0),fees_quote=Decimal(0))
        if summary:values.update({k:Decimal(str(summary[k])) for k in ('equity','cash','realized_pnl','unrealized_pnl','fees_quote')})
        for k in totals:totals[k]+=values[k]
        for p in (summary or {}).get('positions',[]):
            e=exposure.setdefault(p['symbol'],dict(quantity=Decimal(0),market_value=Decimal(0),holders=[]))
            e['quantity']+=Decimal(str(p['quantity']));e['market_value']+=Decimal(str(p.get('market_value') or 0))
            e['holders'].append(dict(session=sid,strategy_id=s['strategy_id'],version=s['version'],quantity=str(p['quantity'])))
        sleeves.append(dict(session=sid,strategy_id=s['strategy_id'],version=s['version'],status=s['status'],last_tick=end,
            **{k:str(v) for k,v in values.items()},return_pct=str((values['equity']/initial-1)*100) if initial else None))
    pnl=totals['equity']-totals['initial_cash']
    for sleeve in sleeves:
        contribution=Decimal(sleeve['equity'])-Decimal(sleeve['initial_cash'])
        sleeve['pnl']=str(contribution);sleeve['share_of_portfolio_pnl_pct']=str(contribution/pnl*100) if pnl else None
        sleeve['capital_weight_pct']=str(Decimal(sleeve['initial_cash'])/totals['initial_cash']*100) if totals['initial_cash'] else None
    shared=[dict(symbol=k,quantity=str(v['quantity']),market_value=str(v['market_value']),holders=v['holders'],shared=len(v['holders'])>1)
        for k,v in sorted(exposure.items())]
    return dict(totals={k:str(v) for k,v in totals.items()},pnl=str(pnl),
        return_pct=str((totals['equity']/totals['initial_cash']-1)*100) if totals['initial_cash'] else None,sleeves=sleeves,exposure=shared,
        gross_market_value=str(sum((v['market_value'] for v in exposure.values()),Decimal(0))),
        limitations=['Each strategy trades its own capital sleeve; sleeves never lend cash to each other.',
            'Shared-symbol exposure is netted for reporting only; orders are not offset across strategies.',
            'A sleeve without a tick yet counts at its initial cash.'])


def load_portfolio(db,pid):
    row=db.execute('SELECT id,name,created,members FROM paper_portfolios WHERE id=?',(pid,)).fetchone()
    if row is None:raise HTTPException(404,'Paper portfolio not found')
    return dict(id=row[0],name=row[1],created=row[2],members=json.loads(row[3]))


@quant_router.post('/paper/portfolios')
def create_portfolio(request:PaperPortfolioRequest):
    if len(set(request.sessions))!=len(request.sessions):raise HTTPException(422,'Sessions must be unique')
    with closing(portfolio_db()) as db:
        for sid in request.sessions:load_session(db,sid)
        pid='pportfolio-'+uuid.uuid4().hex[:12]
        db.execute('INSERT INTO paper_portfolios VALUES(?,?,?,?)',(pid,request.name,utc_ms(),encoded(request.sessions)));db.commit()
        return dict(load_portfolio(db,pid),engine=ENGINE,**combine(db,request.sessions))


@quant_router.get('/paper/portfolios')
def list_portfolios():
    with closing(portfolio_db()) as db:
        rows=db.execute('SELECT id FROM paper_portfolios ORDER BY created DESC LIMIT 100').fetchall()
        return dict(portfolios=[load_portfolio(db,r[0]) for r in rows])


@quant_router.get('/paper/portfolios/{pid}')
def get_portfolio(pid:str):
    with closing(portfolio_db()) as db:
        p=load_portfolio(db,pid);return dict(p,engine=ENGINE,**combine(db,p['members']))


@quant_router.post('/paper/portfolios/{pid}/tick')
def tick_portfolio(pid:str,now:int|None=None):
    """Tick every active member once. One member failing never blocks the others; each outcome is reported."""
    with closing(portfolio_db()) as db:
        p=load_portfolio(db,pid);outcomes={};clock=now or utc_ms()
        for sid in p['members']:
            s=load_session(db,sid)
            if s['status']!='active':outcomes[sid]=dict(status='skipped',detail=f"session is {s['status']}");continue
            try:outcomes[sid]=dict(status='ticked',end_time=tick_session(db,s,clock)['end_time'])
            except HTTPException as error:outcomes[sid]=dict(status='not_applied',detail=error.detail)
        return dict(p,engine=ENGINE,outcomes=outcomes,**combine(db,p['members']))
