from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
import json
from playwright.sync_api import sync_playwright
S=OUT
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1000}); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/nse#algo'); pg.wait_for_timeout(5000)
    pg.evaluate("fetch('/api/nse/algos').then(r=>r.json()).then(l=>Promise.all(l.filter(a=>a.name==='QA settings check').map(a=>fetch('/api/nse/algos/'+a.id,{method:'DELETE'}))))"); pg.reload(); pg.wait_for_timeout(4000)
    pg.click('text=New Algo'); pg.wait_for_timeout(600)
    pg.fill('#a-name','QA settings check')
    pg.click('#a-template [data-v=ma_cross]'); pg.select_option('#a-ma-type','sma'); pg.fill('#a-fast','5'); pg.fill('#a-slow','13')
    pg.evaluate("document.querySelectorAll('#algo-form details').forEach(d=>d.open=true)"); pg.check('#a-trend'); pg.select_option('#a-trend-type','ema'); pg.fill('#a-trend-n','50'); pg.check('#a-vwapf'); pg.uncheck('#a-opp')
    pg.click('#a-source [data-v=manual]'); pg.click('#a-sym-clear'); pg.fill('#a-sym-in','SBIN, ICICIBANK'); pg.press('#a-sym-in','Enter')
    pg.select_option('#a-tf','15m'); pg.select_option('#a-dir','long'); pg.select_option('#a-qmode','capital'); pg.fill('#a-cap','200000'); pg.fill('#a-alloc','40'); pg.select_option('#a-lev','3')
    pg.check('#a-tfilter'); pg.fill('#a-from','10:00'); pg.fill('#a-to','13:30')
    def lv(name, on, unit, val):
        l=pg.locator(f'.lv[data-lv="{name}"]'); c=l.locator('input[type=checkbox]')
        if c.count(): c.set_checked(on)
        l.locator('select').select_option(unit); l.locator('input[type=number]').fill(str(val))
    lv('take_profit',True,'points',6); lv('stop_loss',True,'percent',0.8); lv('trailing_stop',True,'percent',0.6); lv('exit_slippage',True,'points',0.1)
    pg.fill('#a-sq','15:05')
    for k,v in (('a-maxloss',1500),('a-maxtrades',3),('a-reentry',4)):
        pg.check(f'[data-opt="{k}"]'); pg.fill(f'#{k}',str(v))
    pg.select_option('#a-pyr','1')
    sent=pg.evaluate('readAlgo()') if pg.evaluate('typeof readAlgo')=='function' else None
    pg.click('#algo-form button:has-text("Save")'); pg.wait_for_timeout(1500)
    print('save msg:', pg.inner_text('#a-msg') if pg.locator('#a-msg').is_visible() else '(form closed)')
    stored=[a for a in json.loads(pg.evaluate("fetch('/api/nse/algos').then(r=>r.text())")) if a['name']=='QA settings check'][0]
    chk={'timeframe':'15m','direction':'long','capital':200000,'allocation_pct':40,'leverage':3,'time_filter':True,'time_from':'10:00','time_to':'13:30',
         'squareoff':'15:05','max_loss_day':1500,'max_trades_day':3,'reentry_block':4,'pyramid':1,'symbols':['SBIN','ICICIBANK'],'symbol_source':'manual',
         'take_profit':{'enabled':True,'unit':'points','value':6},'stop_loss':{'enabled':True,'unit':'percent','value':0.8},'trailing_stop':{'enabled':True,'unit':'percent','value':0.6},
         'exit_slippage':{'enabled':True,'unit':'points','value':0.1},'max_profit_day':None}
    bad={k:(stored[k],v) for k,v in chk.items() if stored[k]!=v}
    st=stored['strategy']; sbad={k:(st[k],v) for k,v in dict(template='ma_cross',ma_type='sma',fast=5,slow=13,trend_filter=True,trend_type='ema',trend_period=50,vwap_filter=True,exit_on_opposite=False).items() if st[k]!=v}
    print('stored mismatches:', bad, sbad)
    # reload page, reopen, compare form state
    pg.reload(); pg.wait_for_timeout(5000)
    pg.click('.tabs [data-tab=algo]'); pg.wait_for_timeout(500)
    card=pg.locator('.algo-card', has_text='QA settings check').first; card.locator('.menu .icon-btn').click(); card.locator('[data-act=edit]').click(); pg.wait_for_timeout(800)
    vals=pg.evaluate("""()=>({name:a=document.getElementById('a-name').value, tf:document.getElementById('a-tf').value, cap:document.getElementById('a-cap').value,
      from:document.getElementById('a-from').value, sq:document.getElementById('a-sq').value, reentry:document.getElementById('a-reentry').value,
      reentryOn:document.querySelector('[data-opt="a-reentry"]').checked, maxprofitOn:document.querySelector('[data-opt="a-maxprofit"]').checked,
      tsl:document.querySelector('.lv[data-lv="trailing_stop"] input[type=checkbox]').checked, opp:document.getElementById('a-opp').checked,
      chips:[...document.querySelectorAll('#a-chips .chip')].map(c=>c.firstChild.textContent)})""")
    print('reopened form:', vals)
    pg.screenshot(path=S+'e2e_form.png')
    # backtest via Backtest tab using the saved algo
    pg.click('.tabs [data-tab=backtest]'); pg.wait_for_timeout(1000)
    pg.select_option('#b-algo', stored['id']); pg.fill('#b-from','2026-11-01'); pg.fill('#b-to','2026-12-22')
    pg.click('#b-start'); pg.wait_for_selector('#b-report:not([hidden]) .used', timeout=240000); pg.wait_for_timeout(800)
    print('settings card:', pg.inner_text('.used').replace('\n',' | ')[:900])
    print('reasons:', pg.inner_text('table.reasons').replace('\n',' | '))
    rows=pg.locator('td.why'); print('first 4 trade explanations:'); [print('  -', rows.nth(i).inner_text().replace('\n',' // ')) for i in range(min(4, rows.count()))]
    pg.locator('table.reasons').scroll_into_view_if_needed(); pg.screenshot(path=S+'e2e_report.png')
    print('id', stored['id']); print('errors', errs); b.close()
