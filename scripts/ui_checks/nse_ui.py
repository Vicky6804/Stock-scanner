from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/lab#data'); pg.wait_for_timeout(2500)
    pg.select_option('#q-product', 'nse'); pg.wait_for_timeout(300)
    print('symbol', pg.input_value('#q-symbol'), '| interval', pg.input_value('#q-interval'),
          '| enabled intervals', pg.eval_on_selector('#q-interval', 'e=>[...e.options].filter(o=>!o.disabled).map(o=>o.value)'))
    print('note:', pg.inner_text('#q-market-note')[:90])
    print('crypto-only links:', pg.eval_on_selector_all('a.q-crypto-only', 'a=>a.map(x=>x.textContent.trim())'))
    pg.fill('#q-limit', '500'); pg.click('#q-load'); pg.wait_for_timeout(9000)
    print('status:', pg.inner_text('#q-status')[:160])
    pg.screenshot(path=S+'nse_data.png')
    pg.goto('http://127.0.0.1:8010/lab#momentum'); pg.wait_for_timeout(1500)
    if pg.input_value('#q-product') != 'nse': pg.select_option('#q-product', 'nse')
    pg.evaluate("document.getElementById('q-request').requestSubmit()"); pg.wait_for_timeout(15000)
    pg.screenshot(path=S+'nse_momentum.png', full_page=False)
    print('momentum view text:', pg.locator('#q-momentum-view, [id*=momentum]').first.inner_text()[:200].replace('\n',' | '))
    pg.goto('http://127.0.0.1:8010/lab#relative'); pg.wait_for_timeout(1500)
    print('relative symbols/benchmark:', pg.input_value('#relative-symbols'), pg.input_value('#relative-benchmark'))
    pg.select_option('#q-product', 'spot'); pg.wait_for_timeout(300)
    print('back to crypto:', pg.input_value('#q-symbol'), pg.input_value('#relative-benchmark'))
    print('JS errors:', errs); b.close()
