"""Browser acceptance for the Trade Journal: entries, append-only notes, tag filter and comparison."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/trade-journal');output.mkdir(parents=True,exist_ok=True)
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#journal',wait_until='domcontentloaded')
        assert page.locator('#q-heading').inner_text()=='Trade Journal'
        page.wait_for_function('[...document.querySelectorAll("#journal-target option")].some(o=>o.value.startsWith("backtest:"))')
        value=page.evaluate('[...document.querySelectorAll("#journal-target option")].find(o=>o.value.startsWith("backtest:")).value')
        page.locator('#journal-target').select_option(value)
        with page.expect_response(lambda r:'/journal/backtest/' in r.url) as pending:page.locator('#journal-load').click()
        body=pending.value.json();assert pending.value.status==200
        page.wait_for_function('document.querySelector("#journal-status").textContent.includes("fills")')
        rows=page.locator('#journal-entries tbody tr').count();assert rows==len(body['entries'])
        if rows:
            page.locator('#journal-entries tbody tr').first.locator('button').click()
            assert page.locator('#journal-item').input_value().startswith('fill:')
        page.locator('#journal-new-tags').fill('e2e-verification');page.locator('#journal-note').fill('Automated browser acceptance note')
        with page.expect_response(lambda r:r.url.endswith('/journal/notes')) as saved:page.locator('#journal-save').click()
        assert saved.value.status==200,saved.value.text()
        page.wait_for_function('[...document.querySelectorAll("#journal-tags option")].some(o=>o.value==="e2e-verification")')
        page.locator('#journal-tags').select_option('e2e-verification')
        page.wait_for_function('document.querySelector("#journal-tags").value==="e2e-verification"')
        boxes=page.locator('#journal-compare-list input')
        if boxes.count()>=2:
            boxes.nth(0).check();boxes.nth(1).check()
            with page.expect_response(lambda r:r.url.endswith('/journal/compare')) as compared:page.locator('#journal-compare').click()
            assert compared.value.status==200;page.wait_for_function('document.querySelectorAll("#journal-comparison tbody tr").length===2')
        page.set_viewport_size({'width':320,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'journal-mobile.png'),full_page=True)
        assert not errors,errors
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(status='passed',target=value,entries=rows,js_errors=errors),indent=2))
    print('PASS journal',value,rows)


if __name__=='__main__':main()
