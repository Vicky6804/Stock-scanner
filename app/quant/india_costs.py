"""NSE cash-equity transaction charges (intraday MIS and delivery CNC).

Exact Decimal model of the statutory and broker charges on one executed order.
Default rates are discount-broker rates (Zerodha / Dhan): brokerage
min(0.03%, Rs 20) per intraday order and Rs 0 for delivery. Every rate is a
field of IndiaCostSchedule, so a changed circular or another broker is a new
schedule, not a code change.

Verified against a broker transaction estimator (5 x Rs 9,628 intraday buy:
brokerage 14.44, exchange 1.48, SEBI 0.05, stamp 1.44, GST 2.87, total 20.28;
sell estimate 30.88). Each component is rounded to paise, half-up. Contract
notes may round STT/stamp to whole rupees; that is a schedule option.
"""
from dataclasses import dataclass, asdict
from decimal import Decimal, ROUND_HALF_UP

PAISE = Decimal('0.01')
RUPEE = Decimal('1')
BPS = Decimal('10000')


def _d(value):
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round(value, step=PAISE):
    return value.quantize(step, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class IndiaCostSchedule:
    """Rates as fractions of turnover unless named otherwise."""
    name: str = 'nse-discount-2024-10'
    intraday_brokerage_rate: Decimal = Decimal('0.0003')
    intraday_brokerage_cap: Decimal = Decimal('20')
    delivery_brokerage_rate: Decimal = Decimal('0')
    delivery_brokerage_cap: Decimal = Decimal('0')
    intraday_stt_sell: Decimal = Decimal('0.00025')
    delivery_stt_each_side: Decimal = Decimal('0.001')
    exchange_rate: Decimal = Decimal('0.0000307')   # NSE 0.00297% + IPFT 0.0001%
    sebi_rate: Decimal = Decimal('0.000001')        # Rs 10 per crore
    gst_rate: Decimal = Decimal('0.18')             # on brokerage + exchange + SEBI
    intraday_stamp_buy: Decimal = Decimal('0.00003')
    delivery_stamp_buy: Decimal = Decimal('0.00015')
    dp_charge_per_sell: Decimal = Decimal('15.93')  # delivery sell, per scrip per day, incl. GST
    round_stt_to_rupee: bool = False
    round_stamp_to_rupee: bool = False

    def as_dict(self):
        return {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(self).items()}


DEFAULT_SCHEDULE = IndiaCostSchedule()
PRODUCTS = ('intraday', 'delivery')
SIDES = ('buy', 'sell')


def order_charges(side, quantity, price, product='intraday', schedule=DEFAULT_SCHEDULE):
    """Charges on one executed order. Returns Decimals keyed by component."""
    if side not in SIDES:
        raise ValueError(f'side must be one of {SIDES}')
    if product not in PRODUCTS:
        raise ValueError(f'product must be one of {PRODUCTS}')
    quantity, price = _d(quantity), _d(price)
    if quantity <= 0 or price <= 0:
        raise ValueError('quantity and price must be positive')
    s = schedule
    turnover = quantity * price
    intraday = product == 'intraday'
    rate, cap = ((s.intraday_brokerage_rate, s.intraday_brokerage_cap) if intraday
                 else (s.delivery_brokerage_rate, s.delivery_brokerage_cap))
    brokerage = _round(min(turnover * rate, cap) if cap > 0 else turnover * rate)
    stt_rate = (s.intraday_stt_sell if side == 'sell' else Decimal('0')) if intraday else s.delivery_stt_each_side
    stt = _round(turnover * stt_rate, RUPEE if s.round_stt_to_rupee else PAISE)
    exchange = _round(turnover * s.exchange_rate)
    sebi = _round(turnover * s.sebi_rate)
    gst = _round((brokerage + exchange + sebi) * s.gst_rate)
    stamp_rate = (s.intraday_stamp_buy if intraday else s.delivery_stamp_buy) if side == 'buy' else Decimal('0')
    stamp = _round(turnover * stamp_rate, RUPEE if s.round_stamp_to_rupee else PAISE)
    dp = s.dp_charge_per_sell if (not intraday and side == 'sell') else Decimal('0')
    parts = dict(brokerage=brokerage, stt=stt, exchange=exchange, sebi=sebi, gst=gst, stamp=stamp, dp=dp)
    parts['total'] = sum(parts.values(), Decimal('0'))
    parts['turnover'] = _round(turnover)
    return parts


def round_trip(quantity, buy_price, sell_price, product='intraday', schedule=DEFAULT_SCHEDULE, leverage=1):
    """Long round trip: charges, gross/net PnL, breakeven and cost relative to own margin."""
    buy = order_charges('buy', quantity, buy_price, product, schedule)
    sell = order_charges('sell', quantity, sell_price, product, schedule)
    quantity, leverage = _d(quantity), _d(leverage)
    if leverage < 1:
        raise ValueError('leverage must be >= 1')
    if product == 'delivery' and leverage != 1:
        raise ValueError('delivery is unleveraged')
    charges = buy['total'] + sell['total']
    gross = quantity * (_d(sell_price) - _d(buy_price))
    margin = _round(buy['turnover'] / leverage)
    return dict(buy=buy, sell=sell, charges=charges, gross_pnl=_round(gross), net_pnl=_round(gross - charges),
                margin=margin,
                charges_bps_of_turnover=_round(charges / buy['turnover'] * BPS),
                charges_pct_of_margin=_round(charges / margin * 100, Decimal('0.001')),
                breakeven_sell_price=breakeven_sell_price(quantity, buy_price, product, schedule))


def breakeven_sell_price(quantity, buy_price, product='intraday', schedule=DEFAULT_SCHEDULE):
    """Lowest sell price (to the paisa) at which net PnL >= 0, found by bisection on exact charges."""
    quantity, buy_price = _d(quantity), _d(buy_price)
    buy_cost = order_charges('buy', quantity, buy_price, product, schedule)['total']

    def net(p):
        return quantity * (p - buy_price) - buy_cost - order_charges('sell', quantity, p, product, schedule)['total']

    lo, hi = buy_price, buy_price * 2
    while net(hi) < 0:
        hi *= 2
    while hi - lo > PAISE:
        mid = _round((lo + hi) / 2)
        if mid in (lo, hi):
            break
        lo, hi = (mid, hi) if net(mid) < 0 else (lo, mid)
    return hi if net(lo) < 0 else lo
