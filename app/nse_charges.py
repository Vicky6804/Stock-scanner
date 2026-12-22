"""Configurable NSE equity charges, shared by algo backtests and paper trading.

Default = a discount broker (Zerodha / Dhan): brokerage min(₹20, 0.03%) per intraday order, ₹0 on delivery,
plus the statutory charges every broker passes on (STT, NSE transaction charge, SEBI fee, GST, stamp duty and,
on a delivery sell, the DP charge). The exact arithmetic lives in app.quant.india_costs; this module turns a
small user-facing setting into one of its schedules.
"""
from dataclasses import replace
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.quant.india_costs import DEFAULT_SCHEDULE, IndiaCostSchedule, order_charges

PARTS = ('brokerage', 'stt', 'exchange', 'sebi', 'gst', 'stamp', 'dp')
PART_NAMES = dict(brokerage='Brokerage', stt='STT', exchange='NSE transaction', sebi='SEBI fee', gst='GST',
                  stamp='Stamp duty', dp='DP (delivery sell)')


class ChargesConfig(BaseModel):
    enabled: bool = True                     # off = a frictionless test (no brokerage, no taxes)
    brokerage: Literal['discount', 'flat', 'percent', 'zero'] = 'discount'
    brokerage_value: float = Field(20, ge=0, le=100000)   # ₹ per order (flat) or % of order value (percent)
    statutory: bool = True                   # STT, NSE transaction, SEBI, GST, stamp duty, DP


def schedule(cfg: ChargesConfig) -> IndiaCostSchedule:
    s = DEFAULT_SCHEDULE
    if cfg.brokerage == 'flat':          # min(turnover x 100%, ₹X) = ₹X for any real order
        v = Decimal(str(cfg.brokerage_value))
        s = replace(s, intraday_brokerage_rate=Decimal('1'), intraday_brokerage_cap=v,
                    delivery_brokerage_rate=Decimal('1'), delivery_brokerage_cap=v)
    elif cfg.brokerage == 'percent':     # cap 0 = no cap
        r = Decimal(str(cfg.brokerage_value)) / 100
        s = replace(s, intraday_brokerage_rate=r, intraday_brokerage_cap=Decimal('0'),
                    delivery_brokerage_rate=r, delivery_brokerage_cap=Decimal('0'))
    elif cfg.brokerage == 'zero':
        s = replace(s, intraday_brokerage_rate=Decimal('0'), intraday_brokerage_cap=Decimal('0'),
                    delivery_brokerage_rate=Decimal('0'), delivery_brokerage_cap=Decimal('0'))
    if not cfg.statutory:
        z = Decimal('0')
        s = replace(s, intraday_stt_sell=z, delivery_stt_each_side=z, exchange_rate=z, sebi_rate=z, gst_rate=z,
                    intraday_stamp_buy=z, delivery_stamp_buy=z, dp_charge_per_sell=z)
    return s


def charges(side: str, qty, price, product: str, cfg: ChargesConfig) -> dict:
    """Decimal charges on one order by component plus 'total'. product: 'intraday' or 'delivery'."""
    if not cfg.enabled or qty <= 0 or price <= 0:
        return {**{k: Decimal('0') for k in PARTS}, 'total': Decimal('0')}
    parts = order_charges(side, qty, Decimal(str(price)), product, schedule(cfg))
    return {k: parts[k] for k in PARTS + ('total',)}


def describe(cfg: ChargesConfig) -> str:
    if not cfg.enabled:
        return 'Charges off (frictionless test: no brokerage or taxes)'
    b = {'discount': 'brokerage ₹20 or 0.03% per intraday order (lower), ₹0 delivery',
         'flat': f'brokerage ₹{cfg.brokerage_value:g} per order', 'percent': f'brokerage {cfg.brokerage_value:g}% per order',
         'zero': 'no brokerage'}[cfg.brokerage]
    return b + ('; STT, NSE transaction, SEBI, GST, stamp duty and DP charges' if cfg.statutory else '; taxes and exchange fees off')
