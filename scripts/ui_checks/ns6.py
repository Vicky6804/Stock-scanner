from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1000}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse'); pg.wait_for_selector('#d-setups tbody tr',timeout=120000); pg.wait_for_timeout(1000)
    print('clock:',pg.inner_text('#d-clock').replace('\n',' | ')); print('bias:',pg.inner_text('#d-bias')[:150])
    print('setups:',pg.locator('#d-setups tbody tr').count())
    pg.locator('[data-calc]').first.click(); pg.wait_for_timeout(1500); print('calc:',pg.inner_text('#k-out').replace('\n',' ')[:260])
    pg.click('#k-log-win'); pg.fill('#g-pnl','-400'); pg.click('#g-add'); pg.wait_for_timeout(300); print('guard:',pg.inner_text('#g-status').replace('\n',' ')[:200])
    pg.screenshot(path=S+'desk.png',full_page=True)
    pg.locator('[data-chart]').first.click(); pg.wait_for_timeout(5000); print('chart:',pg.inner_text('#c-info')[:60])
    print('errors',errs); b.close()
