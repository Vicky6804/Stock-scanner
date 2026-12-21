"""Trade journal: per-trade explainability, research notes, tags and experiment comparison.

Journal rows are derived from immutable backtest and paper evidence; notes are append-only.
An edited note is a new note that supersedes an earlier one, so the original stays auditable.
"""
from contextlib import closing
from decimal import Decimal
import json
import re
import sqlite3
from typing import Literal

from fastapi import HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field,field_validator

from app.quant.api import quant_router
from app.quant.backtest_api import results_db
from app.quant.market_data import utc_ms

TAG=re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')


def journal_db():
    db=results_db()
    db.executescript('''CREATE TABLE IF NOT EXISTS journal_notes(id INTEGER PRIMARY KEY AUTOINCREMENT,target_kind TEXT NOT NULL,target_id TEXT NOT NULL,
          item TEXT,tags TEXT NOT NULL,note TEXT NOT NULL,supersedes INTEGER,created INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS journal_target ON journal_notes(target_kind,target_id);
        CREATE TRIGGER IF NOT EXISTS immutable_journal_note_update BEFORE UPDATE ON journal_notes BEGIN SELECT RAISE(ABORT,'Journal notes are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_journal_note_delete BEFORE DELETE ON journal_notes BEGIN SELECT RAISE(ABORT,'Journal notes are append-only'); END;''')
    return db


def load_result(kind,target):
    with closing(results_db()) as db:
        if kind=='backtest':
            row=db.execute('SELECT result FROM quant_backtests WHERE run_hash=?',(target,)).fetchone()
            if row is None:raise HTTPException(404,'Backtest not found')
            return json.loads(row[0])
        try:row=db.execute("SELECT result FROM paper_ticks WHERE session=? ORDER BY end_time DESC LIMIT 1",(target,)).fetchone()
        except sqlite3.OperationalError:row=None  # paper_ticks not created yet
        if row is None:raise HTTPException(404,'Paper session has no ticks')
        tick=json.loads(row[0]);s=tick['summary']
        # Paper ticks store a summary; adapt it to the same evidence shape.
        return dict(decisions=s['decisions'],execution_groups=[dict(records=s['fills'])],order_events=s['order_events'],
            settings=dict(strategy_hash=None,definition={}),portfolio=dict(equity=s['equity'],fees_quote=s['fees_quote'],initial_cash=None),
            risk_events=s['risk_events'],equity_curve=s['equity_curve'])


def entries(result):
    """One row per executed fill with decision-time reasons, prices, costs and risk evidence."""
    decisions={(d['symbol'],d['time']):d for d in result['decisions']}
    rows=[]
    for group in result['execution_groups']:
        for r in group['records']:
            if r['status']!='fill':continue
            receipt=r['receipt'];candidate=r.get('candidate',{})
            # The fill's order was decided at the close that made it available.
            decided=decisions.get((receipt['symbol'],candidate.get('available_at')))
            reference=candidate.get('reference_price') or candidate.get('bar_open')
            rows.append(dict(item=f"fill:{receipt['fill_id']}",time=r['time'],symbol=receipt['symbol'],side=receipt['side'],
                order_id=r.get('order_id'),quantity=receipt['quantity'],executed_price=receipt['price'],
                requested=dict(limit=candidate.get('limit_price'),cap=candidate.get('cap_price'),phase=candidate.get('phase')),
                fee_quote=receipt['fee_quote'],assumed_spread_bps=candidate.get('assumed_spread_bps'),assumed_slippage_bps=candidate.get('assumed_slippage_bps'),
                realized_pnl=receipt['realized_pnl'],position_after=receipt['position_quantity_after'],
                decision_reason=(decided or {}).get('proposal',{}).get('reason') or (decided or {}).get('proposal',{}).get('action'),
                rule_evidence=(decided or {}).get('decision'),sizing=(decided or {}).get('sizing'),
                exit_reason=r.get('exit_reason') or candidate.get('exit_reason')))
    rejected=[dict(item=f"decision:{d['symbol']}:{d['time']}",time=d['time'],symbol=d['symbol'],status=d['status'],reason=d.get('reason'),
        action=d['proposal'].get('action')) for d in result['decisions'] if d['status']=='rejected']
    return rows,rejected


@quant_router.get('/journal/{kind}/{target}')
def journal(kind:Literal['backtest','paper'],target:str,tag:str|None=Query(None,pattern=TAG.pattern)):
    result=load_result(kind,target);rows,rejected=entries(result)
    with closing(journal_db()) as db:
        notes=[dict(id=r[0],item=r[1],tags=json.loads(r[2]),note=r[3],supersedes=r[4],created=r[5]) for r in
            db.execute('SELECT id,item,tags,note,supersedes,created FROM journal_notes WHERE target_kind=? AND target_id=? ORDER BY id',(kind,target))]
    superseded={n['supersedes'] for n in notes if n['supersedes']}
    current=[n for n in notes if n['id'] not in superseded]
    if tag:
        tagged={n['item'] for n in current if tag in n['tags']}
        rows=[r for r in rows if r['item'] in tagged];rejected=[r for r in rejected if r['item'] in tagged]
    return dict(kind=kind,target=target,entries=rows,rejected_signals=rejected,notes=current,note_history=notes,
        tags=sorted({t for n in current for t in n['tags']}),
        limitations=['Journal rows are derived from immutable execution evidence; executed prices are simulated fills, not exchange executions.',
            'Market regime and factor scores appear only where the strategy evaluated those fields; funding is not applicable to the unlevered spot engine.'])


class NoteRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    target_kind:Literal['backtest','paper']
    target_id:str=Field(min_length=8,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    item:str|None=Field(default=None,max_length=200)
    tags:list[str]=Field(default_factory=list,max_length=10)
    note:str=Field(default='',max_length=4000)
    supersedes:int|None=None

    @field_validator('tags')
    @classmethod
    def valid_tags(cls,tags):
        tags=sorted({t.strip().lower() for t in tags})
        if any(not TAG.fullmatch(t) for t in tags):raise ValueError('Tags are 1–32 lowercase letters, digits, - or _')
        return tags


@quant_router.post('/journal/notes')
def add_note(request:NoteRequest):
    if not request.note.strip() and not request.tags:raise HTTPException(422,'A note or at least one tag is required')
    load_result(request.target_kind,request.target_id)
    with closing(journal_db()) as db:
        if request.supersedes is not None:
            old=db.execute('SELECT target_kind,target_id FROM journal_notes WHERE id=?',(request.supersedes,)).fetchone()
            if old is None or tuple(old)!=(request.target_kind,request.target_id):raise HTTPException(422,'Superseded note must belong to the same target')
        cursor=db.execute('INSERT INTO journal_notes(target_kind,target_id,item,tags,note,supersedes,created) VALUES(?,?,?,?,?,?,?)',
            (request.target_kind,request.target_id,request.item,json.dumps(request.tags),request.note,request.supersedes,utc_ms()))
        db.commit();return dict(id=cursor.lastrowid,**request.model_dump())


class CompareRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    run_hashes:list[str]=Field(min_length=2,max_length=6)


@quant_router.post('/journal/compare')
def compare(request:CompareRequest):
    """Side-by-side experiment comparison from stored evidence; no metric is recomputed from new data."""
    out=[]
    for run in request.run_hashes:
        r=load_result('backtest',run);rows,rejected=entries(r);p=r['portfolio']
        initial=Decimal(p['initial_cash']);equity=Decimal(p['equity']) if p['equity'] is not None else None
        sells=[Decimal(x['realized_pnl']) for x in rows if x['side']=='sell']
        out.append(dict(run_hash=run,strategy_id=r.get('strategy_id'),version=r.get('version'),timeframe=r['settings']['definition'].get('timeframe'),
            symbols=r['settings']['definition'].get('symbols'),bars=len(r['equity_curve']),final_equity=p['equity'],
            return_pct=str(100*(equity/initial-1)) if equity is not None else None,fees_quote=p['fees_quote'],fills=len(rows),
            closing_fills=len(sells),winning_closing_fills=sum(1 for x in sells if x>0),rejected_signals=len(rejected),
            risk_events=len(r['risk_events']),risk_budget=bool(r.get('risk_budget'))))
    return dict(experiments=out,note='Descriptive comparison of stored samples; different windows, universes or assumptions are not directly comparable.')
