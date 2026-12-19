"""Real frozen-data workflow plus explicitly synthetic available-result rendering."""
import argparse
from copy import deepcopy
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from app.quant.studentized_mean import StudentizedMeanPlan, analyze_studentized_mean


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/mean-evidence');out.mkdir(parents=True,exist_ok=True)
    manifest=next(row['manifest'] for row in requests.get(root+'/api/quant/validation/studies',timeout=30).json()['studies']
        if row['manifest']['timeframe']=='1h' and set(row['manifest']['symbols'])=={'BTCUSDT','ETHUSDT'}
        and row['manifest']['partitions']['train']['bars']>=60)
    suffix=uuid4().hex[:12];study_id='mean-qa-'+suffix;strategy_id='mean-base-'+suffix;source_id='mean-source-'+suffix
    ref=manifest['registered_strategy']
    definition=requests.get(root+f'/api/quant/strategies/{ref["strategy_id"]}/versions/{ref["version"]}',timeout=30).json()['definition']
    definition=deepcopy(definition);definition.update(name='Conditional mean browser QA',cooldown_bars=0,pyramiding_additions=0,
        entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None,regime_filter=None,
        asset_selection=None,confirmation=None,invalidation_exit=None)
    definition['risk'].update(stop_loss_pct='20',take_profit_pct=None,max_holding_bars=5,min_quote_volume='0',max_positions=2,max_daily_trades=10000)
    response=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=strategy_id,definition=definition),timeout=30)
    assert response.status_code==200,response.text
    execution=dict(manifest['execution_assumptions']);execution['dataset']=dict(product=manifest['product'],symbol=manifest['symbols'][0],
        interval='1h',start=manifest['start'],end=manifest['end'],limit=manifest['total_bars'],closed_only=True)
    registration=dict(study_id=study_id,name='Conditional mean browser QA',strategy=dict(strategy_id=strategy_id,version=1),
        execution=execution,split=dict(train_bars=manifest['partitions']['train']['bars'],validation_bars=manifest['partitions']['validation']['bars'],
        holdout_bars=manifest['partitions']['holdout']['bars'],embargo_bars=manifest['embargo_bars']),prior_data_exposure='previously_inspected')
    response=requests.post(root+'/api/quant/validation/studies',json=registration,timeout=120);assert response.status_code==200,response.text
    path=root+'/api/quant/validation/studies/'+study_id;errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport=dict(width=1440,height=1000),accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(root+'/lab#optimizer',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#optimizer-study").options].some(o=>o.value===id)',arg=study_id)
        page.locator('#optimizer-study').select_option(study_id);page.locator('#optimizer-study-load').click()
        page.wait_for_function('(id)=>document.querySelector("#optimizer-base-id").value===id',arg=strategy_id)
        page.locator('#optimizer-base-load').click();page.wait_for_function('!document.querySelector("#optimizer-run").disabled')
        assert page.locator('#optimizer-mean-enabled').is_checked() is False
        assert page.locator('#optimizer-mean-replicates').is_disabled()
        page.locator('#optimizer-request-id').fill(source_id)
        page.locator('#optimizer-budget').fill('2')
        page.locator('#optimizer-dimensions').fill(json.dumps([dict(path='/risk/max_holding_bars',values=[3,6])]))
        page.locator('#optimizer-mean-enabled').check()
        assert page.locator('#optimizer-mean-replicates').input_value()=='999'
        with page.expect_response(lambda r:r.url==path+'/optimizer' and r.request.method=='POST',timeout=180000) as saved:
            page.locator('#optimizer-run').click()
        assert saved.value.status==200,saved.value.text();source=saved.value.json()
        assert source['status']=='completed' and source['result']['verified_configurations']==2
        assert source['inference_protocol']['plan']==StudentizedMeanPlan(replicates=999).model_dump(mode='json')
        page.goto(root+'/lab#mean-evidence',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#mean-study").options].some(o=>o.value===id)',arg=study_id)
        assert page.locator('#q-heading').inner_text()=='Conditional Mean Evidence'
        assert page.locator('#q-request').is_hidden() and page.locator('#q-status').is_hidden()
        page.locator('#mean-study').select_option(study_id)
        held=[];study_pattern='**/validation/studies/'+study_id
        page.route(study_pattern,lambda route:held.append(route));page.locator('#mean-study-load').click()
        page.wait_for_timeout(100);assert held
        assert page.locator('#mean-study-detail').inner_text()==''
        assert page.locator('#mean-source').is_disabled() and page.locator('#mean-jobs').is_disabled()
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(requests.get(path,timeout=30).json()));page.unroute(study_pattern)
        page.wait_for_function('(id)=>[...document.querySelector("#mean-source").options].some(o=>o.value===id)',arg=source_id)
        page.locator('#mean-source').select_option(source_id);page.locator('#mean-source-load').click()
        page.wait_for_function('!document.querySelector("#mean-run").disabled')
        assert source['inference_protocol']['protocol_hash'] in page.locator('#mean-protocol').inner_text()
        started=perf_counter()
        with page.expect_response(lambda r:r.url==path+'/mean-evidence' and r.request.method=='POST',timeout=120000) as accepted:
            page.locator('#mean-run').click()
        assert accepted.value.status==200,accepted.value.text();job=accepted.value.json();seconds=perf_counter()-started
        assert job['status']=='completed' and job['fixed_family'] and job['complete_recorded_family']
        assert all(c['studentized']['status']=='unavailable' for c in job['result']['candidates'])
        assert not job['result']['calibration']['production_eligible']
        page.wait_for_function('!document.querySelector("#mean-result").hidden')
        assert page.locator('#mean-candidates tbody tr').count()==2
        assert 'unavailable' in page.locator('#mean-candidates').inner_text()
        assert page.locator('#mean-attempts tbody tr').count()==2
        assert page.locator('#mean-next').is_disabled()
        with page.expect_download() as download:page.locator('#mean-export').click()
        download.value.save_as(out/'experiment.json');assert json.loads((out/'experiment.json').read_text(encoding='utf-8'))==job
        page.wait_for_function('!document.querySelector("#mean-replay").disabled');page.locator('#mean-replay').click()
        page.wait_for_function('document.querySelector("#mean-status").textContent.includes("Replay verified")')
        exact=dict(request_id=job['request_id'],source_optimizer_id=source_id)
        assert requests.post(path+'/mean-evidence',json=exact,timeout=30).json()==job
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#mean-study").options].some(o=>o.value===id)',arg=study_id)
        page.locator('#mean-study').select_option(study_id);page.locator('#mean-study-load').click()
        page.wait_for_function('!document.querySelector("#mean-job-load").disabled');page.locator('#mean-job-load').click()
        page.wait_for_function('!document.querySelector("#mean-result").hidden')
        assert job['source_snapshot_hash'] in page.locator('#mean-fingerprint').inner_text()
        # Available UI fixture uses the actual independently tested numerical core,
        # explicitly labeled synthetic; never submitted as market/source evidence.
        with localcontext() as ctx:
            ctx.prec=50;panel=[]
            for j in range(3):
                equity=Decimal(10000);curve=[dict(time=1704067200000,equity=str(equity))]
                for i in range(480):
                    equity*=1+(Decimal((i*(j+3))%17-8)/1000+Decimal('0.0001'))
                    curve.append(dict(time=1704067200000+(i+1)*86400000,equity=str(equity)))
                panel.append(dict(candidate_id='synthetic-'+str(j),equity=curve))
        synthetic=deepcopy(job);synthetic['result']=analyze_studentized_mean(panel,'1d',StudentizedMeanPlan(replicates=999),True,True)
        assert synthetic['result']['holm']['status']=='available'
        synthetic['source_optimizer_id']='SYNTHETIC-RENDER-ONLY'
        synthetic['coverage_scope']='Synthetic available-result rendering fixture; not market research evidence.'
        pattern='**/mean-evidence/'+job['request_id']
        page.route(pattern,lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(synthetic)))
        page.locator('#mean-job-load').click();page.wait_for_function('document.querySelector("#mean-fingerprint").textContent.includes("SYNTHETIC-RENDER-ONLY")')
        assert page.locator('#mean-candidates tbody tr').count()==3
        assert page.locator('#mean-draws tbody tr').count()==25
        assert synthetic['result']['candidates'][0]['studentized']['confidence_interval_native_pct'][0] in page.locator('#mean-candidates').inner_text()
        for _ in range(39):page.locator('#mean-next').click()
        assert page.locator('#mean-draws tbody tr').count()==24 and page.locator('#mean-next').is_disabled()
        assert '976–999 of 999' in page.locator('#mean-page').inner_text()
        page.locator('#mean-candidate').select_option('synthetic-1');assert '1–25 of 999' in page.locator('#mean-page').inner_text()
        page.set_viewport_size(dict(width=390,height=844))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        page.screenshot(path=str(out/'synthetic-mobile.png'),full_page=True)
        page.unroute(pattern)
        held=[];page.route(pattern,lambda route:held.append(route));page.locator('#mean-job-load').click();page.wait_for_timeout(100);assert held
        page.locator('#mean-new-id').click();held[0].fulfill(status=200,content_type='application/json',body=json.dumps(job));page.wait_for_timeout(100)
        assert page.locator('#mean-result').is_hidden();page.unroute(pattern)
        failed=deepcopy(job);failed.pop('result');failed.update(status='failed',error='Synthetic retained failure fixture')
        page.route(pattern,lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(failed)))
        page.locator('#mean-job-load').click();page.wait_for_function('!document.querySelector("#mean-result").hidden')
        assert 'Synthetic retained failure fixture' in page.locator('#mean-methodology').inner_text()
        assert page.locator('#mean-replay').is_disabled();page.unroute(pattern)
        # Real source without a protocol is visible for inspection but never runs.
        legacy=dict(request_id='legacy-'+suffix,base_strategy=registration['strategy'],search=source['search']['plan'])
        response=requests.post(path+'/optimizer',json=legacy,timeout=180);assert response.status_code==200,response.text
        page.locator('#mean-study-load').click()
        page.wait_for_function('(id)=>[...document.querySelector("#mean-source").options].some(o=>o.value===id)',arg=legacy['request_id'])
        page.locator('#mean-source').select_option(legacy['request_id']);page.locator('#mean-source-load').click()
        page.wait_for_function('document.querySelector("#mean-status").textContent.includes("missing")')
        assert page.locator('#mean-run').is_disabled()
        for partition in ('train','validation'):
            response=requests.post(path+'/trials',json=dict(request_id='seal-'+partition,strategy=registration['strategy'],partition=partition),timeout=180)
            assert response.status_code==200 and response.json()['status']=='completed',response.text
        response=requests.post(path+'/selection',json=dict(strategy=registration['strategy'],rationale='Freeze QA selection after reviewed training and tuning; no final reveal.'),timeout=30)
        assert response.status_code==200,response.text
        page.locator('#mean-study-load').click()
        page.wait_for_function('document.querySelector("#mean-study-detail").textContent.includes("locked_candidate_not_revealed")')
        page.locator('#mean-source').select_option(source_id);page.locator('#mean-source-load').click()
        page.wait_for_function('document.querySelector("#mean-protocol").textContent.includes("Accepted protocol")')
        assert page.locator('#mean-run').is_disabled()
        page.locator('#mean-job-load').click();page.wait_for_function('!document.querySelector("#mean-result").hidden')
        page.wait_for_function('!document.querySelector("#mean-replay").disabled');page.locator('#mean-replay').click()
        page.wait_for_function('document.querySelector("#mean-status").textContent.includes("Replay verified")')
        page.screenshot(path=str(out/'sealed-mobile.png'),full_page=True)
        assert not errors,errors
        browser.close()
    report=dict(status='passed_main' if root.endswith(':8000') else 'passed_isolated',study_id=study_id,source_optimizer_id=source_id,
        request_id=job['request_id'],request_seconds=round(seconds,3),errors=errors,
        scope='Real frozen BTC/ETH short-source unavailable estimates, GUI pre-outcome protocol, exact export/replay/retry/reload, legacy-source guard, sealed selection, stale study/job guards and mobile. Explicit synthetic numerical-core available-result rendering, all999resample pagination and retained failure display.')
    (out/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
