from final import *
X = Data()
for tf in (3, 5, 15):
    L = TF(tf, X=X); B = L.half == 0; F = five(L); T = {}
    print(f'\n--- {tf}-minute candles, BUILD half, entries 10:00-13:00, stop 3 ATR, target 3R, exit 15:10')
    for nm, m in F.items(): T[nm] = L.trades(m, days=B); print(stats(T[nm], L.K, nm))
    allt = {k: np.concatenate([t[k] for t in T.values()]) for k in ('net', 'gross', 'mkt', 'k', 'why')}; print(stats(allt, L.K, 'all five together'))
