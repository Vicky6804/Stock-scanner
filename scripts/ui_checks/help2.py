from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/'); pg.wait_for_timeout(4000)
    print('main icons', pg.locator('.help-q').count(), 'buttons with tooltip', pg.locator('button[title]').count())
    pg.goto('http://127.0.0.1:8010/lab'); pg.wait_for_timeout(3000)
    links = pg.evaluate("[...new Set([...document.querySelectorAll('a[href^=\"#\"]')].map(a=>a.getAttribute('href')))]")
    for h in links: pg.goto('http://127.0.0.1:8010/lab' + h); pg.wait_for_timeout(600)
    print('lab icons', pg.locator('.help-q').count(), 'views', len(links))
    tips = pg.evaluate("""[...document.querySelectorAll('.help-q')].map(q=>{const host=q.parentElement;return (host.tagName+': '+[...host.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join('').trim().slice(0,45)+' => '+q.dataset.tip.split('. ').length+' sentences')})""")
    import collections; print('sentence counts:', collections.Counter(t.split('=> ')[1] for t in tips))
    open(OUT + 'tips.txt','w',encoding='utf-8').write('\n'.join(sorted(set(tips))))
    pg.goto('http://127.0.0.1:8010/lab#walk-forward'); pg.wait_for_timeout(1500)
    q = pg.locator('main h2 .help-q:visible').first
    if q.count(): q.scroll_into_view_if_needed(); q.click(force=True); pg.wait_for_timeout(200); print('CLICK TIP:', pg.locator('.help-tip').inner_text()); pg.screenshot(path=OUT + 'labtip.png')
    print('JS errors:', errs); b.close()
