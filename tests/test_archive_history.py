from copy import deepcopy
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
import pandas as pd
from app.archive_history import rank_snapshot, build_market, load_stock, snapshot_state


class HistoricalRankingTests(unittest.TestCase):
    def test_current_session_boundaries_and_weekends(self):
        now = datetime(2026, 12, 14, 16, tzinfo=timezone.utc)
        day = now.date()
        self.assertEqual(snapshot_state('us_stocks', 'closing', day, now, False), 'pending')
        self.assertEqual(snapshot_state('indian_stocks', 'closing', day, now, False), 'unavailable')
        self.assertEqual(snapshot_state('crypto', 'closing', day, now, False), 'pending')
        self.assertEqual(snapshot_state('us_stocks', 'opening', date(2026,12,13), now, False), 'closed')
        self.assertEqual(snapshot_state('crypto', 'opening', date(2026,12,13), now, True), 'available')

    def observation(self, **changes):
        return dict(symbol='TEST', close=11, previous_close=10, volume=1_000_000,
                    high=12, low=9, baseline_volumes=[500_000] * 14,
                    as_of='2026-12-14T21:00:00Z', **changes)

    def test_independent_calculations_and_no_mutation(self):
        observations = [self.observation()]
        original = deepcopy(observations)
        row = rank_snapshot('us_stocks', observations, 'closing')['pillars'][0]
        self.assertAlmostEqual(row['change_pct'], 10)
        self.assertEqual(row['rvol'], 2)
        self.assertEqual(row['turnover'], 11)
        self.assertAlmostEqual(row['high_hold_pct'], 66.6667)
        # RVOL 10 + change 15 + liquidity 7.2 + price 5 + hold 4.
        self.assertEqual(row['score'], 41.2)
        self.assertEqual(observations, original)

    def test_missing_history_never_fabricates_rvol(self):
        row = self.observation()
        row['baseline_volumes'] = [500_000] * 13
        result = rank_snapshot('us_stocks', [row], 'opening')
        self.assertIsNone(result['gainers'][0]['rvol'])
        self.assertEqual(result['pillars'], [])

    def test_opening_uses_same_time_volume(self):
        row = self.observation()
        row.update(volume=10_000, baseline_volumes=[2_000] * 14)
        self.assertEqual(rank_snapshot('us_stocks', [row], 'opening')['pillars'][0]['rvol'], 5)
        self.assertEqual(rank_snapshot('us_stocks', [row], 'closing')['pillars'], [])

    def test_invalid_numeric_values_excluded(self):
        for value in (float('nan'), float('inf'), -1):
            row = self.observation()
            row['close'] = value
            self.assertEqual(rank_snapshot('us_stocks', [row], 'closing')['gainers'], [])

    def test_zero_opening_volume_is_not_presented_as_valid_rvol(self):
        row = self.observation()
        row['volume'] = 0
        result = rank_snapshot('indian_stocks', [row], 'opening')
        self.assertEqual(result['pillars'], [])
        self.assertIsNone(result['gainers'][0]['rvol'])
        self.assertIsNone(result['gainers'][0]['total_volume'])
        self.assertIsNone(result['gainers'][0]['turnover'])

    def test_build_uses_only_prior_matching_sessions(self):
        target = date(2026, 12, 14)
        days = [target-timedelta(days=n) for n in range(15, -1, -1)]
        daily = {d: dict(close=10, high=12, low=9, volume=500_000, as_of=str(d)) for d in days}
        opening = {d: dict(close=10, high=12, low=9, volume=2_000, as_of=str(d)) for d in days}
        daily[target].update(close=11, volume=1_000_000)
        opening[target].update(close=11, volume=10_000)
        # A later outlier must not enter the target day's baseline.
        daily[target+timedelta(days=1)] = dict(daily[target], volume=999_999_999)
        result = build_market('us_stocks', ['TEST', 'FAIL'], [target], datetime.now(timezone.utc),
            loader=lambda symbol, *_: (daily, opening) if symbol == 'TEST' else (_ for _ in ()).throw(ValueError('down')))
        data = result[str(target)]
        self.assertEqual(data['phases']['opening']['pillars'][0]['rvol'], 5)
        self.assertEqual(data['phases']['closing']['pillars'][0]['rvol'], 2)
        self.assertEqual(data['phases']['closing']['compared'], 1)
        self.assertEqual(len(data['provider_failures']), 1)

    def test_missing_opening_bar_does_not_shift_baseline(self):
        target = date(2026, 12, 14)
        days = [target-timedelta(days=n) for n in range(20, -1, -1)]
        daily = {d: dict(close=10, high=12, low=9, volume=500_000, as_of=str(d)) for d in days}
        opening = {d: dict(close=11, high=12, low=9, volume=10_000, as_of=str(d)) for d in days}
        del opening[target-timedelta(days=3)]
        data = build_market('us_stocks', ['TEST'], [target], datetime.now(timezone.utc),
                            loader=lambda *_: (daily, opening))[str(target)]
        self.assertIsNone(data['phases']['opening']['gainers'][0]['rvol'])
        self.assertEqual(data['phases']['opening']['pillars'], [])

    def test_symbol_missing_previous_market_session_is_excluded(self):
        target = date(2026, 12, 14)
        def loader(symbol, *_):
            days = [target-timedelta(days=n) for n in range(15, -1, -1)]
            daily = {d: dict(close=11, high=12, low=9, volume=500_000, as_of=str(d)) for d in days}
            if symbol == 'GAP':
                del daily[target-timedelta(days=1)]
            return daily, daily
        data = build_market('us_stocks', ['OK', 'GAP'], [target], datetime.now(timezone.utc), loader=loader)[str(target)]
        self.assertEqual([r['symbol'] for r in data['phases']['closing']['metrics']], ['OK'])

    def test_stock_loader_excludes_incomplete_bars_and_requires_exact_open(self):
        daily = pd.DataFrame(dict(Close=[10., 11.], High=[12., 12.], Low=[9., 9.], Volume=[100., 200.]),
            index=pd.DatetimeIndex(['2026-12-11', '2026-12-14'], tz='America/New_York'))
        intraday = pd.DataFrame(dict(Close=[11., 11.], High=[12., 12.], Low=[9., 9.], Volume=[100., 100.]),
            index=pd.DatetimeIndex(['2026-12-11 09:35', '2026-12-14 09:30'], tz='America/New_York'))
        with patch('app.archive_history.yf.Ticker') as ticker:
            ticker.return_value.history.side_effect = [daily, intraday]
            d, o = load_stock('TEST', 'us_stocks', datetime(2026, 12, 14, 14, 34, tzinfo=timezone.utc))
            self.assertEqual(list(d), [date(2026, 12, 11)])
            self.assertEqual(o, {})  # 09:35 is not the first interval; 09:30 has not completed.
        with patch('app.archive_history.yf.Ticker') as ticker:
            ticker.return_value.history.side_effect = [daily, intraday]
            d, o = load_stock('TEST', 'us_stocks', datetime(2026, 12, 14, 14, 35, tzinfo=timezone.utc))
            self.assertEqual(list(o), [date(2026, 12, 14)])
            self.assertNotIn(date(2026, 12, 14), d)

    def test_stock_early_close_uses_provider_session_schedule(self):
        frame = pd.DataFrame(dict(Close=[11.], High=[12.], Low=[9.], Volume=[100.]),
            index=pd.DatetimeIndex(['2026-11-27'], tz='America/New_York'))
        intraday = frame.copy()
        intraday.index = pd.DatetimeIndex(['2026-11-27 09:30'], tz='America/New_York')
        schedule = pd.DataFrame({'start': [pd.Timestamp('2026-11-27 09:30', tz='America/New_York')],
                                 'end': [pd.Timestamp('2026-11-27 13:00', tz='America/New_York')]})
        with patch('app.archive_history.yf.Ticker') as ticker:
            ticker.return_value.history.side_effect = [frame, intraday]
            ticker.return_value.get_history_metadata.return_value = {'tradingPeriods': schedule}
            daily, opening = load_stock('TEST', 'us_stocks', datetime(2026, 11, 27, 18, tzinfo=timezone.utc))
            self.assertEqual(daily[date(2026, 11, 27)]['as_of'], '2026-11-27T13:00:00-05:00')
            self.assertEqual(opening[date(2026, 11, 27)]['session_minutes'], 210)

    def test_intraday_outage_does_not_discard_completed_daily_history(self):
        frame = pd.DataFrame(dict(Close=[11.], High=[12.], Low=[9.], Volume=[100.]),
            index=pd.DatetimeIndex(['2026-12-11'], tz='America/New_York'))
        with patch('app.archive_history.yf.Ticker') as ticker:
            ticker.return_value.history.side_effect = [frame, RuntimeError('intraday unavailable')]
            daily, opening, errors = load_stock('TEST', 'us_stocks', datetime(2026,12,14,18,tzinfo=timezone.utc))
            self.assertIn(date(2026,12,11), daily)
            self.assertEqual(opening, {})
            self.assertEqual(errors[0]['phase'], 'opening')
