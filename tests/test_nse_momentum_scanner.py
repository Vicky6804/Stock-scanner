"""Offline tests for the NSE intraday momentum shortlist (app/scanner.py)."""
import unittest
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from app import scanner
from app.scanner import (IST, Bar, NseMomentumConfig, apply_spread, by_session, completed_session_bars,
                         evaluate_nse_candidate, find_breakout, nse_momentum_config, nse_score,
                         opening_range_high, rank_nse, slot_median_volume, tod_rvol)

TODAY = date(2026, 12, 22)  # Tuesday


def at(day, hh, mm):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST)


def session(day, count=75, volume=100.0, price=100.0, step=0.0):
    """`count` regular 5-minute bars from 09:15; close rises by `step` per bar."""
    bars = []
    for i in range(count):
        close = price + step * (i + 1)
        open_ = close - step
        bars.append(Bar(at(day, 9, 15) + timedelta(minutes=5 * i), open_, max(open_, close) + 0.05,
                        min(open_, close) - 0.05, close, volume))
    return bars


def history(days=20, volume=100.0, price=100.0):
    bars, day = [], TODAY
    while len(bars) < days * 75:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            bars = session(day, volume=volume, price=price) + bars
    return bars


def quote(price, change=1.0, vwap=None, value_cr=50.0):
    return dict(symbol="TEST", price=price, change_pct=change, vwap=vwap if vwap is not None else price - 0.2,
                turnover_cr=value_cr, volume=1e6, day_high=price + 1, day_low=price - 2, session_date=TODAY)


class ConfigTests(unittest.TestCase):
    def test_defaults_and_env_override(self):
        self.assertEqual(nse_momentum_config({}).tod_rvol_min, 1.5)
        config = nse_momentum_config({"NSE_MOMENTUM_TOD_RVOL_MIN": "2.25", "NSE_MOMENTUM_LIMIT": "12",
                                      "NSE_MOMENTUM_INDEX": "NIFTY 200"})
        self.assertEqual((config.tod_rvol_min, config.limit, config.index), (2.25, 12, "NIFTY 200"))

    def test_invalid_values_rejected(self):
        for env in ({"NSE_MOMENTUM_LIMIT": "ten"}, {"NSE_MOMENTUM_TOD_RVOL_MIN": "-1"},
                    {"NSE_MOMENTUM_EMA_FAST": "20"}, {"NSE_MOMENTUM_TOD_RVOL_MIN": "nan"}):
            with self.assertRaises(ValueError):
                nse_momentum_config(env)


class BarTests(unittest.TestCase):
    def test_forming_and_out_of_session_bars_dropped(self):
        bars = session(TODAY, count=4) + [Bar(at(TODAY, 9, 7), 1, 1, 1, 1, 5),           # pre-open
                                          Bar(at(TODAY, 9, 36), 1, 1, 1, 1, 5),          # misaligned
                                          Bar(at(TODAY, 9, 30), 1, 2, 0.5, float("nan"), 5)]  # NaN close
        done = completed_session_bars(bars, at(TODAY, 9, 34))
        self.assertEqual([b.start.strftime("%H:%M") for b in done], ["09:15", "09:20", "09:25"])

    def test_tod_rvol_is_cumulative_volume_over_same_time_median(self):
        bars = history(20, volume=100) + session(TODAY, count=6, volume=300)
        sessions = by_session(completed_session_bars(bars, at(TODAY, 9, 45)))
        ratio, used = tod_rvol(sessions, TODAY, time(9, 45))
        self.assertEqual((ratio, used), (3.0, 20))  # 6*300 / median(6*100)

    def test_tod_rvol_uses_median_and_last_20_sessions(self):
        old = history(25, volume=100)
        sessions = by_session(old + session(TODAY, count=3, volume=200))
        days = sorted(d for d in sessions if d < TODAY)
        # Two spikes in the baseline move a mean but not the median.
        for day in days[-2:]:
            sessions[day] = [Bar(b.start, b.open, b.high, b.low, b.close, 10_000) for b in sessions[day]]
        ratio, used = tod_rvol(sessions, TODAY, time(9, 30), baseline=20)
        self.assertEqual((ratio, used), (2.0, 20))

    def test_tod_rvol_needs_enough_history_and_skips_partial_sessions(self):
        bars = history(12, volume=100)
        late = [b for b in session(TODAY - timedelta(days=40)) if b.start.time() >= time(10, 0)]
        sessions = by_session(bars + late + session(TODAY, count=3, volume=100))
        self.assertEqual(tod_rvol(sessions, TODAY, time(9, 30), minimum=10), (1.0, 12))
        self.assertEqual(tod_rvol(sessions, TODAY, time(9, 30), minimum=13), (None, 12))

    def test_slot_median_and_opening_range(self):
        sessions = by_session(history(5, volume=100) + session(TODAY, count=4))
        self.assertEqual(slot_median_volume(sessions, TODAY, time(9, 20)), 100)
        today = sessions[TODAY]
        self.assertEqual(opening_range_high(today[:2]), None)
        self.assertEqual(opening_range_high(today), max(b.high for b in today[:3]))


class BreakoutTests(unittest.TestCase):
    def setUp(self):
        self.config = NseMomentumConfig()
        self.base = history(20, volume=100)

    def day(self, last_close, last_volume):
        bars = [Bar(at(TODAY, 9, 15) + timedelta(minutes=5 * i), 100, 101, 99.5, 100.5, 100) for i in range(5)]
        bars.append(Bar(at(TODAY, 9, 40), 100.5, last_close + 0.1, 100.4, last_close, last_volume))
        return bars

    def test_orh_breakout_with_volume_confirmation(self):
        today = self.day(101.5, 200)
        sessions = by_session(self.base + today)
        found = find_breakout(today, sessions, TODAY, 101.6, self.config)
        self.assertTrue(found["confirmed"])
        self.assertIn("Opening-range high", found["kind"])
        self.assertEqual((found["level"], found["volume_ratio"], found["bar_time"]), (101, 2.0, "09:40"))

    def test_breakout_without_volume_is_unconfirmed(self):
        today = self.day(101.5, 120)
        found = find_breakout(today, by_session(self.base + today), TODAY, 101.6, self.config)
        self.assertFalse(found["confirmed"])
        self.assertEqual(found["volume_ratio"], 1.2)

    def test_failed_breakout_and_no_break(self):
        today = self.day(101.5, 300)
        sessions = by_session(self.base + today)
        self.assertIsNone(find_breakout(today, sessions, TODAY, 100.9, self.config))  # price back below level
        flat = self.day(100.8, 300)
        self.assertIsNone(find_breakout(flat, by_session(self.base + flat), TODAY, 100.8, self.config))

    def test_old_breakout_outside_recent_window_is_ignored(self):
        today = self.day(101.5, 300)
        today += [Bar(at(TODAY, 9, 45) + timedelta(minutes=5 * i), 101.4, 101.45, 101.3, 101.4, 100) for i in range(3)]
        found = find_breakout(today, by_session(self.base + today), TODAY, 101.4, self.config)
        self.assertIsNone(found)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.config = NseMomentumConfig()
        self.now = at(TODAY, 9, 46)
        rising = session(TODAY, count=6, volume=300, price=100, step=0.1)
        self.bars = history(20, volume=100) + rising
        self.price = rising[-1].close

    def test_full_qualifying_row(self):
        row, reason = evaluate_nse_candidate(quote(self.price), 300.0, self.bars, self.now, self.config)
        self.assertIsNone(reason)
        self.assertEqual(row["tod_rvol"], 3.0)
        self.assertEqual(row["rvol_as_of"], "09:45")
        self.assertEqual(row["vwap_status"], "Above VWAP")
        self.assertEqual(row["ema_status"], "EMA9 > EMA20")
        self.assertTrue(row["breakout"]["confirmed"])
        self.assertEqual(row["conditions_met"], 4)
        self.assertEqual(row["missing"], [])
        self.assertEqual(row["score"], nse_score(300.0, 3.0, True, True, row["breakout"], self.config))

    def test_hard_filters(self):
        cases = [
            (quote(self.price), 10.0, "insufficient_liquidity"),
            (quote(self.price, change=5.0), 300.0, "too_extended"),
            (quote(self.price, vwap=self.price / 1.02), 300.0, "too_extended"),
            (quote(self.price * 1.05), 300.0, "bar_quote_mismatch"),
        ]
        for q, adtv, expected in cases:
            self.assertEqual(evaluate_nse_candidate(q, adtv, self.bars, self.now, self.config), (None, expected))
        self.assertEqual(evaluate_nse_candidate(quote(self.price), 300.0, history(20), self.now, self.config),
                         (None, "no_completed_bars_today"))
        short = session(TODAY - timedelta(days=1)) + session(TODAY, count=6)
        self.assertEqual(evaluate_nse_candidate(quote(100), 300.0, short, self.now, self.config)[1],
                         "insufficient_volume_history")

    def test_minimum_conditions(self):
        falling = session(TODAY, count=6, volume=100, price=101, step=-0.1)
        bars = history(20, volume=100, price=101) + falling
        q = quote(falling[-1].close, vwap=falling[-1].close + 0.3)
        self.assertEqual(evaluate_nse_candidate(q, 300.0, bars, self.now, self.config), (None, "too_few_conditions"))

    def test_score_components(self):
        config = self.config
        self.assertEqual(nse_score(30.0, 1.0, False, False, None, config), 0)
        self.assertEqual(nse_score(300.0, 3.0, True, True, dict(confirmed=True), config), 100)
        self.assertEqual(nse_score(300.0, 3.0, True, True, dict(confirmed=False), config), 88)
        self.assertEqual(nse_score(3000.0, 9.0, False, False, None, config), 50)  # both capped

    def test_ranking_prioritizes_tod_rvol_threshold(self):
        rows = [dict(symbol="A", tod_rvol=1.2, score=90, avg_value_cr=100),
                dict(symbol="B", tod_rvol=1.6, score=40, avg_value_cr=100),
                dict(symbol="C", tod_rvol=2.0, score=60, avg_value_cr=100)]
        self.assertEqual([r["symbol"] for r in rank_nse(rows, self.config)], ["C", "B", "A"])
        lenient = NseMomentumConfig(tod_rvol_min=1.0)
        self.assertEqual([r["symbol"] for r in rank_nse(rows, lenient)], ["A", "C", "B"])

    def test_spread_only_trusted_on_fresh_live_book(self):
        now = at(TODAY, 10, 0)
        row = {}
        self.assertTrue(apply_spread(row, dict(bid=99.95, ask=100.05, updated=now), True, self.config, now))
        self.assertEqual(row["spread_pct"], 0.1)
        wide = {}
        self.assertFalse(apply_spread(wide, dict(bid=99.8, ask=100.2, updated=now), True, self.config, now))
        stale = {}
        self.assertTrue(apply_spread(stale, dict(bid=99.8, ask=100.2, updated=now - timedelta(minutes=5)), True, self.config, now))
        self.assertEqual(stale["spread_status"], "Unavailable")
        closed = {}
        self.assertTrue(apply_spread(closed, None, False, self.config, now))
        self.assertIn("session closed", closed["spread_status"])


class ScanTests(unittest.TestCase):
    def test_scan_ranks_filters_and_records_meta(self):
        now = at(TODAY, 9, 46)
        good = session(TODAY, count=6, volume=300, price=100, step=0.1)
        price = good[-1].close
        quotes = [dict(quote(price), symbol=s) for s in ("GOOD", "THIN", "WIDE")]
        quotes.append(dict(quote(price, change=6.0), symbol="HOT"))
        quotes.append(dict(quote(20.0), symbol="PENNY"))
        bars = {s: history(20, volume=100) + good for s in ("GOOD", "THIN", "WIDE", "HOT")}
        books = {"GOOD": dict(bid=price - 0.02, ask=price + 0.02, updated=now),
                 "WIDE": dict(bid=price - 0.5, ask=price + 0.5, updated=now)}
        with patch.object(scanner, "_nse_snapshot", return_value=(quotes, now, True)), \
             patch.object(scanner, "_average_daily_value", return_value={"GOOD": 500.0, "THIN": 5.0, "WIDE": 400.0, "HOT": 500.0}), \
             patch.object(scanner, "_intraday_bars", side_effect=lambda symbols, _now: {s: bars[s] for s in symbols}) as fetch, \
             patch.object(scanner, "_order_books", return_value=books):
            rows = scanner.scan_indian_stocks(config=NseMomentumConfig(), now=now)
        self.assertEqual([r["symbol"] for r in rows], ["GOOD"])
        self.assertEqual(sorted(fetch.call_args[0][0]), ["GOOD", "WIDE"])  # thin, extended and penny never fetched
        meta = scanner.nse_scan_meta()
        self.assertEqual((meta["universe"], meta["price_eligible"], meta["liquid"], meta["checked"]), (5, 4, 3, 2))
        self.assertEqual(meta["rejected"], {"spread_too_wide": 1})
        self.assertEqual(meta["session_state"], "Open")
        self.assertIn("not buy signals", meta["note"])

    def test_closed_session_uses_full_day_without_spread(self):
        day = session(TODAY, volume=200, price=100, step=0.01)
        price = day[-1].close
        with patch.object(scanner, "_nse_snapshot", return_value=([quote(price, vwap=price - 0.3)], at(TODAY, 15, 30), False)), \
             patch.object(scanner, "_average_daily_value", return_value={"TEST": 200.0}), \
             patch.object(scanner, "_intraday_bars", return_value={"TEST": history(20) + day}), \
             patch.object(scanner, "_order_books") as books:
            rows = scanner.scan_indian_stocks(now=at(TODAY, 20, 0), config=NseMomentumConfig())
        books.assert_not_called()
        self.assertEqual(rows[0]["tod_rvol"], 2.0)
        self.assertEqual(rows[0]["rvol_as_of"], "15:30")
        self.assertIn("session closed", rows[0]["spread_status"])

    def test_missing_bars_is_failure(self):
        with patch.object(scanner, "_nse_snapshot", return_value=([quote(100)], at(TODAY, 10, 0), True)), \
             patch.object(scanner, "_average_daily_value", return_value={"TEST": 200.0}), \
             patch.object(scanner, "_intraday_bars", return_value={}):
            with self.assertRaises(ValueError):
                scanner.scan_indian_stocks(now=at(TODAY, 10, 0), config=NseMomentumConfig())


if __name__ == "__main__":
    unittest.main()
