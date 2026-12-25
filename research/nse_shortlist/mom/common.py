"""One shared 'early mover' filter on every trigger: is the edge in the filter or in the trigger? (one month, all of it already seen)"""
from tourney import *
h0, h1 = L.half == 0, L.half == 1
def row(nm, m, **kw):
    t = L.trades(m, **kw); day, rows = account(t, K, syms=X.syms, dates=L.dates); d = day / 1000; g = lambda q: np.mean(t['net'][np.isin(t['k'], np.flatnonzero(q))]) if np.isin(t['k'], np.flatnonzero(q)).any() else np.nan
    return f"{nm:42} signals {len(t['net']):4}  per trade {t['net'].mean():+.3f}% (halves {g(h0):+.2f} / {g(h1):+.2f}, market {t['mkt'].mean():+.3f})   account/day {d.mean():+.2f}% (halves {d[h0].mean():+.2f} / {d[h1].mean():+.2f}) green {int((d > 0).sum())}/22"
if __name__ == '__main__':
    F = (r5 > 0) & (L.chg < 2) & (da >= 3); print('filter: on the list, 5-day > 0%, up less than 2% today, daily ATR 3%+; entries 10:00-13:00')
    for nm, m in TR.items(): print('  ' + row(nm, m & F))
    print('\nthe filter with no trigger (first qualifying candle after 10:00)'); print('  ' + row('any listed stock passing the filter', L.on & F & (L.c > L.vwap)))
    print('  ' + row('listed, NOT passing the filter', L.on & ~F & (L.c > L.vwap)))
    print('\nhow sensitive is the filter? (the five leading triggers together)')
    five_ = ['Quiet base starts moving (ADX under 20)', 'EMA 9/20 cross up', 'EMA20 pullback', 'Listed while NIFTY is weak', 'VWAP reclaim']; U = np.logical_or.reduce([TR[k] for k in five_])
    for a, b, c in ((0, 2, 3), (-2, 2, 3), (2, 2, 3), (3, 2, 3), (0, 1.5, 3), (0, 2.5, 3), (0, 3, 3), (0, 4, 3), (0, 2, 2.5), (0, 2, 3.5), (0, 2, 4), (0, 2, 0)): print('  ' + row(f'5-day > {a}%, today < {b}%, ATR >= {c}%', U & (r5 > a) & (L.chg < b) & (da >= c)))
