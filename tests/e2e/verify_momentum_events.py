"""Real-data validation of momentum divergence/exhaustion events through the Momentum Lab event study, plus UI."""
import argparse,json
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright

EVENTS=['bearish_rsi_divergence','bullish_rsi_divergence','upside_exhaustion','downside_exhaustion']


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/momentum-events');out.mkdir(parents=True,exist_ok=True);evidence={};errors=[]
    for metric in EVENTS:
        body=dict(dataset=dict(product='spot',symbol='BTCUSDT',interval='1h',limit=1000,closed_only=True),metric=metric,operator='gte',threshold=1,
            trigger='cross',horizons=[1,5,10,20],event_spacing_bars=10)
        r=requests.post(root+'/api/quant/labs/momentum',json=body,timeout=300);assert r.status_code==200,r.text
        d=r.json();summary=d['research']['horizon_summary']
        evidence[metric]={h:dict(events=v['selected'].get('count'),selected_mean_net=v['selected'].get('mean_cost_adjusted_return_pct'),
            unconditional_mean_net=v['unconditional_same_sample'].get('mean_cost_adjusted_return_pct')) for h,v in summary.items()}
        assert any(v['events'] for v in evidence[metric].values()),(metric,'no events on 1000 real bars')
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#momentum');page.wait_for_timeout(800)
        values=page.locator('option').evaluate_all('o=>o.map(x=>x.value)')
        assert all(e in values for e in EVENTS)
        b.close()
    assert not errors,errors
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS momentum events',json.dumps(evidence)[:1500])


if __name__=='__main__':main()
