"""Real-data browser acceptance for the Statistical Arbitrage and Derivatives labs plus risk-budget controls."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/')
    output=Path('artifacts/pairs-derivatives');output.mkdir(parents=True,exist_ok=True)
    errors=[];evidence={}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        # ---- Statistical Arbitrage Lab
        page.goto(root+'/lab#pairs',wait_until='domcontentloaded')
        assert page.locator('#q-heading').inner_text()=='Statistical Arbitrage Lab'
        page.locator('#q-product').select_option('spot');page.locator('#q-interval').select_option('1h');page.locator('#q-limit').fill('1000')
        page.locator('#pairs-symbols').fill('BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT')
        with page.expect_response(lambda r:r.url.endswith('/labs/pairs') and r.request.method=='POST',timeout=180000) as pending:
            page.locator('#pairs-run').click()
        response=pending.value;assert response.status==200,response.text();result=response.json()
        research=result['research']
        assert research['selection']['tested']==6
        assert research['formation_bars']+research['evaluation_bars']==research['bars']
        assert all(p['holm_pvalue'] is None or p['holm_pvalue']>=p['coint_pvalue'] for p in research['selection']['pairs'])
        page.wait_for_function('!document.querySelector("#pairs-export").disabled')
        assert page.locator('#pairs-selection tbody tr').count()==6
        assert page.locator('#pairs-chosen tbody tr').count()==2
        assert page.locator('#pairs-spread svg').count()==1
        replay=requests.post(root+'/api/quant/labs/pairs',json=result['settings'],timeout=180);replay.raise_for_status()
        assert replay.json()['analysis_hash']==result['analysis_hash']
        with page.expect_download() as download:page.locator('#pairs-export').click()
        target=output/'pairs.json';download.value.save_as(target);assert json.loads(target.read_text())['analysis_hash']==result['analysis_hash']
        evidence['pairs']=dict(hash=result['analysis_hash'],chosen=[research['chosen_pair']['leg_a'],research['chosen_pair']['leg_b']],
            trades=research['simulation']['summary']['trades'],net=research['simulation']['summary']['net_realized_pnl'])
        page.set_viewport_size({'width':320,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'pairs-mobile.png'),full_page=True);page.set_viewport_size({'width':1440,'height':1000})
        print('PASS pairs',evidence['pairs'])
        # ---- Derivatives Lab
        page.goto(root+'/lab#derivatives',wait_until='domcontentloaded')
        assert page.locator('#q-heading').inner_text()=='Derivatives Lab'
        page.locator('#deriv-symbol').fill('ETHUSDT');page.locator('#deriv-limit').fill('300')
        with page.expect_response(lambda r:r.url.endswith('/labs/derivatives') and r.request.method=='POST',timeout=180000) as pending:
            page.locator('#deriv-run').click()
        response=pending.value;assert response.status==200,response.text();result=response.json()
        rows=result['research']['rows'];assert len(rows)==300
        assert result['research']['coverage']['mark']==300 and result['research']['coverage']['funding_rate']>250
        assert result['unavailable']['liquidations']
        page.wait_for_function('!document.querySelector("#deriv-export").disabled')
        assert page.locator('#deriv-latest tbody tr').count()==12 and page.locator('#deriv-rows tbody tr').count()==100
        assert page.locator('#deriv-charts-basis svg').count()==1
        co=result['research']['conditional_outcomes'];assert co['baseline']['count']>=250,co['baseline']
        assert page.locator('#deriv-outcomes tbody tr').count()==1+len(co['by_price_oi'])+len(co['by_crowding'])
        evidence['outcomes']=dict(baseline=co['baseline'],by_price_oi={k:(v['count'],v['mean_net_pct']) for k,v in co['by_price_oi'].items()},by_crowding={k:(v['count'],v['mean_net_pct']) for k,v in co['by_crowding'].items()})
        evidence['derivatives']=dict(hash=result['analysis_hash'],status=result['status'],coverage=result['research']['coverage'],
            funding_interval_hours=result['research']['funding_interval_hours'])
        page.set_viewport_size({'width':320,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'derivatives-mobile.png'),full_page=True);page.set_viewport_size({'width':1440,'height':1000})
        print('PASS derivatives',evidence['derivatives'])
        # ---- Portfolio Manager over immutable saved backtests
        page.goto(root+'/lab#portfolio',wait_until='domcontentloaded')
        assert page.locator('#q-heading').inner_text()=='Portfolio Manager'
        page.wait_for_function('document.querySelectorAll("#portfolio-backtests input").length>=2')
        boxes=page.locator('#portfolio-backtests input')
        for i in range(min(3,boxes.count())):boxes.nth(i).check()
        page.locator('#portfolio-method').select_option('risk_budget')
        with page.expect_response(lambda r:r.url.endswith('/portfolio/allocate'),timeout=60000) as pending:page.locator('#portfolio-run').click()
        response=pending.value;assert response.status==200,response.text();result=response.json()
        total=sum(float(v) for v in result['research']['allocated_capital'].values())+float(result['research']['unallocated_cash'])
        assert abs(total-100000)<1e-6,total
        page.wait_for_function('!document.querySelector("#portfolio-export").disabled')
        assert page.locator('#portfolio-allocation tbody tr').count()==min(3,boxes.count())
        assert page.locator('#portfolio-corr-est table').count()==1
        usage=result['research']['summary']['usage'];assert usage and float(usage['max_leverage'])<=1.0000001,usage
        assert 'Holding-window fees (exact)' in page.locator('#portfolio-summary').inner_text()
        evidence['portfolio']=dict(hash=result['analysis_hash'],weights=result['research']['weights'],holding_fees=usage['holding_fees_total'],
            mean_utilization_pct=usage['mean_utilization_pct'],max_leverage=usage['max_leverage'])
        page.set_viewport_size({'width':320,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'portfolio-mobile.png'),full_page=True);page.set_viewport_size({'width':1440,'height':1000})
        print('PASS portfolio')
        # ---- Backtest risk-budget controls are present and disabled by default
        page.goto(root+'/lab#backtest',wait_until='domcontentloaded')
        assert not page.locator('#backtest-risk-enabled').is_checked()
        json.loads(page.locator('#backtest-risk-policy').input_value())
        assert not errors,errors
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence,js_errors=errors),indent=2))
    print('PASS all; zero JS errors')


if __name__=='__main__':main()
