"""Browser verification on previously executed real-market frozen evidence."""
import argparse
from decimal import Decimal,localcontext
import json
from pathlib import Path
from time import perf_counter

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-performance');output.mkdir(parents=True,exist_ok=True)
    summaries=requests.get(root+'/api/quant/backtests',timeout=30).json()['backtests'];sources=[]
    for summary in summaries[:12]:
        source=requests.get(root+'/api/quant/backtests/'+summary['run_hash'],timeout=30).json()
        if len(source['positions']['closed'])>=2:sources.append(source)
        if len(sources)>=2:break
    assert len(sources)>=2,'Run the real-candle backtest workflow before this analytics verifier'
    source=sources[0];run=source['run_hash'];errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(root+'/lab#performance',wait_until='domcontentloaded')
        page.wait_for_function('(hash)=>Array.from(document.querySelector("#performance-run").options).some(o=>o.value===hash)',arg=run)
        assert page.locator('#q-request').is_hidden()
        page.locator('#performance-run').select_option(run)
        started=perf_counter()
        with page.expect_response(lambda r:'/performance?' in r.url and r.request.method=='GET') as response:page.locator('#performance-analyze').click()
        assert response.value.status==200,response.value.text();report=response.value.json();seconds=perf_counter()-started
        page.wait_for_function('!document.querySelector("#performance-export").disabled')
        with localcontext() as context:
            context.prec=50
            net=Decimal(source['portfolio']['equity'])-Decimal(source['portfolio']['initial_cash'])
            pnl=[Decimal(c['realized_pnl']) for c in source['positions']['closed']]
            factor=sum((v for v in pnl if v>0),Decimal(0))/-sum((v for v in pnl if v<0),Decimal(0))
            assert Decimal(report['summary']['net_profit_quote'])==net
            assert Decimal(report['trades']['profit_factor']['value'])==factor
            peak=float(source['portfolio']['initial_cash']);maximum=0
            for point in source['equity_curve']:
                equity=float(point['equity']);peak=max(peak,equity);maximum=max(maximum,100*(peak-equity)/peak)
            assert abs(float(report['summary']['max_drawdown_pct'])-maximum)<1e-10
        assert report['summary']['sharpe']['value'] is None
        assert '30 calendar days' in page.locator('#performance-unavailable').inner_text()
        assert page.locator('#performance-equity-chart svg polyline').count()==2
        assert page.locator('#performance-drawdown-chart svg polyline').count()==1
        assert page.locator('#performance-return-chart svg rect').count()>0
        assert page.locator('#performance-duration-chart svg rect').count()>0
        assert page.locator('#performance-excursions tbody tr').count()>=4
        assert 'partial' in page.locator('#performance-months').inner_text()
        page.locator('#performance-group').select_option('entry_regime')
        assert 'unavailable' in page.locator('#performance-breakdowns').inner_text()
        with page.expect_download() as download:page.locator('#performance-export').click()
        download.value.save_as(output/'analytics.json');assert json.loads((output/'analytics.json').read_text())==report
        page.locator('#performance-compare-runs').select_option([s['run_hash'] for s in sources])
        with page.expect_response(lambda r:r.url.endswith('/performance/compare') and r.request.method=='POST') as response:
            page.locator('#performance-compare').click()
        assert response.value.status==200,response.value.text();comparison=response.value.json()
        assert comparison['same_market_sample']==(sources[0]['settings']['bars']==sources[1]['settings']['bars'])
        page.wait_for_function('document.querySelectorAll("#performance-comparison tbody tr").length===2')
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        held=[];page.route('**/api/quant/backtests/*/performance?*',lambda route:held.append(route))
        with page.expect_request(lambda r:'/performance?' in r.url):page.locator('#performance-analyze').click()
        page.locator('#performance-rf').fill('5');assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(report));page.wait_for_timeout(200)
        assert page.locator('#performance-result').is_hidden()
        assert page.locator('#performance-export').is_disabled()
        assert not errors,errors;browser.close()
    summary=dict(status='passed',run_hash=run,analytics_hash=report['analytics_hash'],seconds=round(seconds,3),browser_errors=errors,
        net_profit=report['summary']['net_profit_quote'],max_drawdown_pct=report['summary']['max_drawdown_pct'],
        closed_campaigns=report['trades']['closed_campaigns'],checks=['Real frozen execution evidence','Independent net PnL/profit factor/drawdown',
            'Unavailable short-sample Sharpe','Equity/benchmark and drawdown charts','Return and holding distributions','Partial-month heatmap',
            'Retained regime missingness','Exact export','Scoped experiment comparison','320px layout','Delayed-response invalidation'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
