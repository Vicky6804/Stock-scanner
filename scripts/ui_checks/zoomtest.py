from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
def hint(pg): return pg.locator('.cz-controls span').first.inner_text()
with sync_playwright() as p:
    b=p.chromium.launch(); errs=[]
    # NSE studio
    pg=b.new_page(viewport={'width':1440,'height':900}); pg.on('pageerror',lambda e: errs.append('nse:'+str(e)))
    pg.goto('http://127.0.0.1:8010/nse?symbol=RELIANCE#chart'); pg.wait_for_timeout(8000)
    box=pg.locator('#c-canvas').bounding_box(); cx,cy=box['x']+box['width']*0.5, box['y']+box['height']*0.3
    print('nse start:',hint(pg)); pg.mouse.move(cx,cy); pg.mouse.wheel(0,-300); pg.wait_for_timeout(300); print('nse wheel in:',hint(pg))
    pg.mouse.down(); pg.mouse.move(cx+200,cy,steps=8); pg.mouse.up(); pg.wait_for_timeout(300); print('nse after drag:',hint(pg))
    pg.locator('.cz-controls button').nth(1).click(); print('nse + button:',hint(pg))
    pg.screenshot(path=S+'z_nse.png'); pg.mouse.dblclick(cx,cy); pg.wait_for_timeout(300); print('nse dblclick reset:',hint(pg))
    # dashboard
    d=b.new_page(viewport={'width':1440,'height':900}); d.on('pageerror',lambda e: errs.append('dash:'+str(e)))
    d.goto('http://127.0.0.1:8010/'); d.wait_for_timeout(9000)
    box=d.locator('#chart-canvas').bounding_box(); cx,cy=box['x']+box['width']*0.5, box['y']+box['height']*0.4
    print('dash start:',hint(d)); d.mouse.move(cx,cy); d.mouse.wheel(0,-400); d.wait_for_timeout(300); print('dash wheel in:',hint(d))
    before=d.inner_text('#chart-cursor')[:40]; d.mouse.down(); d.mouse.move(cx+150,cy,steps=8); d.mouse.up(); d.wait_for_timeout(300)
    print('dash drag:',hint(d),'| pinned?', d.locator('#chart-clear').is_visible())
    d.screenshot(path=S+'z_dash.png')
    # lab
    q=b.new_page(viewport={'width':1440,'height':900}); q.on('pageerror',lambda e: errs.append('lab:'+str(e)))
    q.goto('http://127.0.0.1:8010/lab#data'); q.wait_for_timeout(2500); q.evaluate("document.getElementById('q-request').requestSubmit()"); q.wait_for_timeout(9000)
    box=q.locator('#q-canvas').bounding_box(); cx,cy=box['x']+box['width']*0.5, box['y']+box['height']*0.4
    cap=lambda: q.inner_text('#q-chart-caption')[:40]
    print('lab start:',cap()); q.mouse.move(cx,cy); q.mouse.wheel(0,-400); q.wait_for_timeout(300); print('lab wheel in:',cap())
    q.mouse.down(); q.mouse.move(cx+150,cy,steps=8); q.mouse.up(); q.wait_for_timeout(300); print('lab drag:',hint(q))
    q.mouse.dblclick(cx,cy); q.wait_for_timeout(300); print('lab reset:',cap())
    print('errors',errs); b.close()
