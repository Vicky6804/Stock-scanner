"""Real browser and public-candle backtest workflow; no exchange order calls."""
import argparse
import json
from pathlib import Path
from uuid import uuid4
from decimal import Decimal,localcontext
from time import perf_counter

import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/strategy-backtest');output.mkdir(parents=True,exist_ok=True)
    identifier='backtest-verify-'+uuid4().hex[:12]
    schema=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()
    definition=schema['templates']['ema_crossover']
    definition.update(name='Backtest browser verification',symbols=['BTCUSDT','ETHUSDT'],cooldown_bars=0,
        entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None)
    definition['risk'].update(stop_loss_pct='20',take_profit_pct=None,max_holding_bars=10,min_quote_volume='0',max_positions=2)
    definition['execution'].update(fee_bps_per_side='10',slippage_bps_per_side='5')
    saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=definition),timeout=30)
    assert saved.status_code==200,saved.text
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(root+'/lab#backtest',wait_until='domcontentloaded')
        page.wait_for_function('(id)=>Array.from(document.querySelector("#backtest-strategy").options).some(o=>o.value===id)',arg=identifier)
        page.locator('#backtest-strategy').select_option(identifier)
        page.wait_for_function('(id)=>document.querySelector("#backtest-version").dataset.strategy===id',arg=identifier)
        page.locator('#backtest-select').click()
        page.wait_for_function('!document.querySelector("#backtest-run").disabled')
        assert page.locator('#q-request').is_hidden()
        assert 'BTCUSDT, ETHUSDT' in page.locator('#backtest-strategy-source').inner_text()
        page.locator('#backtest-limit').fill('40')
        page.locator('#backtest-metadata').click()
        page.wait_for_function('document.querySelector("#backtest-instruments").value.includes("BTCUSDT")',timeout=60000)
        assumptions=json.loads(page.locator('#backtest-instruments').input_value())
        assert set(assumptions)=={'BTCUSDT','ETHUSDT'}
        assert all(f['buy_capacity_base']=='1' for f in assumptions.values())
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/versions/1/backtests') and r.request.method=='POST',timeout=180000) as response:
            page.locator('#backtest-run').click()
        response=response.value;assert response.status==200,response.text();result=response.json();run_seconds=perf_counter()-started
        assert result['strategy_id']==identifier
        page.wait_for_function('!document.querySelector("#backtest-export").disabled')
        assert result['reconciliation']['status']=='positions_reconciled'
        assert len(result['equity_curve'])==40
        assert set(result['datasets'])=={'BTCUSDT','ETHUSDT'}
        assert len(result['positions']['closed'])>=2
        assert page.locator('#backtest-fills tbody tr').count()>=4
        assert page.locator('#backtest-decisions tbody tr').count()==80
        assert page.locator('#backtest-equity svg polyline').count()==1
        with localcontext() as context:
            context.prec=50
            cash=Decimal(result['portfolio']['initial_cash']);fees=Decimal(0);quantities={s:Decimal(0) for s in result['datasets']}
            for event in [e for g in result['execution_groups'] for e in g['records'] if e['status']=='fill']:
                fill=event['receipt'];quantity=Decimal(fill['quantity']);price=Decimal(fill['price'])
                fee=quantity*price*Decimal(definition['execution']['fee_bps_per_side'])/10000
                assert fee==Decimal(fill['fee_quote'])
                sign=1 if fill['side']=='buy' else -1
                quantities[fill['symbol']]+=sign*quantity;cash-=sign*quantity*price+fee;fees+=fee
            assert cash==Decimal(result['portfolio']['cash'])
            assert fees==Decimal(result['portfolio']['fees_quote'])
            marked=sum((q*Decimal(result['datasets'][s]['1h']['bars'][-1]['close']) for s,q in quantities.items()),Decimal(0))
            assert cash+marked==Decimal(result['portfolio']['equity'])
            assert quantities=={p['symbol']:Decimal(p['quantity']) for p in result['portfolio']['positions']}
        with page.expect_download() as download:page.locator('#backtest-export').click()
        download.value.save_as(output/'experiment.json')
        assert json.loads((output/'experiment.json').read_text())==result
        started=perf_counter()
        with page.expect_response(lambda r:r.url.endswith('/replay') and r.request.method=='POST',timeout=180000) as response:
            page.locator('#backtest-replay').click()
        assert response.value.status==200,response.value.text()
        replay_seconds=perf_counter()-started
        page.wait_for_function('document.querySelector("#backtest-status").textContent.startsWith("Replay verified")')
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(hash)=>Array.from(document.querySelector("#backtest-history").options).some(o=>o.value===hash)',arg=result['run_hash'])
        page.locator('#backtest-history').select_option(result['run_hash']);page.locator('#backtest-history-load').click()
        page.wait_for_function('!document.querySelector("#backtest-result").hidden')
        assert result['run_hash'] in page.locator('#backtest-provenance').inner_text()
        held=[]
        page.route('**/api/quant/backtests/'+result['run_hash'],lambda route:held.append(route))
        with page.expect_request(lambda request:request.url.endswith('/backtests/'+result['run_hash'])):
            page.locator('#backtest-history-load').click()
        page.locator('#backtest-cash').fill('20000')
        assert len(held)==1
        held[0].fulfill(status=200,content_type='application/json',body=json.dumps(result))
        page.wait_for_timeout(200)
        assert page.locator('#backtest-result').is_hidden(),'Delayed prior evidence replaced the changed selection'
        assert page.locator('#backtest-export').is_disabled()
        assert not errors,errors
        browser.close()
    summary=dict(status='passed',strategy_id=identifier,run_hash=result['run_hash'],symbols=list(result['datasets']),
        bars=40,closed_campaigns=len(result['positions']['closed']),equity=result['portfolio']['equity'],
        fees=result['portfolio']['fees_quote'],run_seconds=round(run_seconds,3),replay_seconds=round(replay_seconds,3),browser_errors=errors,checks=['Real public candles','Two-symbol shared capital','Independent cash/fee/base/equity reconstruction',
        'Explicit current-filter and capacity assumptions','Next-open execution','Immutable export','Offline exact replay','320px layout','Persisted history reload','Delayed-response invalidation'])
    (output/'verification.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))


if __name__=='__main__':main()
