"""Order Flow Lab browser acceptance on real Binance data: CVD chart, forward table, tick reconciliation, export, mobile."""
import argparse,json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/orderflow');out.mkdir(parents=True,exist_ok=True);errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:m.type=='error' and errors.append(m.text))
        page.goto(root+'/lab#orderflow');assert page.locator('#q-heading').inner_text()=='Order Flow Lab'
        page.fill('#flow-limit','300')
        with page.expect_response(lambda r:r.url.endswith('/labs/orderflow'),timeout=240000) as r:page.click('#flow-run')
        assert r.value.status==200,r.value.text();data=r.value.json()
        page.wait_for_function("document.querySelector('#flow-chart svg path')")
        assert page.locator('#flow-rows tbody tr').count()==80
        assert data['tick_level']['available'] and not data['tick_level']['truncated'],data['tick_level'].get('reason')
        assert data['tick_level']['max_volume_difference_pct']<0.01,data['tick_level']['max_volume_difference_pct']
        assert page.locator('#flow-tick tbody tr').count()==len(data['tick_level']['reconciliation'])>0
        assert data['research']['forward']['available'] and page.locator('#flow-forward tbody tr').count()==6
        with page.expect_download() as d:page.click('#flow-export')
        assert json.loads(Path(d.value.path()).read_text())['analysis_hash']==data['analysis_hash']
        page.screenshot(path=str(out/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        overflow=page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth');assert not overflow,'horizontal overflow at 320px'
        browser.close()
    assert not errors,errors
    evidence=dict(analysis_hash=data['analysis_hash'],tick_trades=data['tick_level']['trades'],max_diff_pct=data['tick_level']['max_volume_difference_pct'],divergences=data['research']['divergences'])
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS orderflow',evidence)


if __name__=='__main__':main()
