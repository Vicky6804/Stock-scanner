"""Executable multi-asset templates on real data: rotation (both modes), funding carry, order-flow imbalance; API reproducibility and UI."""
import argparse,json
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/multi-asset');out.mkdir(parents=True,exist_ok=True);errors=[];ev={}
    post=lambda path,body:requests.post(root+'/api/quant'+path,json=body,timeout=300)
    uni=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','DOGEUSDT']
    for mode in ('cross_sectional','relative_strength'):
        r=post('/labs/rotation',dict(symbols=uni if mode=='cross_sectional' else uni[1:],mode=mode));assert r.status_code==200,r.text;d=r.json()
        again=post('/labs/rotation',dict(symbols=uni if mode=='cross_sectional' else uni[1:],mode=mode)).json();assert again['analysis_hash']==d['analysis_hash'] and again['research']['summary']==d['research']['summary']
        rb=d['research']['rebalances'];assert rb and all(x['execution_time']>x['decision_time']-1 for x in rb)
        assert all(len(x['picks'])<=2 for x in rb)
        ev['rotation_'+mode]=dict(hash=d['analysis_hash'],bars=d['window']['bars'],**{k:d['research']['summary'][k] for k in ('total_return_pct','buy_and_hold_return_pct','max_drawdown_pct','rebalance_count','turnover')})
    r=post('/labs/funding-carry',dict(symbol='BTCUSDT',enter_annualized_pct=5,exit_annualized_pct=2));assert r.status_code==200,r.text;c=r.json()
    s=c['research']['summary'];assert abs(s['net_pnl']-sum(t['net'] for t in c['research']['trades']))<1e-6
    for t in c['research']['trades']:assert abs(t['net']-(t['basis_pnl']+t['funding']-t['costs']))<1e-6
    ev['carry']=dict(hash=c['analysis_hash'],interval_h=c['settings']['funding_interval_hours'],**s)
    r=post('/labs/orderflow-imbalance',dict(symbol='BTCUSDT'));assert r.status_code==200,r.text;o=r.json()
    for t in o['research']['trades']:assert t['entry_time']>=t['signal_time'] and abs(t['net_pct']-(t['gross_pct']-2*(10+5+1)/100))<1e-9
    ev['imbalance']=dict(hash=o['analysis_hash'],**o['research']['summary'])
    tpl=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
        for route,key in (('relative','rot'),('derivatives','carry'),('orderflow','imb')):
            page.goto(root+'/lab#'+route);page.click(f'#{key}-run')
            page.wait_for_function(f"document.querySelectorAll('#{key}-summary .trade-metric').length>=5",timeout=240000)
            assert 'unavailable' not in page.locator(f'#{key}-status').inner_text().lower()[:40]
            page.locator(f'#{key}-panel').screenshot(path=str(out/f'{key}.png'))
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=ev),indent=2));print('PASS multi-asset',json.dumps(ev)[:2000])


if __name__=='__main__':main()
