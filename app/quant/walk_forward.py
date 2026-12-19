"""Predeclared rolling/expanding selection using earlier training outcomes only."""
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.quant.market_data import INTERVAL_MS
from app.quant.portfolio_ledger import LedgerError,decimal_math,text
from app.quant.strategy_rules import StrictModel

WALK_FORWARD_ENGINE='chronological-candidate-walk-forward/1'


class TrainingSelection(StrictModel):
    objective:Literal['return_minus_drawdown','sharpe']='return_minus_drawdown'
    drawdown_penalty:Decimal=Field(default=Decimal('1'),ge=0,le=10)
    max_training_drawdown_pct:Decimal=Field(default=Decimal('20'),gt=0,le=100)
    min_closed_campaigns:int=Field(default=1,ge=0,le=1000,strict=True)
    min_training_score:Decimal|None=Field(default=Decimal('0'),ge=-10000,le=10000)


class WalkForwardWindows(StrictModel):
    mode:Literal['rolling','expanding']='rolling'
    train_bars:int=Field(default=40,ge=30,le=900,strict=True)
    test_bars:int=Field(default=20,ge=10,le=300,strict=True)
    folds:int=Field(default=3,ge=2,le=8,strict=True)
    embargo_bars:int=Field(default=0,ge=0,le=100,strict=True)


class WalkForwardPlan(TrainingSelection,WalkForwardWindows):
    pass


def walk_forward_windows(manifest,plan,candidate_count):
    """All folds stay inside the registered training partition."""
    available=manifest['partitions']['train'];duration=INTERVAL_MS[manifest['timeframe']]
    if plan.train_bars+plan.folds*plan.test_bars+plan.embargo_bars>available['bars']:
        raise LedgerError('Walk-forward folds exceed the registered training segment; tuning and final segments are prohibited')
    windows=[];work=0
    for index in range(plan.folds):
        train_end=available['start']+(plan.train_bars+index*plan.test_bars)*duration
        train_start=available['start'] if plan.mode=='expanding' else train_end-plan.train_bars*duration
        train_count=(train_end-train_start)//duration;test_start=train_end+plan.embargo_bars*duration
        windows.append(dict(fold=index+1,train=dict(start=train_start,end=train_end,bars=train_count),
            test=dict(start=test_start,end=test_start+plan.test_bars*duration,bars=plan.test_bars)))
        work+=candidate_count*train_count+plan.test_bars
    if work*len(manifest['symbols'])>20000:raise LedgerError('Walk-forward work exceeds 20000 symbol-candles; reduce candidates, folds or windows')
    return windows


@decimal_math
def choose_training_candidate(rows,plan):
    """Only persisted training summaries enter scoring; no forward argument exists."""
    ranked=[]
    for row in rows:
        reason=None;score=None
        if row['status']!='completed':reason='Training execution failed: '+row.get('error','No verified result')
        else:
            summary=row['summary'];trades=row['trades'];drawdown=Decimal(summary['max_drawdown_pct'])
            if drawdown>plan.max_training_drawdown_pct:reason='Training drawdown exceeds the predeclared gate'
            elif trades['closed_campaigns']<plan.min_closed_campaigns:reason='Insufficient closed training campaigns'
            elif plan.objective=='sharpe':
                value=summary['sharpe']['value']
                if value is None:reason='Training Sharpe unavailable: '+str(summary['sharpe'].get('reason'))
                else:score=Decimal(value)
            else:score=Decimal(summary['total_return_pct'])-plan.drawdown_penalty*drawdown
            if score is not None and plan.min_training_score is not None and score<plan.min_training_score:reason='Training score below the predeclared minimum'
        ranked.append(dict(candidate=row['candidate'],training_request_id=row['request_id'],eligible=reason is None,
            score=text(score) if score is not None else None,reason=reason))
    eligible=sorted((r for r in ranked if r['eligible']),key=lambda r:(-Decimal(r['score']),r['candidate']['strategy_id'],r['candidate']['version'],r['candidate']['content_hash']))
    return dict(selected=eligible[0]['candidate'] if eligible else None,selected_score=eligible[0]['score'] if eligible else None,
        candidates=ranked,objective=plan.objective,
        scoring='Net training return percentage minus drawdown_penalty times positive maximum close drawdown percentage' if plan.objective=='return_minus_drawdown' else 'Sample-gated annualized training Sharpe',
        tie_policy='Ascending saved strategy ID, version, content hash; no future results enter selection')
