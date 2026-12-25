from pathlib import Path
from playwright.sync_api import sync_playwright
S = Path(__file__).resolve().parent
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport=dict(width=420, height=1400)); pg.goto('http://127.0.0.1:8011/nse#algo'); pg.wait_for_selector('.algo-card'); over = lambda: pg.evaluate('document.documentElement.scrollWidth-innerWidth'); print('closed', over()); pg.locator('.algo-card summary').first.click(); pg.wait_for_timeout(200); print('open', over()); pg.locator('.algo-card').first.scroll_into_view_if_needed(); pg.screenshot(path=S / '7_phone.png'); b.close()
