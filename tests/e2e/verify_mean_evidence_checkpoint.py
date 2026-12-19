"""Verify persisted evidence on the main runtime without new financial runs."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/mean-evidence')
    job=json.loads((out/'experiment.json').read_text(encoding='utf-8'))
    path=root+'/api/quant/validation/studies/'+job['study_id']
    response=requests.get(path+'/mean-evidence/'+job['request_id'],timeout=30)
    assert response.status_code==200,response.text;assert response.json()==job
    response=requests.post(path+'/mean-evidence/'+job['request_id']+'/replay',timeout=60)
    assert response.status_code==200,response.text;assert response.json()['status']=='verified'
    study=requests.get(path,timeout=30).json();assert study['holdout_state']=='locked_candidate_not_revealed'
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport=dict(width=1440,height=1000),accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#mean-evidence',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#mean-study").options].some(o=>o.value===id)',arg=job['study_id'])
        page.locator('#mean-study').select_option(job['study_id']);page.locator('#mean-study-load').click()
        page.wait_for_function('document.querySelector("#mean-study-detail").textContent.includes("locked_candidate_not_revealed")')
        page.locator('#mean-source').select_option(job['source_optimizer_id']);page.locator('#mean-source-load').click()
        page.wait_for_function('document.querySelector("#mean-protocol").textContent.includes("Accepted protocol")')
        assert page.locator('#mean-run').is_disabled()
        page.locator('#mean-jobs').select_option(job['request_id']);page.locator('#mean-job-load').click()
        page.wait_for_function('!document.querySelector("#mean-result").hidden')
        assert job['source_snapshot_hash'] in page.locator('#mean-fingerprint').inner_text()
        assert page.locator('#mean-candidates tbody tr').count()==2
        with page.expect_download() as download:page.locator('#mean-export').click()
        download.value.save_as(out/'main-export.json');assert json.loads((out/'main-export.json').read_text(encoding='utf-8'))==job
        page.wait_for_function('!document.querySelector("#mean-replay").disabled');page.locator('#mean-replay').click()
        page.wait_for_function('document.querySelector("#mean-status").textContent.includes("Replay verified")')
        page.set_viewport_size(dict(width=390,height=844));assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(out/'main-mobile.png'),full_page=True)
        assert not errors,errors;browser.close()
    report=dict(status='passed_main_checkpoint',base_url=root,study_id=job['study_id'],request_id=job['request_id'],errors=errors,
        scope='Exact persisted real evidence, historical replay, sealed-holdout controls, JSON export, mobile and no new financial runs.')
    (out/'main-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
