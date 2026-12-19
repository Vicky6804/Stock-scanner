"""Main runtime: frozen real reports, replay and final responsive factor UI."""
import argparse
import json
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/factor-lab');errors=[]
    reports={kind:json.loads((out/(kind+'.json')).read_text(encoding='utf-8')) for kind in ['spot','perpetual']}
    for report in reports.values():
        response=requests.post(root+'/api/quant/labs/factors/replay',json=dict(report=report),timeout=120)
        assert response.status_code==200,response.text;assert response.json()['result_hash']==report['result_hash']
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport=dict(width=1440,height=1000),accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#factors',wait_until='domcontentloaded')
        page.wait_for_function('document.querySelectorAll("#factor-definitions tbody tr").length===11')
        pattern='**/api/quant/labs/factors'
        def handler(saved):
            def respond(route):route.fulfill(status=200,content_type='application/json',body=json.dumps(saved))
            return respond
        for kind,report in reports.items():
            # Real exported data are rendered from an intercepted collection
            # response; the actual main HTTP replay above verifies all sources
            # and calculations without repeating provider requests.
            page.locator('#q-product').select_option(kind)
            page.route(pattern,handler(report))
            page.locator('#factor-run').click()
            page.wait_for_function('(hash)=>document.querySelector("#factor-fingerprint").textContent.includes(hash)',arg=report['result_hash'])
            assert page.locator('#factor-rankings tbody tr').count()==3
            assert page.locator('#factor-decay tbody tr').count()==3
            counts=page.locator('#factor-decay tbody tr td:nth-child(2)').all_text_contents()
            assert len(set(counts))==1
            with page.expect_download() as download:page.locator('#factor-export').click()
            download.value.save_as(out/(kind+'-main-export.json'))
            assert json.loads((out/(kind+'-main-export.json')).read_text(encoding='utf-8'))==report
            page.wait_for_function('!document.querySelector("#factor-replay").disabled');page.locator('#factor-replay').click()
            page.wait_for_function('document.querySelector("#factor-status").textContent.includes("Replay verified")')
            page.unroute(pattern)
        page.set_viewport_size(dict(width=390,height=844))
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert page.locator('#factor-weights').evaluate('(e)=>e.getBoundingClientRect().width>250')
        assert page.locator('#factor-weights').evaluate('(e)=>getComputedStyle(e).backgroundColor!="rgb(255, 255, 255)"')
        page.screenshot(path=str(out/'main-mobile.png'),full_page=True)
        assert not errors,errors;browser.close()
    result=dict(status='passed_main_checkpoint',base_url=root,errors=errors,
        scope='Actual main HTTP provider-free replay of both real frozen product reports; exact export/rendering/IC and matched decay, responsive dark JSON editor, zero JS errors. Collection rendering uses the verified exports; no new provider calls or orders.')
    (out/'main-verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))


if __name__=='__main__':main()
