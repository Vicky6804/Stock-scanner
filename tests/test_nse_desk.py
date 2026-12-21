import unittest
from datetime import datetime, date
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.nse_desk import CalcRequest, calc, find_setups, session_clock, snapshot

IST = ZoneInfo('Asia/Kolkata')


def day_bars(day, prices, vol=1000):
    out = []
    for i, (o, h, l, c) in enumerate(prices):
        m = 9 * 60 + 15 + 5 * i
        t = int(datetime(day.year, day.month, day.day, m // 60, m % 60, tzinfo=IST).timestamp() * 1000)
        out.append(dict(t=t, day=day, minute=m, o=o, h=h, l=l, c=c, v=vol))
    return out


class DeskTests(unittest.TestCase):
    def test_clock_phases(self):
        self.assertEqual(session_clock(datetime(2026, 12, 18, 9, 20, tzinfo=IST))['phase'], 'Opening range')
        c = session_clock(datetime(2026, 12, 18, 10, 0, tzinfo=IST))
        self.assertEqual(c['phase'], 'Prime window'); self.assertTrue(c['new_entries']); self.assertEqual(c['minutes_to_squareoff'], 320)
        self.assertFalse(session_clock(datetime(2026, 12, 18, 15, 5, tzinfo=IST))['new_entries'])
        self.assertEqual(session_clock(datetime(2026, 12, 19, 10, 0, tzinfo=IST))['phase'], 'Weekend')

    def test_orb_breakout_detected(self):
        prev = day_bars(date(2026, 12, 17), [(100, 100.5, 99.5, 100)] * 10, vol=1000)
        today = day_bars(date(2026, 12, 18), [(100, 101, 99.5, 100.5), (100.5, 101, 100, 100.8), (100.8, 101, 100.2, 100.9),
                                              (100.9, 101.2, 100.8, 101.1), (101.1, 102.2, 101, 102.0)], vol=3000)
        s = snapshot(prev + today)
        self.assertEqual((s['orb_high'], s['orb_low']), (101, 99.5))
        self.assertAlmostEqual(s['rvol'], 3.0)
        found = find_setups('TEST', s, 'bullish')
        orb = [x for x in found if x['setup'] == 'ORB breakout'][0]
        self.assertEqual(orb['side'], 'long'); self.assertLess(orb['stop'], orb['entry'])
        self.assertAlmostEqual(orb['target'] - orb['entry'], 2 * (orb['entry'] - orb['stop']), places=1)

    def test_calc_sizes_by_risk_and_margin(self):
        r = calc(CalcRequest(side='long', entry=1000, stop=990, target=1020, capital=100000, risk_pct=0.5, leverage=5))
        self.assertEqual(r['quantity'], 50); self.assertEqual(r['limited_by'], 'risk')
        self.assertLess(r['net_at_target'], 1000); self.assertLess(r['net_at_stop'], -500)
        self.assertGreater(r['breakeven'], 1000)
        tight = calc(CalcRequest(side='short', entry=1000, stop=1001, target=998, capital=100000, risk_pct=1, leverage=1))
        self.assertEqual(tight['quantity'], 100); self.assertEqual(tight['limited_by'], 'margin')
        with self.assertRaises(HTTPException):
            calc(CalcRequest(side='long', entry=1000, stop=1010, target=1020))


if __name__ == '__main__':
    unittest.main()
