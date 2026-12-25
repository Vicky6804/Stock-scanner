"""The chart's indicator lines (app/static/tv/indicators.js) must equal the ones the backtests use (app/nse_algo.py)."""
import json
import random
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import nse_algo as na

JS = Path(__file__).parents[1] / 'app/static/tv/indicators.js'
CASES = [  # chart indicator, its inputs, {plot: (backtest kind, settings)}
    ('sma', dict(period=20), dict(ma=('sma', dict(period=20)))),
    ('ema', dict(period=20), dict(ma=('ema', dict(period=20)))),
    ('macd', {}, dict(macd=('macd', {}), sig=('macd_signal', {}), hist=('macd_hist', {}))),
    ('rsi', dict(period=14), dict(rsi=('rsi', dict(period=14)))),
    ('bb', dict(period=20, mult=2), dict(up=('bb_upper', dict(period=20)), mid=('bb_mid', dict(period=20)), lo=('bb_lower', dict(period=20)))),
    ('bbw', dict(period=20, mult=2), dict(w=('bb_width', dict(period=20)))),
    ('stoch', dict(k=14, smooth=1), dict(k=('stoch_k', dict(period=14)))),
    ('adx', dict(period=14), dict(adx=('adx', {}), pdi=('plus_di', {}), mdi=('minus_di', {}))),
    ('atr', dict(period=14), dict(atr=('atr', {}))),
    ('cci', dict(period=20), dict(cci=('cci', dict(period=20)))),
    ('mfi', dict(period=14), dict(mfi=('mfi', {}))),
    ('obv', {}, dict(obv=('obv', {}))),
    ('roc', dict(period=9), dict(roc=('roc', dict(period=9)))),
    ('vwap', {}, dict(mid=('vwap', {}))),
    ('orb', dict(minutes=15), dict(hi=('orb_high', dict(period=15)), lo=('orb_low', dict(period=15)))),
    ('prevday', {}, dict(h=('prev_day_high', {}), l=('prev_day_low', {}), c=('prev_day_close', {}))),
    ('pivots', {}, dict(p=('pivot', {}), top=('cpr_top', {}), bot=('cpr_bottom', {}), r1=('r1', {}), s1=('s1', {}), r2=('r2', {}), s2=('s2', {}))),
]


def bars():
    rnd, out, price = random.Random(7), [], 500.0
    for day in range(6):
        start = datetime(2026, 1, 5, 9, 15, tzinfo=na.IST) + timedelta(days=day if day < 5 else 7)
        for i in range(75):
            o = price; c = round(o * (1 + rnd.gauss(0, .003)), 2); price = c
            out.append(dict(t=int((start + timedelta(minutes=5 * i)).timestamp() * 1000), o=o, h=round(max(o, c) + rnd.random(), 2), l=round(min(o, c) - rnd.random(), 2), c=c, v=rnd.randint(0, 9000)))
    return out


@pytest.fixture(scope='module')
def js():
    if not shutil.which('node'): pytest.skip('node is not installed')
    data = bars()
    code = '''import(process.argv[1]).then(({INDICATORS: I, defaults}) => { let s = ''; process.stdin.on('data', d => s += d).on('end', () => {
      const {bars, cases} = JSON.parse(s), ctx = {intraday: true, barMs: 300000, day: bars.map(b => Math.floor((b.t + 19800000) / 86400000))};
      const out = cases.map(([t, p]) => I[t].calc(bars, {...defaults(t), ...p}, ctx)); const st = I.supertrend.calc(bars, {period: 10, mult: 3}, ctx);
      out.push({line: st.up.map((x, i) => x ?? st.dn[i])});
      const all = Object.keys(I).map(t => [t, Object.keys(I[t].plots).filter(k => { const r = I[t].calc(bars, defaults(t), ctx)[k]; return !r || r.length < bars.length || !r.some(x => x != null); })]);
      console.log(JSON.stringify({out, bad: all.filter(x => x[1].length)})); }); });'''
    run = subprocess.run(['node', '-e', code, JS.as_uri()], input=json.dumps(dict(bars=data, cases=[c[:2] for c in CASES])), capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    return data, json.loads(run.stdout)


def same(a, b, what):
    for i, (x, y) in enumerate(zip(a, b, strict=True)):
        assert (x is None) == (y is None) and (x is None or abs(x - y) <= 1e-6 * max(1, abs(y))), f'{what} candle {i}: chart {x}, backtest {y}'


@pytest.mark.parametrize('n', range(len(CASES)), ids=[c[0] for c in CASES])
def test_same_as_backtest(js, n):
    data, got = js
    for plot, (kind, settings) in CASES[n][2].items():
        same(got['out'][n][plot], na.series(data, dict(kind=kind, **settings), '5m'), f'{CASES[n][0]}.{plot}')


def test_supertrend(js):
    data, got = js
    same(got['out'][-1]['line'], na.series(data, dict(kind='supertrend', period=10, mult=3), '5m'), 'supertrend')


def test_every_indicator_draws_something(js):
    assert js[1]['bad'] == []
