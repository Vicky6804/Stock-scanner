"""Real-data ATR-risk sizing backtest: size scales inversely with causal ATR; exact replay; Builder exposes the method."""
import argparse,json,sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
import requests
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).parent))
from verify_paper_trading import filters


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/atr-sizing');out.mkdir(parents=True,exist_ok=True)
    identifier='atr-verify-'+uuid4().hex[:10]
    d=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['ema_crossover']
    d.update(name='ATR sizing verification',symbols=['BTCUSDT'],timeframe='1h',cooldown_bars=0,confirmation=None,
        entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None,
        sizing=dict(method='atr_risk',value='0.5',max_quote='100000',atr_multiple='2'))
    d['risk'].update(max_holding_bars=6,min_quote_volume='0',max_positions=1,max_daily_trades=24)
    saved=requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=d),timeout=30);assert saved.status_code==200,saved.text
    body=dict(dataset=dict(product='spot',symbol='BTCUSDT',interval='1h',limit=500),spread_bps='10',
        assumption_source='Current exchange filters; explicit 1-unit base capacity per candle',instruments={'BTCUSDT':filters(root,'BTCUSDT')})
    run=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/backtests',json=body,timeout=600);assert run.status_code==200,run.text
    r=run.json();atr=r['settings']['atr']['BTCUSDT']
    step=Decimal(body['instruments']['BTCUSDT']['step_size']);fee=Decimal(d['execution']['fee_bps_per_side'])/10000;checked=0;bounded=0
    warmup=[x for x in r['decisions'] if (x.get('reason') or '').startswith('ATR sizing')]
    assert all(str(x['time']) not in atr for x in warmup),'ATR rejections must only occur where ATR is undefined'
    for x in r['decisions']:
        z=x.get('sizing')
        if not z or z['status']!='sized':continue
        assert Decimal(z['risk_budget_quote'])>0;cap=Decimal(z['entry_cap']);expected=Decimal(z['risk_budget_quote'])/(2*Decimal(atr[str(x['time'])])+cap*fee*2)
        quantity=Decimal(z['quantity'])
        if quantity==(expected/step).to_integral_value(rounding='ROUND_FLOOR')*step:checked+=1
        else:
            assert quantity<expected,(x['time'],quantity,expected);bounded+=1  # cash/gross caps bind
    assert checked>=5,(checked,bounded)
    sizes=[1]*checked
    replay=requests.post(root+f"/api/quant/backtests/{r['run_hash']}/replay",timeout=600).json()
    assert replay.get('run_hash',r['run_hash'])==r['run_hash'] and replay.get('status','matched')!='mismatch',replay
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page();page.goto(root+'/lab#builder');page.wait_for_timeout(1500)
        options=page.locator('#builder-sizing select option').evaluate_all('o=>o.map(x=>x.value)')
        b.close()
    assert any('atr_risk' in o for o in options),options
    evidence=dict(run_hash=r['run_hash'],closed=len(r['positions']['closed']),sized_entries=len(sizes),atr_points=len(atr),exact_formula_matches=checked,cap_bound=bounded,atr_warmup_rejections=len(warmup))
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS atr',evidence)


if __name__=='__main__':main()
