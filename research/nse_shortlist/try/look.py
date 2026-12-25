from pathlib import Path
from playwright.sync_api import sync_playwright
S = Path(__file__).resolve().parent; errs = []
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport=dict(width=1500, height=1500)); pg.on('pageerror', lambda e: errs.append(str(e))); pg.on('dialog', lambda d: d.accept()); pg.goto('http://127.0.0.1:8011/nse#algo'); pg.wait_for_selector('.algo-card'); pg.evaluate("document.documentElement.dataset.theme='light'")
    pg.locator('.algo-card summary').first.click(); pg.wait_for_timeout(300); pg.screenshot(path=S / '5_light.png'); pg.locator('.algo-card').first.locator('.menu .icon-btn').click(); pg.locator('.algo-card').first.locator('[data-act=edit]').click(); pg.wait_for_timeout(300); pg.locator('#a-members').screenshot(path=S / '6_members.png'); pg.click('#algo-back')
    pg.locator('.algo-card').first.locator('.play').click(); pg.click('#b-new-days'); pg.wait_for_timeout(200); print(pg.input_value('#b-from'), pg.input_value('#b-to'), '|', pg.inner_text('#b-dur')); pg.click('#b-start'); pg.wait_for_function("document.querySelector('#b-msg').classList.contains('err')", timeout=60000); print(pg.inner_text('#b-msg'))
    pg.set_viewport_size(dict(width=420, height=1400)); pg.click('[data-tab=algo]'); pg.wait_for_timeout(300); print('page wider than the phone by', pg.evaluate('document.documentElement.scrollWidth-innerWidth')); pg.screenshot(path=S / '7_phone.png'); print(errs); b.close()
