from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':900}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse#algo'); pg.wait_for_timeout(6000)
    print('suggestions:', pg.evaluate("document.querySelectorAll('#sym-list option').length"))
    pg.click('text=New Algo'); pg.wait_for_timeout(800)
    pg.click('#a-source [data-v=manual]'); pg.wait_for_timeout(300)
    pg.fill('#a-sym-in','IRFC, tata motors'); pg.press('#a-sym-in','Enter')
    pg.fill('#a-sym-in','ZZZNOTREAL'); pg.press('#a-sym-in','Enter')
    print('chips after typing:', pg.inner_text('#a-chips').replace('✕','').split(), '| msg:', pg.inner_text('#a-msg'))
    print('import options:', pg.evaluate("[...document.querySelectorAll('#a-import option')].map(o=>o.textContent)"))
    pg.select_option('#a-import','dash-scanner'); pg.click('#a-import-add'); pg.wait_for_timeout(300)
    print('chips after scanner import:', len(pg.query_selector_all('#a-chips .chip')))
    pg.locator('#a-sym-note').scroll_into_view_if_needed(); pg.screenshot(path=S+'sym_manual.png')
    pg.click('#a-source [data-v=screener]'); pg.wait_for_timeout(300)
    print('screener options:', pg.evaluate("[...document.querySelectorAll('#a-screener optgroup')].map(g=>g.label+': '+[...g.children].map(o=>o.textContent).join(' | '))"))
    print('errors', errs); b.close()
