"""Real frozen training-equity scenario calculation, charting and exact audit."""
import argparse
import json
from math import isclose
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-scenarios');output.mkdir(parents=True,exist_ok=True)
    studies=requests.get(root+'/api/quant/validation/studies',timeout=30).json()['studies']
    manifest=next(s['manifest'] for s in studies if s['manifest']['timeframe']=='1h' and s['manifest']['partitions']['train']['bars']>=60
        and set(s['manifest']['symbols'])=={'BTCUSDT','ETHUSDT'})
    study_id='scenario-qa-'+uuid4().hex[:12];source_id='scenario-source-'+uuid4().hex[:12]
    execution=dict(manifest['execution_assumptions']);execution['dataset']=dict(product=manifest['product'],symbol=manifest['symbols'][0],
        interval=manifest['timeframe'],start=manifest['start'],end=manifest['end'],limit=manifest['total_bars'],closed_only=True)
    registration=dict(study_id=study_id,name='Conditional scenario browser QA',strategy={k:manifest['registered_strategy'][k] for k in ('strategy_id','version')},
        execution=execution,split=dict(train_bars=manifest['partitions']['train']['bars'],validation_bars=manifest['partitions']['validation']['bars'],
            holdout_bars=manifest['partitions']['holdout']['bars'],embargo_bars=manifest['embargo_bars']),prior_data_exposure='previously_inspected')
    response=requests.post(root+'/api/quant/validation/studies',json=registration,timeout=120);assert response.status_code==200,response.text
    study=response.json();response=requests.post(root+'/api/quant/validation/studies/'+study_id+'/trials',json=dict(
        request_id=source_id,strategy=registration['strategy'],partition='train'),timeout=180)
    assert response.status_code==200,response.text;source=response.json();assert source['status']=='completed',source
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#scenarios',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#scenario-study").options).some(o=>o.value===id)',arg=study_id)
        assert page.locator('#q-heading').inner_text()=='Monte Carlo and Bootstrap';assert page.locator('#q-request').is_hidden()
        page.locator('#scenario-study').select_option(study_id);page.locator('#scenario-study-load').click()
        page.wait_for_function('(id)=>Array.from(document.querySelector("#scenario-source").options).some(o=>o.value===id)',arg=source_id)
        page.locator('#scenario-source').select_option(source_id);page.locator('#scenario-source-load').click()
        page.wait_for_function('!document.querySelector("#scenario-run").disabled')
        assert str(study['manifest']['partitions']['train']['bars']) in page.locator('#scenario-source-detail').inner_text()
        page.locator('#scenario-paths').fill('400');page.locator('#scenario-mass').fill('0.9');page.locator('#scenario-block').fill('3')
        page.locator('#scenario-horizon').fill('40');page.locator('#scenario-seed').fill('17')
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/scenarios') and r.request.method=='POST',timeout=120000) as response:
            page.locator('#scenario-run').click()
        assert response.value.status==200,response.value.text();job=response.value.json();seconds=perf_counter()-started
        assert job['status']=='completed',job;assert job['result']['coverage']=='all_methods_available',job['result']
        assert job['source_series']['sample_returns']==study['manifest']['partitions']['train']['bars']
        assert job['source_series']['observed_net_return_pct']==source['summary']['total_return_pct']
        for method in job['result']['methods']:
            assert method['paths_verified']==400 and len(method['path_audit'])==400
            assert method['fan'][0]==dict(bar=0,lower=100.,median=100.,upper=100.)
            values=[p['total_return_pct'] for p in method['path_audit']]
            expected=np.quantile(values,[.05,.5,.95],method='linear')
            for key,value in zip(('lower','median','upper'),expected):assert isclose(method['summary']['total_return_pct'][key],value,rel_tol=1e-12,abs_tol=1e-12)
        page.wait_for_function('!document.querySelector("#scenario-result").hidden && document.querySelector("#scenario-audit tbody")?.rows.length===50')
        assert page.locator('#scenario-coverage tbody tr').count()==2
        assert page.locator('#scenario-fan svg circle').count()==41 and page.locator('#scenario-histogram svg rect').count()==20
        assert page.locator('#scenario-audit tbody tr').first.locator('td').first.inner_text()=='1'
        page.locator('#scenario-next').click();assert page.locator('#scenario-audit tbody tr').first.locator('td').first.inner_text()=='51'
        page.locator('#scenario-prev').click()
        page.locator('#scenario-display').select_option('1');assert 'gaussian_ar1' in page.locator('#scenario-method-status').inner_text()
        assert page.locator('#scenario-fan svg circle').count()==41
        assert 'not a calibrated probability' in page.locator('#scenario-frequency').inner_text()
        with page.expect_download() as download:page.locator('#scenario-export').click()
        download.value.save_as(output/'experiment.json');assert json.loads((output/'experiment.json').read_text())==job
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=120000) as response:
            page.locator('#scenario-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['methods_recomputed']==2
        assert 'not recomputed' in response.value.json()['scope']
        page.wait_for_function('document.querySelector("#scenario-status").textContent.startsWith("Scenario replay verified")')
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        page.wait_for_function('Number(document.querySelector("#scenario-fan svg").getAttribute("viewBox").split(" ")[2])<400')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/scenarios') and r.request.method=='POST',timeout=30000) as response:
            page.locator('#scenario-run').click()
        assert response.value.json()==job
        page.wait_for_function('!document.querySelector("#scenario-run").disabled')
        page.locator('#scenario-new-id').click();page.locator('#scenario-block').fill('20');page.locator('#scenario-mass').fill('0.95')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/scenarios') and r.request.method=='POST',timeout=120000) as response:
            page.locator('#scenario-run').click()
        assert response.value.status==200,response.value.text();unavailable=response.value.json()
        assert all(m['status']=='unavailable' and m['summary'] is None for m in unavailable['result']['methods'])
        page.wait_for_function('!document.querySelector("#scenario-result").hidden && document.querySelector("#scenario-method-status").textContent.includes("unavailable")')
        assert page.locator('#scenario-fan svg').count()==0 and page.locator('#scenario-histogram svg').count()==0
        assert page.locator('#scenario-audit tbody tr').count()==0
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#scenario-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#scenario-study').select_option(study_id);page.locator('#scenario-study-load').click()
        page.wait_for_function('document.querySelector("#scenario-jobs").options.length===2')
        page.locator('#scenario-jobs').select_option(job['request_id']);page.locator('#scenario-job-load').click()
        page.wait_for_function('(id)=>!document.querySelector("#scenario-result").hidden && document.querySelector("#scenario-fingerprint").textContent.includes(id)',arg=job['request_id'])
        assert page.locator('#scenario-audit tbody tr').count()==50
        held=[];page.route('**/api/quant/validation/studies/'+study_id+'/scenarios/'+job['request_id'],lambda r:held.append(r))
        with page.expect_request(lambda r:r.url.endswith('/scenarios/'+job['request_id'])):page.locator('#scenario-job-load').click()
        page.locator('#scenario-seed').fill('18');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(job));page.wait_for_timeout(200)
        assert page.locator('#scenario-result').is_hidden() and page.locator('#scenario-export').is_disabled()
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed',study_id=study_id,source_trial_id=source_id,job_id=job['request_id'],unavailable_job_id=unavailable['request_id'],
        simulation_request_seconds=round(seconds,3),methods_available=2,paths_per_method=400,browser_errors=errors,
        checks=['Real frozen BTC/ETH training equity','Initial cash baseline and audited net return','Independent NumPy scenario quantiles',
            'Bootstrap/AR1 fan and distribution charts','All-path audit pagination','Conditional frequency interpretation','Exact export and scenario replay',
            'Idempotent retry','Unavailable tails/block adequacy without fake charts','Persisted reload','Responsive 320px charts','Stale-response rejection','Final segment sealed'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
