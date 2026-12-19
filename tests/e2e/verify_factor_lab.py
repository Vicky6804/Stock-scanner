"""Real cached spot/perpetual factors; synthetic decile rendering is separate."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
from time import perf_counter

import requests
from playwright.sync_api import sync_playwright
from scipy.stats import rankdata

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.quant.factor_api import report as frozen_report
from app.quant.market_data import utc_ms
from app.quant.portfolio_ledger import digest
import test_quant_factor_research as fixtures


def synthetic_report():
    fixture=fixtures.FactorResearchTests();symbols=['S'+str(i).zfill(2)+'USDT' for i in range(10)]
    plan=fixture.request(symbols=symbols,model=dict(name='SYNTHETIC diagnostic rendering fixture',factors=[dict(factor='momentum')]))
    plan.dataset=plan.dataset.model_copy(update=dict(start=fixtures.START,end=fixtures.START+12*fixtures.STEP,limit=12))
    datasets={}
    for symbol,bars in fixture.data(n=12,symbols=symbols).items():
        identity=dict(schema=1,venue='binance',product='spot',symbol=symbol,interval='1m',start=plan.dataset.start,
            end=plan.dataset.end,bars=[b.model_dump(mode='json') for b in bars])
        datasets[symbol]=dict(identity,status='ok',dataset_hash=digest(identity),source='Explicit synthetic fixture, not market prices',quality=dict(missing_count=0))
    return frozen_report(datasets,{},plan,utc_ms())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/factor-lab');out.mkdir(parents=True,exist_ok=True)
    errors=[];evidence={};hour=3600000
    with sqlite3.connect('data/quant.sqlite3') as db:
        end=db.execute("SELECT min(last) FROM (SELECT max(ended) last FROM research_candles WHERE interval='1h' AND symbol IN ('BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT') GROUP BY product,symbol)").fetchone()[0]
    start=end-250*hour
    from datetime import datetime,timezone
    iso=lambda t:datetime.fromtimestamp(t/1000,timezone.utc).strftime('%Y-%m-%dT%H:%M')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport=dict(width=1440,height=1000),accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(root+'/lab#factors',wait_until='domcontentloaded')
        page.wait_for_function('document.querySelectorAll("#factor-definitions tbody tr").length===11')
        assert page.locator('#q-heading').inner_text()=='Factor Research Lab'
        assert page.locator('#q-load').is_hidden() and page.locator('#q-status').is_hidden()
        page.locator('#q-interval').select_option('1h');page.locator('#q-limit').fill('250')
        page.locator('#factor-start').fill(iso(start));page.locator('#factor-end').fill(iso(end))
        for product in ['spot','perpetual']:
            page.locator('#q-product').select_option(product)
            assert page.locator('#factor-export').is_disabled()
            started=perf_counter()
            with page.expect_response(lambda r:r.url.endswith('/labs/factors') and r.request.method=='POST',timeout=180000) as pending:
                page.locator('#factor-run').click()
            response=pending.value;assert response.status==200,response.text();report=response.json();seconds=perf_counter()-started
            assert report['status']=='ok',report['errors']
            assert report['research']['eligible_decisions']>100
            assert report['settings']['dataset']['product']==product
            assert len(report['datasets'])==4 and all(d['quality']['missing_count']==0 for d in report['datasets'].values())
            panel=next(p for p in report['research']['timeline'] if p['eligible'])
            for f in report['settings']['model']['factors']:
                raw=[float(r['raw'][f['factor']]) for r in panel['rows']]
                expected=(rankdata(raw,method='average')-1)/2
                assert all(abs(float(row['normalized'][f['factor']])-wanted)<1e-12 for row,wanted in zip(panel['rows'],expected))
            page.wait_for_function('!document.querySelector("#factor-result").hidden')
            assert page.locator('#factor-rankings tbody tr').count()==3
            assert page.locator('#factor-summary tbody tr').count()==7
            assert page.locator('#factor-exposures tbody tr').count()==9
            assert page.locator('#factor-deciles tbody tr').count()==0
            assert 'ten fixed-universe' in page.locator('#factor-decile-status').inner_text()
            assert page.locator('#factor-redundancy-table tbody tr').count()==3
            with page.expect_download() as download:page.locator('#factor-export').click()
            download.value.save_as(out/(product+'.json'))
            assert json.loads((out/(product+'.json')).read_text(encoding='utf-8'))==report
            page.wait_for_function('!document.querySelector("#factor-replay").disabled');page.locator('#factor-replay').click()
            page.wait_for_function('document.querySelector("#factor-status").textContent.includes("Replay verified")')
            page.locator('#factor-time').select_option(index=0)
            assert 'Mandatory known-NATR' in page.locator('#factor-rankings').inner_text()
            assert all(text=='Unavailable' for text in page.locator('#factor-rankings tbody tr td:nth-child(2)').all_text_contents())
            page.locator('#factor-next').click();assert '26–50' in page.locator('#factor-page').inner_text()
            evidence[product]=dict(analysis_hash=report['analysis_hash'],result_hash=report['result_hash'],
                eligible_decisions=report['research']['eligible_decisions'],request_seconds=round(seconds,3),
                response_bytes=len(response.body()),work_units=report['research']['work_units'])
        # Exact same real report survives provider-free replay; GUI risk changes
        # invalidate old outcomes immediately and cannot be rescued by scores.
        page.locator('#factor-form details summary').click()
        page.locator('#factor-max-natr').fill('0.001')
        assert page.locator('#factor-result').is_hidden() and page.locator('#factor-export').is_disabled()
        with page.expect_response(lambda r:r.url.endswith('/labs/factors') and r.request.method=='POST',timeout=180000) as blocked:
            page.locator('#factor-run').click()
        risk=blocked.value.json();assert risk['research']['eligible_decisions']==0
        page.wait_for_function('!document.querySelector("#factor-result").hidden')
        assert all(text=='Unavailable' for text in page.locator('#factor-rankings tbody tr td:nth-child(2)').all_text_contents())
        page.locator('#factor-max-natr').fill('10')
        # Explicitly labeled synthetic AVAILABLE decile UI rendering, not a
        # replacement for the real HTTP/data path above.
        synthetic=synthetic_report();pattern='**/api/quant/labs/factors'
        page.route(pattern,lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(synthetic)))
        page.locator('#factor-run').click()
        page.wait_for_function('document.querySelector("#factor-fingerprint").textContent.includes("SYNTHETIC")')
        assert page.locator('#factor-rankings tbody tr').count()==10
        assert page.locator('#factor-deciles tbody tr').count()==10
        page.locator('#factor-horizon').select_option('3')
        assert all(text=='7' for text in page.locator('#factor-deciles tbody tr td:nth-child(2)').all_text_contents())
        page.locator('#factor-horizon').select_option('1')
        assert all(text=='9' for text in page.locator('#factor-deciles tbody tr td:nth-child(2)').all_text_contents())
        page.set_viewport_size(dict(width=390,height=844))
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(out/'synthetic-mobile.png'),full_page=True);page.unroute(pattern)
        held=[];page.route(pattern,lambda route:held.append(route));page.locator('#factor-run').click();page.wait_for_timeout(100);assert held
        page.locator('#factor-model-name').fill('Changed selection while response pending')
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(report));page.wait_for_timeout(100)
        assert page.locator('#factor-result').is_hidden() and page.locator('#factor-export').is_disabled();page.unroute(pattern)
        # Required unavailable derivative factor cannot become an invented zero.
        page.locator('#factor-weights').fill('[{"factor":"momentum"},{"factor":"derivatives_positioning"}]')
        with page.expect_response(lambda r:r.url.endswith('/labs/factors') and r.request.method=='POST',timeout=180000) as unknown:
            page.locator('#factor-run').click()
        unavailable=unknown.value.json();assert unavailable['research']['eligible_decisions']==0
        page.wait_for_function('!document.querySelector("#factor-result").hidden')
        assert 'derivatives_positioning' in page.locator('#factor-rankings').inner_text()
        page.screenshot(path=str(out/'unavailable-mobile.png'),full_page=True)
        assert not errors,errors;browser.close()
    result=dict(status='passed_isolated' if root.endswith(':8010') else 'passed_main',base_url=root,evidence=evidence,errors=errors,
        scope='Real fixed cached BTC/ETH/SOL/BNB spot+perpetual source path, independent ranks, frozen export/replay, gate precedence, unknown derivatives, coverage pagination, stale responses and mobile. Ten-asset decile rendering separately labeled synthetic.')
    (out/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))


if __name__=='__main__':main()
