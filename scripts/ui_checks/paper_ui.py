from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1000}); errs=[]
    pg.on('pageerror',lambda e: errs.append(str(e))); pg.on('dialog', lambda d: d.accept())
    pg.goto('http://127.0.0.1:8011/nse#paper'); pg.wait_for_timeout(5000)
    kpi=lambda: pg.inner_text('#p-funds').replace('\n',' | ')[:200]
    print('chip:', pg.inner_text('#p-chip')); print('funds:', kpi())
    # B on first watchlist row
    row=pg.locator('.watch-row').first; sym=row.get_attribute('data-s'); row.hover(); row.locator('.tb-buy').click(); pg.wait_for_timeout(3500)
    print('ticket for', sym, '| name:', pg.inner_text('#t-name'), '| type:', pg.input_value('#t-type'), '| limit:', pg.input_value('#t-price'))
    ltp=float(pg.input_value('#t-price')); pg.fill('#t-qty','10'); pg.fill('#t-price', f'{ltp*0.98:.2f}'); pg.wait_for_timeout(1200)
    print('estimate:', pg.inner_text('#t-est').replace('\n',' | ')); pg.screenshot(path=S+'paper_ticket.png')
    pg.click('#t-submit'); pg.wait_for_timeout(2500)
    print('toast:', pg.inner_text('#toast')); print('funds after limit:', kpi())
    print('orders:', pg.inner_text('#p-orders').replace('\n',' | ')[:300])
    # sell with nothing held
    row.hover(); row.locator('.tb-sell').click(); pg.wait_for_timeout(3000); pg.fill('#t-qty','5'); pg.wait_for_timeout(1200)
    print('sell estimate warn:', pg.inner_text('#t-est').split('\n')[-1]); pg.click('#t-submit'); pg.wait_for_timeout(1500); print('sell msg:', pg.inner_text('#t-msg'))
    pg.click('#t-close')
    # bad tick
    row.hover(); row.locator('.tb-buy').click(); pg.wait_for_timeout(3000); pg.fill('#t-price', '300.03'); pg.click('#t-submit'); pg.wait_for_timeout(1500); print('bad tick msg:', pg.inner_text('#t-msg')); pg.click('#t-close')
    # cancel order
    pg.locator('[data-cancel]').first.click(); pg.wait_for_timeout(1500)
    print('after cancel funds:', kpi()); print('orders:', pg.inner_text('#p-orders').replace('\n',' | ')[:300])
    pg.screenshot(path=S+'paper_tab.png', full_page=False)
    print('errors', errs); b.close()
