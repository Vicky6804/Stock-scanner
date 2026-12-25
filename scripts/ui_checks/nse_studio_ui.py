import sys
from playwright.sync_api import sync_playwright
S=sys.argv[1]
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':950})
    errs=[]; pg.on('pageerror',lambda e: errs.append(str(e))); pg.on('console',lambda m: m.type=='error' and errs.append(m.text))
    pg.goto('http://127.0.0.1:8010/nse'); pg.wait_for_timeout(9000)
    print('chart info:',pg.inner_text('#c-info')[:150]); pg.screenshot(path=S+'/ns_chart.png')
    pg.click('[data-tab=algo]'); pg.wait_for_timeout(800); print('algo cards',pg.locator('.algo-card').count()); pg.screenshot(path=S+'/ns_algos.png')
    pg.click('#algo-new'); pg.wait_for_timeout(500)
    pg.fill('#a-name','My EMA test'); pg.click('#a-template [data-v=ma_cross]'); pg.select_option('#a-ma-type','sma'); pg.fill('#a-fast','10'); pg.fill('#a-slow','30')
    pg.fill('#a-sym-in','TCS, sbin'); pg.press('#a-sym-in','Enter'); pg.select_option('#a-tf','15m')
    pg.screenshot(path=S+'/ns_form.png',full_page=True)
    pg.click('#a-test'); pg.wait_for_timeout(1500)
    print('backtest algo:',pg.locator('#b-algo option:checked').inner_text(), '|', pg.inner_text('#b-algo-sum')[:120])
    pg.click('#b-presets [data-d="182"]'); print('limit note:',pg.inner_text('#b-limit')[:100])
    pg.click('#b-start'); pg.wait_for_selector('#b-report:not([hidden]) .kpis',timeout=120000); pg.wait_for_timeout(800)
    print('report kpis:',pg.inner_text('.kpis').replace('\n',' ')[:300]); pg.screenshot(path=S+'/ns_report.png',full_page=True)
    pg.click('#r-back'); pg.wait_for_timeout(1500); print('history rows',pg.locator('.hist-row').count())
    pg.click('[data-tab=screener]'); pg.select_option('#s-pick',label='Above SMA 200, RSI > 50'); pg.wait_for_selector('#s-table tbody tr',timeout=120000); pg.wait_for_timeout(15000)
    print('screener:',pg.inner_text('#s-count')); pg.screenshot(path=S+'/ns_screen.png')
    pg.click('[data-tab=chart]'); pg.select_option('#c-algo',label='MACD · 5 minutes'); pg.wait_for_timeout(6000)
    print('chart w/ algo:',pg.inner_text('#c-info')[:80], '| trades table:', pg.locator('#c-trades tr').count()); pg.screenshot(path=S+'/ns_chart_algo.png')
    print('errors',errs); b.close()
