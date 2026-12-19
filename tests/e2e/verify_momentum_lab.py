"""Real-provider browser verification; run against an isolated lifespan-off server.

python tests/e2e/verify_momentum_lab.py --base-url http://127.0.0.1:8010
Requires Playwright and its Chromium browser. Outputs are actual research exports,
not demonstration data. No order or paper-session endpoint is called.
"""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright, Error as BrowserError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    parser.add_argument('--output-dir',default='artifacts/momentum-lab')
    args = parser.parse_args()
    root = args.base_url.rstrip('/')
    output = Path(args.output_dir)
    output.mkdir(parents=True,exist_ok=True)
    failures, evidence = [], {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error: failures.append(str(error)))
        page.goto(root+'/lab#momentum',wait_until='domcontentloaded')
        page.locator('#momentum-form').wait_for(state='visible')
        page.locator('#momentum-metric').select_option('rsi')
        page.locator('#momentum-operator').select_option('gte')
        page.locator('#momentum-threshold').fill('0')
        page.locator('#momentum-trigger').select_option('level')
        for product in ('spot','perpetual'):
            page.locator('#q-product').select_option(product)
            assert page.locator('#momentum-export').is_disabled()
            assert not page.locator('#momentum-hash').inner_text()
            with page.expect_response(lambda r:r.url.endswith('/api/quant/labs/momentum') and r.request.method=='POST',timeout=90000) as pending:
                page.locator('#momentum-run').click()
            response = pending.value
            assert response.status==200,(product,response.status,response.text())
            result = response.json()
            dataset, research = result['dataset'], result['research']
            assert dataset['product']==product
            assert dataset['quality']['missing_count']==0,dataset['quality']
            assert len(dataset['bars'])==250
            assert research['event_count']>0
            assert research['horizon_summary']['20']['selected']['count']>0
            assert research['settings']['dataset']['start']==dataset['start']
            assert research['settings']['dataset']['end']==dataset['end']
            labels = [outcome['label'] for event in research['events'] for outcome in event['outcomes'].values() if outcome['label']]
            assert labels and all(label['cost_adjusted_return_pct']<label['gross_return_pct'] for label in labels)
            page.wait_for_function('!document.querySelector("#momentum-export").disabled')
            assert dataset['dataset_hash'] in page.locator('#momentum-hash').inner_text()
            assert product in page.locator('#momentum-provenance').inner_text()
            with page.expect_download() as downloaded:
                page.locator('#momentum-export').click()
            target = output/(product+'-study.json')
            downloaded.value.save_as(target)
            assert json.loads(target.read_text())['analysis_hash']==result['analysis_hash']
            replay = requests.post(root+'/api/quant/labs/momentum',json=research['settings'],timeout=90)
            replay.raise_for_status()
            assert replay.json()['analysis_hash']==result['analysis_hash']
            evidence[product] = dict(dataset_hash=dataset['dataset_hash'],analysis_hash=result['analysis_hash'],
                events=research['event_count'],bars=len(dataset['bars']),source=dataset['source'])
            print('PASS',product,evidence[product])
        assert evidence['spot']['dataset_hash']!=evidence['perpetual']['dataset_hash']
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':844})
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.locator('#momentum-threshold').fill('1')
        page.locator('#momentum-threshold').press('Tab')
        assert page.locator('#momentum-export').is_disabled()
        assert not page.locator('#momentum-hash').inner_text()
        # Fault injection reuses a genuine prior response. It must never appear
        # after the user changes product during an outstanding study request.
        held = []
        page.route('**/api/quant/labs/momentum',lambda route: held.append(route))
        with page.expect_request('**/api/quant/labs/momentum'):
            page.locator('#momentum-run').click()
        page.locator('#q-product').select_option('spot')
        assert held
        for route in held:
            try:
                route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
            except BrowserError as error:
                if not any(word in str(error).lower() for word in ('aborted','canceled','cancelled')):
                    raise
        page.unroute('**/api/quant/labs/momentum')
        page.wait_for_load_state('networkidle')
        assert page.locator('#momentum-export').is_disabled()
        assert not page.locator('#momentum-hash').inner_text()
        assert not failures,failures
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(provider_mode='real',evidence=evidence,browser_errors=failures),indent=2))
    print('PASS exact exports, frozen-window replay, product isolation, delayed-response race, stale-setting reset and 320px containment')


if __name__=='__main__':
    main()
