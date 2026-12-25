from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
import json
from playwright.sync_api import sync_playwright
S=OUT
B='http://127.0.0.1:8011'
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1100}); errs=[]
    pg.on('pageerror',lambda e: errs.append(str(e))); pg.on('dialog', lambda d: d.accept())
    pg.goto(B+'/nse/paper-admin'); pg.wait_for_timeout(3000)
    print('status:', pg.inner_text('#a-status').replace('\n',' | ')[:160])
    print('charges preview rows:', pg.locator('#s-charges .ch-table tbody tr').count(), '|', pg.inner_text('#s-charges .ch-table').replace('\n',' | ').replace('\t',' ')[:400])
    pg.screenshot(path=S+'admin_default.png', full_page=True)
    pg.select_option('#s-lev','3'); pg.fill('#s-sq','15:10'); pg.check('#s-short'); pg.select_option('#s-fill','bid_ask')
    pg.check('#s-slip-on'); pg.fill('#s-slip','0.1'); pg.select_option('#s-slip-unit','percent')
    pg.select_option('#s-charges [data-c=brokerage]','flat'); pg.fill('#s-charges [data-c=brokerage_value]','15'); pg.wait_for_timeout(800)
    print('flat ₹15 preview:', pg.inner_text('#s-charges .ch-table tbody').replace('\n',' | ').replace('\t',' '))
    for k,v in (('s-maxloss',1000),('s-maxtrades',3),('s-maxvalue',300000)):
        pg.check(f'[data-opt="{k}"]'); pg.fill(f'#{k}',str(v))
    print('lev hint:', pg.inner_text('#s-lev-hint'))
    pg.click('#settings button[type=submit]'); pg.wait_for_timeout(1200); print('save msg:', pg.inner_text('#s-msg'))
    pg.reload(); pg.wait_for_timeout(2500)
    got=json.loads(pg.evaluate("fetch('/api/nse/paper/settings').then(r=>r.text())"))['settings']
    print('stored:', got)
    print('form after reload:', pg.input_value('#s-lev'), pg.input_value('#s-sq'), pg.is_checked('#s-slip-on'), pg.input_value('#s-slip'), pg.input_value('#s-charges [data-c=brokerage]'), pg.input_value('#s-charges [data-c=brokerage_value]'), pg.input_value('#s-maxloss'), pg.input_value('#s-maxtrades'))
    # validation
    pg.select_option('#s-lev','custom'); pg.fill('#s-lev-custom','30'); pg.click('#settings button[type=submit]'); pg.wait_for_timeout(500); print('bad leverage msg:', pg.inner_text('#s-msg'))
    pg.reload(); pg.wait_for_timeout(2000)
    # paper tab reflects rules; ticket estimate
    pg.goto(B+'/nse#paper'); pg.wait_for_timeout(5000)
    print('rules:', pg.inner_text('#p-rules'))
    row=pg.locator('.watch-row').first; row.hover(); row.locator('.tb-sell').click(); pg.wait_for_timeout(3500)
    pg.fill('#t-qty','10'); pg.wait_for_timeout(1500); print('short estimate:', pg.inner_text('#t-est').replace('\n',' | '))
    pg.select_option('#t-product','CNC'); pg.wait_for_timeout(1500); print('CNC sell warn:', pg.inner_text('#t-est').split('\n')[-1])
    pg.select_option('#t-product','MIS'); pg.wait_for_timeout(800); pg.click('#t-submit'); pg.wait_for_timeout(2000)
    print('toast:', pg.inner_text('#toast'))
    st=json.loads(pg.evaluate("fetch('/api/nse/paper/state').then(r=>r.text())"))
    o=st['orders'][0]; print('order:', o['side'], o['qty'], o['product'], o['status'], 'limit', o['limit_price'], 'blocked', o['blocked'], '| funds available', st['funds']['available'])
    pg.screenshot(path=S+'paper_after.png')
    print('errors', errs); b.close()
