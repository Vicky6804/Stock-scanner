from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':900}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse?symbol=M%26M#chart'); pg.wait_for_timeout(9000)
    print('chart:',pg.inner_text('#c-info')[:70]); print('lists:',pg.inner_text('#watch-lists').replace('\n',' | '))
    print('watch rows:',pg.locator('.watch-row').count(), pg.inner_text('.watch-row >> nth=0').replace('\n',' '))
    pg.screenshot(path=S+'ns_dash.png')
    pg.click('[data-tab=algo]'); pg.click('#algo-new'); pg.click('#a-source [data-v=screener]')
    print('algo screener options:', pg.eval_on_selector('#a-screener','e=>[...e.options].map(o=>o.text).slice(0,5)'))
    d=b.new_page(viewport={'width':1440,'height':900}); d.on('pageerror',lambda e: errs.append(str(e)))
    d.goto('http://127.0.0.1:8010/'); d.wait_for_timeout(6000)
    d.fill('#chart-symbol','TEJASNET'); 
    btn=d.locator('[data-market=indian_stocks]').first
    if btn.count(): btn.click(); d.wait_for_timeout(5000)
    link=d.locator('#nse-test'); print('dashboard link visible:',link.is_visible(), link.get_attribute('href'), link.inner_text() if link.is_visible() else '')
    print('errors',errs); b.close()
