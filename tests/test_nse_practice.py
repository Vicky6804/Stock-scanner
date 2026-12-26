"""Practice day: nothing after the clock may show, and orders must fill the way the rules say."""
from datetime import date, timedelta

import numpy as np
import pytest
from fastapi import HTTPException

from app import nse_paper as P, nse_practice as R, nse_shortlist as N, scanner

DAYS = [d for d in (date(2026, 11, 2) + timedelta(days=i) for i in range(60)) if d.weekday() < 5][:25]
DAY = DAYS[-1]
NAMES = [f'S{i:02d}' for i in range(30)]


def market():
    rng = np.random.default_rng(7); out, last = {}, np.linspace(100, 900, len(NAMES))
    for d in DAYS:
        drift = rng.normal(0, .0002, len(NAMES)); steps = rng.normal(drift[:, None], .0011, (len(NAMES), N.MINUTES))
        c = last[:, None] * np.exp(np.cumsum(steps, 1)); o = np.concatenate([last[:, None], c[:, :-1]], 1); wig = np.abs(rng.normal(0, .0005, c.shape))
        out[d] = np.stack([o, np.maximum(o, c) * (1 + wig), np.minimum(o, c) * (1 - wig), c, rng.integers(9000, 60000, c.shape) * (1 + 2 * (d == DAY) * (np.arange(len(NAMES)) % 3 == 0))[:, None]], 2).round(2); last = c[:, -1]
    return out


def load(monkeypatch, table):
    daily = {}
    for i, s in enumerate(NAMES):
        px = [[table[d][i, 0, 0], table[d][i, :, 1].max(), table[d][i, :, 2].min(), table[d][i, -1, 3], table[d][i, :, 4].sum()] for d in DAYS[:-1]]
        daily[s] = np.array([N._num(d) for d in DAYS[:-1]]), np.array(px)
    monkeypatch.setattr(N, 'load_session', lambda d, names: table[d][[NAMES.index(s) for s in names]].copy())
    monkeypatch.setattr(N, 'prepare', lambda a, b, tf, now: (N.build(NAMES, DAYS, [DAY], tf, lambda d: table[d].copy(), daily), []))
    monkeypatch.setattr(N, 'daily_candles', lambda names, a, b, keys: daily)
    monkeypatch.setattr(R.archive_nse, 'instrument_keys', lambda now: {})
    monkeypatch.setattr(R.Day, '_index', classmethod(lambda cls, day, key: (DAYS[-6:], np.stack([table[d][0] for d in DAYS[-6:]]), 100.0)))
    return R.Day(DAY)


@pytest.fixture
def desk(monkeypatch, tmp_path):
    table = market(); live = lambda *a, **k: pytest.fail('practice must never read a live price')
    monkeypatch.setattr(P, 'get_quote', live); monkeypatch.setattr(R, 'DB_PATH', tmp_path / 'practice.sqlite3'); monkeypatch.setattr(P, 'DB_PATH', tmp_path / 'paper.sqlite3')
    monkeypatch.setattr(R, 'days_available', lambda: DAYS[15:])
    box = load(monkeypatch, table); R._loaded.day, R._loaded.box = DAY, box
    yield table, box
    R._loaded.day = R._loaded.box = None


@pytest.mark.parametrize('m', [0, 3, 5, 17, 76, 200, 365])
def test_nothing_after_the_clock_changes_what_is_shown(monkeypatch, desk, m):
    table, box = desk
    changed = {d: x.copy() for d, x in table.items()}; changed[DAY][:, m:, :4] *= 3; changed[DAY][:, m:, 4] *= 50
    other = load(monkeypatch, changed)
    for a, b in ((box.scan(m), other.scan(m)), (box.gainers(m), other.gainers(m)), (box.lists(m), other.lists(m)), (box.prices(m), other.prices(m)), (box.desk(m), other.desk(m))): assert a == b
    for tf in ('1m', '3m', '5m', '15m', '1d'): assert box.chart('S03', tf, m) == other.chart('S03', tf, m)
    assert box.quote('S03', m) == other.quote('S03', m)


def test_the_scanner_list_is_what_the_live_function_returns(desk):
    _, box = desk; m = 133; rows = box.scan(m); assert rows
    for r in rows:
        i = NAMES.index(r['symbol']); k = m - 1
        bars = [scanner.Bar(R.at(d, 5 * b), *(float(box.F.five[f][i, s, b]) for f in range(5))) for s, d in enumerate(DAYS) for b in range(75)]
        q = dict(symbol=r['symbol'], price=round(float(box.close[i, k]), 2), change_pct=float((box.close[i, k] / box.prev[i] - 1) * 100), vwap=float(box.value[i, k] / box.volume[i, k]), turnover_cr=float(box.value[i, k] / 1e7),
                 volume=1, day_high=r['day_high'], day_low=r['day_low'], session_date=DAY)
        row, reason = scanner.evaluate_nse_candidate(q, float(box.adtv[i]), bars, R.at(DAY, m), box.cfg); assert reason is None
        assert {k: v for k, v in row.items() if k != 'spread_status'} == {k: v for k, v in r.items() if k not in ('as_of', 'spread_status')}


def test_candles_match_the_minutes(desk):
    table, box = desk
    for tf, n in (('1m', 1), ('3m', 3), ('5m', 5)):
        bars = box.chart('S05', tf, 77, True); part = table[DAY][5, :77]; assert len(bars) == -(-77 // n)
        last = part[(len(bars) - 1) * n:]; b = bars[-1]
        assert (b['o'], b['h'], b['l'], b['c'], b['v']) == pytest.approx((last[0, 0], last[:, 1].max(), last[:, 2].min(), last[-1, 3], last[:, 4].sum()), abs=.006)


# ---------------------------------------------------------------- orders on a hand-made stock
def candles(monkeypatch, desk, rows, at=75):
    """Puts S00 on 500 with exact candles from minute `at`: rows of (open, high, low, close)."""
    table, _ = desk; table[DAY][0, :, :4] = 500; table[DAY][0, :, 4] = 100000
    for j, r in enumerate(rows): table[DAY][0, at + j, :4] = r
    box = load(monkeypatch, table); R._loaded.day, R._loaded.box = DAY, box
    R.api_start(R.Start(day=DAY, time='10:30')); return box


def buy(**k):
    return R.api_place(R.PracticeOrder(**{**dict(symbol='S00', side='BUY', qty=100), **k}))


def go(n):
    s = R._row(); return R.api_step(R.Step(run=s['run'], to=s['minute'] + n))


def test_market_order_fills_at_the_next_traded_price(monkeypatch, desk):
    candles(monkeypatch, desk, [(502, 503, 501, 502)]); out = buy()
    assert out['order']['fill_price'] == 502.10                                             # 502 plus 0.02% slippage, on the tick
    p = out['state']['positions'][0]; assert p['ltp'] == 500 and p['margin'] == pytest.approx(502.10 * 100 / 5, abs=.01)


def test_stop_is_taken_before_the_target_in_the_same_minute(monkeypatch, desk):
    candles(monkeypatch, desk, [(500, 501, 499, 500), (500, 520, 490, 510)]); buy(stop_points=5, target_points=10); go(2)
    t = R.api_review()['trades'][0]; assert t['why'].startswith('Stop loss') and t['exit'] == 495.00 and t['net'] < 0      # stop 495.10, sold 0.02% lower


def test_target_needs_price_to_trade_through_it(monkeypatch, desk):
    candles(monkeypatch, desk, [(500, 501, 499, 500), (500, 510.10, 500, 505), (505, 512, 504, 511)]); buy(stop_points=20, target_points=10)
    assert not go(2)['events']; e = go(1)['events'][0]; assert e['price'] == 510.10 and e['note'].startswith('Target')


def test_a_gap_past_the_stop_fills_at_the_worse_open(monkeypatch, desk):
    candles(monkeypatch, desk, [(500, 501, 499, 500), (480, 481, 479, 480)]); buy(stop_points=5); e = go(2)['events'][0]; assert e['price'] == pytest.approx(479.90, abs=.01)


def test_short_with_stop_and_target(monkeypatch, desk):
    candles(monkeypatch, desk, [(500, 501, 499, 500), (500, 500.5, 488, 489)]); buy(side='SELL', stop_points=5, target_points=10); go(2)
    t = R.api_review()['trades'][0]; assert t['side'] == 'Short' and t['exit'] == 489.90 and t['net'] > 0


def test_limit_waits_and_its_stop_works_from_the_same_minute(monkeypatch, desk):
    candles(monkeypatch, desk, [(500, 501, 499, 500), (500, 500, 498, 499), (499, 499, 480, 485)]); out = buy(order_type='LIMIT', limit_price=498, stop_points=5)
    assert out['order']['status'] == 'OPEN' and not go(2)['events']                             # touching the limit is not enough
    e = go(1)['events']; assert [x['price'] for x in e] == [498.00, pytest.approx(492.90, abs=.01)]


def test_open_positions_are_squared_off_at_1520_and_the_day_is_saved(monkeypatch, desk):
    candles(monkeypatch, desk, []); buy(); end = R.api_step(R.Step(run=R._row()['run'], to=375))
    assert end['ended'] and end['events'][0]['time'] == '15:20'; r = R.api_days()['results'][0]; assert r['trades'] == 1 and r['net'] < 0
    paper = R.api_paper(); assert paper['funds']['net_pnl'] == pytest.approx(r['net']) and not paper['positions']
    with pytest.raises(HTTPException): buy()


def test_no_trade_or_too_few_shares_is_refused(monkeypatch, desk):
    table, _ = desk; candles(monkeypatch, desk, []); table[DAY][0, 75] = np.nan; R._loaded.box = load(monkeypatch, table)
    with pytest.raises(HTTPException, match='did not trade'): buy()
    go(1)
    with pytest.raises(HTTPException, match='Too few'): buy(qty=100001)


def test_the_clock_only_moves_forward_and_closed_days_are_explained(desk):
    R.api_start(R.Start(day=DAY, time='10:30')); run = R._row()['run']
    with pytest.raises(HTTPException): R.api_step(R.Step(run=run, to=10))
    with pytest.raises(HTTPException): R.api_step(R.Step(run=run + 1, to=90))
    with pytest.raises(HTTPException, match='closed on'): R.api_start(R.Start(day=DAYS[15] + timedelta(days=5 - DAYS[15].weekday())))


def test_the_paper_account_is_not_touched(monkeypatch, desk):
    candles(monkeypatch, desk, []); buy(); assert P.snapshot({}, P.DB_PATH)['trades'] == []


@pytest.mark.parametrize('tf', ['1m', '5m', '1d'])
def test_strategy_tester_ignores_everything_after_the_clock(monkeypatch, desk, tmp_path, tf):
    from datetime import datetime
    from app import nse_algo as A
    monkeypatch.setattr(A, 'STORE', tmp_path / 'studio.json'); R.api_start(R.Start(day=DAY, time='10:30')); m = R._row()['minute']; clock = int(R.at(DAY, m).timestamp() * 1000); asked = []
    size = {'1m': 1, '5m': 5}.get(tf); days = DAYS if size else [DAY - timedelta(days=i) for i in range(90, -1, -1)]

    def bars(shift):
        out = []
        for d in days:
            for k in range(0, N.MINUTES if size else 1, size or 1):
                t = int(R.at(d, k).timestamp() * 1000); end = t + (size or N.MINUTES) * 60000 - 1; c = 100 + 5 * np.sin(len(out) / 7) + (shift if end >= clock else 0)
                out.append(dict(t=t, end=end, o=c, h=c + .5, l=c - .5, c=c, v=1000))
        return out
    algo = A.Algo(name='check', timeframe=tf, symbols=['S01'], intraday=bool(size), strategy=A.StrategyConfig(template='ma_cross', fast=3, slow=8))
    def run(shift):
        monkeypatch.setattr(A, 'backtest_candles', lambda s, i, a, b: (asked.append(b), (bars(shift), 'x'))[1]); r = R.api_backtest(R.PracticeRun(whole_day=False, algo=algo, start=days[-6] if size else days[20], end=DAY + timedelta(days=9), save=False))
        return r['trades'], r['overall'], r['period'], r['notes']
    one = run(0); assert one[0] and one == run(50) and max(asked) <= clock and one[2][1] == DAY.isoformat() and 'Practice day' in one[3][0]
    assert all(t['exit_time'] <= clock for t in one[0])
    monkeypatch.setattr(A, 'backtest_candles', lambda s, i, a, b: (asked.append(b), (bars(0), 'x'))[1]); full = R.api_backtest(R.PracticeRun(algo=algo, start=DAY, end=DAY + timedelta(days=9), save=False))
    assert full['notes'] == [] and full['period'][1] == DAY.isoformat() and max(asked) == int(R.at(DAY, N.MINUTES).timestamp() * 1000)       # all of the day, never the next one
    if size: assert max(t['exit_time'] for t in full['trades']) > clock
    with pytest.raises(HTTPException, match='practice day is'): R.api_backtest(R.PracticeRun(whole_day=False, algo=algo, start=DAY + timedelta(days=1), end=DAY + timedelta(days=1), save=False))
    live = algo.model_copy(update=dict(symbol_source='screener', screener_id='dash-gainers'))
    with pytest.raises(HTTPException, match="today's prices"): R.api_backtest(R.PracticeRun(whole_day=False, algo=live, start=DAY, end=DAY, save=False))


def test_shortlist_test_on_a_practice_day_stops_at_the_clock(monkeypatch, tmp_path):
    from datetime import datetime
    from app import nse_algo as A
    table = market(); cut = R.at(DAY, 120); daily = {}
    for i, s in enumerate(NAMES):
        daily[s] = np.array([N._num(d) for d in DAYS[:-1]]), np.array([[table[d][i, 0, 0], table[d][i, :, 1].max(), table[d][i, :, 2].min(), table[d][i, -1, 3], table[d][i, :, 4].sum()] for d in DAYS[:-1]])
    monkeypatch.setattr(N, 'trading_days', lambda a, b, now: [d for d in DAYS if a <= d <= b]); monkeypatch.setattr(N, 'membership', lambda days, now: {d: (set(NAMES), d) for d in days})
    monkeypatch.setattr(N.archive_nse, 'instrument_keys', lambda now: {s: s for s in NAMES}); monkeypatch.setattr(N, 'ensure_minutes', lambda *a: set()); monkeypatch.setattr(N, '_stored', lambda d: set(NAMES))
    monkeypatch.setattr(N, 'daily_candles', lambda *a: daily); monkeypatch.setattr(N, 'load_session', lambda d, names: table[d][[NAMES.index(s) for s in names]].copy())
    algo = A.Algo(name='check', timeframe='5m', symbol_source='shortlist', strategy=A.StrategyConfig(template='ma_cross', fast=3, slow=8)); now = datetime(2026, 12, 26, 12, tzinfo=N.IST)
    run = lambda: {k: v for k, v in N.backtest(algo, DAY, DAY, now=now, cut=cut).items() if k in ('trades', 'overall', 'days', 'notes')}
    one = run(); table[DAY][:, 120:, :4] *= 1.2; table[DAY][:, 120:, 4] *= 9; assert one == run() and '11:15' in one['notes'][0] and one['days'][0]['live']
    assert all(t['exit_time'] <= cut.timestamp() * 1000 for t in one['trades'])
    with pytest.raises(HTTPException, match='09:20'): N.backtest(algo, DAY, DAY, now=now, cut=R.at(DAY, 2))
