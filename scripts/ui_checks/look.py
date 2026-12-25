from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
import sys
from playwright.sync_api import sync_playwright
S=OUT
tag=sys.argv[1]
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':900})
    for t in ('desk','chart','algo','paper'):
        pg.goto(f'http://127.0.0.1:8010/nse#{t}'); pg.wait_for_timeout(9000)
        pg.screenshot(path=f'{S}{tag}_{t}.png')
    pg.goto('http://127.0.0.1:8010/nse#desk'); pg.evaluate("document.documentElement.dataset.theme='dark'"); pg.wait_for_timeout(1500); pg.screenshot(path=f'{S}{tag}_dark.png')
    b.close()
