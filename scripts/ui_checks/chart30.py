from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/'); pg.wait_for_timeout(4000)
    print('options:', pg.eval_on_selector('#chart-interval', 'e=>[...e.options].map(o=>o.value)'))
    with pg.expect_response(lambda r: '/api/chart' in r.url and 'interval=30s' in r.url, timeout=60000) as resp:
        pg.select_option('#chart-interval', '30s')
    r = resp.value; print('request:', r.url.split('?')[1], r.status)
    pg.wait_for_timeout(1500)
    print('source line:', pg.locator('#chart-source').inner_text() if pg.locator('#chart-source').count() else 'n/a')
    pg.screenshot(path=OUT + 'chart30.png')
    print('JS errors:', errs); b.close()
