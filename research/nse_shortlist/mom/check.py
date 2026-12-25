from account import *
L = TF(5); F = five(L); C = L.half == 1; A = L.half >= 0
print('CHECK half:', [int(d) for d in L.dates[C]]); T = {n: L.trades(m, days=C) for n, m in F.items()}
for n, t in T.items(): print(stats(t, L.K, n))
al = {k: np.concatenate([t[k] for t in T.values()]) for k in ('net', 'gross', 'mkt', 'k', 'why')}; print(stats(al, L.K, 'all five together'))
print('\naccount, CHECK half')
for n, t in T.items(): show(n, *account(t, L.K, syms=L.X.syms, dates=L.dates), C)
print('\naccount, FULL month (25 Nov - 24 Dec)')
for n, m in F.items(): t = L.trades(m); show(n, *account(t, L.K, syms=L.X.syms, dates=L.dates), A)
