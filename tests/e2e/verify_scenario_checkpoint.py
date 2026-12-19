"""Verify immutable conditional-scenario evidence on main after restart."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-scenarios')
    job=json.loads((output/'experiment.json').read_text());prior=json.loads((output/'verification.json').read_text());study_id=job['study_id']
    response=requests.get(root+'/api/quant/validation/studies/'+study_id+'/scenarios/'+job['request_id'],timeout=30)
    assert response.status_code==200,response.text;assert response.json()==job;errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#scenarios',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#scenario-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#scenario-study').select_option(study_id);page.locator('#scenario-study-load').click()
        page.wait_for_function('document.querySelector("#scenario-jobs").options.length===2')
        page.locator('#scenario-jobs').select_option(job['request_id']);page.locator('#scenario-job-load').click()
        page.wait_for_function('(id)=>!document.querySelector("#scenario-result").hidden && document.querySelector("#scenario-fingerprint").textContent.includes(id)',arg=job['request_id'])
        assert page.locator('#scenario-fan svg circle').count()==41
        assert page.locator('#scenario-audit tbody tr').count()==50
        page.locator('#scenario-display').select_option('1');assert 'gaussian_ar1' in page.locator('#scenario-method-status').inner_text()
        with page.expect_download() as download:page.locator('#scenario-export').click()
        download.value.save_as(output/'main-export.json');assert json.loads((output/'main-export.json').read_text())==job
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=120000) as response:
            page.locator('#scenario-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['methods_recomputed']==2
        page.wait_for_function('document.querySelector("#scenario-status").textContent.startsWith("Scenario replay verified")')
        page.screenshot(path=str(output/'main-desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        page.wait_for_function('Number(document.querySelector("#scenario-fan svg").getAttribute("viewBox").split(" ")[2])<400')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'main-mobile.png'),full_page=True)
        page.locator('#scenario-jobs').select_option(prior['unavailable_job_id']);page.locator('#scenario-job-load').click()
        page.wait_for_function('(id)=>!document.querySelector("#scenario-result").hidden && document.querySelector("#scenario-fingerprint").textContent.includes(id)',arg=prior['unavailable_job_id'])
        assert 'unavailable' in page.locator('#scenario-method-status').inner_text()
        assert page.locator('#scenario-fan svg').count()==0 and page.locator('#scenario-audit tbody tr').count()==0
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed_main',study_id=study_id,job_id=job['request_id'],browser_errors=errors,
        checks=['Persisted exact scenario audit','Bootstrap and AR1 charts after restart','Full audit pagination available','Exact export',
            'Two methods replayed without source re-execution','Responsive 320px charts','Unavailable state clears prior plots','Final remains sealed'])
    (output/'main-verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
