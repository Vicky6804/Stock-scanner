from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1000}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse?symbol=RELIANCE#chart'); pg.wait_for_timeout(7000)
    pg.click('.more-ind summary')
    for x in ('supertrend','levels','orb','adx'): pg.check(f'[data-extra={x}]'); pg.wait_for_timeout(2500)
    pg.click('.more-ind summary'); pg.wait_for_timeout(1500); pg.screenshot(path=S+'ind_chart.png')
    pg.click('[data-tab=algo]'); pg.click('#algo-new'); pg.click('#a-template [data-v=custom]')
    r=pg.locator('#algo-form .rule').first; r.locator('.k').first.select_option('supertrend'); pg.wait_for_timeout(200)
    print('st operand: period',r.locator('.p').first.input_value(),'mult',r.locator('.m').first.input_value(), 'mult visible', r.locator('.m').first.is_visible())
    pg.fill('#a-name','ST custom'); pg.click('#a-test'); pg.wait_for_timeout(1500); print('summary:',pg.inner_text('#b-algo-sum')[:90])
    print('errors',errs); b.close()
