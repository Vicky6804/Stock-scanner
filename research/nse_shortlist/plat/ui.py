"""Uses the page like a person: open the algo, run last month's backtest, open a day, open a chart, make a new shortlist algo."""
import sys, time, json
from playwright.sync_api import sync_playwright
S = sys.argv[1]; errs = []
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport=dict(width=1500, height=950)); pg.on('pageerror', lambda e: errs.append('PAGE ' + str(e))); pg.on('console', lambda m: errs.append('CONSOLE ' + m.text) if m.type == 'error' else None)
    pg.goto('http://127.0.0.1:8010/nse#algo'); pg.wait_for_selector('.algo-card'); pg.wait_for_timeout(1500); pg.screenshot(path=f'{S}/1_algos.png')
    cards = pg.locator('.algo-card h3').all_inner_texts(); print('cards', cards)
    pg.locator('.algo-card').first.locator('.play').click(); pg.wait_for_timeout(300); print('note:', pg.inner_text('#b-daily'))
    pg.fill('#b-from', '2026-11-25'); pg.fill('#b-to', '2026-12-24'); pg.dispatch_event('#b-to', 'change'); pg.screenshot(path=f'{S}/2_setup.png')
    t = time.time(); pg.click('#b-start'); seen = []
    while pg.locator('#b-report').is_hidden() and time.time() - t < 240:
        m = pg.inner_text('#b-msg') if pg.locator('#b-msg').is_visible() else ''
        if m and (not seen or seen[-1].split('(')[0] != m.split('(')[0]): seen.append(m)
        if 'err' in (pg.get_attribute('#b-msg', 'class') or ''): print('ERROR', m); break
        pg.wait_for_timeout(250)
    print(f'report after {time.time() - t:.0f}s; progress texts:', seen); pg.wait_for_timeout(400); pg.screenshot(path=f'{S}/3_report.png')
    print('title:', pg.inner_text('#b-report h2')); print([x.replace('\n', ' = ') for x in pg.locator('#b-report .kpi').all_inner_texts()])
    row = pg.locator('.day-row').nth(20); print('day row:', row.inner_text().replace('\t', ' | ')); row.click(); row.scroll_into_view_if_needed(); pg.wait_for_timeout(200); pg.screenshot(path=f'{S}/4_day.png')
    pg.locator('.day-names:not([hidden]) .chip.took').first.click(); pg.wait_for_timeout(4000); print('chart:', pg.inner_text('#c-info')[:160], '|', pg.inner_text('#c-trades')[:160].replace('\n', ' ')); pg.screenshot(path=f'{S}/5_chart.png')
    print('errors', errs); b.close()
