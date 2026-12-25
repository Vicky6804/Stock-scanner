"""Opens a saved shortlist report and an old report, in both themes, and the chart shortcut on a shortlist strategy."""
import sys
from playwright.sync_api import sync_playwright
S = sys.argv[1]; errs = []
def history(pg, name):
    pg.goto('about:blank'); pg.goto('http://127.0.0.1:8010/nse#backtest'); pg.wait_for_selector('#b-hist-btn', state='visible', timeout=30000); pg.click('#b-hist-btn')
    pg.wait_for_selector('.hist-row'); pg.wait_for_timeout(300); return pg.locator('.hist-row', has_text=name).first
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport=dict(width=1500, height=950)); pg.set_default_timeout(15000); pg.on('pageerror', lambda e: errs.append('PAGE ' + str(e))); pg.on('console', lambda m: errs.append('CONSOLE ' + m.text) if m.type == 'error' else None)
    row = history(pg, 'Quiet base start'); pg.screenshot(path=f'{S}/7_history.png'); print('history row:', row.inner_text().replace('\n', ' | ')); row.locator('h4').click()
    pg.wait_for_selector('#b-report .day-row'); pg.wait_for_timeout(500); pg.screenshot(path=f'{S}/8_report_dark.png')
    print('title:', pg.inner_text('#b-report h2').replace('\n', ' '))
    print('results block:', pg.locator('#b-report .tested').first.inner_text().replace('\n', ' | ') if pg.locator('#b-report .tested').count() else 'MISSING')
    rows = pg.locator('.day-row'); print('days', rows.count()); last = rows.nth(rows.count() - 1); last.click(); pg.wait_for_timeout(300); box = pg.locator('.day-names:not([hidden])').bounding_box(); print('opened list is on screen:', bool(box and box['y'] >= 0 and box['y'] + box['height'] <= 951), box); pg.screenshot(path=f'{S}/9_day_dark.png')
    pg.click('#theme'); pg.wait_for_timeout(300); pg.screenshot(path=f'{S}/10_day_light.png'); pg.evaluate("document.querySelector('#b-report').scrollIntoView()"); pg.wait_for_timeout(200); pg.screenshot(path=f'{S}/11_report_light.png')
    pg.goto('about:blank'); pg.goto('http://127.0.0.1:8010/nse#algo'); pg.wait_for_selector('.algo-card', state='visible', timeout=30000); pg.wait_for_timeout(500); pg.screenshot(path=f'{S}/12_cards_light.png')
    card = pg.locator('.algo-card').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=chart]').click(); pg.wait_for_timeout(3500); print('chart opened on:', pg.input_value('#c-symbol'), '|', pg.inner_text('#c-info')[:90])
    row = history(pg, 'Renamed test'); row.locator('h4').click(); pg.wait_for_timeout(1200); print('old report still opens:', pg.inner_text('#b-report h2').replace('\n', ' '), '| daily table rows:', pg.locator('.day-row').count())
    print('errors', errs); b.close()
