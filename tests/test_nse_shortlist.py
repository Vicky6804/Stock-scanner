"""The momentum-shortlist backtest: same list as the scanner, no look-ahead, honest fills, one shared account, cached downloads."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi import HTTPException

from app import nse_algo as A, nse_presets, nse_shortlist as N, scanner as sc
from app.nse_presets import PRESETS, TEAM

IST = N.IST


def weekdays(start, count):
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5: out.append(d)
        d += timedelta(days=1)
    return out


def market(seed=1, stocks=14, sessions=21, first_test=18, tf=5):
    """A made-up market: random walks with drifts, one stock listed late, one that skips a day, and minutes without trades."""
    rng = np.random.default_rng(seed); days = weekdays(date(2026, 10, 1), sessions); names = [f'S{i:02d}' for i in range(stocks)]
    price = rng.uniform(80, 3000, stocks); raw, daily = {}, {s: [] for s in names}
    for d, day in enumerate(days):
        M = np.full((stocks, 375, 5), np.nan)
        for i in range(stocks):
            if i == 0 and d < 6 or i == 1 and d == 10: continue
            step = rng.normal(rng.normal(0, 0.00005), 0.0009, 375); c = price[i] * np.exp(np.cumsum(step)); o = np.r_[price[i], c[:-1]]
            h, l = np.maximum(o, c) * (1 + rng.uniform(0, .0006, 375)), np.minimum(o, c) * (1 - rng.uniform(0, .0006, 375))
            v = np.round(rng.lognormal(0, .8, 375) * 4e6 / price[i] * rng.uniform(.5, 2.5)); M[i] = np.c_[o, h, l, c, v]
            if i == 2: M[i, rng.choice(np.arange(5, 375), 40, replace=False)] = np.nan
            seen = np.isfinite(M[i, :, 3]); price[i] = M[i, seen, 3][-1]
            daily[names[i]].append((N._num(day), [M[i, 0, 0], np.nanmax(M[i, :, 1]), np.nanmin(M[i, :, 2]), price[i], np.nansum(M[i, :, 4])]))
        raw[day] = M
    daily = {s: (np.array([x[0] for x in rows], np.int64), np.array([x[1] for x in rows])) for s, rows in daily.items()}
    make = lambda table=None, upto=None: N.build(names, days, days[first_test:], tf, lambda d: (table or raw)[d].copy(), daily, upto)
    return SimpleNamespace(make=make, raw=raw, days=days, names=names)


CFG = sc.NseMomentumConfig(limit=5, intraday_candidates=9, max_day_change_pct=2.5, min_day_change_pct=-1.0)


class ReplayTests(unittest.TestCase):
    def test_same_list_as_the_live_scanner(self):
        """The fast replay and the scanner's own functions must give the same stocks in the same order, or the backtest is of another list."""
        rows = 0
        for seed in (1, 2, 3):
            F = N.replay(market(seed).make(), CFG); o, h, l, c, v = F.five
            for d in F.test:
                for b in (2, 5, 11, 26, 40, 74):
                    now = datetime.combine(F.days[d], datetime.min.time(), IST) + timedelta(minutes=555 + 5 * b + 5); pool = []
                    for i, s in enumerate(F.symbols):
                        change = round((c[i, d, b] / F.prev[i, d] - 1) * 100, 2)
                        if CFG.min_price <= c[i, d, b] <= CFG.max_price and F.adtv[i, d] >= CFG.min_avg_value_cr and CFG.min_day_change_pct <= change <= CFG.max_day_change_pct:
                            pool.append(dict(symbol=s, i=i, price=c[i, d, b], change_pct=change, vwap=F.vwap[i, d, b], turnover_cr=F.value[i, d, b], day_high=0, day_low=0, session_date=F.days[d]))
                    pool = sorted(pool, key=lambda q: -q['turnover_cr'] / F.adtv[q['i'], d])[:CFG.intraday_candidates]; found = []
                    for q in pool:
                        bars = [sc.Bar(datetime.combine(F.days[e], datetime.min.time(), IST) + timedelta(minutes=555 + 5 * k), *(float(a[q['i'], e, k]) for a in F.five))
                                for e in range(d + 1) if F.have[q['i'], e] for k in range(75 if e < d else b + 1)]
                        row, _ = sc.evaluate_nse_candidate(q, F.adtv[q['i'], d], bars, now, CFG)
                        if row: found.append(row)
                    want = [r['symbol'] for r in sc.rank_nse(found, CFG)][:CFG.limit]; rank = F.rank[:, d, b]
                    self.assertEqual([F.symbols[i] for i in np.argsort(rank, kind='stable') if rank[i] < N.OFF], want, (seed, d, b)); rows += len(want)
        self.assertGreater(rows, 60)

    def test_later_prices_never_change_an_earlier_list_or_signal(self):
        m = market(4); F = N.replay(m.make(), CFG); day, cut = m.days[-1], 30; future = {d: M.copy() for d, M in m.raw.items()}
        future[day][:, cut * 5:, :4] *= 1.03; future[day][:, cut * 5:, 4] *= 7; G = N.replay(m.make(future), CFG); d = F.test[-1]
        np.testing.assert_array_equal(F.rank[:, d, :cut], G.rank[:, d, :cut]); self.assertFalse(np.array_equal(F.rank[:, d], G.rank[:, d]))
        algo = simple_algo(strategy=dict(template='ma_cross', ma_type='ema', fast=3, slow=8, exit_on_opposite=False)); early = lambda X: [(x.i, x.d, x.at, x.side) for x in N.find_signals(X, algo) if x.d < d or x.at <= cut * 5]
        self.assertEqual(early(F), early(G)); self.assertTrue(early(F))

    def test_running_session_stops_at_the_last_finished_minute(self):
        m = market(5); day = m.days[-1]; F = N.replay(m.make(upto={day: 122}), CFG); full = N.replay(m.make(), CFG); d = F.test[-1]
        np.testing.assert_array_equal(F.rank[:, d, :24], full.rank[:, d, :24]); self.assertTrue((F.rank[:, d, 24:] == N.OFF).all())


def simple_algo(**kw):
    base = dict(name='shortlist test', timeframe='5m', direction='long', symbol_source='shortlist', qty_mode='risk', risk_pct=1, capital=100000, leverage=5, max_open=2, time_filter=False, squareoff='15:10',
                strategy=dict(template='custom', long_entry=[dict(left=dict(kind='price'), op='>', right=dict(kind='number', value=0))], exit_on_opposite=False),
                stop_loss=dict(enabled=True, unit='points', value=2), take_profit=dict(enabled=True, unit='r', value=2), trailing_stop=dict(enabled=False),
                entry_slippage=dict(enabled=False), exit_slippage=dict(enabled=False), charges=dict(enabled=False))
    return A.Algo(**{**base, **kw})


class SignalTests(unittest.TestCase):
    def test_only_listed_stocks_one_signal_each_inside_the_window(self):
        for tf, frame in ((5, '5m'), (3, '3m'), (15, '15m')):
            F = N.replay(market(6, tf=tf).make(), CFG); got = N.find_signals(F, simple_algo(timeframe=frame, time_filter=True, time_from='10:00', time_to='11:00')); self.assertTrue(got)
            self.assertEqual(len({(x.i, x.d) for x in got}), len(got))
            for x in got:
                close = x.at - N.DELAY; self.assertTrue(45 <= close <= 105 and close % tf == 0); self.assertLess(F.rank[x.i, x.d, close // 5 - 1], N.OFF)

    def test_recently_listed_window(self):
        F = N.replay(market(6).make(), CFG); d = F.test[0]; F.rank[:] = N.OFF; F.rank[3, d, 20] = 0                       # listed once, at 11:00 (minute 105)
        first = lambda **kw: [x.at for x in N.find_signals(F, simple_algo(time_filter=True, time_to='15:00', **kw))]
        self.assertEqual(first(time_from='11:00'), [106]); self.assertEqual(first(time_from='11:05'), []); self.assertEqual(first(time_from='11:55', list_within=60), [161]); self.assertEqual(first(time_from='12:00', list_within=60), [])

    def test_exit_rules_are_followed_after_entry(self):
        F = N.replay(market(7).make(), CFG); rule = [dict(left=dict(kind='rsi', period=14), op='<', right=dict(kind='number', value=101))]
        algo = simple_algo(stop_loss=dict(enabled=True, unit='percent', value=50)); algo.strategy.long_exit = [A.Condition(**rule[0])]; got = N.find_signals(F, algo); trades, _ = N.trade(F, algo, got)
        self.assertTrue(trades); self.assertEqual({t['reason'] for t in trades}, {'exit rule'}); self.assertEqual({(t['exit_time'] - t['entry_time']) // 60000 for t in trades}, {5})


class FollowTests(unittest.TestCase):
    def run_one(self, minutes, side='long', upto=375, entry=100.0, **kw):
        rows = [[100.0, 100.0, 100.0, 100.0, 1.0] for _ in range(375)]
        for m, bar in minutes.items(): rows[m] = [*bar, 1.0]
        algo = simple_algo(direction='both', **kw); lot = dict(atr=1.5); lot['risk'] = A._dist(algo.stop_loss, entry, lot); sig = SimpleNamespace(side=side, at=50, leave={})
        return N.follow(algo, rows, sig, entry, lot, upto, A.signal_texts(algo.strategy))[:3]

    def test_stop_target_order_gaps_and_square_off(self):
        self.assertEqual(self.run_one({60: (100, 100.5, 97.9, 98)}), (60, 98.0, 'stop loss'))
        self.assertEqual(self.run_one({60: (97, 97, 96, 96.5)}), (60, 97.0, 'stop loss'))                                # opened below the stop
        self.assertEqual(self.run_one({60: (100, 104.5, 100, 104)}), (60, 104.0, 'take profit'))
        self.assertEqual(self.run_one({60: (100, 104.0, 100, 104)})[2], 'square-off')                                     # only touched, not traded through
        self.assertEqual(self.run_one({60: (100, 105, 97, 100)})[2], 'stop loss')                                         # both in one minute: the stop comes first
        self.assertEqual(self.run_one({}), (355, 100.0, 'square-off')); self.assertEqual(self.run_one({}, squareoff='15:30')[0], 374); self.assertEqual(self.run_one({}, upto=200)[:1] + self.run_one({}, upto=200)[2:], (200, 'still open'))

    def test_shorts_mirror_longs_and_slippage_always_costs(self):
        self.assertEqual(self.run_one({60: (100, 102.1, 100, 102)}, 'short'), (60, 102.0, 'stop loss')); self.assertEqual(self.run_one({60: (100, 100, 95.5, 96)}, 'short'), (60, 96.0, 'take profit'))
        slip = dict(exit_slippage=dict(enabled=True, unit='points', value=0.1)); self.assertEqual(self.run_one({60: (100, 100, 97, 98)}, **slip)[1], 97.9); self.assertEqual(self.run_one({60: (100, 103, 100, 102)}, 'short', **slip)[1], 102.1)

    def test_atr_stop_and_trailing_stop(self):
        self.assertEqual(self.run_one({60: (100, 100, 95.4, 96)}, stop_loss=dict(enabled=True, unit='atr', value=3)), (60, 95.5, 'stop loss'))
        got = self.run_one({60: (100, 103, 100, 103), 61: (103, 103, 101.4, 102)}, trailing_stop=dict(enabled=True, unit='atr', value=1)); self.assertEqual(got, (61, 101.5, 'trailing stop'))
        rows = {60: (100, 103, 100, 103), 61: (103, 103, 101.4, 102)}; armed = lambda v: self.run_one(dict(rows), trailing_stop=dict(enabled=True, unit='atr', value=1), trail_arm=dict(enabled=True, unit='percent', value=v))
        self.assertEqual(armed(2.9), got); self.assertNotEqual(armed(3.5)[2], 'trailing stop')                                      # the best profit was 3%


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.M = np.full((6, 375, 5), 100.0); self.M[..., 4] = 1000
        self.F = SimpleNamespace(symbols=[f'S{i}' for i in range(6)], days=[date(2026, 12, 1), date(2026, 12, 2)], test=[0, 1], tf=5, J=75, upto=[375, 375], minutes=lambda d: self.M, rank=np.zeros((6, 2, 75), np.int16))

    def sig(self, i, at, d=0, rvol=2.0): return SimpleNamespace(i=i, d=d, at=at, side='long', atr=1.0, rvol=rvol, rank=0, leave={}, since=5, close=100.0, signal=0)

    def test_slots_trade_limit_and_new_day(self):
        algo = simple_algo(max_open=2, max_trades_day=3); self.M[0, 60, 2] = 97.0                                          # S0 is stopped out at minute 60
        trades, skipped = N.trade(self.F, algo, [self.sig(0, 50), self.sig(1, 50), self.sig(2, 55), self.sig(3, 61), self.sig(4, 70), self.sig(5, 50, d=1)])
        self.assertEqual([t['symbol'] for t in trades], ['S0', 'S1', 'S3', 'S5']); self.assertEqual(skipped[0], {N.SKIPS['open']: 1, N.SKIPS['trades']: 1}); self.assertEqual(skipped[1], {})

    def test_risk_size_is_capped_by_buying_power(self):
        trades, _ = N.trade(self.F, simple_algo(max_open=5), [self.sig(0, 50)]); self.assertEqual(trades[0]['qty'], 500)            # 1,000 risk / 2 stop distance
        trades, _ = N.trade(self.F, simple_algo(max_open=5, stop_loss=dict(enabled=True, unit='points', value=0.5)), [self.sig(0, 50)]); self.assertEqual(trades[0]['qty'], 1000)   # 5,00,000 / 5 slots / 100
        self.M[0, 60:, 2] = 97.0; trades, _ = N.trade(self.F, simple_algo(), [self.sig(0, 50)]); self.assertEqual(trades[0]['net'], -1000.0)

    def test_daily_loss_limit_stops_new_trades_only_after_losses_are_closed(self):
        self.M[:2, 60, 2] = 97.0; algo = simple_algo(max_open=3, max_loss_day=2000); trades, skipped = N.trade(self.F, algo, [self.sig(0, 50), self.sig(1, 50), self.sig(2, 60), self.sig(3, 61), self.sig(4, 50, d=1)])
        self.assertEqual([t['symbol'] for t in trades], ['S0', 'S1', 'S4']); self.assertEqual(skipped[0], {N.SKIPS['loss']: 2})
        algo = simple_algo(max_open=3, max_loss_day=2, max_loss_unit='percent'); self.assertEqual(N.trade(self.F, algo, [self.sig(0, 50), self.sig(1, 50), self.sig(2, 60), self.sig(3, 61), self.sig(4, 50, d=1)]), (trades, skipped))      # 2% of the 1,00,000 account

    def test_report_counts_every_day_and_is_plain_json(self):
        algo = simple_algo(); self.M[0, 60, 1] = 105.0; signals = [self.sig(0, 50)]; trades, skipped = N.trade(self.F, algo, signals); r = N.summarise(self.F, algo, signals, trades, skipped); json.dumps(r, allow_nan=False)
        self.assertEqual(r['daily'], dict(days=2, avg=1.0, low=-1.0, high=3.0, green=1, red=0, target=1, best=2.0, worst=0.0)); self.assertEqual(r['overall']['total_pnl'], 2000.0); self.assertEqual(r['overall']['trading_days'], 2)
        self.assertEqual([(d['date'], d['trades'], d['pct'], len(d['names'])) for d in r['days']], [('2026-12-01', 1, 2.0, 6), ('2026-12-02', 0, 0.0, 6)]); self.assertNotIn('d', r['trades'][0])


def saved(rows):
    """Algos as they sit in the data file, with ids."""
    return [json.loads(json.dumps(dict(A.Algo(**r).model_dump(), id=k))) for k, r in rows.items()]


def ready_team():
    rows = saved({p['key']: p['algo'] for p in TEAM['members']}); return A.Algo(**{**TEAM['algo'], 'strategy': dict(TEAM['algo']['strategy'], members=[r['id'] for r in rows])}), rows


class TeamTests(unittest.TestCase):
    """Several strategies feeding one account."""
    def setUp(self):
        AccountTests.setUp(self); self.team = simple_algo(name='the team', max_open=4, max_trades_day=3, strategy=dict(template='team', members=['a', 'b']))
        self.a, self.b = simple_algo(name='wide stop', stop_loss=dict(enabled=True, unit='points', value=5)), simple_algo(name='tight stop', direction='both', stop_loss=dict(enabled=True, unit='points', value=1))

    def sig(self, algo, i, at, side='long', **kw): return SimpleNamespace(**{**vars(AccountTests.sig(self, i, at, **kw)), 'algo': algo, 'side': side})

    def test_each_keeps_its_own_exits_and_the_team_sets_the_size(self):
        self.M[:, 60, 2] = 98.5; trades, _ = N.trade(self.F, self.team, [self.sig(self.a, 0, 50), self.sig(self.b, 1, 50), self.sig(self.b, 2, 50, 'short')])
        self.assertEqual([(t['strategy'], t['side'], t['reason'], t['exit']) for t in trades], [('wide stop', 'long', 'square-off', 100.0), ('tight stop', 'long', 'stop loss', 99.0), ('tight stop', 'short', 'square-off', 100.0)])
        self.assertEqual([t['qty'] for t in trades], [200, 1000, 1000])                              # 1% of the team's capital / own stop distance

    def test_a_stock_is_traded_once_a_day_whoever_asks(self):
        trades, skipped = N.trade(self.F, self.team, N._in_order([self.sig(self.b, 0, 50), self.sig(self.a, 0, 50), self.sig(self.a, 0, 70), self.sig(self.a, 1, 80), self.sig(self.b, 2, 90), self.sig(self.b, 3, 95), self.sig(self.a, 0, 50, d=1)]))
        self.assertEqual([(t['symbol'], t['strategy'], t['d']) for t in trades], [('S0', 'tight stop', 0), ('S1', 'wide stop', 0), ('S2', 'tight stop', 0), ('S0', 'wide stop', 1)])      # a tie goes to the one listed first
        self.assertEqual(skipped[0], {N.SKIPS['stock']: 2, N.SKIPS['trades']: 1})

    def test_whole_run_adds_up(self):
        m = market(8, stocks=30); team, rows = ready_team(); easy = saved({'up': simple_algo(name='always in', stop_loss=dict(enabled=True, unit='percent', value=1)).model_dump(), 'never': simple_algo(name='never', strategy=dict(template='custom', long_entry=[dict(left=dict(kind='price'), op='<', right=dict(kind='number', value=0))])).model_dump()})
        both = simple_algo(name='pair', max_open=3, max_trades_day=4, strategy=dict(template='team', members=['up', 'never'])); alone = A.Algo(**dict(easy[0], max_open=3, max_trades_day=4))
        with patch.object(N, 'prepare', lambda *a: (m.make(), ['note'])), patch.object(N, 'nse_momentum_config', lambda: CFG), patch.object(A, 'db', lambda: dict(algos=rows + easy)):
            run = lambda algo: A.backtest(A.BacktestRun(algo=algo, start=m.days[-3], end=m.days[-1], save=False)); r, pair, one = run(team), run(both), run(alone)
        json.dumps(r, allow_nan=False); self.assertEqual([x['name'] for x in r['strategies']], [p['algo']['name'] for p in TEAM['members']]); self.assertEqual([x['id'] for x in r['team']], team.strategy.members); self.assertEqual(r['tested']['key'], 'team-of-six')
        self.assertTrue(one['trades']); self.assertNotIn('strategies', one); bare = lambda q: [{k: v for k, v in t.items() if k != 'strategy'} for t in q['trades']]; self.assertEqual(bare(pair), bare(one))               # a silent partner changes nothing
        self.assertAlmostEqual(sum(x['net'] for x in pair['strategies']), pair['overall']['total_pnl'], places=1); self.assertEqual([x['trades'] for x in pair['strategies']], [len(one['trades']), 0])
        days = [(t['symbol'], t['entry_time'] // 86400000) for t in pair['trades']]; self.assertEqual(len(set(days)), len(days))

    def test_clear_refusals(self):
        ok = simple_algo().model_dump(); algos = saved(dict(a=ok, b=ok, slow=dict(ok, timeframe='15m'), manual=dict(ok, symbol_source='manual'), nostop=dict(ok, stop_loss=dict(enabled=False), take_profit=dict(enabled=False)), team=self.team.model_dump()))
        make = lambda *ids, **kw: A.team_of(simple_algo(**{**dict(strategy=dict(template='team', members=list(ids))), **kw}), algos); self.assertEqual([m.id for m in make('b', 'a')], ['b', 'a']); self.assertEqual(A.team_of(simple_algo(), algos), [])
        for ids, kw, text in ((('a',), {}, 'at least two'), (('a', 'a'), {}, 'at least two'), (('a', 'gone'), {}, 'deleted'), (('a', 'slow'), {}, 'one timeframe'), (('a', 'manual'), {}, 'cannot be in a team'), (('a', 'team'), {}, 'cannot be in a team'), (('a', 'nostop'), {}, 'stop loss'), (('a', 'b'), dict(symbol_source='manual'), 'momentum shortlist')):
            with self.assertRaises(HTTPException) as e: make(*ids, **kw)
            self.assertEqual(e.exception.status_code, 422); self.assertIn(text, e.exception.detail)
        self.assertEqual(len(make('a', 'nostop', qty_mode='capital')), 2)                            # no stop is fine when the size does not depend on it


class BacktestTests(unittest.TestCase):
    def setUp(self):
        """A backtest reads the saved algos, which adds the ready-made ones to a new file: keep that away from the real one."""
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); p = patch.object(A, 'STORE', Path(folder.name) / 'studio.json'); p.start(); self.addCleanup(p.stop)

    def test_every_strategy_runs_end_to_end(self):
        """Through the public function with stand-in data: trades only in stocks on that day's list, and a report that can be saved."""
        m = market(8, stocks=30)
        for p in PRESETS:
            algo = A.Algo(**p['algo'])
            with patch.object(N, 'prepare', lambda *a: (m.make(), ['note'])), patch.object(N, 'nse_momentum_config', lambda: CFG):
                r = A.backtest(A.BacktestRun(algo=algo, start=m.days[-3], end=m.days[-1], save=False))
            json.dumps(r, allow_nan=False); self.assertEqual((r['mode'], r['timeframe'], len(r['days'])), ('shortlist', '5m', 3)); listed = {d['date']: {n[0] for n in d['names']} for d in r['days']}
            for t in r['trades']: self.assertIn(t['symbol'], listed[datetime.fromtimestamp(t['entry_time'] / 1000, IST).date().isoformat()])
        self.assertFalse(N.progress()['running'])

    def test_clear_refusals(self):
        run = lambda **kw: A.backtest(A.BacktestRun(algo=simple_algo(**kw.pop('algo', {})), start=kw.get('start', date(2026, 12, 1)), end=date(2026, 12, 24), save=False))
        for kw, text in ((dict(algo=dict(timeframe='1m')), '3, 5 or 15'), (dict(start=date(2026, 1, 1)), '6 months'), (dict(algo=dict(stop_loss=dict(enabled=False))), 'stop loss')):
            with self.assertRaises(HTTPException) as e: run(**kw)
            self.assertEqual(e.exception.status_code, 422); self.assertIn(text, e.exception.detail)
        N._busy.acquire()
        try:
            with self.assertRaises(HTTPException) as e: run()
            self.assertEqual(e.exception.status_code, 409)
        finally: N._busy.release()


class StoreTests(unittest.TestCase):
    """Downloads against a stand-in for the Upstox API that counts requests."""
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup); self.calls = []; self.trading = [d for d in weekdays(date(2026, 11, 2), 30) if d != date(2026, 11, 10)]
        for x in (patch.object(N, 'STORE', Path(self.dir.name)), patch.object(N, '_candles', self.api)): x.start(); self.addCleanup(x.stop)
        N._live.clear(); self.addCleanup(N._live.clear); self.keys = {'AAA': 'K|1', 'BBB': 'K|2'}; self.now = datetime(2026, 12, 9, 18, 0, tzinfo=IST)

    def api(self, path):
        self.calls.append(path); parts = path.strip('/').split('/')
        minute = lambda d, last=375: [[f'{d}T{(555 + m) // 60:02d}:{(555 + m) % 60:02d}:00+05:30', 100 + m * .01, 101, 99, 100 + m * .01, 10, 0] for m in reversed(range(last))]
        if parts[0] == 'intraday': return minute('2026-12-09', self.running if hasattr(self, 'running') else 375)
        days = [d for d in self.trading if parts[-1] <= d.isoformat() <= parts[-2]]
        return [x for d in reversed(days) for x in (minute(d) if 'minutes' in parts else [[f'{d}T00:00:00+05:30', 100, 101, 99, 100, 1e6, 0]])]

    def test_each_session_is_downloaded_once(self):
        days = [d for d in self.trading if d < date(2026, 12, 5)]; self.assertEqual(N.ensure_minutes(['AAA', 'BBB'], days, self.keys, self.now), set()); self.assertEqual(len(self.calls), 4)      # two stocks x two months
        self.calls.clear(); N.ensure_minutes(['AAA', 'BBB'], days, self.keys, self.now); self.assertEqual(self.calls, []); M = N.load_session(days[0], ['BBB', 'NEW']); self.assertEqual(M.shape, (2, 375, 5)); self.assertAlmostEqual(M[0, 10, 3], 100.1, places=4); self.assertTrue(np.isnan(M[1]).all())
        self.keys['NEW'] = 'K|3'; N.ensure_minutes(['AAA', 'BBB', 'NEW'], days, self.keys, self.now); self.assertEqual(len(self.calls), 2); self.assertAlmostEqual(N.load_session(days[0], ['AAA', 'NEW'])[1, 10, 3], 100.1, places=4)     # only the new stock

    def test_a_day_without_a_normal_session_is_remembered_and_skipped(self):
        odd = date(2026, 11, 10); N.ensure_minutes(['AAA', 'BBB'], [odd], self.keys, self.now); self.assertEqual(N._stored(odd), set()); self.calls.clear(); N.ensure_minutes(['AAA', 'BBB'], [odd], self.keys, self.now); self.assertEqual(self.calls, []); self.assertIsNone(N.load_session(odd, ['AAA']))

    def test_todays_session_is_not_stored_until_it_is_over(self):
        today = date(2026, 12, 9); self.running = 60; N.ensure_minutes(['AAA', 'BBB'], [today], self.keys, self.now.replace(hour=10, minute=15)); self.assertIsNone(N._stored(today)); self.assertEqual(np.isfinite(N.load_session(today, ['AAA'])[0, :, 3]).sum(), 60)
        del self.running; N.ensure_minutes(['AAA', 'BBB'], [today], self.keys, self.now); self.assertEqual(N._stored(today), {'AAA', 'BBB'}); self.assertEqual(np.isfinite(N.load_session(today, ['AAA'])[0, :, 3]).sum(), 375)

    def test_daily_candles_ask_again_only_when_a_newer_day_exists(self):
        a, b = date(2026, 11, 2), date(2026, 12, 3); got = N.daily_candles(['AAA'], a, b, self.keys); self.assertEqual(int(got['AAA'][0][-1]), 20261203); self.calls.clear(); N.daily_candles(['AAA'], a, b, self.keys); self.assertEqual(self.calls, [])
        late = self.trading.pop(self.trading.index(date(2026, 12, 4))); N.daily_candles(['AAA'], a, late, self.keys); self.trading.append(late); self.trading.sort(); self.assertEqual(int(N.daily_candles(['AAA'], a, late, self.keys)['AAA'][0][-1]), 20261204)       # not published at first

    def test_calendar_leaves_out_holidays(self):
        self.assertNotIn(date(2026, 11, 10), N.trading_days(date(2026, 11, 2), date(2026, 11, 20), self.now)); self.assertEqual(N.last_session(self.now), date(2026, 12, 9))

    def test_too_many_failures_stop_the_test(self):
        def broken(path): raise ValueError('down')
        with patch.object(N, '_candles', broken), self.assertRaises(HTTPException) as e: N.ensure_minutes([f'X{i}' for i in range(10)], self.trading[:2], {f'X{i}': 'k' for i in range(10)}, self.now)
        self.assertEqual(e.exception.status_code, 502)


class PresetTests(unittest.TestCase):
    def test_results_are_shown_only_for_the_settings_that_were_tested(self):
        self.assertEqual(len(PRESETS), 5)
        for p in PRESETS:
            row = dict(A.Algo(**p['algo']).model_dump(), id='abc', name='My copy'); self.assertEqual(nse_presets.tested(json.loads(json.dumps(row)))['key'], p['key']); self.assertIsNone(nse_presets.tested(dict(row, risk_pct=2.0))); self.assertIsNone(nse_presets.tested(dict(row, symbol_source='manual')))
            strategy = json.loads(json.dumps(row['strategy'])); strategy['long_entry'].pop(); self.assertIsNone(nse_presets.tested(dict(row, strategy=strategy)))

    def test_team_results_belong_to_the_exact_team(self):
        team, rows = ready_team(); row = json.loads(json.dumps(team.model_dump())); got = nse_presets.tested(row, rows); self.assertEqual((got['key'], len(got['rows'])), ('team-of-six', 4)); self.assertLess(got['rows'][-1]['avg'], 0); self.assertTrue(got['verdict'].startswith('Failed'))
        self.assertEqual([nse_presets.tested(r)['part_of'] for r in rows], [TEAM['algo']['name']] * 6); self.assertNotIn('rows', nse_presets.tested(rows[0]))
        self.assertIsNone(nse_presets.tested(row, rows[1:])); self.assertIsNone(nse_presets.tested(row, [dict(rows[0], list_within=30)] + rows[1:])); self.assertIsNone(nse_presets.tested(dict(row, max_open=3), rows))
        self.assertEqual(nse_presets.tested(row, [dict(r, name='renamed') for r in rows])['key'], 'team-of-six')

    def test_added_once_and_stay_deleted(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(A, 'STORE', Path(folder) / 'studio.json'):
            mine = lambda: [a for a in A.list_algos() if a['symbol_source'] == 'shortlist']; self.assertEqual(len(mine()), 12); self.assertTrue(all('tested' in a for a in mine())); self.assertEqual(len(A.list_algos()), 15)
            for a in mine(): A.delete_algo(a['id'])
            self.assertEqual(mine(), []); self.assertEqual(len(A.list_algos()), 3)

    def test_an_older_data_file_gets_only_the_team(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(A, 'STORE', Path(folder) / 'studio.json'):
            own = saved(dict(x=simple_algo(name='my own').model_dump())); A._save(dict(algos=own, screeners=[], backtests=[], seeded=True, shortlist_presets=1)); algos = A.list_algos()
            self.assertEqual(len(algos), 8); self.assertEqual(algos[-1]['id'], 'x'); self.assertEqual(algos[0]['strategy']['members'], [a['id'] for a in algos[1:7]]); self.assertEqual(algos[0]['tested']['key'], 'team-of-six')
            self.assertEqual(A.save_algo(A.Algo(**{k: v for k, v in algos[0].items() if k in A.Algo.model_fields}))['id'], algos[0]['id']); self.assertEqual([a['id'] for a in A.list_algos()], [a['id'] for a in algos])


if __name__ == '__main__':
    unittest.main()
