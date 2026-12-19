"""Real-data paper session: create, two forward ticks without divergence, idempotent retick, emergency stop."""
import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright


def filters(root,symbol):
    data=requests.get(root+'/api/quant/instruments',params=dict(product='spot'),timeout=60).json()
    item=next(i for i in data['instruments'] if i['symbol']==symbol);f={x['filterType']:x for x in item['filters']}
    strip=lambda v:v.rstrip('0').rstrip('.') if '.' in v else v
    return dict(tick_size=strip(f['PRICE_FILTER']['tickSize']),step_size=strip(f['LOT_SIZE']['stepSize']),min_quantity=strip(f['LOT_SIZE']['minQty']),
        min_notional=strip(f['NOTIONAL']['minNotional']),buy_capacity_base='1',sell_capacity_base='1')


def wait_next_minute(pad=5):
    now=time.time();time.sleep(60-now%60+pad)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/paper-trading');output.mkdir(parents=True,exist_ok=True)
    identifier='paper-verify-'+uuid4().hex[:10]
    definition=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['ema_crossover']
    definition.update(name='Paper browser verification',symbols=['BTCUSDT'],timeframe='1m',cooldown_bars=0,
        entry=dict(kind='condition',timeframe='1m',field='close',operator='gt',value=0),exit=None,confirmation=None)
    definition['risk'].update(stop_loss_pct='20',take_profit_pct=None,max_holding_bars=3,min_quote_volume='0',max_positions=1)
    saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=definition),timeout=30)
    assert saved.status_code==200,saved.text
    execution=dict(dataset=dict(product='spot',symbol='BTCUSDT',interval='1m',limit=300),spread_bps='10',
        assumption_source='Explicit paper capacity and current exchange-filter assumptions',instruments={'BTCUSDT':filters(root,'BTCUSDT')})
    errors=[];evidence={}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#paper',wait_until='domcontentloaded')
        assert page.locator('#q-heading').inner_text()=='Paper Trading'
        page.wait_for_function('document.querySelector("#paper-live").textContent.includes("disabled")')
        page.locator('#paper-strategy').fill(identifier);page.locator('#paper-execution').fill(json.dumps(execution))
        page.locator('#paper-create').click()
        page.wait_for_function('document.querySelector("#paper-state").textContent.includes("status active")')
        session=page.locator('#paper-session').input_value();assert session.startswith('paper-')
        wait_next_minute(0)  # the engine needs two completed bars in the session window
        for n in (1,2):
            wait_next_minute()
            with page.expect_response(lambda r:r.url.endswith('/tick'),timeout=120000) as pending:page.locator('#paper-tick').click()
            assert pending.value.status==200,pending.value.text()
            page.wait_for_function(f'document.querySelector("#paper-state").textContent.includes("{n} ticks")',timeout=60000)
        detail=requests.get(root+f'/api/quant/paper/sessions/{session}',timeout=30).json()
        assert detail['status']=='active' and len(detail['ticks'])==2
        latest=detail['latest']
        assert latest['summary']['audit_status']=='verified'
        retick=requests.post(root+f'/api/quant/paper/sessions/{session}/tick',timeout=120)
        assert retick.status_code==200 and retick.json()['end_time'] in (latest['end_time'],latest['end_time']+60000)
        assert page.locator('#paper-decisions tbody tr').count()>=1
        page.on('dialog',lambda d:d.accept())
        page.locator('#paper-stop').click()
        page.wait_for_function('document.querySelector("#paper-state").textContent.includes("status stopped")')
        assert requests.post(root+f'/api/quant/paper/sessions/{session}/tick',timeout=60).status_code==409
        page.set_viewport_size({'width':320,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'paper-mobile.png'),full_page=True)
        evidence=dict(session=session,ticks=[t['end_time'] for t in detail['ticks']],equity=latest['summary']['equity'],
            fills=len(latest['summary']['fills']),run_hash=latest['run_hash'])
        assert not errors,errors
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence,js_errors=errors),indent=2))
    print('PASS paper',evidence)


if __name__=='__main__':main()
