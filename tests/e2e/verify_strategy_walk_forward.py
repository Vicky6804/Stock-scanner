"""Real-market audited walk-forward selection and protected final-data workflow."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-walk-forward');output.mkdir(parents=True,exist_ok=True)
    suffix=uuid4().hex[:12];identifier='wf-long-'+suffix;cash_id='wf-cash-'+suffix;study_id='wf-study-'+suffix
    schema=requests.get(root+'/api/quant/strategies/schema',timeout=30).json();definition=deepcopy(schema['templates']['ema_crossover'])
    definition.update(name='Walk-forward execution QA',symbols=['BTCUSDT','ETHUSDT'],cooldown_bars=0,
        entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None)
    definition['risk'].update(stop_loss_pct='20',take_profit_pct=None,max_holding_bars=5,min_quote_volume='0',max_positions=2)
    for strategy,operator in [(identifier,'gt'),(cash_id,'lt')]:
        candidate=deepcopy(definition);candidate['entry']['operator']=operator
        saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=strategy,definition=candidate),timeout=30)
        assert saved.status_code==200,saved.text
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda e:errors.append(str(e)));page.goto(root+'/lab#validation',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#validation-strategy").options).some(o=>o.value===id)',arg=identifier)
        page.locator('#validation-strategy').select_option(identifier)
        page.wait_for_function('(id)=>document.querySelector("#validation-version").dataset.strategy===id',arg=identifier)
        page.locator('#validation-strategy-load').click();page.wait_for_function('!document.querySelector("#validation-create").disabled')
        page.locator('#validation-id').fill(study_id)
        for key,count in [('train','70'),('tuning','20'),('test','20')]:page.locator('#validation-'+key).fill(count)
        page.locator('#validation-prior').select_option('previously_inspected');page.locator('#validation-metadata').click()
        page.wait_for_function('document.querySelector("#validation-instruments").value.includes("BTCUSDT")',timeout=60000)
        with page.expect_response(lambda r:r.url.endswith('/validation/studies') and r.request.method=='POST',timeout=180000) as response:
            page.locator('#validation-create').click()
        assert response.value.status==200,response.value.text();study=response.value.json()
        page.wait_for_function('!document.querySelector("#validation-wf-run").disabled')
        page.locator('#validation-wf-candidates').fill(json.dumps([dict(strategy_id=s,version=1) for s in [identifier,cash_id]]))
        page.locator('#validation-wf-min-score').fill('-100')
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/walk-forward') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#validation-wf-run').click()
        assert response.value.status==200,response.value.text();job=response.value.json();seconds=perf_counter()-started
        assert job['status']=='completed',job;result=job['result'];assert result['verified_forward_folds']==2,result
        assert all(f['selection']['selected']['strategy_id']==identifier for f in result['folds'])
        page.wait_for_function('!document.querySelector("#validation-wf-export").disabled')
        assert page.locator('#validation-wf-fold-results tbody tr').count()==2
        assert page.locator('#validation-wf-ranking tbody tr').count()==4
        assert 'Insufficient closed training campaigns' in page.locator('#validation-wf-ranking').inner_text()
        assert page.locator('#validation-trials tbody tr').count()==6
        assert page.locator('#validation-lock').is_disabled()
        assert page.locator('#validation-reveal').is_disabled()
        public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
        assert public['holdout_state']=='sealed' and public['selection'] is None
        for trial in public['trials']:
            detail=requests.get(root+f'/api/quant/validation/studies/{study_id}/trials/'+trial['request_id'],timeout=30).json()
            end=trial['execution_window']['end'];assert end<=study['manifest']['partitions']['train']['end']
            assert all(b['end_time']<=end for frames in detail['result']['run']['datasets'].values() for data in frames.values() for b in data['bars'])
        with page.expect_download() as download:page.locator('#validation-wf-export').click()
        download.value.save_as(output/'walk-forward.json');assert json.loads((output/'walk-forward.json').read_text())==job
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/walk-forward') and r.request.method=='POST',timeout=30000) as response:
            page.locator('#validation-wf-run').click()
        assert response.value.json()==job
        page.wait_for_function('!document.querySelector("#validation-wf-run").disabled')
        page.locator('#validation-wf-new-id').click();page.locator('#validation-wf-min-trades').fill('1000')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/walk-forward') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#validation-wf-run').click()
        assert response.value.status==200,response.value.text();ineligible=response.value.json()
        assert ineligible['result']['verified_forward_folds']==0
        assert all(f['forward'] is None for f in ineligible['result']['folds'])
        page.wait_for_function('document.querySelector("#validation-wf-methods").textContent.startsWith("0/2")')
        assert 'Unavailable' in page.locator('#validation-wf-fold-results').inner_text()
        page.locator('#validation-wf-jobs').select_option(job['request_id']);page.locator('#validation-wf-load').click()
        page.wait_for_function('document.querySelector("#validation-wf-methods").textContent.startsWith("2/2")')
        page.screenshot(path=str(output/'desktop.png'),full_page=True);page.set_viewport_size({'width':320,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#validation-studies").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#validation-studies').select_option(study_id);page.locator('#validation-study-load').click()
        page.wait_for_function('document.querySelector("#validation-wf-jobs").options.length===2')
        page.locator('#validation-wf-jobs').select_option(job['request_id']);page.locator('#validation-wf-load').click()
        page.wait_for_function('document.querySelector("#validation-wf-methods").textContent.startsWith("2/2")')
        held=[];page.route('**/api/quant/validation/studies/'+study_id+'/walk-forward/'+job['request_id'],lambda route:held.append(route))
        with page.expect_request(lambda r:r.url.endswith('/walk-forward/'+job['request_id'])):page.locator('#validation-wf-load').click()
        page.locator('#validation-wf-penalty').fill('2');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(job));page.wait_for_timeout(200)
        assert page.locator('#validation-wf-result').is_hidden()
        assert page.locator('#validation-wf-export').is_disabled()
        assert not errors,errors;browser.close()
    summary=dict(status='passed',study_id=study_id,job_id=job['request_id'],seconds=round(seconds,3),verified_forward_folds=2,
        no_eligible_plan_forward_folds=0,browser_errors=errors,checks=['Real BTC/ETH data','Predeclared two-version cohort',
            'Training gates and recorded ranking','Two later executed folds','Selection before test','Tuning/final data excluded',
            'Exact export','Identical retry','No-eligible coverage','Persisted audit reload','320px layout','Delayed-response invalidation'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
