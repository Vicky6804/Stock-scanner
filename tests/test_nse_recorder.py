import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app import nse_recorder

IST = ZoneInfo('Asia/Kolkata')


class RecorderCandleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = nse_recorder.DB
        nse_recorder.DB = Path(self.tmp.name) / 'ticks.sqlite3'

    def tearDown(self):
        nse_recorder.DB = self.old
        self.tmp.cleanup()

    def test_buckets_ohlc_and_volume(self):
        open_ = datetime(2026, 12, 18, 9, 15, tzinfo=IST)
        ms = lambda s: int((open_ + timedelta(seconds=s)).timestamp() * 1000)
        ticks = [('TCS', ms(1), 100, 1000), ('TCS', ms(5), 102, 1100), ('TCS', ms(9), 99, 1150), ('TCS', ms(14), 101, 1200),
                 ('TCS', ms(16), 103, 1300), ('TCS', ms(29), 104, 1400), ('TCS', ms(31), 104, 1400),
                 ('TCS', ms(-60), 90, 500)]  # pre-open: ignored
        with nse_recorder._db() as con:
            con.executemany('INSERT INTO ticks VALUES (?,?,?,?)', ticks)
        c15 = nse_recorder.candles('TCS', '15s', ms(-120), ms(60))
        self.assertEqual([b['t'] for b in c15], [ms(0), ms(15), ms(30)])
        self.assertEqual((c15[0]['o'], c15[0]['h'], c15[0]['l'], c15[0]['c']), (100, 102, 99, 101))
        self.assertEqual(c15[0]['v'], 200)          # first sample of the day has no prior volume
        self.assertEqual(c15[1]['v'], 200)          # 1200 -> 1400
        c30 = nse_recorder.candles('TCS', '30s', ms(-120), ms(60))
        self.assertEqual(len(c30), 2)
        self.assertEqual((c30[0]['o'], c30[0]['h'], c30[0]['c']), (100, 104, 104))

    def test_market_hours(self):
        self.assertTrue(nse_recorder.market_open(datetime(2026, 12, 18, 9, 15, tzinfo=IST)))
        self.assertFalse(nse_recorder.market_open(datetime(2026, 12, 18, 15, 30, tzinfo=IST)))
        self.assertFalse(nse_recorder.market_open(datetime(2026, 12, 19, 11, 0, tzinfo=IST)))  # Saturday


if __name__ == '__main__':
    unittest.main()
