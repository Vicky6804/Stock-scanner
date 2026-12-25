"""Editing a shortlist strategy: every field shows, survives saving, and refuses settings that cannot work."""
import sys, json, urllib.request
from playwright.sync_api import sync_playwright
S = sys.argv[1]; errs = []; get = lambda p: json.load(urllib.request.urlopen('http://127.0.0.1:8010/api/nse' + p))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport=dict(width=1500, height=1250)); pg.on('pageerror', lambda e: errs.append(str(e))); pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None); pg.on('dialog', lambda d: d.accept())
    pg.goto('http://127.0.0.1:8010/nse#algo'); pg.wait_for_selector('.algo-card'); before = get('/algos')
    card = pg.locator('.algo-card', has_text='EMA pullback').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=dup]').click(); pg.wait_for_timeout(700)
    copy = next(a for a in get('/algos') if a['name'].endswith('copy')); print('copy keeps its results:', 'tested' in copy)
    card = pg.locator('.algo-card', has_text='EMA pullback copy').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=edit]').click(); pg.wait_for_timeout(300)
    pg.locator('#a-source').scroll_into_view_if_needed(); pg.wait_for_timeout(200); pg.screenshot(path=f'{S}/6_form.png', full_page=False)
    show = {k: pg.locator(k).is_visible() for k in ('#a-within', '#a-maxopen', '#a-risk', '#a-cap', '#a-alloc', '#a-qty', '#a-pyr', '#a-reentry')}; print('visible', show); print(pg.inner_text('#a-size-note'), '|', pg.inner_text('#a-tf-note'), '|', pg.inner_text('#a-cap-label'))
    pg.click('#algo-form button[type=submit]'); pg.wait_for_timeout(700); same = next(a for a in get('/algos') if a['id'] == copy['id']); strip = lambda a: {k: v for k, v in a.items() if k != 'updated'}; print('saving without a change keeps every setting:', strip(same) == strip(copy), [k for k in strip(copy) if strip(copy).get(k) != strip(same).get(k)])
    card = pg.locator('.algo-card', has_text='EMA pullback copy').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=edit]').click(); pg.wait_for_timeout(200)
    pg.locator('.lv[data-lv=stop_loss] input[type=checkbox]').uncheck(); pg.click('#algo-form button[type=submit]'); pg.wait_for_timeout(200); print('no stop:', pg.inner_text('#a-msg')); pg.locator('.lv[data-lv=stop_loss] input[type=checkbox]').check()
    pg.select_option('#a-tf', '1m'); pg.click('#algo-form button[type=submit]'); pg.wait_for_timeout(200); print('1 minute:', pg.inner_text('#a-msg')); pg.select_option('#a-tf', '3m')
    pg.fill('#a-risk', '0.5'); pg.fill('#a-maxopen', '2'); pg.select_option('#a-within', '30'); pg.click('#algo-form button[type=submit]'); pg.wait_for_timeout(700); new = next(a for a in get('/algos') if a['id'] == copy['id']); print('edited:', {k: new[k] for k in ('timeframe', 'risk_pct', 'max_open', 'list_within')}, 'still claims the tested results:', 'tested' in new)
    pg.click('#algo-new'); pg.wait_for_timeout(200); pg.locator('#a-source button[data-v=manual]').click(); print('manual algo shows', {k: pg.locator(k).is_visible() for k in ('#a-within', '#a-maxopen', '#a-risk', '#a-cap', '#a-alloc', '#a-pyr', '#a-reentry')}, pg.inner_text('#a-cap-label')); pg.click('#algo-back')
    card = pg.locator('.algo-card', has_text='EMA pullback copy').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=del]').click(); pg.wait_for_timeout(700); print('cleaned up:', [a['id'] for a in get('/algos')] == [a['id'] for a in before]); print('errors', errs); b.close()
