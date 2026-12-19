"""Risk Management calculators: pre-trade sizing and margin checks using the engine's own formulas.

Calculators never place orders. Spot sizing uses the same modeled loss distance as the backtest
sizer (entry cost with fee versus adverse stop fill net of fee); the perpetual check is the exact
``pretrade_check`` used by the perpetual engine.
"""
from decimal import Decimal,ROUND_FLOOR,localcontext

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field

from app.quant.api import quant_router
from app.quant.perp_margin import pretrade_check
from app.quant.portfolio_ledger import LedgerError

POS=dict(gt=0,le=Decimal('1e12'))


class SpotSizeRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    equity:Decimal=Field(**POS)
    entry:Decimal=Field(**POS)
    stop_loss_pct:Decimal=Field(gt=0,lt=100)
    risk_pct:Decimal=Field(gt=0,le=100)
    fee_bps:Decimal=Field(default=Decimal('10'),ge=0,le=200)
    slippage_bps:Decimal=Field(default=Decimal('5'),ge=0,le=1000)
    step_size:Decimal=Field(default=Decimal('0.00001'),gt=0,le=Decimal('1e9'))
    min_quantity:Decimal=Field(default=Decimal('0.00001'),gt=0,le=Decimal('1e9'))
    min_notional:Decimal=Field(default=Decimal('5'),ge=0,le=Decimal('1e12'))
    max_notional:Decimal|None=Field(default=None,gt=0,le=Decimal('1e12'))


def spot_size(r):
    with localcontext() as ctx:
        ctx.prec=40
        fee=r.fee_bps/10000;slip=r.slippage_bps/10000
        cap=r.entry*(1+slip);stop=r.entry*(1-r.stop_loss_pct/100);stop_fill=stop*(1-slip)
        unit=cap*(1+fee)-stop_fill*(1-fee)
        budget=r.equity*r.risk_pct/100
        raw=budget/unit
        limits=[('risk budget',raw*cap),('available equity',r.equity/(1+fee))]
        if r.max_notional is not None:limits.append(('maximum notional',r.max_notional))
        binding,notional=min(limits,key=lambda x:x[1])
        qty=((notional/cap/r.step_size).to_integral_value(rounding=ROUND_FLOOR)*r.step_size).quantize(r.step_size)
        reasons=[]
        if qty<r.min_quantity:reasons.append('Quantity below exchange minimum')
        if qty*cap<r.min_notional:reasons.append('Notional below exchange minimum')
        loss=qty*unit
        return dict(allowed=not reasons,reasons=reasons,quantity=str(qty),entry_cap=str(cap),stop_price=str(stop),modeled_stop_fill=str(stop_fill),
            notional=str(qty*cap),reserved_with_fee=str(qty*cap*(1+fee)),modeled_loss_at_stop=str(loss),loss_pct_of_equity=str(100*loss/r.equity),
            risk_budget=str(budget),binding_limit=binding,exposure_pct_of_equity=str(100*qty*cap/r.equity),
            limitation='Gaps through the stop can lose more than modeled; exchange filters and liquidity must be rechecked at submission.')


@quant_router.post('/risk/spot-size')
def spot_size_endpoint(request:SpotSizeRequest):return spot_size(request)


class PerpCheckRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    side:str=Field(pattern='^(long|short)$')
    quantity:Decimal=Field(**POS)
    price:Decimal=Field(**POS)
    leverage:Decimal=Field(ge=1,le=125)
    available_margin:Decimal=Field(ge=0,le=Decimal('1e12'))
    fee_bps:Decimal=Field(default=Decimal('5'),ge=0,le=200)
    maintenance_margin_rate:Decimal=Field(default=Decimal('0.004'),gt=0,lt=Decimal('0.5'))
    maintenance_amount:Decimal=Field(default=Decimal('0'),ge=0)
    max_leverage:Decimal=Field(default=Decimal('20'),ge=1,le=125)
    min_liquidation_distance_pct:Decimal=Field(default=Decimal('5'),ge=0,le=100)
    stop_price:Decimal|None=Field(default=None,gt=0)


@quant_router.post('/risk/perp-check')
def perp_check(r:PerpCheckRequest):
    try:
        return pretrade_check(r.side,r.quantity,r.price,r.leverage,r.available_margin,r.fee_bps,r.maintenance_margin_rate,r.maintenance_amount,
            max_leverage=r.max_leverage,min_liquidation_distance_pct=r.min_liquidation_distance_pct,stop_price=r.stop_price)
    except LedgerError as error:raise HTTPException(422,str(error)) from None
