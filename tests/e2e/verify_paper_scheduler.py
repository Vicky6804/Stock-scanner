"""Server-side paper scheduler on real data: enable in the UI, close the browser, ticks appear on their own; then stop."""
import argparse,json,sys,time
from pathlib import Path
from uuid import uuid4
import requests
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).parent))
from verify_paper_trading import filters


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/paper-scheduler');out.mkdir(parents=True,exist_ok=True);errors=[]
    identifier='sched-verify-'+uuid4().hex[:10]
    d=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['ema_crossover']
    d.update(name='Scheduler verification',symbols=['BTCUSDT'],timeframe='1m',cooldown_bars=0,confirmation=None,
        entry=dict(kind='condition',timeframe='1m',field='close',operator='gt',value=0),exit=None)
    d['risk'].update(min_quote_volume='0',max_holding_bars=2)
    assert requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=d),timeout=30).status_code==200
    execution=dict(dataset=dict(product='spot',symbol='BTCUSDT',interval='1m',limit=300),spread_bps='10',
        assumption_source='Current exchange filters; explicit 1-unit base capacity per candle',instruments={'BTCUSDT':filters(root,'BTCUSDT')})
    session=requests.post(root+'/api/quant/paper/sessions',json=dict(strategy_id=identifier,version=1,execution=execution),timeout=30).json();sid=session['id']
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#paper');page.wait_for_timeout(800);page.select_option('#paper-session',sid);page.click('#paper-open')
        page.wait_for_function("!document.querySelector('#paper-server-schedule').disabled")
        page.check('#paper-server-schedule');page.wait_for_function("document.querySelector('#paper-status').textContent.startsWith('Server scheduler enabled')")
        b.close()  # browser closed: any further ticks are server-side
    assert requests.get(root+f'/api/quant/paper/sessions/{sid}/schedule',timeout=30).json()['enabled']
    deadline=time.time()+260;ticks=[]
    while time.time()<deadline:
        ticks=requests.get(root+f'/api/quant/paper/sessions/{sid}',timeout=30).json()['ticks']
        if len(ticks)>=2:break
        time.sleep(10)
    assert len(ticks)>=2,f'only {len(ticks)} server ticks'
    gaps=[b['end_time']-a['end_time'] for a,b in zip(ticks,ticks[1:])];assert all(g==60000 for g in gaps),gaps
    stopped=requests.post(root+f'/api/quant/paper/sessions/{sid}/stop',timeout=30).json();assert stopped['status']=='stopped'
    time.sleep(20);after=requests.get(root+f'/api/quant/paper/sessions/{sid}',timeout=30).json()['ticks']
    schedule=requests.get(root+f'/api/quant/paper/sessions/{sid}/schedule',timeout=30).json()
    assert not schedule['enabled'],'stop must disable the server schedule'
    assert not errors,errors
    evidence=dict(session=sid,server_ticks=len(ticks),tick_spacing_ms=gaps,ticks_after_stop=len(after)-len(ticks),schedule_after_stop=schedule)
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS scheduler',evidence)


if __name__=='__main__':main()
