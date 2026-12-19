"""Overview: market/symbol regime snapshot, BTC/ETH conditions, market-wide momentum, funding/OI heatmaps on real spot and perpetual scans."""
import argparse,json
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright
from verify_scanner_columns import run


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/overview-regime');out.mkdir(parents=True,exist_ok=True);errors=[]
    defaults=requests.get(root+'/api/quant/scanner/schema',timeout=30).json()['defaults']
    everything=dict(kind='any',children=[dict(field='price',operator='gt',value=0,timeframe='1h')])
    symbols=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','DOGEUSDT']
    spot,_=run(root,dict(defaults,symbols=symbols,filters=everything))
    perp,_=run(root,dict(defaults,product='perpetual',symbols=symbols,filters=everything))
    s=requests.get(root+f'/api/quant/overview/{spot}',timeout=60).json();p=requests.get(root+f'/api/quant/overview/{perp}',timeout=60).json()
    assert {b['symbol'] for b in s['benchmark_conditions']}=={'BTCUSDT','ETHUSDT'},s['benchmark_conditions']
    assert len(s['symbol_regimes'])==s['valid_data_symbols']
    for dim in ('direction','trend','volatility'):
        mr=s['market_regime'][dim];assert mr['valid']+mr['missing']==6 and sum(mr['counts'].values())==mr['valid']
        if mr['valid']:assert mr['dominant'] in (*mr['counts'],'mixed')
    for r in s['symbol_regimes']:
        row=next(x for x in s['benchmark_conditions'] if x['symbol']==r['symbol'])['metrics'] if r['symbol'] in ('BTCUSDT','ETHUSDT') else None
        if row and row['adx'] is not None:assert r['trend']==('strong trend' if row['adx']>=25 else 'range-bound' if row['adx']<=15 else 'weak trend')
    m=s['momentum'];assert m['positive_24h']['valid']==s['valid_data_symbols'] and m['median_rsi'] is not None
    assert not s['derivatives'] and len(p['derivatives'])==p['valid_data_symbols']
    assert any(d['open_interest_change_24h_pct'] is not None for d in p['derivatives'])
    with sync_playwright() as pw:
        b=pw.chromium.launch();page=b.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#overview')
        for scan,product in ((spot,'spot'),(perp,'perpetual')):
            page.evaluate(f"localStorage.setItem('strategy-lab-last-scan','{scan}')");page.click('#overview-load')
            page.wait_for_function(f"document.querySelector('#overview-source').textContent.includes('{scan}')",timeout=60000)
            page.wait_for_function("document.querySelectorAll('#overview-regime tbody tr').length===3")
            assert page.locator('#overview-benchmarks tbody tr').count()==2
            assert page.locator('#overview-momentum .trade-metric, #overview-momentum dt').count()>=10
            fund=page.locator('#overview-funding-heat .q-heat-tile').count();oi=page.locator('#overview-oi-heat .q-heat-tile').count()
            if product=='spot':assert fund==0 and 'perpetual scan' in page.locator('#overview-funding-note').inner_text()
            else:assert fund==p['valid_data_symbols'] and oi==p['valid_data_symbols'],(fund,oi)
        page.locator('#q-overview-view').screenshot(path=str(out/'overview-perp.png'))
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    evidence=dict(spot=spot,perp=perp,market_regime=s['market_regime'],benchmarks=[(x['symbol'],x['regime']) for x in s['benchmark_conditions']],momentum=m,
        perp_derivatives=[(d['symbol'],d['funding_rate'],d['open_interest_change_24h_pct']) for d in p['derivatives']])
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS overview regime',json.dumps(evidence)[:1800])


if __name__=='__main__':main()
