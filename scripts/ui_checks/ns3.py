from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    answers=iter(['Renamed test','TP 1%, 15 min'])
    pg.on('dialog',lambda d: d.accept(next(answers)))
    pg.goto('http://127.0.0.1:8010/nse#backtest'); pg.wait_for_timeout(4000)
    pg.click('#b-hist-btn'); pg.wait_for_timeout(1500)
    print(pg.inner_text('#b-history h2'))
    pg.click('.hist-row [data-a=ren]'); pg.wait_for_timeout(1500)
    print(pg.inner_text('.hist-row').replace('\n',' | ')[:120]); print('errors',errs); b.close()
