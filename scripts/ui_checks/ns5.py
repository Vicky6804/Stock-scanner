from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':900}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse'); pg.wait_for_timeout(8000)
    print('badge:',pg.inner_text('#rec'))
    pg.select_option('#c-tf','3m'); pg.wait_for_timeout(5000); print('3m:',pg.inner_text('#c-info')[:70])
    pg.select_option('#c-tf','15s'); pg.wait_for_timeout(3000); print('15s:',pg.inner_text('#c-info')[:90])
    pg.click('[data-tab=algo]'); pg.click('#algo-new'); pg.select_option('#a-tf','30s'); print('note:',pg.inner_text('#a-tf-note')[:110])
    print('tf options:',pg.eval_on_selector('#a-tf','e=>[...e.options].map(o=>o.value)')); print('errors',errs); b.close()
