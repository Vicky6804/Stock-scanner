from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from app.strategy import StrategyRequest, StrategySettings, evaluate_strategy, simulate


def candles(count):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return [dict(time=(start + timedelta(minutes=i * 15)).isoformat(),
                 session_date=(start + timedelta(minutes=i * 15)).date().isoformat(),
                 open=100 + i * .1, high=102 + i * .1, low=99 + i * .1,
                 close=101 + i * .1, volume=100 + i) for i in range(count)]


class StrategyAPITests(unittest.TestCase):
    def test_request_uses_real_provider_adapter_and_serializes_finite_data(self):
        chart = dict(points=candles(80), interval="15m", timezone="UTC", symbol="BTCUSDT",
                     source="Fixture source", currency="USDT", fetched_at="2025-01-01T00:00:00Z")
        with patch("app.strategy.get_chart", return_value=chart) as provider:
            response = evaluate_strategy(StrategyRequest(market="crypto", symbol="BTC"))
        provider.assert_called_once()
        self.assertEqual(response["source"], "Fixture source")
        self.assertEqual(response["symbol"], "BTCUSDT")
        self.assertEqual(response["completed_bars"], 80)
        self.assertEqual(response["observation_status"], "historical_or_delayed")
        json.dumps(response, allow_nan=False)

    def test_daily_session_exit_cannot_pretend_to_model_intraday_exits(self):
        with self.assertRaises(HTTPException) as caught:
            evaluate_strategy(StrategyRequest(market="us_stocks", symbol="AAPL", interval="1d"))
        self.assertEqual(caught.exception.status_code, 422)

    def test_bad_dates_and_nonfinite_parameters_are_rejected(self):
        with self.assertRaises(HTTPException):
            evaluate_strategy(StrategyRequest(market="crypto", symbol="BTC", range="custom", start="invalid"))
        with self.assertRaises(ValidationError):
            StrategySettings(initial_equity=float("nan"))

    def test_indicator_and_earlier_signals_do_not_change_with_future_candles(self):
        settings = StrategySettings(trigger="breakout", min_volume_ratio=0)
        short = simulate(candles(55), settings, "crypto", "15m", "UTC")
        long = simulate(candles(80), settings, "crypto", "15m", "UTC")
        self.assertEqual(short["indicators"], long["indicators"][:55])
        self.assertEqual(short["signals"], [signal for signal in long["signals"] if signal["index"] < 55])
