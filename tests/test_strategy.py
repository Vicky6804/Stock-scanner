from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from app.strategy import StrategySettings, closed_bars, position_plan, simulate


def bar(index, op=100, high=102, low=99, close=101):
    return dict(time=f"2025-01-02T10:{index * 5:02d}:00+00:00", session_date="2025-01-02",
                open=op, high=high, low=low, close=close, volume=100)


def values(count):
    return [dict(time=str(i), atr=2, ema_fast=101, ema_slow=100, macd_histogram=1 if i else -1,
                 macd=1, macd_signal=0, rsi=60, vwap=100, volume_ratio=1) for i in range(count)]


class StrategyTests(unittest.TestCase):
    def settings(self, **kwargs):
        defaults = dict(trend_filter=False, min_volume_ratio=0, fee_bps=0, slippage_bps=0,
                        session_exit=False, stop_atr=1, target_r=2, min_net_rr=1.5)
        return StrategySettings(**(defaults | kwargs))

    def test_cost_adjusted_risk_and_cap(self):
        settings = self.settings(fee_bps=10, slippage_bps=10, max_exposure_pct=20, risk_pct=1, min_net_rr=1.2)
        plan = position_plan(100, 2, "long", 10000, settings, "us_stocks")
        self.assertTrue(plan["eligible"])
        self.assertLessEqual(plan["modeled_risk"], 100)
        self.assertLessEqual(plan["notional"] * 1.001, 2000)
        self.assertEqual(plan["quantity"], int(plan["quantity"]))
        self.assertLess(plan["net_rr"], 2)

    def test_minimum_rr_rejects_net_unprofitable_plan(self):
        plan = position_plan(100, .1, "long", 10000,
                             self.settings(fee_bps=50, slippage_bps=50), "us_stocks")
        self.assertFalse(plan["eligible"])

    def test_next_open_and_stop_first(self):
        bars = [bar(0), bar(1), bar(2, 110, 120, 100, 111)]
        with patch("app.strategy.indicator_series", return_value=values(3)):
            result = simulate(bars, self.settings(), "crypto", "5m", "UTC")
        trade = result["trades"][0]
        self.assertEqual(trade["signal_time"], bars[1]["time"])
        self.assertEqual(trade["entry_time"], bars[2]["time"])
        self.assertEqual(trade["entry_fill"], 110)
        self.assertEqual(trade["exit_fill"], 108)
        self.assertEqual(trade["reason"], "Stop")

    def test_stop_gap_and_quantity_constraint(self):
        bars = [bar(0), bar(1), bar(2, 100, 101, 99, 100), bar(3, 95, 96, 94, 95)]
        with patch("app.strategy.indicator_series", return_value=values(4)):
            result = simulate(bars, self.settings(), "crypto", "5m", "UTC")
        self.assertEqual(result["trades"][0]["reason"], "Stop gap")
        self.assertEqual(result["trades"][0]["exit_fill"], 95)
        plan = position_plan(100, 2, "long", 100, self.settings(quantity_step=3), "crypto")
        self.assertFalse(plan["eligible"])

    def test_forming_bars_are_withheld(self):
        now = datetime(2025, 1, 2, 10, 12, tzinfo=timezone.utc)
        bars = [bar(0), bar(1), bar(2)]
        self.assertEqual(len(closed_bars(bars, "5m", now, "UTC")), 2)
        self.assertEqual(closed_bars(bars, "1d", now, "UTC"), [])

    def test_break_even_applies_to_following_bar(self):
        bars = [bar(0), bar(1), bar(2, 100, 104, 99, 103), bar(3, 102, 103, 99, 101)]
        with patch("app.strategy.indicator_series", return_value=values(4)):
            result = simulate(bars, self.settings(target_r=4, break_even_r=1), "crypto", "5m", "UTC")
        self.assertEqual(result["trades"][0]["exit_time"], bars[3]["time"])
        self.assertEqual(result["trades"][0]["exit_fill"], 100)

    def test_daily_trade_limit_is_enforced(self):
        bars = [bar(i, 100, 108, 98, 102) for i in range(8)]
        series = values(8)
        for i, row in enumerate(series):
            row["macd_histogram"] = 1 if i % 2 else -1
        with patch("app.strategy.indicator_series", return_value=series):
            result = simulate(bars, self.settings(max_trades_per_day=1, cooldown_bars=0),
                              "crypto", "5m", "UTC")
        self.assertEqual(len(result["trades"]), 1)
        self.assertGreater(result["blocked"].get("Daily trade limit", 0), 0)

    def test_trailing_stop_never_loosens_and_acts_next_bar(self):
        bars = [bar(0), bar(1), bar(2, 100, 104, 99, 103), bar(3, 102, 103, 100, 101)]
        with patch("app.strategy.indicator_series", return_value=values(4)):
            result = simulate(bars, self.settings(target_r=5, trailing_atr=1),
                              "crypto", "5m", "UTC")
        trade = result["trades"][0]
        self.assertEqual(trade["exit_fill"], 101)
        self.assertEqual(trade["exit_time"], bars[3]["time"])
        self.assertGreater(trade["active_stop"], trade["stop"])

    def test_marked_loss_triggers_daily_exit_and_blocks_entries(self):
        bars = [bar(0), bar(1), bar(2, 100, 101, 99, 99)]
        with patch("app.strategy.indicator_series", return_value=values(3)):
            result = simulate(bars, self.settings(daily_loss_pct=.1), "crypto", "5m", "UTC")
        self.assertEqual(result["trades"][0]["reason"], "Daily loss exit")
        self.assertIn("Daily loss limit", result["guard_state"]["reasons"])

    def test_drawdown_exit_is_latched(self):
        bars = [bar(0), bar(1), bar(2, 100, 101, 99, 99), bar(3)]
        with patch("app.strategy.indicator_series", return_value=values(4)):
            result = simulate(bars, self.settings(max_drawdown_pct=.1), "crypto", "5m", "UTC")
        self.assertTrue(result["halted"])
        self.assertEqual(result["trades"][0]["reason"], "Drawdown exit")
        self.assertIn("Drawdown/equity circuit breaker", result["guard_state"]["reasons"])


class MovingAverageTypeTests(unittest.TestCase):
    def test_sma_lines_are_plain_averages_and_ema_default_unchanged(self):
        bars = [dict(bar(0, op=100 + i, high=102 + i, low=99 + i, close=100 + i + (i % 3)),
                     time=f"2025-01-02T{10 + i * 5 // 60:02d}:{i * 5 % 60:02d}:00+00:00") for i in range(60)]
        closes = [b["close"] for b in bars]
        sma = simulate(bars, StrategySettings(trigger="ema_cross", ma_type="sma", fast=5, slow=20), "crypto", "5m", "UTC")
        last = sma["indicators"][-1]
        self.assertAlmostEqual(last["ema_fast"], sum(closes[-5:]) / 5, places=9)
        self.assertAlmostEqual(last["ema_slow"], sum(closes[-20:]) / 20, places=9)
        self.assertIsNone(sma["indicators"][18]["ema_slow"])
        ema = simulate(bars, StrategySettings(trigger="ema_cross", fast=5, slow=20), "crypto", "5m", "UTC")
        self.assertNotAlmostEqual(ema["indicators"][-1]["ema_fast"], last["ema_fast"], places=6)
        self.assertEqual(ema["indicators"][-1]["macd"], last["macd"])  # MACD stays EMA-based
