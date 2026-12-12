from collections import OrderedDict
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from fastapi import Response

from app import research


class ResearchTests(unittest.TestCase):
    def test_news_rejects_bad_links_missing_dates_and_duplicates(self):
        now = datetime(2026, 6, 14, 14, tzinfo=timezone.utc)
        valid = {
            "title": "Exchange notice",
            "pubDate": "2026-06-14T13:00:00Z",
            "canonicalUrl": {"url": "https://example.test/notice"},
            "provider": {"displayName": "Exchange"},
        }
        rows = [
            {"content": valid},
            {"content": valid},
            {"content": {**valid, "pubDate": "2026-06-15T13:00:00Z"}},
            {"content": {**valid, "pubDate": None}},
            {"content": {**valid, "canonicalUrl": {"url": "javascript:alert(1)"}}},
        ]
        self.assertEqual(research._news_items(rows, now), [{
            "title": "Exchange notice",
            "published_at": "2026-06-14T13:00:00+00:00",
            "publisher": "Exchange",
            "url": "https://example.test/notice",
        }])

    def test_quote_has_no_invented_timestamp_or_crossed_spread(self):
        quote = research._market_quote("Test", "USD", "10.10", "10.20")
        self.assertAlmostEqual(quote["spread"], .10)
        self.assertAlmostEqual(quote["spread_pct"], .10 / 10.15 * 100)
        self.assertIsNone(quote["as_of"])
        crossed = research._market_quote("Test", "USD", "10.20", "10.10")
        self.assertEqual(crossed["status"], "unavailable")
        self.assertIsNone(crossed["spread"])

    def test_search_requires_the_exact_yahoo_feed_symbol(self):
        now = datetime(2026, 6, 14, 14, tzinfo=timezone.utc)
        article = {
            "title": "Bitcoin market update",
            "providerPublishTime": int(now.timestamp()),
            "link": "https://example.test/bitcoin",
        }
        with patch.object(research.yf, "Search") as search, patch.object(research, "_now", return_value=now):
            search.return_value.news = [
                {**article, "relatedTickers": ["BTC"]},
                {**article, "relatedTickers": ["BTC-USD"]},
            ]
            news = research._symbol_news("BTC-USD", "BTCUSDT")["news"]
        self.assertEqual(news["status"], "ok")
        self.assertEqual(len(news["items"]), 1)
        self.assertEqual(news["feed_symbol"], "BTC-USD")
        self.assertIn("BTCUSDT", news["note"])

    def test_calendar_preserves_the_reported_earnings_window(self):
        now = datetime(2026, 6, 14, 14, tzinfo=timezone.utc)
        with patch.object(research, "_now", return_value=now):
            events = research._stock_events({
                "earningsTimestampStart": "2026-07-20",
                "earningsTimestampEnd": "2026-07-22",
                "exDividendDate": "2026-06-01",
            })["items"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["date"], "2026-07-20")
        self.assertEqual(events[0]["end_date"], "2026-07-22")
        self.assertTrue(events[0]["estimated"])

    def test_crypto_returns_exchange_details_when_quote_fails(self):
        def payload(endpoint, symbol):
            if endpoint == "ticker/bookTicker":
                raise RuntimeError("Quote provider unavailable")
            return {"symbols": [{
                "symbol": symbol, "status": "TRADING", "baseAsset": "TEST",
                "quoteAsset": "USDT", "isSpotTradingAllowed": True,
                "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.01"}],
            }]}

        with patch.object(research, "_cache", OrderedDict()), patch.object(research, "_binance", side_effect=payload):
            with self.assertLogs(research.logger, level="WARNING"):
                result = research.get_research(Response(), "crypto", "TEST/USDT")
        self.assertEqual(result["symbol"], "TESTUSDT")
        self.assertEqual(result["profile"]["tick_size"], .01)
        self.assertEqual(result["quote"]["status"], "unavailable")
        self.assertEqual(result["news"]["status"], "not_supported")
