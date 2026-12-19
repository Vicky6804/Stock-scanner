"""Persisted stress-v2 audits, actual ledger replay and context on main."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/execution-stress')
    job=json.loads((output/'experiment.json').read_text(encoding='utf-8'));prior=json.loads((output/'verification.json').read_text(encoding='utf-8'))
    assert job['engine']=='frozen-execution-stress/2';study_id=job['study_id'];response=requests.get(root+'/api/quant/validation/studies/'+study_id+'/stress/'+job['request_id'],timeout=30)
    assert response.status_code==200,response.text;assert response.json()==job;errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#stress',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#stress-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#stress-study').select_option(study_id);page.locator('#stress-study-load').click()
        page.wait_for_function('document.querySelector("#stress-jobs").options.length===2')
        page.locator('#stress-jobs').select_option(job['request_id']);page.locator('#stress-job-load').click()
        page.wait_for_function('!document.querySelector("#stress-result").hidden && document.querySelector("#stress-cases tbody")?.rows.length===9')
        assert page.locator('#stress-context-panel').is_visible();assert page.locator('#stress-context tbody tr').count()==4
        assert 'reconciles to source' in page.locator('#stress-context-source').inner_text()
        page.locator('#stress-display').select_option('2')
        page.wait_for_function('(hash)=>document.querySelector("#stress-case-metrics").textContent.includes(hash)',arg=job['result']['cases'][1]['run_hash'])
        assert page.locator('#stress-equity svg polyline').count()==2
        with page.expect_download() as download:page.locator('#stress-export').click()
        download.value.save_as(output/'main-export.json');assert json.loads((output/'main-export.json').read_text(encoding='utf-8'))==job
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#stress-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['cases_verified']==8
        page.wait_for_function('document.querySelector("#stress-status").textContent.startsWith("Stress replay verified")')
        page.screenshot(path=str(output/'main-desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        page.wait_for_function('Number(document.querySelector("#stress-equity svg").getAttribute("viewBox").split(" ")[2])<400')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.screenshot(path=str(output/'main-mobile.png'),full_page=True)
        page.locator('#stress-jobs').select_option(prior['missing_regime_job_id']);page.locator('#stress-job-load').click()
        page.wait_for_function('(id)=>document.querySelector("#stress-fingerprint").textContent.includes(id)',arg=prior['missing_regime_job_id'])
        assert 'regime_evidence_unavailable' in page.locator('#stress-cases').inner_text()
        assert 'unknown native periods' in page.locator('#stress-context-source').inner_text()
        page.locator('#stress-display').select_option('2')
        page.wait_for_function('!document.querySelector("#stress-case-export").disabled')
        assert '0 known' in page.locator('#stress-case-metrics').inner_text()
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed_main',study_id=study_id,job_id=job['request_id'],browser_errors=errors,
        checks=['Persisted exact stress-v2 audit','Original baseline prior-open regime reconciliation','Actual case equity overlay',
            'Exact UTF-8 export after restart','Eight cases re-executed and replayed','Responsive320px chart','Unknown regime history remains explicit','Final remains sealed'])
    (output/'main-verification.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary))


if __name__=='__main__':main()
