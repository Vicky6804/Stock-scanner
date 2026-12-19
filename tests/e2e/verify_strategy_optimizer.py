"""Frozen real-market grid/random search, complete audit and exact replay workflow."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-optimizer');output.mkdir(parents=True,exist_ok=True)
    studies=requests.get(root+'/api/quant/validation/studies',timeout=30).json()['studies']
    source=next(s for s in studies if s['manifest']['partitions']['train']['bars']>=50 and s['manifest']['timeframe']=='1h')
    manifest=source['manifest'];study_id='optimizer-verify-'+uuid4().hex[:12]
    execution=dict(manifest['execution_assumptions']);execution['dataset']=dict(product=manifest['product'],symbol=manifest['symbols'][0],
        interval=manifest['timeframe'],start=manifest['start'],end=manifest['end'],limit=manifest['total_bars'],closed_only=True)
    registration=dict(study_id=study_id,name='Optimizer browser QA',strategy={k:manifest['registered_strategy'][k] for k in ('strategy_id','version')},
        execution=execution,split=dict(train_bars=manifest['partitions']['train']['bars'],validation_bars=manifest['partitions']['validation']['bars'],
            holdout_bars=manifest['partitions']['holdout']['bars'],embargo_bars=manifest['embargo_bars']),prior_data_exposure='previously_inspected')
    registered=requests.post(root+'/api/quant/validation/studies',json=registration,timeout=120)
    assert registered.status_code==200,registered.text;source=registered.json()
    window=source['manifest']['partitions']['train'];errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda e:errors.append(str(e)));page.goto(root+'/lab#optimizer',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#optimizer-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('document.querySelector("#optimizer-base-id").value.length>0')
        page.locator('#optimizer-base-load').click();page.wait_for_function('!document.querySelector("#optimizer-run").disabled')
        assert page.locator('#q-request').is_hidden()
        dimensions=[dict(path='/risk/max_holding_bars',values=[3,6]),dict(path='/risk/stop_loss_pct',values=['2','-1'])]
        page.locator('#optimizer-dimensions').fill(json.dumps(dimensions));page.locator('#optimizer-budget').fill('4')
        page.locator('#optimizer-min-score').fill('-100')
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/optimizer') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();grid=response.value.json();seconds=perf_counter()-started
        assert grid['status']=='completed',grid;result=grid['result']
        assert result['planned_candidates']==4 and result['verified_configurations']==2,result
        assert sum(c['status']=='invalid' for c in result['configurations'])==2
        page.wait_for_function('!document.querySelector("#optimizer-export").disabled')
        assert page.locator('#optimizer-configurations tbody tr').count()==4
        assert page.locator('#optimizer-sensitivity tbody tr').count()==4
        assert 'Unavailable' in page.locator('#optimizer-heatmap').inner_text()
        assert page.locator('#optimizer-heatmap tbody tr').count()==2
        assert all(b['end_time']<=window['end'] for frames in grid['frozen_training_datasets'].values() for d in frames.values() for b in d['bars'])
        for row in result['configurations']:
            if row['status']!='completed':continue
            candidate=row['candidate'];saved=requests.get(root+f'/api/quant/strategies/{candidate["strategy_id"]}/versions/{candidate["version"]}',timeout=30).json()
            assert saved['content_hash']==row['content_hash']
        public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
        assert public['holdout_state']=='sealed' and public['selection'] is None
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'grid.json');assert json.loads((output/'grid.json').read_text())==grid
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-replay').click()
        assert response.value.status==200,response.value.text()
        assert response.value.json()['configurations_verified']==2
        page.wait_for_function('document.querySelector("#optimizer-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/optimizer') and r.request.method=='POST',timeout=30000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.json()==grid
        page.wait_for_function('!document.querySelector("#optimizer-run").disabled')
        page.locator('#optimizer-new-id').click();page.locator('#optimizer-method').select_option('random')
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,4,5,6])]))
        page.locator('#optimizer-budget').fill('2');page.locator('#optimizer-seed').fill('17')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/optimizer') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();random=response.value.json()
        assert random['result']['method']=='random' and random['result']['verified_configurations']==2
        assert len({r['cartesian_rank'] for r in random['result']['configurations']})==2
        page.wait_for_function('!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-configurations tbody")?.rows.length===2')
        page.locator('#optimizer-new-id').click();page.locator('#optimizer-method').select_option('bayesian')
        assert page.locator('#optimizer-bayesian-settings').is_visible()
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,4,5,6,7,8,9,10])]))
        page.locator('#optimizer-budget').fill('4');page.locator('#optimizer-initial-points').fill('2')
        page.locator('#optimizer-pool-size').fill('32');page.locator('#optimizer-min-trades').fill('0')
        page.locator('#optimizer-max-dd').fill('100');page.locator('#optimizer-min-score').fill('')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/optimizer') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();bayesian=response.value.json()
        assert bayesian['status']=='completed',bayesian
        assert bayesian['result']['verified_configurations']==4
        assert [p['proposal']['phase'] for p in bayesian['proposals']]==['seeded_warmup','seeded_warmup','expected_improvement','expected_improvement']
        assert [len(p['proposal']['observations']) for p in bayesian['proposals']]==[0,1,2,3]
        page.wait_for_function('!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-proposals tbody")?.rows.length===4')
        assert page.locator('#optimizer-proposals-panel').is_visible()
        assert 'expected improvement' in page.locator('#optimizer-proposals').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'bayesian.json');assert json.loads((output/'bayesian.json').read_text())==bayesian
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['configurations_verified']==4
        page.wait_for_function('document.querySelector("#optimizer-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'bayesian-mobile.png'),full_page=True)
        page.locator('#optimizer-new-id').click();page.locator('#optimizer-method').select_option('grid')
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,4,5])]))
        page.locator('#optimizer-budget').fill('3');page.locator('#optimizer-robust-enabled').check()
        assert page.locator('#optimizer-stability-settings').is_visible()
        page.locator('#optimizer-min-neighbors').fill('2');page.locator('#optimizer-max-range').fill('1000000')
        page.locator('#optimizer-min-worst').fill('')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/optimizer') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();stable=response.value.json()
        assert stable['status']=='completed',stable
        assert stable['result']['stability']['selected_center_index']==2
        assert stable['result']['selection']['selected']==stable['result']['stability']['selected']
        page.wait_for_function('!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-stability tbody")?.rows.length===3')
        assert page.locator('#optimizer-stability-panel').is_visible()
        assert 'Unavailable' in page.locator('#optimizer-stability-heatmap').inner_text()
        assert 'worst objective' in page.locator('#optimizer-selected').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        with page.expect_download() as download:page.locator('#optimizer-export').click()
        download.value.save_as(output/'stability.json');assert json.loads((output/'stability.json').read_text())==stable
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['configurations_verified']==3
        page.wait_for_function('document.querySelector("#optimizer-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'stability-mobile.png'),full_page=True)
        page.locator('#optimizer-new-id').click()
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,5])]))
        page.locator('#optimizer-budget').fill('2')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/optimizer') and r.request.method=='POST',timeout=240000) as response:
            page.locator('#optimizer-run').click()
        assert response.value.status==200,response.value.text();sparse=response.value.json()
        assert sparse['result']['selection']['selected'] is None
        assert sparse['result']['selection']['pointwise_selected'] is not None
        page.wait_for_function('document.querySelector("#optimizer-selected").textContent.includes("no isolated-score fallback")')
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#optimizer-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('document.querySelector("#optimizer-jobs").options.length>=5')
        page.locator('#optimizer-jobs').select_option(stable['request_id']);page.locator('#optimizer-job-load').click()
        page.wait_for_function('!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-stability tbody")?.rows.length===3')
        page.locator('#optimizer-jobs').select_option(bayesian['request_id']);page.locator('#optimizer-job-load').click()
        page.wait_for_function('!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-proposals tbody")?.rows.length===4')
        assert page.locator('#optimizer-stability-panel').is_hidden()
        page.locator('#optimizer-jobs').select_option(grid['request_id']);page.locator('#optimizer-job-load').click()
        page.wait_for_function('(id)=>!document.querySelector("#optimizer-result").hidden && document.querySelector("#optimizer-source").textContent.includes(id)',arg=grid['request_id'])
        assert page.locator('#optimizer-proposals-panel').is_hidden()
        held=[];page.route('**/api/quant/validation/studies/'+study_id+'/optimizer/'+grid['request_id'],lambda r:held.append(r))
        with page.expect_request(lambda r:r.url.endswith('/optimizer/'+grid['request_id'])):page.locator('#optimizer-job-load').click()
        page.locator('#optimizer-penalty').fill('2');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(grid));page.wait_for_timeout(200)
        assert page.locator('#optimizer-result').is_hidden() and page.locator('#optimizer-export').is_disabled()
        assert not errors,errors;browser.close()
    summary=dict(status='passed',study_id=study_id,grid_job_id=grid['request_id'],random_job_id=random['request_id'],bayesian_job_id=bayesian['request_id'],grid_seconds=round(seconds,3),
        grid_planned=4,grid_verified=2,grid_invalid=2,random_verified=2,bayesian_verified=4,stability_job_id=stable['request_id'],stability_selected_center=2,browser_errors=errors,
        checks=['Real frozen BTC/ETH evidence','Typed full grid','Recorded invalid combinations','Seeded random distinct choices','Immutable generated versions',
            'Training-only scope','Final segment sealed','Sensitivity missing cells','Exact export and replay','Idempotent retry','Persisted reload','320px layout','Delayed-response invalidation',
            'Bayesian sequential expected improvement','Earlier-score proposal audit','Bayesian exact export/replay/reload',
            'Predeclared tested stable region','Stability coverage heatmap and exact replay','Missing neighborhood no pointwise fallback'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
