from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
import json
from playwright.sync_api import sync_playwright
S=OUT
B='http://127.0.0.1:8011'
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1100}); errs=[]
    pg.on('pageerror',lambda e: errs.append(str(e))); pg.on('dialog', lambda d: d.accept())
    pg.goto(B+'/nse#algo'); pg.wait_for_timeout(4000)
    pg.evaluate("fetch('/api/nse/algos').then(r=>r.json()).then(l=>Promise.all(l.filter(a=>a.name.startsWith('QA charges')).map(a=>fetch('/api/nse/algos/'+a.id,{method:'DELETE'}))))"); pg.reload(); pg.wait_for_timeout(4000)
    pg.click('text=New Algo'); pg.wait_for_timeout(800)
    print('default charges ui:', pg.is_checked('#a-charges [data-c=enabled]'), pg.input_value('#a-charges [data-c=brokerage]'), pg.is_checked('#a-charges [data-c=statutory]'))
    pg.fill('#a-name','QA charges flat'); pg.click('#a-source [data-v=manual]'); pg.click('#a-sym-clear'); pg.fill('#a-sym-in','RELIANCE'); pg.press('#a-sym-in','Enter')
    pg.select_option('#a-charges [data-c=brokerage]','flat'); pg.fill('#a-charges [data-c=brokerage_value]','10'); pg.uncheck('#a-charges [data-c=statutory]'); pg.wait_for_timeout(800)
    print('preview:', pg.inner_text('#a-charges .ch-table tbody').replace('\n',' | ').replace('\t',' '))
    pg.locator('#a-charges').scroll_into_view_if_needed(); pg.screenshot(path=S+'algo_charges.png')
    pg.click('#algo-form button[type=submit]'); pg.wait_for_timeout(1500)
    algos=json.loads(pg.evaluate("fetch('/api/nse/algos').then(r=>r.text())")); a=[x for x in algos if x['name']=='QA charges flat'][0]
    print('stored charges:', a['charges'])
    # reopen
    card=pg.locator('.algo-card', has_text='QA charges flat').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=edit]').click(); pg.wait_for_timeout(900)
    print('reopened:', pg.is_checked('#a-charges [data-c=enabled]'), pg.input_value('#a-charges [data-c=brokerage]'), pg.input_value('#a-charges [data-c=brokerage_value]'), pg.is_checked('#a-charges [data-c=statutory]'))
    # backtest through the UI
    pg.click('.tabs [data-tab=backtest]'); pg.wait_for_timeout(800); pg.select_option('#b-algo', a['id']); pg.fill('#b-from','2026-11-20'); pg.fill('#b-to','2026-12-22')
    pg.click('#b-start'); pg.wait_for_selector('#b-report:not([hidden]) .used', timeout=240000); pg.wait_for_timeout(800)
    print('settings card charges:', [l for l in pg.inner_text('.used').split('\n')][-1])
    print('charges card:', pg.locator('.card', has_text='Charges paid').first.inner_text().replace('\n',' | ').replace('\t',' '))
    bt=json.loads(pg.evaluate("fetch('/api/nse/backtests').then(r=>r.text())")); r=[x for x in bt if x['name']=='QA charges flat'][0]
    full=json.loads(pg.evaluate(f"fetch('/api/nse/backtests/{r['id']}').then(r=>r.text())"))
    tr=full['trades']; print('trades', len(tr), '| every trade charges == 20:', all(abs(t['charges']-20)<1e-9 for t in tr), '| net == gross - 20:', all(abs(t['net']-(t['gross']-20))<0.011 for t in tr))
    print('source:', full['source'])
    pg.locator('.card', has_text='Charges paid').first.scroll_into_view_if_needed(); pg.screenshot(path=S+'bt_charges.png')
    print('ids', a['id'], r['id']); print('errors', errs); b.close()
