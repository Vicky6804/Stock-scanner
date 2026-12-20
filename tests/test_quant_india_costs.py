from dataclasses import replace
from decimal import Decimal as D

import pytest

from app.quant.india_costs import DEFAULT_SCHEDULE, breakeven_sell_price, order_charges, round_trip


def test_intraday_buy_matches_broker_estimator():
    c = order_charges('buy', 5, '9628')
    assert c['turnover'] == D('48140.00')
    assert (c['brokerage'], c['exchange'], c['sebi'], c['stt'], c['gst'], c['stamp']) == (
        D('14.44'), D('1.48'), D('0.05'), D('0'), D('2.87'), D('1.44'))
    assert c['total'] == D('20.28')


def test_intraday_sell_matches_broker_estimator():
    c = order_charges('sell', 5, '9628')
    assert c['stt'] == D('12.04') and c['stamp'] == 0
    assert c['total'] == D('30.88')


def test_rounded_stamp_matches_contract_style_display():
    c = order_charges('buy', 5, '9628', schedule=replace(DEFAULT_SCHEDULE, round_stamp_to_rupee=True))
    assert c['stamp'] == D('1') and c['total'] == D('19.84')


def test_brokerage_cap_applies_above_66667():
    assert order_charges('buy', 100, '1000')['brokerage'] == D('20.00')


def test_delivery_has_no_brokerage_and_stt_both_sides_and_dp():
    buy, sell = order_charges('buy', 5, '9628', 'delivery'), order_charges('sell', 5, '9628', 'delivery')
    assert buy['brokerage'] == 0 and buy['stt'] == D('48.14') and buy['stamp'] == D('7.22')
    assert sell['stt'] == D('48.14') and sell['dp'] == D('15.93')


def test_round_trip_leverage_and_breakeven():
    r = round_trip(5, '9628', '9628', leverage=5)
    assert r['charges'] == D('51.16') and r['net_pnl'] == D('-51.16')
    assert r['margin'] == D('9628.00')
    assert r['charges_pct_of_margin'] == D('0.531')
    be = r['breakeven_sell_price']
    assert round_trip(5, '9628', be)['net_pnl'] >= 0
    assert round_trip(5, '9628', be - D('0.01'))['net_pnl'] < 0
    assert D('9638') < be < D('9639')


def test_invalid_inputs():
    with pytest.raises(ValueError):
        order_charges('short', 1, 1)
    with pytest.raises(ValueError):
        round_trip(1, 100, 100, 'delivery', leverage=5)
    with pytest.raises(ValueError):
        order_charges('buy', 0, 100)


def test_breakeven_function_direct():
    assert breakeven_sell_price(5, '9628') == round_trip(5, '9628', '9700')['breakeven_sell_price']
