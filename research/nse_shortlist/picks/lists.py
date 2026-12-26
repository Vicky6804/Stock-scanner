"""Saves the momentum shortlist exactly as it stood at chosen times of past days, with the minute prices needed to test it.

python lists.py 2026-09-28 2026-11-11 --times 10:00,10:30,11:00 --part 0/6

Run the parts side by side (0/6 ... 5/6). Files go to data/archive-nse/picks, one per day; times already saved are kept.
"""
import argparse, pickle, sys, time, warnings
from datetime import date
from pathlib import Path
import numpy as np
warnings.simplefilter('ignore')
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT)); STORE = ROOT / 'data' / 'archive-nse' / 'picks'


def minute(text):
    h, m = map(int, text.split(':')); return h * 60 + m - 555


def main():
    import app.nse_practice as R
    p = argparse.ArgumentParser(); p.add_argument('start', type=date.fromisoformat); p.add_argument('end', type=date.fromisoformat)
    p.add_argument('--times', default='09:55'); p.add_argument('--part', default='0/1'); a = p.parse_args(); part, parts = map(int, a.part.split('/'))
    STORE.mkdir(parents=True, exist_ok=True); began, done = time.time(), 0
    for n, day in enumerate(d for d in R.days_available() if a.start <= d <= a.end):
        path = STORE / f'{day}.pkl'; saved = pickle.loads(path.read_bytes()) if path.exists() else dict(lists={}, bars={}, index={})
        want = [m for m in map(minute, a.times.split(',')) if m not in saved['lists']]
        if n % parts != part or not want: continue
        try: box = R.Day(day)
        except Exception as e: print(day, 'left out:', str(e)[:90]); continue
        for name, (rows, prev) in box.index.items(): saved['index'][name] = np.array(rows[box.d]), prev
        for m in want:                                                 # m finished minutes, so 09:55 = 40
            saved['lists'][m] = []
            for q in box.scan(m):
                i = box.ix[q['symbol']]; px = float(box.close[i, m - 1])
                saved['lists'][m].append(dict(symbol=q['symbol'], px=px, change_pct=q['change_pct'], tod_rvol=q['tod_rvol'], turnover=q['turnover'],
                                              vwap_d=(px / float(q['vwap']) - 1) * 100, below_high=(float(box.high[i, m - 1]) / px - 1) * 100))
                saved['bars'][q['symbol']] = np.array(box.raw[i, box.d - 1:box.d + 1])      # the day before and the day: open, high, low, close, volume
        path.write_bytes(pickle.dumps(saved)); done += 1
    print(f'part {a.part}: {done} days in {time.time() - began:.0f} s')


if __name__ == '__main__': main()
