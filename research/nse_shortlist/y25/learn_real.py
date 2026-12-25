from learn import *
t = time.time(); m = Moments(None); h, n, link = fair_model(m); np.save(C / 'real_model.npy', h); z = h.std(ddof=1) / DAYS ** .5
print(f'real MODEL fair {line(h)}, {n / DAYS:.1f} trades a day | {quarters(h)} | link between forecast and result {link.mean():+.3f} (t {link.mean() / link.std(ddof=1) * NF ** .5:+.1f}) | average minus 2.3 standard errors = {h.mean() - 2.3 * z:+.2f} | {time.time() - t:.0f}s'); print('  by month:', {int(FOLDS[f]): round(float(h[FOLD == f].mean()), 2) for f in range(NF)})
