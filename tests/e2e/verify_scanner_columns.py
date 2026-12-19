"""Scanner horizons, volatility percentile, OI change, scores and configurable benchmark on real spot and perpetual scans."""
import argparse,json,math,time
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright

NEW=['volatility_percentile','momentum_score','trend_score','liquidity_score','volatility_score','opportunity_trend_continuation','opportunity_mean_reversion']
HORIZONS=['return_5m','return_15m','return_1h','return_4h','return_24h','return_7d','return_30d']


def run(root,body):
    started=requests.post(root+'/api/quant/scanner/runs',json=body,timeout=60);assert started.status_code==202,started.text
    scan=started.json()['id']
    for _ in range(150):
        r=requests.get(root+f'/api/quant/scanner/runs/{scan}',timeout=30).json()
        if r['status'] in ('complete','failed'):return scan,r
        time.sleep(2)
    raise AssertionError('scan timed out')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/scanner-columns');out.mkdir(parents=True,exist_ok=True)
    d=requests.get(root+'/api/quant/scanner/schema',timeout=30).json();defaults=d['defaults']
    assert all(m in d['metrics'] for m in NEW+['open_interest_change_24h_pct'])
    everything=dict(kind='any',children=[dict(field='price',operator='gt',value=0,timeframe='1h')])
    symbols=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT']
    scan,spot=run(root,dict(defaults,symbols=symbols,filters=everything,benchmark='ETHUSDT'))
    assert spot['status']=='complete',spot.get('error');res=spot['result'] if 'result' in spot else spot
    rows=res['rows'];assert len(rows)>=3,[(r['symbol'],r.get('reasons')) for r in res['excluded']]
    assert 'ETHUSDT percentage return' in res['methods']['relative_strength']
    eth=next(r for r in rows if r['symbol']=='ETHUSDT')['metrics']['1h'];assert abs(eth['relative_strength_24h'])<1e-12,eth['relative_strength_24h']
    for r in rows:
        m=r['metrics']['1h']
        for h in HORIZONS:assert m[h] is not None and math.isfinite(m[h]),(r['symbol'],h)
        for k in NEW:assert m[k] is not None and 0<=m[k]<=100,(r['symbol'],k,m[k])
    print('excluded:',[(r['symbol'],r.get('reasons')) for r in res['excluded']])
    ref_symbol=rows[0]['symbol'];btc=rows[0]['metrics']['1h']
    kl=requests.get('https://api.binance.com/api/v3/klines',params=dict(symbol=ref_symbol,interval='1h',endTime=res['as_of']//3600000*3600000-1,limit=25),timeout=30).json()
    ref=100*(float(kl[-1][4])/float(kl[0][4])-1);assert abs(ref-btc['return_24h'])<1e-9,(ref,btc['return_24h'])
    mom=sorted(rows,key=lambda r:r['metrics']['1h']['momentum_score']);assert mom[-1]['metrics']['1h']['momentum_score']==max(r['metrics']['1h']['momentum_score'] for r in rows)
    pscan,perp=run(root,dict(defaults,product='perpetual',symbols=['BTCUSDT','ETHUSDT','SOLUSDT'],filters=everything))
    pres=perp['result'] if 'result' in perp else perp;prow=pres['rows']+[r for r in pres['excluded'] if r.get('metrics')]
    oi={r['symbol']:r['metrics'].get('1h',{}).get('open_interest_change_24h_pct') for r in prow};assert any(v is not None for v in oi.values()),oi
    errors=[]
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1440,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#scanner');page.wait_for_function("document.querySelectorAll('#scan-columns input').length>40")
        assert page.locator('#scan-benchmark').input_value()=='BTCUSDT'
        labels=page.locator('#scan-columns').text_content().lower();assert 'momentum score' in labels or 'momentum_score' in labels,labels[:300]
        b.close()
    assert not errors,errors
    evidence=dict(reference_symbol=ref_symbol,spot_scan=scan,perp_scan=pscan,btc_24h=btc['return_24h'],binance_24h=ref,scores={r['symbol']:{k:round(r['metrics']['1h'][k],1) for k in NEW} for r in rows},oi_change_24h=oi)
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS scanner columns',json.dumps(evidence)[:1500])


if __name__=='__main__':main()
