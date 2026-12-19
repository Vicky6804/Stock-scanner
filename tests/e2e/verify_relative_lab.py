"""Real-data fixed-universe ranking workflow, replay and stale-response checks."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright,Error as BrowserError


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    args=parser.parse_args();root=args.base_url.rstrip('/')
    output=Path('artifacts/relative-lab');output.mkdir(parents=True,exist_ok=True)
    errors=[];evidence={}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(root+'/lab#relative',wait_until='domcontentloaded')
        for product in ['spot','perpetual']:
            page.locator('#q-product').select_option(product)
            assert page.locator('#relative-export').is_disabled()
            with page.expect_response(lambda r:r.url.endswith('/labs/cross-sectional') and r.request.method=='POST',timeout=120000) as pending:
                page.locator('#relative-run').click()
            response=pending.value
            assert response.status==200,response.text()
            result=response.json()
            assert result['status']=='ok',result['errors']
            assert result['settings']['dataset']['product']==product
            assert result['research']['eligible_decisions']>100
            assert result['research']['summary']['5']['complete_decisions']>100
            assert len(result['datasets'])==4
            for dataset in result['datasets'].values():
                assert dataset['product']==product and dataset['quality']['missing_count']==0
                assert len(dataset['bars'])==250
            for panel in result['research']['timeline']:
                if panel['eligible']:
                    assert len(panel['rankings'])==3 and panel['excluded']=={}
                    assert all(row['regression_observations']==20 for row in panel['rankings'])
                    assert all(float(row['order_participation_pct'])<=1 for row in panel['rankings'])
            page.wait_for_function('!document.querySelector("#relative-export").disabled')
            assert page.locator('#relative-ranks tbody tr').count()==3
            assert page.locator('#relative-summary tbody tr').count()==3
            with page.expect_download() as download:page.locator('#relative-export').click()
            target=output/(product+'.json');download.value.save_as(target)
            assert json.loads(target.read_text())['analysis_hash']==result['analysis_hash']
            replay=requests.post(root+'/api/quant/labs/cross-sectional',json=result['settings'],timeout=120)
            replay.raise_for_status();assert replay.json()['analysis_hash']==result['analysis_hash']
            evidence[product]=dict(hash=result['analysis_hash'],eligible=result['research']['eligible_decisions'])
            page.locator('#relative-time').select_option(index=0)
            assert page.locator('#relative-ranks tbody tr').count()==3
            page.set_viewport_size({'width':320,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.screenshot(path=str(output/(product+'-mobile.png')),full_page=True)
            page.set_viewport_size({'width':1440,'height':1000})
            print('PASS',product,evidence[product])
        assert evidence['spot']['hash']!=evidence['perpetual']['hash']
        held=[]
        page.route('**/labs/cross-sectional',lambda route:held.append(route))
        with page.expect_request('**/labs/cross-sectional'):page.locator('#relative-run').click()
        page.locator('#q-product').select_option('spot')
        for route in held:
            try:route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
            except BrowserError as error:
                if not any(s in str(error).lower() for s in ['abort','cancel']):raise
        assert held
        page.unroute('**/labs/cross-sectional');page.wait_for_load_state('networkidle')
        assert page.locator('#relative-export').is_disabled()
        assert not page.locator('#relative-provenance').inner_text()
        assert not errors,errors
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(provider='real',evidence=evidence,browser_errors=errors),indent=2))
    print('PASS fixed-universe rankings, products, exports, replay, decision selection, mobile and stale-response rejection')


if __name__=='__main__':main()
