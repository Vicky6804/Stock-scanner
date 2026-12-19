"""USD-M perpetual isolated-margin arithmetic and pre-trade margin/leverage/liquidation checks.

Linear (USDT-margined) contracts, one isolated position per symbol. All values are Decimal.
Liquidation price follows the exchange's published single-position isolated formula:

    LP = (WB + cum - side * qty * entry) / (qty * MMR - side * qty)

with WB the isolated wallet balance (margin), cum the maintenance amount of the notional
bracket, MMR the maintenance margin rate and side +1 long / -1 short. Bracket parameters are
account/venue specific and must be declared explicitly; nothing is assumed silently.
"""
from decimal import Decimal,localcontext

from app.quant.portfolio_ledger import LedgerError,amount as _strict

MARGIN_ENGINE='isolated-linear-margin/1'


def amount(value,positive=False):
    """Strict validation for external inputs; internal Decimals keep full working precision."""
    if isinstance(value,Decimal):
        if not value.is_finite() or value<0 or positive and value==0:raise LedgerError('Amount must be finite and nonnegative, or positive where required')
        return value
    return _strict(value,positive)


def side_sign(side):
    if side not in ('long','short'):raise LedgerError('Side must be long or short')
    return 1 if side=='long' else -1


def initial_margin(notional,leverage):
    notional,leverage=amount(notional,True),amount(leverage,True)
    if leverage<1 or leverage>125:raise LedgerError('Leverage must be between 1 and 125')
    with localcontext() as c:c.prec=50;return notional/leverage


def maintenance_margin(notional,mmr,cum='0'):
    with localcontext() as c:
        c.prec=50;value=amount(notional)*amount(mmr)-amount(cum)
    if value<0:raise LedgerError('Maintenance amount exceeds maintenance margin for this notional; bracket inconsistent')
    return value


def liquidation_price(side,quantity,entry,wallet,mmr,cum='0'):
    """Isolated liquidation price; None when the position cannot be liquidated (e.g. fully collateralized long)."""
    s=side_sign(side);q,e,wb,m,c=amount(quantity,True),amount(entry,True),amount(wallet),amount(mmr),amount(cum)
    if m>=1:raise LedgerError('Maintenance margin rate must be below 1')
    with localcontext() as ctx:
        ctx.prec=50
        price=(wb+c-s*q*e)/(q*m-s*q)
    return price if price>0 else None


def unrealized(side,quantity,entry,price):
    with localcontext() as c:c.prec=50;return side_sign(side)*amount(quantity)*(amount(price,True)-amount(entry,True))


def funding_payment(side,quantity,mark,rate):
    """Signed cash flow to the position holder: longs pay positive funding, shorts receive it."""
    with localcontext() as c:
        c.prec=50;return -side_sign(side)*amount(quantity)*amount(mark,True)*Decimal(str(rate))


def margin_ratio(side,quantity,entry,mark,wallet,mmr,cum='0'):
    """Maintenance margin / margin balance; >= 1 means liquidation."""
    with localcontext() as c:
        c.prec=50
        balance=amount(wallet)+unrealized(side,quantity,entry,mark)
        mm=maintenance_margin(amount(quantity)*amount(mark,True),mmr,cum)
        return None if balance<=0 else mm/balance


def pretrade_check(side,quantity,price,leverage,available,fee_bps,mmr,cum='0',*,max_leverage='20',min_liquidation_distance_pct='5',stop_price=None):
    """Margin availability, leverage cap and liquidation-distance checks before opening a position."""
    q,p=amount(quantity,True),amount(price,True)
    with localcontext() as c:
        c.prec=50
        notional=q*p;im=initial_margin(notional,leverage);fee=notional*amount(fee_bps)/10000
        liq=liquidation_price(side,q,p,im,mmr,cum)
        distance=None if liq is None else abs(p-liq)/p*100
        reasons=[]
        if amount(leverage,True)>amount(max_leverage,True):reasons.append('Leverage exceeds the configured maximum')
        if im+fee>amount(available):reasons.append('Insufficient available margin for initial margin plus fee')
        if distance is not None and distance<amount(min_liquidation_distance_pct):reasons.append('Liquidation distance below the configured minimum')
        if stop_price is not None and liq is not None:
            st=amount(stop_price,True)
            if side=='long' and st<=liq or side=='short' and st>=liq:reasons.append('Protective stop lies beyond the liquidation price')
        return dict(engine=MARGIN_ENGINE,allowed=not reasons,reasons=reasons,notional=str(notional),initial_margin=str(im),fee=str(fee),
            liquidation_price=str(liq) if liq is not None else None,liquidation_distance_pct=str(distance) if distance is not None else None,
            maintenance_margin=str(maintenance_margin(notional,mmr,cum)))
