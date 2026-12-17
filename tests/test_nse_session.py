from datetime import datetime, timedelta
import unittest
from unittest.mock import MagicMock, patch

from app.nse_session import ZONE, validate_quote, session_day, nse_gainers, load_snapshot, same_time_rvol
import app.nse_session as nse

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=ZONE)


def quote():
    return dict(metaData=dict(symbol='TEST', companyName='Test Equity', series='EQ', marketType='N',
                             previousClose=100, basePrice=100, adjPrice=0, pChange=5,
                             dayLow=100, dayHigh=106),
                tradeInfo=dict(series='EQ', lastPrice=105, totalTradedVolume=2_000_000,
                               totalTradedValue=208_000_000),
                priceInfo=dict(priceBand='80-120', tickSize=.05),
                secInfo=dict(boardStatus='Main', classShare='Equity', tradingSegment='Normal Market',
                             isSuspended='Active', secStatus='Listed', listingDate='01-Jan-2000 00:00:00'),
                orderBook=dict(buyPrice1=104.9, sellPrice1=105.1, totalBuyQuantity=100, totalSellQuantity=200),
                lastUpdateTime='17-Dec-2026 11:59:00')


class ValidationTests(unittest.TestCase):
    def validate(self, raw, now=NOW, live=True):
        return validate_quote(raw, NOW.date(), now, live, NOW)

    def test_independent_calculations(self):
        row, reason = self.validate(quote())
        self.assertIsNone(reason)
        self.assertAlmostEqual(row['change_pct'], 5)
        self.assertEqual(row['turnover'], 20.8)  # 208,000,000 INR / 10,000,000
        self.assertAlmostEqual(row['spread_pct'], .2 / 105 * 100)
        self.assertEqual(row['previous_close'], 100)

    def test_all_special_series_and_metadata(self):
        for series in ['BL', 'RE', 'SM', 'ST', 'BE', 'BZ', 'BT', None]:
            with self.subTest(series=series):
                raw = quote(); raw['metaData']['series'] = series
                self.assertEqual(self.validate(raw)[1], 'ineligible_or_unverified_instrument')
        for key, value in [('boardStatus', 'SME'), ('tradingSegment', 'Trade to Trade'),
                           ('classShare', 'ETF'), ('isSuspended', 'Suspended')]:
            raw = quote(); raw['secInfo'][key] = value
            self.assertIsNone(self.validate(raw)[0])

    def test_stale_delayed_missing_future(self):
        for value, reason in [('16-Dec-2026 15:30:00', 'stale_session'),
                              ('17-Dec-2026 11:50:00', 'delayed_quote'),
                              (None, 'stale_session'), ('17-Dec-2026 12:05:00', 'future_quote')]:
            raw = quote(); raw['lastUpdateTime'] = value
            self.assertEqual(self.validate(raw)[1], reason)

    def test_corporate_action_adjusted_reference(self):
        for adjusted, base in [(50, 100), (0, 50)]:
            raw = quote()
            raw['metaData'].update(previousClose=100, basePrice=base, adjPrice=adjusted,
                                   dayLow=50, dayHigh=54, pChange=5)
            raw['tradeInfo'].update(lastPrice=52.5, totalTradedValue=104_000_000)
            raw['priceInfo']['priceBand'] = '40-60'
            row, reason = self.validate(raw)
            self.assertIsNone(reason)
            self.assertAlmostEqual(row['change_pct'], 5)
            self.assertEqual(row['previous_close'], 100)
            self.assertEqual(row['reference_price'], 50)
        raw['metaData']['pChange'] = -47.5
        self.assertEqual(self.validate(raw)[1], 'reference_change_mismatch')

    def test_ipo_not_issue_price_gain(self):
        raw = quote(); raw['secInfo']['listingDate'] = '17-Dec-2026';raw['metaData']['previousClose'] = 0
        self.assertEqual(self.validate(raw)[1], 'ipo_listing_session')

    def test_invalid_data(self):
        for section, key in [('tradeInfo', 'lastPrice'), ('metaData', 'previousClose'),
                             ('tradeInfo', 'totalTradedVolume'), ('tradeInfo', 'totalTradedValue')]:
            for value in [0, -1, None, float('nan'), float('inf')]:
                with self.subTest(key=key, value=value):
                    raw = quote();raw[section][key] = value
                    self.assertIsNone(self.validate(raw)[0])
        raw = quote();raw['tradeInfo']['totalTradedValue'] = 1
        self.assertEqual(self.validate(raw)[1], 'turnover_range_mismatch')

    def test_large_gain_not_automatically_locked_or_rejected(self):
        raw = quote(); raw['tradeInfo'].update(lastPrice=125, totalTradedValue=245_000_000)
        raw['metaData'].update(pChange=25, dayLow=120, dayHigh=126)
        raw['priceInfo']['priceBand'] = '70-130'
        row, reason = self.validate(raw)
        self.assertIsNone(reason)
        self.assertAlmostEqual(row['change_pct'], 25)
        self.assertFalse(row['upper_locked'])
        self.assertIn('Large move', row['validation'])

    def test_circuit_requires_depth(self):
        raw = quote();raw['priceInfo']['priceBand'] = '80-105'
        raw['orderBook'].update(totalSellQuantity=0, buyPrice1=105, buyQuantity1=10)
        self.assertTrue(self.validate(raw)[0]['upper_locked'])
        raw['priceInfo']['ppriceBand'] = 'No Band'
        self.assertFalse(self.validate(raw)[0]['upper_locked'])
        self.assertEqual(self.validate(raw)[0]['circuit_status'], 'No fixed circuit band')
        raw['priceInfo'].pop('ppriceBand')
        raw['orderBook']['buyPrice1'] = 104.9
        self.assertFalse(self.validate(raw)[0]['upper_locked'])
        raw['orderBook'] = {}
        self.assertFalse(self.validate(raw)[0]['upper_locked'])
        self.assertEqual(self.validate(raw)[0]['circuit_status'], 'At upper band')
        raw['priceInfo']['priceBand'] = 'No Band'
        self.assertEqual(self.validate(raw)[0]['circuit_status'], 'Band unavailable')

    def test_calendar_weekend_holiday_preopen_special_session(self):
        self.assertEqual(session_day(NOW, {NOW.date()}, {})[0], NOW.date() - timedelta(days=1))
        monday = NOW.replace(day=21, hour=8)
        self.assertEqual(session_day(monday, set(), {})[0].day, 18)
        saturday = NOW.replace(day=19)
        self.assertEqual(session_day(saturday, set(), {})[0].day, 18)
        status = {'marketState': [dict(market='Capital Market', marketStatus='Open', tradeDate='19-Dec-2026 12:00')]}
        self.assertEqual(session_day(saturday, set(), status), (saturday.date(), True))


class FilterTests(unittest.TestCase):
    def test_defaults_boundaries_missing_rvol_lock_and_sort(self):
        base, _ = validate_quote(quote(), NOW.date(), NOW, True, NOW)
        base['as_of'] = datetime.now(ZONE).isoformat()
        rows = [dict(base, symbol=symbol, **values) for symbol, values in [
            ('A', dict(price=20, change_pct=3, turnover=10)),
            ('B', dict(price=19.99)), ('C', dict(change_pct=2.99)),
            ('D', dict(turnover=9.99)), ('E', dict(upper_locked=True, turnover=30)),
            ('F', dict(turnover=40)), ('G', dict(turnover=50))]]
        def rv(symbol, observed):
            return {'A': (2, 3), 'E': (3, 3), 'F': (None, None), 'G': (1.99, 3)}[symbol]
        with patch('app.nse_session.load_snapshot', return_value=dict(rows=rows, status='ok', rejected={})), patch('app.nse_session.same_time_rvol', side_effect=rv):
            result = nse_gainers(20, 3, 10, 2, False, False, 'turnover', True)
            self.assertEqual([r['symbol'] for r in result['rows']], ['F', 'E', 'A'])
            result = nse_gainers(20, 3, 10, 2, True, True, 'rvol', False)
            self.assertEqual([r['symbol'] for r in result['rows']], ['A'])


class ProviderTests(unittest.TestCase):
    def setUp(self):
        nse._cache.clear()
        nse._history_cache.clear()

    def test_duplicate_symbols_ipo_and_abnormal_crosscheck(self):
        raw = quote()
        raw['lastUpdateTime'] = '17-Dec-2026 12:00:00'
        ipo = quote();ipo['metaData']['symbol'] = 'IPO';ipo['secInfo']['listingDate'] = '17-Dec-2026'
        large = quote();large['metaData'].update(symbol='BIG', pChange=25, dayLow=120, dayHigh=126)
        large['tradeInfo'].update(lastPrice=125, totalTradedValue=245_000_000)
        large['priceInfo']['priceBand'] = '70-130'
        client = MagicMock()
        def get(path, **kwargs):
            if path == 'holiday-master':return {'CM': [{'tradingDate': '26-Jan-2026'}]}
            if path == 'marketStatus':return {}
            if path == 'equity-stock-indices':
                entries = [dict(symbol=s, series='EQ', lastPrice=105, pChange=5, totalTradedValue=208_000_000)
                           for s in ['TEST', 'TEST', 'IPO', 'BIG']]
                return dict(timestamp='17-Dec-2026 12:00:00', data=entries)
            raise AssertionError(path)
        client.get.side_effect = get
        client.quote.side_effect = lambda symbol: {'TEST': raw, 'IPO': ipo, 'BIG': large}[symbol]
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW
        with patch('app.nse_session.NSEClient', return_value=client), patch('app.nse_session.datetime', Clock):
            result = load_snapshot(20, 3, 10)
        self.assertEqual([r['symbol'] for r in result['rows']], ['TEST.NS'])
        self.assertEqual([r['symbol'] for r in result['ipos']], ['IPO.NS'])
        self.assertEqual(result['rejected']['abnormal_move_unconfirmed'], 1)
        self.assertEqual(client.quote.call_count, 3)

    def test_provider_failure_no_fallback(self):
        client = MagicMock();client.session.get.side_effect = RuntimeError('offline')
        with patch('app.nse_session.NSEClient', return_value=client):
            result = load_snapshot()
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['rows'], [])

    def test_same_time_volume_uses_aligned_completed_bars(self):
        from app.trade_context import Bar, Period
        periods, bars = {}, []
        for day, volume in [(15, 100), (16, 100), (17, 200)]:
            start = NOW.replace(day=day, hour=11, minute=50)
            periods[start.date()] = {'regular': Period(start, start + timedelta(minutes=15))}
            for minutes in [0, 5, 10]:
                bars.append(Bar(start + timedelta(minutes=minutes), 100, 101, 99, 100, volume))
        with patch('app.nse_session.yf.Ticker') as ticker, patch('app.trade_context._from_yahoo', return_value=bars), patch('app.trade_context._yahoo_periods', return_value=periods):
            ticker.return_value.get_history_metadata.return_value = {}
            ratio, sessions = same_time_rvol('TEST.NS', NOW)
        self.assertEqual(ratio, 2)  # 400 completed shares / mean(200, 200), not 600 / 300.
        self.assertEqual(sessions, 2)

    def test_missing_history_is_null(self):
        with patch('app.nse_session.yf.Ticker', side_effect=RuntimeError('no history')):
            self.assertEqual(same_time_rvol('TEST.NS', NOW), (None, None))

if __name__ == '__main__':
    unittest.main()
