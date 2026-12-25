from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    for url in ['http://127.0.0.1:8010/', 'http://127.0.0.1:8010/lab']:
        pg.goto(url); pg.wait_for_timeout(5000)
        print(url, 'icons', pg.locator('.help-q').count(), 'twins', pg.locator('.help-twin').count())
        q = pg.locator('main .help-q:visible').nth(3); q.scroll_into_view_if_needed(); q.hover(force=True); pg.wait_for_timeout(200)
        print('  tip:', pg.locator('.help-tip').inner_text()[:100])
        print('  missing:', pg.evaluate('[...(window.__helpMissing||[])].slice(0,40)'))
    # visit lab views to trigger dynamic rendering
    links = pg.evaluate("[...document.querySelectorAll('a[href^=\"#\"]')].map(a=>a.getAttribute('href'))")
    for h in dict.fromkeys(links):
        pg.goto('http://127.0.0.1:8010/lab' + h); pg.wait_for_timeout(700)
    print('lab views', len(set(links)), 'icons now', pg.locator('.help-q').count(), 'twins', pg.locator('.help-twin').count())
    print('missing after views:', pg.evaluate('[...(window.__helpMissing||[])]'))
    tw = pg.locator('.help-twin:visible').first
    if pg.goto('http://127.0.0.1:8010/') or True:
        pg.wait_for_timeout(3000); tw = pg.locator('.help-twin').first; tw.scroll_into_view_if_needed()
        inp = tw.locator('xpath=preceding-sibling::input[1]')
        tw.locator('.help-ref').fill('2000'); tw.locator('.help-pts').fill('10')
        print('  10 pts @2000 ->', inp.input_value())
    print('JS errors:', errs[:5])
    b.close()
