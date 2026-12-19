"""Real-candle chronological registration, candidate lock and final reveal workflow."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-validation');output.mkdir(parents=True,exist_ok=True)
    identifier='validation-verify-'+uuid4().hex[:12];study_id='study-verify-'+uuid4().hex[:12]
    schema=requests.get(root+'/api/quant/strategies/schema',timeout=30).json();definition=schema['templates']['ema_crossover']
    definition.update(name='Chronological browser verification',symbols=['BTCUSDT','ETHUSDT'],cooldown_bars=0,
        entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None)
    definition['risk'].update(stop_loss_pct='20',take_profit_pct=None,max_holding_bars=5,min_quote_volume='0',max_positions=2)
    saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=definition),timeout=30)
    assert saved.status_code==200,saved.text
    errors=[];timings={}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#validation',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#validation-strategy").options).some(o=>o.value===id)',arg=identifier)
        page.locator('#validation-strategy').select_option(identifier)
        page.wait_for_function('(id)=>document.querySelector("#validation-version").dataset.strategy===id',arg=identifier)
        page.locator('#validation-strategy-load').click();page.wait_for_function('!document.querySelector("#validation-create").disabled')
        assert page.locator('#q-request').is_hidden()
        page.locator('#validation-id').fill(study_id)
        for key,value in [('train','30'),('tuning','20'),('test','20')]:page.locator('#validation-'+key).fill(value)
        page.locator('#validation-prior').select_option('previously_inspected')
        page.locator('#validation-metadata').click();page.wait_for_function('document.querySelector("#validation-instruments").value.includes("BTCUSDT")',timeout=60000)
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/validation/studies') and r.request.method=='POST',timeout=180000) as response:
            page.locator('#validation-create').click()
        assert response.value.status==200,response.value.text();study=response.value.json();timings['registration_seconds']=round(perf_counter()-started,3)
        assert study['holdout_state']=='sealed' and not study['trials']
        assert 'private' not in study and 'bars' not in study
        page.wait_for_function('!document.querySelector("#validation-run-train").disabled')
        assert page.locator('#validation-reveal').is_disabled()
        assert 'not certified' in page.locator('#validation-integrity').inner_text()
        assert page.locator('#validation-windows tbody tr td:first-child').all_text_contents()==['train','validation','holdout']
        outcomes={}
        for partition,button in [('train','validation-run-train'),('validation','validation-run-tuning')]:
            started=perf_counter()
            with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/trials') and r.request.method=='POST',timeout=180000) as response:
                page.locator('#'+button).click()
            assert response.value.status==200,response.value.text();trial=response.value.json();outcomes[partition]=trial
            timings[partition+'_seconds']=round(perf_counter()-started,3)
            assert trial['status']=='completed',trial
            end=study['manifest']['partitions'][partition]['end'];run=trial['result']['run']
            assert all(b['end_time']<=end for frames in run['datasets'].values() for data in frames.values() for b in data['bars'])
            assert all(row['end_time']<=end for frames in run['settings']['observations'].values() for rows in frames.values() for row in rows)
            page.wait_for_function('!document.querySelector("#validation-run-tuning").disabled')
        assert page.locator('#validation-trials tbody tr').count()==2
        assert page.locator('#validation-outcome-chart svg polyline').count()==1
        page.locator('#validation-rationale').fill('QA selected the predeclared always-positive rule to verify timing, shared cash, immutable selection and final-segment access; no edge claim.')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/selection') and r.request.method=='POST') as response:
            page.locator('#validation-lock').click()
        assert response.value.status==200,response.value.text()
        page.wait_for_function('!document.querySelector("#validation-reveal").disabled')
        assert page.locator('#validation-run-train').is_disabled()
        assert page.locator('#validation-run-tuning').is_disabled()
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/holdout') and r.request.method=='POST',timeout=180000) as response:
            page.locator('#validation-reveal').click()
        assert response.value.status==200,response.value.text();holdout=response.value.json();timings['holdout_seconds']=round(perf_counter()-started,3)
        assert holdout['status']=='completed',holdout
        page.wait_for_function('document.querySelector("#validation-reveal").disabled && document.querySelectorAll("#validation-trials tbody tr").length===3')
        assert holdout['result']['run']['execution_window']==study['manifest']['partitions']['holdout']
        assert len(holdout['result']['run']['settings']['bars']['BTCUSDT'])==20
        with page.expect_download() as download:page.locator('#validation-trial-export').click()
        download.value.save_as(output/'holdout-trial.json');assert json.loads((output/'holdout-trial.json').read_text())==holdout
        with page.expect_download() as download:page.locator('#validation-study-export').click()
        download.value.save_as(output/'study.json')
        exported=json.loads((output/'study.json').read_text());assert exported['holdout_state']=='exposed'
        repeated=requests.post(root+'/api/quant/validation/studies/'+study_id+'/holdout',timeout=30)
        assert repeated.status_code==200 and repeated.json()==holdout
        page.screenshot(path=str(output/'desktop.png'),full_page=True);page.set_viewport_size({'width':320,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#validation-studies").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#validation-studies').select_option(study_id);page.locator('#validation-study-load').click()
        page.wait_for_function('document.querySelectorAll("#validation-trials tbody tr").length===3')
        assert page.locator('#validation-reveal').is_disabled()
        held=[];page.route('**/api/quant/validation/studies/'+study_id,lambda route:held.append(route))
        with page.expect_request(lambda r:r.url.endswith('/validation/studies/'+study_id)):
            page.locator('#validation-study-refresh').click()
        page.locator('#validation-candidate-version').fill('2');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(exported));page.wait_for_timeout(200)
        assert page.locator('#validation-candidate-version').input_value()=='2'
        assert not errors,errors;browser.close()
    summary=dict(status='passed',study_id=study_id,strategy_id=identifier,timings=timings,trial_statuses={k:v['status'] for k,v in outcomes.items()},
        holdout_status=holdout['status'],holdout_run_hash=holdout['result']['run']['run_hash'],browser_errors=errors,
        prior_overlapping_evaluations=study['manifest']['prior_application_outcomes']['known_overlapping_evaluations'],
        checks=['Real BTC/ETH candles','Sealed final segment','No future candles/features in tuning outputs','Recorded train/tuning outcomes',
            'Immutable candidate lock','One-use final reveal','Prior-exposure labels','Exact trial and study exports','Persisted reload','320px layout','Delayed-response guard'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
