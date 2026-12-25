import sys
from playwright.sync_api import sync_playwright
S=sys.argv[1]
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':2600})
    errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse#algo'); pg.wait_for_timeout(4000)
    pg.click('#algo-new'); pg.click('#a-template [data-v=custom]'); pg.wait_for_timeout(400)
    print('macd visible?', pg.is_visible('#a-mf'), '| rule rows', pg.locator('#algo-form .rule').count())
    pg.screenshot(path=S+'/ns_custom.png')
    print(errs); b.close()
