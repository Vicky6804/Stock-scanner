from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':1440,'height':1100}); logs=[]
    pg.on('request', lambda r: logs.append(r.method+' '+r.url) if 'settings' in r.url else None)
    pg.goto('http://127.0.0.1:8011/nse/paper-admin'); pg.wait_for_timeout(2500)
    pg.select_option('#s-lev','4')
    print('read() lev via form:', pg.input_value('#s-lev'))
    btn=pg.locator('#settings button[type=submit]'); print('buttons:', btn.count(), btn.is_visible())
    btn.click(); print('msg immediately:', repr(pg.inner_text('#s-msg'))); pg.wait_for_timeout(1500); print('msg later:', repr(pg.inner_text('#s-msg')))
    print(logs)
    b.close()
