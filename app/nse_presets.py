"""Ready-made strategies for the NSE momentum shortlist, all on 5-minute candles, with the results they were tested to.

PRESETS: five entries that share one "early mover" filter and one set of exits. `tested` holds this platform's own backtest numbers
for the month the rules were chosen on, and for an earlier period that was kept unseen until the rules were frozen.
TEAM: six strategies that feed one account, picked from 1.6 million rules because they did well on 78 days. Frozen on 24 Dec 2026, 23:07 IST,
then tested once on 187 days they had never seen (January to September 2025), where they lost money. Kept as a record, not as a strategy to trade.
"""
import json


def _x(kind, period=14, **kw):
    return dict(kind=kind, period=period, **kw)


def _rule(left, op, right):
    side = lambda v: dict(kind='number', value=v) if isinstance(v, (int, float)) else v if isinstance(v, dict) else dict(kind=v)
    return dict(left=side(left), op=op, right=side(right))


# up less than 2% today, up more than 2% over the previous 5 sessions, and a stock that normally moves 3% or more a day
EARLY = [_rule('day_change', '<', 2), _rule('week_change', '>', 2), _rule('daily_atr', '>', 3)]
UP_TODAY = _rule('day_change', '>', 0)      # stocks on the list are never down on the day; one listed earlier may be
UP = _rule(_x('ema', 9), '>', _x('ema', 20))
OVER_VWAP = _rule('price', '>', 'vwap')


def _base(name, strategy, **settings):
    slip = dict(enabled=True, unit='percent', value=0.04)
    return dict(name=name, timeframe='5m', symbol_source='shortlist', symbols=['RELIANCE'], strategy=strategy, capital=100000, leverage=5, qty_mode='risk', risk_pct=1,
                max_trades_day=4, max_loss_day=2000, intraday=True, squareoff='15:10', entry_slippage=slip, exit_slippage=slip, **settings)


def _algo(name, rules, listed=0, start='10:00', end='13:00', side='long', stop=3, target=3, trail=None, max_open=3):
    """stop and trail in ATR(14), target in multiples of the risk."""
    return _base(name, dict(template='custom', **{side + '_entry': rules}, exit_on_opposite=False), direction=side, list_within=listed, max_open=max_open, time_filter=True, time_from=start, time_to=end,
                 stop_loss=dict(enabled=True, unit='atr', value=stop), take_profit=dict(enabled=True, unit='r', value=target) if target else dict(enabled=False),
                 trailing_stop=dict(enabled=True, unit='atr', value=trail) if trail else dict(enabled=False))


def _early(name, rules, *when):
    return _algo('Shortlist: ' + name, EARLY + rules, *when)


# (average % a day, low, high: two standard errors either side, total %, trades, profit factor, largest drawdown %, days in profit)
CHOSEN_ON = dict(period='25 Nov - 24 Dec 2026', days=22, role='days used to choose the rules')
UNSEEN = dict(period='1 Oct - 23 Dec 2025', days=56, role='days it had never seen')
FIELDS = ('avg', 'low', 'high', 'total', 'trades', 'profit_factor', 'drawdown', 'green')
FRESH = '2026-12-25'          # every rule here was final before this day, so results from it onward were never used to choose anything

PRESETS = [                                      # best unseen result first
    dict(key='quiet-base', about='A quiet stock on the list (ADX under 20) closes above its last 30-minute high, above VWAP.',
         algo=_early('Quiet base start', [_rule('adx', '<', 20), _rule('price', '>', _x('highest', 6)), OVER_VWAP]),
         month=(0.87, 0.14, 1.60, 19.1, 46, 2.23, 2.1, 16), unseen=(0.08, -0.18, 0.34, 4.4, 60, 1.19, 5.2, 17)),
    dict(key='ema-cross', about='EMA 9 crosses above EMA 20 while price is above VWAP.',
         algo=_early('EMA 9/20 fresh cross', [_rule(_x('ema', 9), 'crosses_above', _x('ema', 20)), OVER_VWAP]),
         month=(0.49, -0.07, 1.06, 10.9, 39, 1.86, 4.2, 12), unseen=(-0.13, -0.38, 0.13, -7.1, 58, 0.74, 11.8, 13)),
    dict(key='ema-pullback', about='In an uptrend, price dips to EMA 20 and closes back above EMA 9 while above VWAP.',
         algo=_early('EMA pullback', [UP_TODAY, UP, OVER_VWAP, _rule(_x('ema_touch', 20), '<', 3), _rule('price', 'crosses_above', _x('ema', 9))], 60, '10:15'),
         month=(0.97, 0.18, 1.77, 21.4, 57, 2.31, 2.4, 17), unseen=(-0.18, -0.50, 0.14, -10.1, 83, 0.71, 12.2, 19)),
    dict(key='macd-second-wind', about='MACD crosses above its signal line while already above zero, above VWAP and with EMA 20 over EMA 50.',
         algo=_early('MACD second wind', [_rule('macd', 'crosses_above', 'macd_signal'), _rule('macd', '>', 0), OVER_VWAP, _rule(_x('ema', 20), '>', _x('ema', 50))]),
         month=(1.01, 0.01, 2.02, 22.3, 52, 2.47, 2.8, 12), unseen=(-0.27, -0.48, -0.06, -15.2, 58, 0.53, 15.7, 10)),
    dict(key='vwap-reclaim', about='Price closes back above VWAP on more than its usual volume for that time of day.',
         algo=_early('VWAP reclaim', [UP_TODAY, _rule('price', 'crosses_above', 'vwap'), _rule('slot_volume', '>', 1)], 60, '10:15'),
         month=(0.68, -0.35, 1.70, 14.9, 68, 1.65, 3.7, 10), unseen=(-0.41, -0.80, -0.02, -23.0, 103, 0.55, 24.8, 19)),
]
DOWN = _rule(_x('ema', 9), '<', _x('ema', 20))
FAST = _rule('daily_atr', '>', 4)           # a stock that normally moves more than 4% a day


def _member(key, name, about, rules, **kw):
    return dict(key=key, about=about, algo=_algo('Team: ' + name, rules, max_open=4, **kw))


TEAM = dict(
    key='team-of-six', about='Six strategies, three that buy and three that short, trade the day\'s shortlist from one account. At most 4 trades a day, each in a different stock.',
    algo=_base('Shortlist team: 6 strategies, one account', dict(template='team', exit_on_opposite=False), direction='both', max_open=4),
    members=[                                    # in this order: it settles ties on the same stock
        _member('dip-reclaim', 'VWAP reclaim after a dip', 'Buys when a stock on the list has sagged (EMA 9 under EMA 20, MACD under zero) and then closes back above VWAP. The idea: the selling is over and buyers are back in control.',
                [_rule('price', 'crosses_above', 'vwap'), _rule('macd', '<', 0), DOWN], target=None),
        _member('fast-pullback', 'Pullback in a fast mover', 'Buys a stock that normally moves over 4% a day but is up less than 1% today, when it dips to EMA 20 in an uptrend and closes back above EMA 9. The idea: most of its usual daily move is still to come.',
                [_rule('day_change', '<', 1), FAST, UP, _rule(_x('ema_touch', 20), '<', 3), _rule('price', 'crosses_above', _x('ema', 9))], listed=60, end='11:30', target=None, trail=3),
        _member('vwap-lost', 'VWAP lost in a fast mover', 'Shorts a stock that normally moves over 4% a day when its strong run (ADX over 35) breaks and it closes below VWAP. The idea: late buyers are now losing money and rush out.',
                [_rule('price', 'crosses_below', 'vwap'), FAST, _rule('adx', '>', 35)], side='short', stop=2, target=2),
        _member('prev-low', 'Yesterday\'s low breaks', 'Shorts a stock that is down over the last 5 sessions when it closes below yesterday\'s low, after being on the list within the last hour. The idea: the bounce failed and the old downtrend resumes.',
                [_rule('price', 'crosses_below', 'prev_day_low'), _rule('week_change', '<', 0), _rule('daily_atr', '>', 3)], side='short', listed=60, target=None, trail=3),
        _member('macd-volume', 'MACD cross on heavy volume', 'Buys when MACD crosses above its signal while the day\'s volume is over 4 times normal and RSI is above 70. The idea: heavy buying has started again after a pause.',
                [_rule('macd', 'crosses_above', 'macd_signal'), _rule('tod_rvol', '>', 4), _rule('rsi', '>', 70)], listed=60, end='11:30', target=2),
        _member('hour-low', 'New one-hour low', 'Shorts a stock that normally moves over 4% a day when it closes below its lowest price of the last hour with EMA 20 under EMA 50. The idea: the morning strength has turned into a downtrend.',
                [_rule('price', '<', _x('lowest', 12)), FAST, _rule(_x('ema', 20), '<', _x('ema', 50))], side='short', listed=60, stop=2, target=2)],
    rows=[dict(period='1 Oct - 23 Dec 2025', days=56, role='hindsight: used to pick this team', avg=1.58, low=1.06, high=2.09, trades=198, green=43),
          dict(period='25 Nov - 24 Dec 2026', days=22, role='hindsight: used to pick this team', avg=1.63, low=0.78, high=2.49, trades=84, green=17),
          dict(period='All 78 days, fair test', days=78, role='each week traded by a team picked on the other weeks', avg=0.56, low=0.03, high=1.10, trades=292, green=48),
          dict(period='1 Jan - 30 Sep 2025', days=187, role='days it had never seen, tested once with the rules frozen', avg=-0.43, low=-0.73, high=-0.12, trades=682, green=64)],      # last row = the one that decides
    verdict='Failed: it lost money on 187 days it had never seen, so the gains above were luck. Not for trading.')
_known = {}


def _settings(row, others=()):
    """Everything that changes a result. The name, id and symbol list do not: the list is rebuilt for each day. A team is its own settings plus its members' settings."""
    from app.nse_algo import Algo
    full = Algo(**{k: v for k, v in row.items() if k in Algo.model_fields}).model_dump()
    full = Algo(**full).model_dump(exclude={'id', 'name', 'symbols', 'screener_id'})                              # second pass: defaults become 100.0, not 100
    if full['strategy']['members']: rows = {a['id']: a for a in others}; full['strategy']['members'] = [_settings(rows[k]) if k in rows else k for k in full['strategy']['members']]
    return json.dumps(full, sort_keys=True)


def _presets():
    members = [dict(p['algo'], id=p['key']) for p in TEAM['members']]; team = dict(TEAM['algo'], strategy=dict(TEAM['algo']['strategy'], members=[m['id'] for m in members]))
    return {**{_settings(p['algo']): p for p in PRESETS + TEAM['members']}, _settings(team, members): TEAM}


def tested(row, others=()):
    """Test results for an algo that still has the exact settings they were measured with, otherwise None. others = the saved algos, to look up a team's members."""
    if row.get('symbol_source') != 'shortlist': return None
    if not _known: _known.update(_presets())
    p = _known.get(_settings(row, others))
    if not p: return None
    out = dict(key=p['key'], about=p['about'], timeframe=p['algo']['timeframe'], fresh=FRESH)
    if p is TEAM: return dict(out, rows=TEAM['rows'], verdict=TEAM['verdict'])
    if 'month' not in p: return dict(out, part_of=TEAM['algo']['name'])
    month, unseen = (dict(zip(FIELDS, p[k]), **about) for k, about in (('month', CHOSEN_ON), ('unseen', UNSEEN)))
    return dict(out, month=month, unseen=unseen,
                verdict='Best of the five, but its result on unseen days is too small to tell from luck.' if unseen['avg'] > 0 else 'Lost money on unseen days. Not ready for real money.')
