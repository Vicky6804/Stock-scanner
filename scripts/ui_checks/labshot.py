from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/lab'); pg.wait_for_timeout(2000)
    links = pg.evaluate("[...new Set([...document.querySelectorAll('a[href^=\"#\"]')].map(a=>a.getAttribute('href')))]")
    for h in links: pg.goto('http://127.0.0.1:8010/lab' + h); pg.wait_for_timeout(500)
    print('lab icons', pg.locator('.help-q').count())
    for h in ('#walk-forward', '#validation', '#optimizer', '#builder'):
        if h not in links: continue
        pg.goto('http://127.0.0.1:8010/lab' + h); pg.wait_for_timeout(1200)
        q = pg.locator('.help-q:visible').first
        if not q.count(): continue
        q.scroll_into_view_if_needed(); q.click(force=True); pg.wait_for_timeout(200)
        print(h, '|', q.evaluate('e=>e.parentElement.textContent.slice(0,50)'), '\n   ', pg.locator('.help-tip').inner_text())
        pg.screenshot(path=OUT + f'tip{h[1:]}.png')
    print('views', links); print('JS errors:', errs); b.close()
