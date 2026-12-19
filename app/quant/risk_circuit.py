"""Independent loss circuits for deterministic, unlevered spot simulations."""
from decimal import Decimal

from app.quant.portfolio_ledger import amount,decimal_math,text,timestamp,LedgerError

RISK_ENGINE='spot-loss-circuit/1'


class SpotLossCircuit:
    """Equity-based UTC daily loss and run drawdown; never blocks reducing risk."""
    def __init__(self,max_daily_loss_pct,max_drawdown_pct):
        self.daily_limit=amount(max_daily_loss_pct,True);self.drawdown_limit=amount(max_drawdown_pct,True)
        if self.daily_limit>100 or self.drawdown_limit>100:raise LedgerError('Loss limits cannot exceed 100 percent')
        self.peak=None;self.day=None;self.day_start=None;self.daily_halt=False;self.drawdown_halt=False;self.last_time=None
        self.events=[]

    @decimal_math
    def observe(self,snapshot,now):
        timestamp(now)
        if self.last_time is not None and now<self.last_time:raise LedgerError('Risk observations cannot move backward')
        self.last_time=now
        if snapshot['equity'] is None or snapshot['missing_marks'] or snapshot['stale_marks']:
            return dict(allowed=False,reason='Portfolio marks unavailable or stale',engine=RISK_ENGINE)
        equity=Decimal(snapshot['equity'])
        if not equity.is_finite() or equity<0:raise LedgerError('Invalid spot equity observation')
        day=now//86400000
        if self.day!=day:
            self.day=day;self.day_start=equity;self.daily_halt=False
        self.peak=max(self.peak or equity,equity)
        daily=100*max(Decimal(0),self.day_start-equity)/self.day_start if self.day_start else Decimal(100)
        drawdown=100*max(Decimal(0),self.peak-equity)/self.peak if self.peak else Decimal(100)
        for field,breach in [('daily_halt',daily>=self.daily_limit),('drawdown_halt',drawdown>=self.drawdown_limit)]:
            if breach and not getattr(self,field):
                setattr(self,field,True);self.events.append(dict(time=now,circuit=field,equity=text(equity)))
        reason='Maximum portfolio drawdown latched' if self.drawdown_halt else 'Maximum UTC daily loss latched' if self.daily_halt else None
        return dict(engine=RISK_ENGINE,allowed=reason is None,reason=reason,equity=text(equity),
            peak_equity=text(self.peak),utc_day=self.day,day_start_equity=text(self.day_start),
            daily_loss_pct=text(daily),drawdown_pct=text(drawdown))

    @decimal_math
    def authorize_entry(self,snapshot,now,quantity,price,mark,fee_bps):
        current=self.observe(snapshot,now)
        if not current['allowed']:return current
        quantity=amount(quantity,True);price=amount(price,True);mark=amount(mark,True);fee=amount(fee_bps)/10000
        projected=Decimal(snapshot['equity'])+quantity*(mark-price)-quantity*price*fee
        # Hypothetical rejected fills never change the actual peak or latch.
        if projected<=self.day_start*(1-self.daily_limit/100):reason='Entry would breach UTC daily loss limit'
        elif projected<=self.peak*(1-self.drawdown_limit/100):reason='Entry would breach portfolio drawdown limit'
        else:reason=None
        return dict(**{k:v for k,v in current.items() if k not in ('allowed','reason')},allowed=reason is None,
            reason=reason,projected_equity=text(projected))
