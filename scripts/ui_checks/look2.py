from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':900}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse'); pg.wait_for_selector('#d-setups tbody tr',timeout=120000); pg.wait_for_timeout(1500)
    pg.screenshot(path=S+'a2_desk.png')
    for t in ('algo','chart'):
        pg.click(f'.tabs [data-tab={t}]'); pg.wait_for_timeout(5000); pg.screenshot(path=S+f'a2_{t}.png')
    pg.click('#theme'); pg.wait_for_timeout(1200); pg.click('.tabs [data-tab=desk]'); pg.wait_for_timeout(1000); pg.screenshot(path=S+'a2_light.png')
    pg.click('#theme'); print(errs); b.close()
