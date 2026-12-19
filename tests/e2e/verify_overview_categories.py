"""Real scan -> overview without categories (explicitly unavailable) and with a declared mapping (UI + API)."""
import argparse,json,time
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/overview-categories');out.mkdir(parents=True,exist_ok=True);errors=[]
    defaults=requests.get(root+'/api/quant/scanner/schema',timeout=30).json()['defaults']
    started=requests.post(root+'/api/quant/scanner/runs',json=dict(defaults,symbols=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','DOGEUSDT']),timeout=60)
    assert started.status_code==202,started.text;scan=started.json()['id']
    for _ in range(120):
        run=requests.get(root+f'/api/quant/scanner/runs/{scan}',timeout=30).json()
        if run['status'] in ('complete','failed'):break
        time.sleep(2)
    assert run['status']=='complete',run.get('error')
    plain=requests.get(root+f'/api/quant/overview/{scan}',timeout=60).json()['category_performance'];assert plain['status']=='unavailable'
    mapping={'Large caps':['BTCUSDT','ETHUSDT'],'Alt L1':['SOLUSDT','BNBUSDT'],'Payments and memes':['XRPUSDT','DOGEUSDT']}
    bad=requests.get(root+f'/api/quant/overview/{scan}',params=dict(categories=json.dumps(mapping)),timeout=60);assert bad.status_code==422
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1280,'height':900})
        page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:m.type=='error' and errors.append(m.text))
        page.goto(root+'/lab#overview');page.evaluate(f"localStorage.setItem('strategy-lab-last-scan','{scan}')")
        page.click('#overview-load');page.wait_for_function("document.querySelector('#overview-category-status').textContent.includes('unavailable')")
        page.click('#overview-category-form summary');page.fill('#overview-categories',json.dumps(mapping));page.fill('#overview-category-source','E2E illustrative grouping')
        page.click('#overview-categories-apply');page.wait_for_function("document.querySelectorAll('#overview-categories-table tbody tr').length===3")
        text=page.locator('#overview-category-status').inner_text();assert 'E2E illustrative grouping' in text
        tiles=page.locator('#overview-heatmap .q-heat-tile');assert tiles.count()==6,tiles.count()
        heat_api=requests.get(root+f'/api/quant/overview/{scan}',timeout=60).json()['heatmap'];valid=[h for h in heat_api if h['return_24h'] is not None]
        assert page.locator('#overview-heatmap .q-heat-missing').count()==6-len(valid)
        first=tiles.first.inner_text().split('\n')[0];assert first==max(valid,key=lambda h:h['return_24h'])['symbol'],first
        terms=page.locator('.q-term').count();assert terms>=5,terms
        tip=page.locator('#overview-correlation th.q-term, .q-term').first.get_attribute('title');assert tip and len(tip)>20
        page.locator('#overview-heatmap').screenshot(path=str(out/'heatmap.png'))
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    api=requests.get(root+f'/api/quant/overview/{scan}',params=dict(categories=json.dumps(mapping),category_source='E2E illustrative grouping'),timeout=60).json()['category_performance']
    evidence=dict(heatmap=[(h['symbol'],h['return_24h']) for h in heat_api],glossary_terms=terms,scan=scan,categories=[(c['category'],c['valid'],c['equal_weight_return_24h']) for c in api['categories']])
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS overview categories',evidence)


if __name__=='__main__':main()
