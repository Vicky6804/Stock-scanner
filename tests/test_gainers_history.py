from datetime import date, datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import Response
import pandas as pd

from app import gainers


class HistoricalGainersTests(TestCase):
    def test_uses_common_close_and_latest_baseline_before_cutoff(self):
        session = date(2026, 12, 9)
        cutoff = session - timedelta(days=60)
        prior_session = cutoff - timedelta(days=2)
        histories = {
            'FIRST': {session: 120, prior_session: 80, cutoff - timedelta(days=4): 100},
            'SECOND': {session: 110, cutoff: 100},
            'DECLINED': {session: 90, cutoff: 100},
            'NEWIPO': {session: 90, cutoff + timedelta(days=1): 1},
            'STALE': {session - timedelta(days=1): 1000, cutoff: 100},
            'OLD_BASELINE': {session: 90, cutoff - timedelta(days=10): 1},
        }

        board = gainers._rank(histories, 'us_stocks', session, 'Test coverage', 6)

        self.assertEqual(board.session_date, session)
        self.assertEqual(board.cutoff, cutoff)
        self.assertEqual(board.compared, 3)
        self.assertEqual([row['symbol'] for row in board.rows], ['FIRST', 'SECOND'])
        self.assertEqual(board.rows[0]['baseline_date'], prior_session.isoformat())
        self.assertEqual(board.rows[0]['change_pct'], 50)
        self.assertIn('Limited coverage', board.message)

    def test_stock_download_covers_start_date_when_both_sessions_move_earlier(self):
        ticker = Mock()
        ticker.history.return_value = pd.DataFrame(columns=['Close', 'Volume'])
        day = date(2026, 12, 9)
        with patch.object(gainers.yf, 'Ticker', return_value=ticker):
            gainers._stock_history('TEST', day)

        self.assertEqual(ticker.history.call_args.kwargs['start'], (day - timedelta(days=74)).isoformat())

    def test_intraday_stock_bars_are_excluded_until_regular_close(self):
        self.assertEqual(
            gainers._latest_eligible_day('us_stocks', datetime(2026, 7, 22, 19, 59, tzinfo=timezone.utc)),
            date(2026, 7, 21),
        )
        self.assertEqual(
            gainers._latest_eligible_day('indian_stocks', datetime(2026, 7, 22, 10, tzinfo=timezone.utc)),
            date(2026, 7, 22),
        )

    def test_binance_ignores_incomplete_and_invalid_candles(self):
        session = date(2026, 12, 9)
        start = int(datetime(2026, 12, 9, tzinfo=timezone.utc).timestamp() * 1000)
        close_time = start + 86_400_000 - 1
        response = Mock()
        response.json.return_value = [
            [start, '1', '2', '1', '2', '100', close_time],
            [start, '1', '2', '1', 'nan', '100', close_time],
            [start + 86_400_000, '2', '3', '2', '2.5', '100', close_time + 86_400_000],
        ]
        with patch.object(gainers.requests, 'get', return_value=response) as get:
            histories = gainers._crypto_history('PAIRUSDT', session)

        self.assertEqual(histories, {session: 2})
        self.assertEqual(get.call_args.kwargs['params']['endTime'], close_time)

    def test_endpoint_reuses_last_good_market_and_starts_only_one_job_per_market(self):
        now = datetime.now(timezone.utc)
        entry = gainers.CacheEntry(
            board=gainers.Board([{'symbol': 'TEST'}], 'Test coverage', 12, 10, now.date(), now.date()),
            refreshed_at=now, expires_at=float('inf'), failed=True,
        )
        entries = dict(crypto=entry, indian_stocks=gainers.CacheEntry(), us_stocks=gainers.CacheEntry())
        with patch.object(gainers, '_entries', entries), patch.object(gainers, '_executor') as executor:
            result = gainers.historical_gainers(Response())
            gainers.historical_gainers(Response())

        self.assertEqual(executor.submit.call_count, 2)
        self.assertEqual(result['status']['crypto']['state'], 'stale')
        self.assertEqual(result['markets']['crypto'], [{'symbol': 'TEST'}])
        self.assertEqual(result['status']['us_stocks']['state'], 'loading')
