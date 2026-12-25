from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
def run(pg, sel, read, name):
    c=pg.locator(sel); c.scroll_into_view_if_needed(); pg.wait_for_timeout(500)
    box=c.bounding_box(); x,y=box['x']+box['width']*0.5, box['y']+box['height']*0.4
    print(name,'start:',read()); pg.mouse.move(x,y); pg.mouse.wheel(0,-400); pg.wait_for_timeout(300); print(name,'wheel in:',read())
    pg.mouse.down(); pg.mouse.move(x+200,y,steps=10); pg.mouse.up(); pg.wait_for_timeout(300); print(name,'dragged:',read())
    pg.screenshot(path=S+f'z_{name}.png')
    pg.mouse.dblclick(x,y); pg.wait_for_timeout(300); print(name,'reset:',read())
with sync_playwright() as p:
    b=p.chromium.launch(); errs=[]
    q=b.new_page(viewport={'width':1440,'height':900}); q.on('pageerror',lambda e: errs.append('lab '+str(e)))
    q.goto('http://127.0.0.1:8010/lab#data'); q.wait_for_timeout(2500); q.evaluate("document.getElementById('q-request').requestSubmit()"); q.wait_for_timeout(9000)
    run(q,'#q-canvas',lambda: q.inner_text('#q-chart-caption')[:34]+' | '+q.locator('.cz-controls span').inner_text(),'lab')
    d=b.new_page(viewport={'width':1440,'height':900}); d.on('pageerror',lambda e: errs.append('dash '+str(e)))
    d.goto('http://127.0.0.1:8010/'); d.wait_for_timeout(9000)
    print('dash plot hidden:', d.evaluate("document.getElementById('chart-plot').hidden"))
    run(d,'#chart-canvas',lambda: d.locator('.cz-controls span').inner_text()+' | pinned='+str(d.locator('#chart-clear').is_visible()),'dash')
    print('errors',errs); b.close()
