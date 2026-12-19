"""Real browser/API workflow for visual rules, immutable versions and causal replay."""
import argparse
import copy
import json
from pathlib import Path
import re
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright,Error as BrowserError


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-builder');output.mkdir(parents=True,exist_ok=True)
    identifier='builder-verify-'+uuid4().hex[:16];errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(root+'/lab#builder',wait_until='domcontentloaded')
        page.wait_for_function('document.querySelector("#builder-status").textContent.startsWith("Ready.")')
        assert page.locator('#q-request').is_hidden()
        page.locator('#builder-template').select_option('higher_timeframe_trend');page.locator('#builder-template-load').click()
        page.locator('#builder-id').fill(identifier)
        page.locator('#builder-general [data-property="name"]').fill('Visual strategy workflow verification')
        confirmation=page.locator('#builder-rules > section').filter(has=page.locator('h3',has_text=re.compile('^confirmation$')))
        confirmation.get_by_label('Rule feature',exact=True).select_option('ema_50')
        page.get_by_text('Reusable named rule blocks',exact=True).click();page.locator('#builder-add-block').click()
        entry=page.locator('#builder-rules > section').filter(has=page.locator('h3',has_text=re.compile('^entry$')))
        rule=entry.locator(':scope > .builder-rule')
        rule.locator(':scope > .builder-rule-bar select').select_option('all')
        rule.get_by_role('button',name='Add condition',exact=True).click()
        children=rule.locator(':scope > div > .builder-rule')
        children.nth(0).locator(':scope > .builder-rule-bar select').select_option('any')
        children.nth(0).get_by_role('button',name='Add condition',exact=True).click()
        children.nth(0).get_by_label('Rule operator',exact=True).nth(1).select_option('lt')
        children.nth(1).locator(':scope > .builder-rule-bar select').select_option('ref')
        assert children.nth(1).get_by_label('Reusable block reference',exact=True).input_value()=='participation'
        page.get_by_text('Stops, exits and portfolio risk definitions',exact=True).click()
        page.locator('#builder-risk [data-property="stop_loss_pct"]').fill('1.5')
        def save():
            with page.expect_response(lambda r:r.url.endswith('/strategies/versions') and r.request.method=='POST') as response:
                page.locator('#builder-save').click()
            return response.value
        first=save();assert first.status==200,first.text();first=first.json()
        assert first['version']==1 and first['definition']['risk']['stop_loss_pct']=='1.5'
        assert first['definition']['entry']['kind']=='all'
        assert first['definition']['entry']['children'][0]['kind']=='any'
        assert first['definition']['entry']['children'][1]['name']=='participation'
        page.wait_for_function('!document.querySelector("#builder-preview").disabled')
        repeat=save();assert repeat.json()['idempotent'] is True
        page.wait_for_function('!document.querySelector("#builder-preview").disabled')
        with page.expect_response(lambda r:r.url.endswith('/preview') and r.request.method=='POST',timeout=120000) as pending:
            page.locator('#builder-preview').click()
        assert pending.value.status==200,pending.value.text();preview=pending.value.json()
        assert preview['counts']==dict(passed=250,rejected=0,unknown=0),preview['counts']
        page.wait_for_function('!document.querySelector("#builder-export-preview").disabled')
        assert 'participation' in page.locator('#builder-entry-evidence').inner_text()
        assert page.locator('#builder-preview-table tbody tr').count()==250
        page.locator('#builder-decision').select_option(index=0)
        for button,filename in [('builder-export','definition.json'),('builder-export-preview','preview.json')]:
            with page.expect_download() as download:page.locator('#'+button).click()
            download.value.save_as(output/filename)
        exported=json.loads((output/'definition.json').read_text());assert exported['content_hash']==first['content_hash']
        replay=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/preview',json=dict(dataset=preview['settings']),timeout=120)
        replay.raise_for_status();assert replay.json()['evaluation_hash']==preview['evaluation_hash']
        page.locator('#builder-general [data-property="name"]').fill('Visual version two')
        assert page.locator('#builder-preview').is_disabled() and page.locator('#builder-export-preview').is_disabled()
        second=save();assert second.status==200 and second.json()['version']==2
        second=second.json();external=copy.deepcopy(second['definition']);external['name']='Concurrent external edit'
        response=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,expected_parent_hash=second['content_hash'],definition=external),timeout=30)
        response.raise_for_status();assert response.json()['version']==3
        page.locator('#builder-general [data-property="name"]').fill('Preserve this stale draft')
        conflict=save();assert conflict.status==409
        assert page.locator('#builder-general [data-property="name"]').input_value()=='Preserve this stale draft'
        old=requests.get(root+f'/api/quant/strategies/{identifier}/versions/1',timeout=30);old.raise_for_status();assert old.json()['definition']==first['definition']
        page.locator('#builder-refresh').click();page.locator('#builder-saved').select_option(identifier)
        page.wait_for_function('document.querySelector("#builder-version").dataset.strategy===document.querySelector("#builder-saved").value && [...document.querySelector("#builder-version").options].some(o=>o.value==="3")')
        page.locator('#builder-version').select_option('1');page.locator('#builder-load').click()
        page.wait_for_function('document.querySelector("#builder-identity").textContent.startsWith("Loaded ")')
        assert page.locator('#builder-general [data-property="name"]').input_value()==first['definition']['name']
        page.locator('#builder-clone').click();assert page.locator('#builder-preview').is_disabled()
        with page.expect_response(lambda r:r.url.endswith('/strategies/validate') and r.request.method=='POST') as imported:
            page.locator('#builder-import').set_input_files(str(output/'definition.json'))
        assert imported.value.status==200
        page.wait_for_function('document.querySelector("#builder-identity").textContent.startsWith("Validated imported")')
        page.locator('#builder-id').fill(identifier+'-import');roundtrip=save();assert roundtrip.status==200
        assert roundtrip.json()['content_hash']==first['content_hash']
        page.wait_for_function('!document.querySelector("#builder-preview").disabled')
        held=[];page.route('**/preview',lambda route:held.append(route))
        with page.expect_request('**/preview'):page.locator('#builder-preview').click()
        page.locator('#builder-general [data-property="name"]').fill('Newer draft survives late replay')
        for route in held:
            try:route.fulfill(status=200,content_type='application/json',body=json.dumps(preview))
            except BrowserError as error:
                if not any(word in str(error).lower() for word in ['abort','cancel']):raise
        assert held;page.unroute('**/preview');page.wait_for_load_state('networkidle')
        assert page.locator('#builder-export-preview').is_disabled()
        assert not page.locator('#builder-preview-source').inner_text()
        # A late validated import cannot overwrite a new visual edit.
        page.get_by_text('Advanced JSON import and editing',exact=True).click();page.locator('#builder-json').fill(json.dumps(first['definition']))
        held=[];page.route('**/strategies/validate',lambda route:held.append(route))
        with page.expect_request('**/strategies/validate'):page.locator('#builder-json-apply').click()
        page.locator('#builder-general [data-property="name"]').fill('Newer visual edit survives late import')
        for route in held:route.fulfill(status=200,content_type='application/json',body=json.dumps(dict(definition=first['definition'])))
        assert held;page.unroute('**/strategies/validate');page.wait_for_load_state('networkidle')
        assert page.locator('#builder-general [data-property="name"]').input_value()=='Newer visual edit survives late import'
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        assert not errors,errors
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(provider='real',strategy_id=identifier,versions=3,
        content_hash=first['content_hash'],evaluation_hash=preview['evaluation_hash'],decisions=250,browser_errors=errors),indent=2))
    print('PASS visual nested rules/blocks, risk edits, versions/conflict, real replay, export/import, history, clone, races and 320px containment')


if __name__=='__main__':main()
