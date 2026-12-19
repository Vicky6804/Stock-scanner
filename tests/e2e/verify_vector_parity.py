"""Real-data parity between the vectorized explorer and the event engine with stops, targets and cooldown."""
import argparse,json,sys
from pathlib import Path
from uuid import uuid4
import requests
sys.path.insert(0,str(Path(__file__).parent))
from verify_paper_trading import filters


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/vector-parity');out.mkdir(parents=True,exist_ok=True);evidence=[]
    for symbol,stop,target,cooldown in [('BTCUSDT','1','1.5',2),('ETHUSDT','1.5',None,0)]:
        identifier='parity-'+uuid4().hex[:10]
        d=requests.get(root+'/api/quant/strategies/schema',timeout=30).json()['templates']['ema_crossover']
        d.update(name='Vectorized parity verification',symbols=[symbol],timeframe='1h',cooldown_bars=cooldown,confirmation=None,
            entry=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0),exit=None)
        d['risk'].update(stop_loss_pct=stop,take_profit_pct=target,max_holding_bars=12,min_quote_volume='0',max_positions=1,max_daily_trades=24)
        d['sizing']=dict(d['sizing'],value='500') if d['sizing'].get('method')=='fixed_quote' else d['sizing']
        assert requests.post(root+'/api/quant/strategies/versions',json=dict(strategy_id=identifier,definition=d),timeout=30).status_code==200
        body=dict(dataset=dict(product='spot',symbol=symbol,interval='1h',limit=1000),spread_bps='10',
            assumption_source='Current exchange filters; explicit 1-unit base capacity per candle',instruments={symbol:filters(root,symbol)})
        run=requests.post(root+f'/api/quant/strategies/{identifier}/versions/1/backtests',json=body,timeout=600);assert run.status_code==200,run.text
        h=run.json()['run_hash'];p=requests.get(root+f'/api/quant/backtests/{h}/parity',timeout=120).json()
        assert p['engine_campaigns']>=20,p['engine_campaigns']
        assert p['match_rate']>=0.95,p
        assert p['max_net_return_difference_pp']<0.05,p['max_net_return_difference_pp']
        evidence.append({k:p[k] for k in ('run_hash','symbols','engine_campaigns','fast_trades','matched','match_rate','max_net_return_difference_pp')}|dict(mismatches=p['mismatches'][:5]))
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS parity',json.dumps(evidence))


if __name__=='__main__':main()
