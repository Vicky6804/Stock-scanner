"""Real-data prospective holdout: register in the UI, early evaluation refused, evaluate after post-lock bars, immutable replay."""
import argparse,json,sys,time
from pathlib import Path
from uuid import uuid4
import requests
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).parent))
from verify_paper_trading import filters


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/holdout');out.mkdir(parents=True,exist_ok=True);errors=[]
    identifier='holdout-verify-'+uuid4().hex[:10]
    d=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['ema_crossover']
    d.update(name='Holdout verification',symbols=['BTCUSDT'],timeframe='1m',cooldown_bars=0,confirmation=None,
        entry=dict(kind='condition',timeframe='1m',field='close',operator='gt',value=0),exit=None)
    d['risk'].update(min_quote_volume='0',max_holding_bars=1)
    assert requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=d),timeout=30).status_code==200
    execution=dict(dataset=dict(product='spot',symbol='BTCUSDT',interval='1m',limit=300),spread_bps='10',
        assumption_source='Current exchange filters; explicit 1-unit base capacity per candle',instruments={'BTCUSDT':filters(root,'BTCUSDT')})
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1280,'height':900})
        page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:m.type=='error' and 'status of 409' not in m.text and errors.append(m.text))
        page.goto(root+'/lab#paper');page.fill('#paper-strategy',identifier);page.fill('#paper-version','1');page.fill('#paper-execution',json.dumps(execution))
        page.fill('#holdout-min-bars','2');page.click('#holdout-create');page.wait_for_function("document.querySelector('#holdout-status').textContent.startsWith('Registered')")
        hid=page.locator('#holdout-status').inner_text().split()[1].rstrip(';')
        page.locator('#holdout-list tr',has_text=hid).get_by_role('button',name='Evaluate').click();page.wait_for_function("document.querySelector('#holdout-status').textContent.includes('required post-lock bars')")
        h=requests.get(root+f'/api/quant/holdouts/{hid}',timeout=30).json()
        assert h['lock_time']>h['created'],'lock must be after registration'
        wait=(h['lock_time']+2*60000+5000)/1000-time.time()
        if wait>0:time.sleep(wait)
        page.locator('#holdout-list tr',has_text=hid).get_by_role('button',name='Evaluate').click()
        page.wait_for_function("document.querySelector('#holdout-status').textContent.includes('post-lock bars ·')",timeout=240000)
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    again=requests.post(root+f'/api/quant/holdouts/{hid}/evaluate',timeout=300).json()
    stored=requests.get(root+f'/api/quant/holdouts/{hid}',timeout=30).json()['evaluations']
    assert stored and stored[0]['run_hash'] and stored[0]['lock_time']==h['lock_time']
    evidence=dict(holdout=hid,lock_time=h['lock_time'],evaluations=[(e['end_time'],e['bars'],e['equity'],e['closed_campaigns'],e['audit']) for e in stored],latest_bars=again['bars'])
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS holdout',evidence)


if __name__=='__main__':main()
