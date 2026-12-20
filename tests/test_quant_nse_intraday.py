from datetime import datetime, timedelta
from decimal import Decimal as D

import pytest

from app.quant.india_costs import order_charges
from app.quant.nse_intraday import IST, simulate_nse_intraday


def bars_from(rows, start='2026-12-14 09:15', step=5):
    t0 = datetime.strptime(start, '%Y-%m-%d %H:%M').replace(tzinfo=IST)
    out = []
    for k, (o, h, l, c) in enumerate(rows):
        t = t0 + timedelta(minutes=step * k)
        ms = int(t.timestamp() * 1000)
        out.append(dict(open_time=ms, end_time=ms + step * 60000 - 1, open=o, high=h, low=l, close=c))
    return out


BASE = dict(capital='100000', leverage='5', risk_pct='0.5', stop_pct='1', slippage_bps='0', tick='0.05', side='long')


def test_long_target_exact_net_with_charges():
    bars = bars_from([(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 102.5, 99.9, 102), (102, 102, 102, 102)])
    sig = [dict(long_entry=True), {}, {}, {}]
    r = simulate_nse_intraday(bars, sig, {**BASE, 'target_pct': '2'})
    t = r['trades'][0]
    # risk 500 / (100 x 1%) = 500 shares; buying power 100000*5/100 = 5000 -> 500
    assert t['quantity'] == 500 and t['entry_price'] == '100' and D(t['exit_price']) == D('102.00')
    expect = order_charges('buy', 500, 100)['total'] + order_charges('sell', 500, D('102.00'))['total']
    assert D(t['charges']) == expect and D(t['net_pnl']) == D('1000') - expect
    assert D(r['summary']['final_equity']) == D('100000') + D('1000') - expect


def test_stop_first_when_both_touched_and_gap_fill_at_open():
    bars = bars_from([(100, 100, 100, 100), (100, 103, 98, 100), (100, 100, 100, 100)])
    r = simulate_nse_intraday(bars, [dict(long_entry=True), {}, {}], {**BASE, 'target_pct': '2'})
    assert r['trades'][0]['exit_reason'] == 'protective stop' and D(r['trades'][0]['exit_price']) == D('99.00')
    gap = bars_from([(100, 100, 100, 100), (100, 100, 100, 100), (97, 97.5, 96, 97), (97, 97, 97, 97)])
    r = simulate_nse_intraday(gap, [dict(long_entry=True), {}, {}, {}], BASE)
    assert D(r['trades'][0]['exit_price']) == D('97')


def test_short_charges_sell_stt_on_entry():
    bars = bars_from([(100, 100, 100, 100), (100, 100.2, 99, 99), (98, 98, 98, 98), (98, 98, 98, 98)])
    sig = [dict(short_entry=True), dict(short_exit=True), {}, {}]
    r = simulate_nse_intraday(bars, sig, {**BASE, 'side': 'short'})
    t = r['trades'][0]
    expect = order_charges('sell', 500, 100)['total'] + order_charges('buy', 500, 98)['total']
    assert t['side'] == 'short' and D(t['gross_pnl']) == D('1000') and D(t['charges']) == expect


def test_squareoff_at_1520_and_no_entries_after_last_entry():
    rows = [(100, 100, 100, 100)] * 4
    bars = bars_from(rows, start='2026-12-14 15:05')  # 15:05, 15:10, 15:15, 15:20
    sig = [{}, dict(long_entry=True), {}, {}]
    r = simulate_nse_intraday(bars, sig, {**BASE, 'last_entry': '15:20'})
    assert r['trades'][0]['exit_reason'] == 'intraday square-off'
    r = simulate_nse_intraday(bars, sig, BASE)  # default last entry 15:00
    assert not r['trades'] and r['events'][-1]['reasons'] == ['After last entry time']


def test_never_carries_overnight_and_trade_limit():
    day1 = bars_from([(100, 100, 100, 100)] * 3)
    day2 = bars_from([(100, 100, 100, 100)] * 4, start='2026-12-15 09:15')
    sig = [dict(long_entry=True), {}, {}] + [dict(long_entry=True), dict(long_exit=True), dict(long_entry=True), {}]
    r = simulate_nse_intraday(day1 + day2, sig, {**BASE, 'max_trades_per_day': 1})
    assert r['trades'][0]['exit_reason'] == 'session end (data)'
    assert len({r2['entry_time'] // 86400000 for r2 in r['trades']}) == len(r['trades'])
    assert any(e.get('reasons') == ['Daily trade limit reached'] for e in r['events'])


def test_buying_power_caps_size_and_leverage_bounds():
    bars = bars_from([(1000, 1000, 1000, 1000)] * 3)
    r = simulate_nse_intraday(bars, [dict(long_entry=True), {}, {}], {**BASE, 'stop_pct': '0.1', 'leverage': '1'})
    assert r['trades'][0]['quantity'] < 100  # 100000*1/1000 = 100 less charges
    with pytest.raises(ValueError):
        simulate_nse_intraday(bars, [{}] * 3, {**BASE, 'leverage': '6'})


def test_adverse_slippage_rounds_to_tick():
    bars = bars_from([(100, 100, 100, 100), (100, 100, 100, 100), (100, 100, 100, 100)])
    r = simulate_nse_intraday(bars, [dict(long_entry=True), {}, {}], {**BASE, 'slippage_bps': '3'})
    assert D(r['trades'][0]['entry_price']) == D('100.05')  # 100.03 rounded up to tick
