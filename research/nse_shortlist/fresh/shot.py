import sys
from playwright.sync_api import sync_playwright
out = sys.argv[1]; errs = []
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport=dict(width=1366, height=900)); pg.on('pageerror', lambda e: errs.append(str(e))); pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8010/nse', wait_until='domcontentloaded'); pg.wait_for_timeout(2500); pg.click('text=Algos'); pg.wait_for_selector('.tested', timeout=20000); pg.wait_for_timeout(500); pg.screenshot(path=out + '/card.png')
    print(pg.inner_text('.tested >> nth=0')); pg.click('nav >> text=Backtest') if pg.query_selector('nav >> text=Backtest') else pg.click('text=Backtest'); pg.wait_for_timeout(1500); pg.screenshot(path=out + '/bt.png'); print('errors:', errs); b.close()
