"""Real frozen BTC/ETH stress executions, baseline proof and financial audits."""
import argparse
from copy import deepcopy
from decimal import Decimal,localcontext
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/execution-stress');output.mkdir(parents=True,exist_ok=True)
    manifest=next(s['manifest'] for s in requests.get(root+'/api/quant/validation/studies',timeout=30).json()['studies']
        if s['manifest']['timeframe']=='1h' and s['manifest']['partitions']['train']['bars']>=60 and set(s['manifest']['symbols'])=={'BTCUSDT','ETHUSDT'})
    suffix=uuid4().hex[:12];study_id='stress-qa-'+suffix;source_id='stress-source-'+suffix;strategy_id='stress-base-'+suffix
    base=requests.get(root+f'/api/quant/strategies/{manifest["registered_strategy"]["strategy_id"]}/versions/{manifest["registered_strategy"]["version"]}',timeout=30).json()
    definition=deepcopy(base['definition']);definition.update(name='Execution stress browser QA',cooldown_bars=0,pyramiding_additions=0,
        entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None,regime_filter=None,asset_selection=None,confirmation=None,invalidation_exit=None)
    definition['execution']['fee_bps_per_side']='20';definition['parameters']['percentile_lookback']=500
    definition['risk'].update(stop_loss_pct='20',take_profit_pct=None,max_holding_bars=5,min_quote_volume='0',max_positions=2,max_daily_trades=10000)
    definition['assumptions']=list(dict.fromkeys(definition['assumptions']+['QA fees of20bps per side are explicit cost hypotheses, not venue quotes.',
        'A deliberately long volatility-percentile warmup must remain unavailable when history is insufficient.']))
    response=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=strategy_id,definition=definition),timeout=30)
    assert response.status_code==200,response.text
    execution=dict(manifest['execution_assumptions']);execution['dataset']=dict(product=manifest['product'],symbol=manifest['symbols'][0],interval='1h',
        start=manifest['start'],end=manifest['end'],limit=manifest['total_bars'],closed_only=True)
    registration=dict(study_id=study_id,name='Execution stress browser QA',strategy=dict(strategy_id=strategy_id,version=1),execution=execution,
        split=dict(train_bars=manifest['partitions']['train']['bars'],validation_bars=manifest['partitions']['validation']['bars'],holdout_bars=manifest['partitions']['holdout']['bars'],embargo_bars=manifest['embargo_bars']),prior_data_exposure='previously_inspected')
    response=requests.post(root+'/api/quant/validation/studies',json=registration,timeout=120);assert response.status_code==200,response.text
    response=requests.post(root+'/api/quant/validation/studies/'+study_id+'/trials',json=dict(request_id=source_id,strategy=registration['strategy'],partition='train'),timeout=180)
    assert response.status_code==200,response.text;source=response.json();assert source['status']=='completed',source;errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)));page.goto(root+'/lab#stress',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#stress-study").options).some(o=>o.value===id)',arg=study_id)
        assert page.locator('#q-heading').inner_text()=='Execution Stress Testing';assert page.locator('#q-request').is_hidden()
        page.locator('#stress-study').select_option(study_id);page.locator('#stress-study-load').click()
        page.wait_for_function('(id)=>Array.from(document.querySelector("#stress-source").options).some(o=>o.value===id)',arg=source_id)
        page.locator('#stress-source').select_option(source_id);page.locator('#stress-source-load').click()
        page.wait_for_function('!document.querySelector("#stress-run").disabled')
        costs=[dict(label='fees_2x',fee_multiplier='2'),dict(label='slippage_add',slippage_add_bps='10'),dict(label='invalid_fee',fee_multiplier='10',fee_add_bps='100')]
        page.locator('#stress-costs').fill(json.dumps(costs));started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/stress') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#stress-run').click()
        assert response.value.status==200,response.value.text();job=response.value.json();seconds=perf_counter()-started
        assert job['status']=='completed' and job['result']['baseline_reproduced'],job
        rows=job['result']['cases'];assert len(rows)==9 and job['result']['verified_cases']==8
        context=job['result']['baseline_regime'];assert context['reference_symbol']=='BTCUSDT'
        assert context['known_periods']+context['unknown_periods']==source['result']['run']['execution_window']['bars']
        assert context['reconciliation']['reconciled']
        assert all(p['state_observation_end']<=p['start'] for p in context['periods'] if p['state'] is not None)
        assert rows[3]['status']=='invalid' and job['generated']['cases'][3]['definition']['execution']['fee_bps_per_side']=='300'
        for row in [r for r in rows if r['status']=='completed']:
            trial=requests.get(root+'/api/quant/validation/studies/'+study_id+'/trials/'+row['request_id'],timeout=30).json()
            assert all(b['end_time']<=job['source_execution_window']['end'] for frames in trial['result']['run']['datasets'].values() for d in frames.values() for b in d['bars'])
            if row['kind']=='baseline':
                for key in ('portfolio','equity_curve','order_events','positions','risk_events','audit','reconciliation'):
                    assert trial['result']['run'][key]==source['result']['run'][key],key
            if row['kind']=='symbol':
                assert trial['result']['run']['settings']['definition']['symbols']==[row['symbol']]
                assert trial['result']['run']['portfolio']['initial_cash']==source['result']['run']['portfolio']['initial_cash']
                assert row['comparison'] is None
        page.wait_for_function('!document.querySelector("#stress-result").hidden && document.querySelector("#stress-cases tbody")?.rows.length===9')
        page.locator('#stress-display').select_option('2')
        page.wait_for_function('(hash)=>document.querySelector("#stress-case-metrics").textContent.includes(hash)',arg=rows[1]['run_hash'])
        assert page.locator('#stress-equity svg polyline').count()==2
        with page.expect_download() as download:page.locator('#stress-case-export').click()
        download.value.save_as(output/'fee-case.json');fee_case=json.loads((output/'fee-case.json').read_text(encoding='utf-8'))
        with localcontext() as context:
            context.prec=50;expected=sum((Decimal(e['receipt']['quantity'])*Decimal(e['receipt']['price'])*Decimal('40')/10000 for e in fee_case['result']['run']['order_events'] if e['status']=='fill'),Decimal(0))
        assert expected==Decimal(rows[1]['fees_quote'])
        with page.expect_download() as download:page.locator('#stress-export').click()
        download.value.save_as(output/'experiment.json');assert json.loads((output/'experiment.json').read_text(encoding='utf-8'))==job
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#stress-replay').click()
        assert response.value.status==200,response.value.text();assert response.value.json()['cases_verified']==8
        page.wait_for_function('document.querySelector("#stress-status").textContent.startsWith("Stress replay verified")')
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        page.wait_for_function('Number(document.querySelector("#stress-equity svg").getAttribute("viewBox").split(" ")[2])<400')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        page.locator('#stress-display').select_option('4');assert page.locator('#stress-equity svg').count()==0
        assert page.locator('#stress-case-export').is_disabled() and 'invalid' in page.locator('#stress-detail-status').inner_text()
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/stress') and r.request.method=='POST',timeout=30000) as response:
            page.locator('#stress-run').click()
        assert response.value.json()==job
        page.wait_for_function('!document.querySelector("#stress-run").disabled')
        page.locator('#stress-new-id').click();page.locator('#stress-costs').fill('[]');page.locator('#stress-symbols').uncheck()
        page.locator('#stress-axis').select_option('volatility')
        with page.expect_response(lambda r:r.url.endswith('/'+study_id+'/stress') and r.request.method=='POST',timeout=300000) as response:
            page.locator('#stress-run').click()
        assert response.value.status==200,response.value.text();missing=response.value.json()
        assert missing['status']=='completed' and missing['result']['baseline_reproduced'],missing
        assert missing['result']['baseline_regime']['unknown_periods']==source['result']['run']['execution_window']['bars']
        assert all(r['activity']=='regime_evidence_unavailable' and r['fill_count']==0 for r in missing['result']['cases'][1:])
        page.wait_for_function('(id)=>document.querySelector("#stress-fingerprint").textContent.includes(id)',arg=missing['request_id'])
        assert 'regime_evidence_unavailable' in page.locator('#stress-cases').inner_text()
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#stress-study").options).some(o=>o.value===id)',arg=study_id)
        page.locator('#stress-study').select_option(study_id);page.locator('#stress-study-load').click()
        page.wait_for_function('document.querySelector("#stress-jobs").options.length===2')
        page.locator('#stress-jobs').select_option(job['request_id']);page.locator('#stress-job-load').click()
        page.wait_for_function('!document.querySelector("#stress-case-export").disabled')
        held=[];cost_route='**/api/quant/validation/studies/'+study_id+'/trials/'+rows[1]['request_id']
        page.route(cost_route,lambda r:held.append(r))
        with page.expect_request(lambda r:r.url.endswith('/trials/'+rows[1]['request_id'])):page.locator('#stress-display').select_option('2')
        page.locator('#stress-display').select_option('3')
        page.wait_for_function('(hash)=>document.querySelector("#stress-case-metrics").textContent.includes(hash)',arg=rows[2]['run_hash'])
        assert len(held)==1;held[0].fulfill(status=200,content_type='application/json',body=json.dumps(fee_case));page.wait_for_timeout(200)
        assert rows[2]['run_hash'] in page.locator('#stress-case-metrics').inner_text()
        page.unroute(cost_route)
        held=[];page.route('**/api/quant/validation/studies/'+study_id+'/stress/'+job['request_id'],lambda r:held.append(r))
        with page.expect_request(lambda r:r.url.endswith('/stress/'+job['request_id'])):page.locator('#stress-job-load').click()
        page.locator('#stress-costs').fill('[]');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(job));page.wait_for_timeout(200)
        assert page.locator('#stress-result').is_hidden() and page.locator('#stress-export').is_disabled()
        assert not errors,errors;browser.close()
    public=requests.get(root+'/api/quant/validation/studies/'+study_id,timeout=30).json()
    assert public['holdout_state']=='sealed' and public['selection'] is None
    summary=dict(status='passed',study_id=study_id,job_id=job['request_id'],missing_regime_job_id=missing['request_id'],request_seconds=round(seconds,3),
        planned_cases=9,verified_cases=8,invalid_cases=1,browser_errors=errors,
        checks=['Real frozen BTC/ETH panel','Every baseline financial field reproduced','Actual cost and slippage re-execution','Independent fill-fee sum',
            'Full-capital single-symbol diagnostics','Confirmed-regime entry gates','Original baseline prior-known regime context and PnL reconciliation','Invalid caps retained','Unavailable regime history is explicit',
            'Case financial audit export','Exact full report and execution replay','Immutable retry','Persisted reload','Responsive320px equity overlay',
            'Stale case-detail rejection','Stale parent-response rejection','Final segment sealed'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary))


if __name__=='__main__':main()
