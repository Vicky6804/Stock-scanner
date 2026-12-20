"""Real-data perpetual long+short (direction both) backtest via API and UI, with exact replay."""
import argparse,json
from pathlib import Path
from uuid import uuid4
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/perp-both');output.mkdir(parents=True,exist_ok=True)
    identifier='perp-both-'+uuid4().hex[:10]
    d=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['bollinger_reversion']
    z=lambda op,v:dict(kind='condition',timeframe='1h',field='price_zscore',operator=op,value=v)
    d.update(name='Perpetual two-sided reversion verification',product='perpetual',direction='both',symbols=['ETHUSDT'],timeframe='1h',
        hypothesis='Stretched ETH perpetual deviations in either direction may revert; research only.',
        entry=z('lt',-1.5),exit=z('gte',0),short_entry=z('gt',1.5),short_exit=z('lte',0),confirmation=None,invalidation_exit=None)
    d['risk'].update(stop_loss_pct='4',max_holding_bars=48,min_quote_volume='0')
    saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=d),timeout=30);assert saved.status_code==200,saved.text
    body=dict(limit=720,leverage='3',max_leverage='5',maintenance_margin_rate='0.005',initial_wallet='10000',margin_per_trade='500',
        min_liquidation_distance_pct='10',assumption_source='Declared 0.5% maintenance rate; not an account bracket')
    first=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/perp-backtests',json=body,timeout=300);assert first.status_code==200,first.text
    r=first.json();trades=r['result']['trades'];sides={t['side'] for t in trades}
    assert sides=={'long','short'},('expected both sides traded over 720 real hours',sides,len(trades))
    opens=[e for e in r['result']['events'] if e['event']=='open'];assert all(e.get('side') in ('long','short') for e in opens)
    assert any('Direction both' in x for x in r['limitations'])
    replay=requests.post(root+f"/api/quant/perp-backtests/{r['run_hash']}/replay",timeout=300).json();assert replay['status']=='matched',replay
    body['end']=r['window']['end']
    cross=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/perp-backtests',json={**body,'margin_mode':'cross'},timeout=300);assert cross.status_code==200,cross.text
    c=cross.json();assert c['settings'].get('margin_mode')=='cross' and c['run_hash']!=r['run_hash']
    assert any('Cross margin' in x for x in c['limitations'])
    cross_replay=requests.post(root+f"/api/quant/perp-backtests/{c['run_hash']}/replay",timeout=300).json();assert cross_replay['status']=='matched',cross_replay
    errors=[]
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1280,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#builder');page.wait_for_timeout(1500)
        page.goto(root+'/lab#backtest');page.fill('#perp-strategy',identifier);page.fill('#perp-limit','720');page.fill('#perp-max-leverage','5');page.fill('#perp-mmr','0.005');page.fill('#perp-min-distance','10')
        page.click('#perp-run');page.wait_for_function("document.querySelector('#perp-status').textContent.includes('run ')",timeout=300000)
        text=page.locator('#perp-trades').inner_text();assert 'long' in text and 'short' in text
        b.close()
    assert not errors,errors
    evidence=dict(run_hash=r['run_hash'],summary=r['result']['summary'],long=sum(t['side']=='long' for t in trades),short=sum(t['side']=='short' for t in trades),replay=replay['status'],cross_summary=c['result']['summary'],cross_replay=cross_replay['status'])
    (output/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS perp both',evidence)


if __name__=='__main__':main()
