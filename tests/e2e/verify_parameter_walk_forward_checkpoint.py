"""Check persisted fold-search audits on main after a controlled reload."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/parameter-walk-forward')
    audits={name:json.loads((output/(name+'.json')).read_text()) for name in ('grid','bayesian')}
    study_id=audits['grid']['study_id'];assert audits['bayesian']['study_id']==study_id
    for job in audits.values():
        response=requests.get(root+'/api/quant/validation/studies/'+study_id+'/parameter-walk-forward/'+job['request_id'],timeout=30)
        assert response.status_code==200,response.text;assert response.json()==job
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#optimizer',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#optimizer-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('document.querySelector("#optimizer-jobs").options.length>=9')
        for name,job in audits.items():
            page.locator('#optimizer-jobs').select_option('fold:'+job['request_id']);page.locator('#optimizer-job-load').click()
            page.wait_for_function('(id)=>!document.querySelector("#optimizer-fold-result").hidden && document.querySelector("#optimizer-fold-source").textContent.includes(id)',arg=job['request_id'])
            assert page.locator('#optimizer-result').is_hidden()
            assert page.locator('#optimizer-folds-table tbody tr').count()==2
            assert page.locator('#optimizer-fold-temporal tbody tr').count()==len(job['result']['temporal_stability']['configurations'])
            assert 'Worst eligible training score' in page.locator('#optimizer-fold-temporal thead').text_content()
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'bayesian-main-export.json')
        assert json.loads((output/'bayesian-main-export.json').read_text())==audits['bayesian']
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#optimizer-replay').click()
        assert response.value.status==200,response.value.text()
        assert response.value.json()['training_searches_verified']==2 and response.value.json()['forward_folds_verified']==2
        page.wait_for_function('document.querySelector("#optimizer-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'main-desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'main-mobile.png'),full_page=True)
        child=audits['bayesian']['result']['folds'][0]['search_request_id']
        page.locator('#optimizer-folds-table button').first.click()
        page.wait_for_function('(id)=>!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-source").textContent.includes(id)',arg=child)
        assert page.locator('#optimizer-proposals tbody tr').count()==3
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed_main',study_id=study_id,browser_errors=errors,
        checks=['Persisted exact grid/Bayesian parent audits','Temporal coverage and eligible-score labels','Exact export after restart',
            'Two training searches plus two later folds replayed','Bayesian child proposal drilldown','320px no overflow','Final segment sealed'])
    (output/'main-verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
