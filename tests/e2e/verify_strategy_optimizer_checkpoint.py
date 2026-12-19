"""Verify persisted real optimizer evidence after the main server reload.

Reuses the full isolated verifier's exports; creates no studies or strategies.
"""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-optimizer')
    audits={name:json.loads((output/(name+'.json')).read_text()) for name in ('grid','bayesian','stability')}
    study_id=audits['stability']['study_id'];assert all(j['study_id']==study_id for j in audits.values())
    for job in audits.values():
        response=requests.get(root+'/api/quant/validation/studies/'+study_id+'/optimizer/'+job['request_id'],timeout=30)
        assert response.status_code==200,response.text;assert response.json()==job
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#optimizer',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#optimizer-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('document.querySelector("#optimizer-jobs").options.length>=5')
        for name,job in audits.items():
            page.locator('#optimizer-jobs').select_option(job['request_id']);page.locator('#optimizer-job-load').click()
            page.wait_for_function('(id)=>!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-source").textContent.includes(id)',arg=job['request_id'])
            assert page.locator('#optimizer-configurations tbody tr').count()==job['result']['planned_candidates']
            assert page.locator('#optimizer-proposals-panel').is_visible()==(name=='bayesian')
            assert page.locator('#optimizer-stability-panel').is_visible()==(name=='stability')
        assert page.locator('#optimizer-stability tbody tr').count()==3
        assert 'Unavailable' in page.locator('#optimizer-stability-heatmap').inner_text()
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'stability-main-export.json')
        assert json.loads((output/'stability-main-export.json').read_text())==audits['stability']
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['configurations_verified']==3
        page.wait_for_function('document.querySelector("#optimizer-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'stability-main-desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'stability-main-mobile.png'),full_page=True)
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed_main',study_id=study_id,source='Existing real frozen-data grid/Bayesian/stability audits',
        checks=['Main persisted exact jobs','Correct independent panels','Complete stability coverage table','Missing-cell heatmap',
            'Exact export after reload','Three-candidate stored-data replay','320px no overflow','Final segment remains sealed'],browser_errors=errors)
    (output/'main-verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
