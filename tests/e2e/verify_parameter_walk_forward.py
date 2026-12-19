"""Real frozen BTC/ETH fold searches, selection, temporal evidence and replay."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/parameter-walk-forward');output.mkdir(parents=True,exist_ok=True)
    studies=requests.get(root+'/api/quant/validation/studies',timeout=30).json()['studies']
    manifest=next(s['manifest'] for s in studies if s['manifest']['timeframe']=='1h' and
        s['manifest']['partitions']['train']['bars']>=52 and set(s['manifest']['symbols'])=={'BTCUSDT','ETHUSDT'})
    study_id='parameter-wf-qa-'+uuid4().hex[:12]
    execution=dict(manifest['execution_assumptions']);execution['dataset']=dict(product=manifest['product'],symbol=manifest['symbols'][0],
        interval=manifest['timeframe'],start=manifest['start'],end=manifest['end'],limit=manifest['total_bars'],closed_only=True)
    registration=dict(study_id=study_id,name='Per-fold parameter browser QA',strategy={k:manifest['registered_strategy'][k] for k in ('strategy_id','version')},
        execution=execution,split=dict(train_bars=manifest['partitions']['train']['bars'],validation_bars=manifest['partitions']['validation']['bars'],
            holdout_bars=manifest['partitions']['holdout']['bars'],embargo_bars=manifest['embargo_bars']),prior_data_exposure='previously_inspected')
    response=requests.post(root+'/api/quant/validation/studies',json=registration,timeout=120)
    assert response.status_code==200,response.text;study=response.json();errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#optimizer',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#optimizer-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('document.querySelector("#optimizer-base-id").value.length>0')
        page.locator('#optimizer-base-load').click();page.wait_for_function('!document.querySelector("#optimizer-run").disabled')
        page.locator('#optimizer-fold-enabled').check();assert page.locator('#optimizer-fold-settings').is_visible()
        page.locator('#optimizer-fold-train').fill('30');page.locator('#optimizer-fold-test').fill('10')
        page.locator('#optimizer-fold-count').fill('2');page.locator('#optimizer-fold-embargo').fill('2')
        page.locator('#optimizer-budget').fill('3')
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,4,5])]))
        page.locator('#optimizer-min-trades').fill('0');page.locator('#optimizer-max-dd').fill('100');page.locator('#optimizer-min-score').fill('')
        page.locator('#optimizer-robust-enabled').check();page.locator('#optimizer-min-neighbors').fill('2')
        page.locator('#optimizer-max-range').fill('1000000');page.locator('#optimizer-min-worst').fill('')
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/parameter-walk-forward') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();grid=response.value.json();seconds=perf_counter()-started
        assert grid['status']=='completed',grid;assert grid['result']['verified_forward_folds']==2,grid['result']
        assert len(grid['selections'])==2
        for fold in grid['result']['folds']:
            assert fold['selection']['selected']==fold['forward']['candidate']
            assert fold['train']['end']<fold['test']['start'] and fold['test']['end']<=study['manifest']['partitions']['train']['end']
            assert fold['search_result']['stability']['selected_center_index']==2
            child=requests.get(root+'/api/quant/validation/studies/'+study_id+'/optimizer/'+fold['search_request_id'],timeout=30).json()
            assert child['execution_window']==fold['train']
            assert all(b['end_time']<=fold['train']['end'] for frames in child['frozen_training_datasets'].values() for d in frames.values() for b in d['bars'])
        page.wait_for_function('!document.querySelector("#optimizer-fold-result").hidden && document.querySelector("#optimizer-folds-table tbody")?.rows.length===2')
        assert page.locator('#optimizer-result').is_hidden()
        assert page.locator('#optimizer-fold-temporal tbody tr').count()==3
        assert page.locator('#optimizer-fold-heatmap tbody tr').count()==3
        assert '*' in page.locator('#optimizer-fold-heatmap').inner_text()
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'grid.json');assert json.loads((output/'grid.json').read_text())==grid
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#optimizer-replay').click()
        assert response.value.status==200,response.value.text()
        assert response.value.json()['training_searches_verified']==2 and response.value.json()['forward_folds_verified']==2
        page.wait_for_function('document.querySelector("#optimizer-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        child_id=grid['result']['folds'][0]['search_request_id']
        page.locator('#optimizer-folds-table button').first.click()
        page.wait_for_function('(id)=>!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-source").textContent.includes(id)',arg=child_id)
        assert page.locator('#optimizer-stability-panel').is_visible()
        page.locator('#optimizer-jobs').select_option('fold:'+grid['request_id']);page.locator('#optimizer-job-load').click()
        page.wait_for_function('(id)=>!document.querySelector("#optimizer-fold-result").hidden && document.querySelector("#optimizer-fold-source").textContent.includes(id)',arg=grid['request_id'])
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/parameter-walk-forward') and r.request.method=='POST',timeout=30000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.json()==grid
        page.wait_for_function('!document.querySelector("#optimizer-run").disabled')
        page.locator('#optimizer-new-id').click();page.locator('#optimizer-method').select_option('bayesian')
        page.locator('#optimizer-robust-enabled').uncheck();page.locator('#optimizer-initial-points').fill('2')
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,4,5,6,7,8,9,10])]))
        page.locator('#optimizer-fold-mode').select_option('expanding')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/parameter-walk-forward') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();bayesian=response.value.json()
        assert bayesian['status']=='completed' and bayesian['result']['verified_forward_folds']==2,bayesian
        for fold in bayesian['result']['folds']:
            child=requests.get(root+'/api/quant/validation/studies/'+study_id+'/optimizer/'+fold['search_request_id'],timeout=30).json()
            assert [len(p['proposal']['observations']) for p in child['proposals']]==[0,1,2]
            assert child['proposals'][-1]['proposal']['phase']=='expected_improvement'
        assert bayesian['result']['folds'][1]['train']['bars']==40
        page.wait_for_function('(id)=>!document.querySelector("#optimizer-fold-result").hidden && document.querySelector("#optimizer-fold-source").textContent.includes(id)',arg=bayesian['request_id'])
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'bayesian.json');assert json.loads((output/'bayesian.json').read_text())==bayesian
        page.locator('#optimizer-new-id').click();page.locator('#optimizer-method').select_option('grid')
        page.locator('#optimizer-budget').fill('2');page.locator('#optimizer-robust-enabled').check()
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,5])]))
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/parameter-walk-forward') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();skipped=response.value.json()
        assert skipped['result']['verified_forward_folds']==0
        assert all(f['forward'] is None and f['selection']['selected'] is None for f in skipped['result']['folds'])
        page.wait_for_function('document.querySelector("#optimizer-folds-table").textContent.includes("no eligible training candidate")')
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#optimizer-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('document.querySelector("#optimizer-jobs").options.length>=9')
        page.locator('#optimizer-jobs').select_option('fold:'+grid['request_id']);page.locator('#optimizer-job-load').click()
        page.wait_for_function('(id)=>!document.querySelector("#optimizer-fold-result").hidden && document.querySelector("#optimizer-fold-source").textContent.includes(id)',arg=grid['request_id'])
        held=[];route='**/api/quant/validation/studies/'+study_id+'/parameter-walk-forward/'+grid['request_id']
        page.route(route,lambda r:held.append(r))
        with page.expect_request(lambda r:r.url.endswith('/parameter-walk-forward/'+grid['request_id'])):page.locator('#optimizer-job-load').click()
        page.locator('#optimizer-penalty').fill('2');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(grid));page.wait_for_timeout(200)
        assert page.locator('#optimizer-fold-result').is_hidden() and page.locator('#optimizer-export').is_disabled()
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed',study_id=study_id,grid_job_id=grid['request_id'],bayesian_job_id=bayesian['request_id'],skipped_job_id=skipped['request_id'],
        grid_seconds=round(seconds,3),verified_grid_folds=2,verified_bayesian_folds=2,browser_errors=errors,
        checks=['Real frozen BTC/ETH training prefixes','Predeclared embargo and rolling/expanding folds','Required stable region before forward execution',
            'Fresh Bayesian observations each fold','Temporal coverage heatmap','Exact export and causal replay','Immutable retry','Child audit drilldown',
            'No eligible region means no forward fallback','Persisted reload','320px no overflow','Stale-response rejection','Final segment remains sealed'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
