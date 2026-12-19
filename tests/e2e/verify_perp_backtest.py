"""Real-data perpetual short backtest via API: leverage, funding, margin checks and exact re-run."""
import argparse,json
from pathlib import Path
from uuid import uuid4
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/perp-backtest');output.mkdir(parents=True,exist_ok=True)
    identifier='perp-verify-'+uuid4().hex[:10]
    d=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['bollinger_reversion']
    d.update(name='Perpetual short verification',product='perpetual',direction='short',symbols=['ETHUSDT'],timeframe='1h',
        hypothesis='Overextended upside deviations on ETH perpetuals may revert; research only.',
        entry=dict(kind='condition',timeframe='1h',field='price_zscore',operator='gt',value=1.5),confirmation=None,invalidation_exit=None,
        exit=dict(kind='condition',timeframe='1h',field='price_zscore',operator='lte',value=0))
    d['risk'].update(stop_loss_pct='4',max_holding_bars=48,min_quote_volume='0')
    saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=d),timeout=30);assert saved.status_code==200,saved.text
    body=dict(limit=720,leverage='3',max_leverage='5',maintenance_margin_rate='0.005',initial_wallet='10000',margin_per_trade='500',
        min_liquidation_distance_pct='10',assumption_source='Declared 0.5% maintenance rate; not an account bracket')
    first=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/perp-backtests',json=body,timeout=300);assert first.status_code==200,first.text
    r=first.json();s=r['result']['summary']
    assert r['funding_settlements']>=80,r['funding_settlements']
    assert all(e['event']!='entry_rejected' for e in r['result']['events']),'3x with a 4% stop should pass margin checks'
    funded=[e for e in r['result']['events'] if e['event']=='funding']
    body['end']=r['window']['end']
    again=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/perp-backtests',json=body,timeout=300).json()
    assert again['run_hash']==r['run_hash'] and again['result']==r['result']
    risky=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/perp-backtests',json={**body,'leverage':'30','max_leverage':'50'},timeout=300).json()
    rejected=[e for e in risky['result']['events'] if e['event']=='entry_rejected']
    assert not s['closed_trades'] or rejected,'30x with a 4% stop must be rejected (stop beyond liquidation)'
    stored=requests.get(root+f"/api/quant/perp-backtests/{r['run_hash']}",timeout=30).json();assert stored['result']==r['result']
    replay=requests.post(root+f"/api/quant/perp-backtests/{r['run_hash']}/replay",timeout=300).json();assert replay['status']=='matched',replay
    errors=[]
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1280,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#backtest');page.fill('#perp-strategy',identifier);page.fill('#perp-limit','720');page.fill('#perp-max-leverage','5');page.fill('#perp-mmr','0.005');page.fill('#perp-min-distance','10')
        page.click('#perp-run');page.wait_for_function("document.querySelector('#perp-status').textContent.includes('run ')",timeout=300000)
        ui_rows=page.locator('#perp-trades tbody tr').count();assert ui_rows==min(200,s['closed_trades']),(ui_rows,s['closed_trades'])
        page.click('#perp-replay');page.wait_for_function("document.querySelector('#perp-status').textContent.startsWith('Replay matched')",timeout=300000)
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    evidence=dict(run_hash=r['run_hash'],summary=s,funding_events=len(funded),rejected_at_30x=len(rejected),replay=replay['status'],ui_trade_rows=ui_rows)
    (output/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS perp',evidence)


if __name__=='__main__':main()
