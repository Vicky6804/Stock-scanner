"""Real HTTP/data integration for immutable strategy versions and causal replay."""
import argparse
import copy
import json
from pathlib import Path
from uuid import uuid4

import requests


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/')+'/api/quant'
    output=Path('artifacts/strategy-rules');output.mkdir(parents=True,exist_ok=True)
    schema=requests.get(root+'/strategies/schema',timeout=30);schema.raise_for_status()
    definition=schema.json()['templates']['higher_timeframe_trend']
    definition['name']='HTTP verification '+uuid4().hex[:10]
    definition['hypothesis']='Mechanical positive-price conditions verify causal replay, not a trading edge.'
    definition['entry']=dict(kind='condition',timeframe='1h',field='close',operator='gt',value=0)
    definition['confirmation']=dict(kind='condition',timeframe='4h',field='ema_50',operator='gt',value=0)
    identifier='verify-'+uuid4().hex
    save=dict(strategy_id=identifier,definition=definition)
    first=requests.post(root+'/strategies/versions',json=save,timeout=30);first.raise_for_status();first=first.json()
    repeat=requests.post(root+'/strategies/versions',json=save,timeout=30);repeat.raise_for_status()
    assert repeat.json()['idempotent'] and repeat.json()['content_hash']==first['content_hash']
    changed=copy.deepcopy(definition);changed['name']+=' version two'
    conflict=requests.post(root+'/strategies/versions',json=dict(strategy_id=identifier,definition=changed),timeout=30)
    assert conflict.status_code==409,conflict.text
    second=requests.post(root+'/strategies/versions',json=dict(strategy_id=identifier,definition=changed,
                         expected_parent_hash=first['content_hash']),timeout=30);second.raise_for_status()
    assert second.json()['version']==2
    old=requests.get(root+f'/strategies/{identifier}/versions/1',timeout=30);old.raise_for_status()
    assert old.json()['definition']==first['definition']
    query=dict(dataset=dict(product='spot',symbol='BTCUSDT',interval='1h',limit=250,closed_only=True))
    preview=requests.post(root+f'/strategies/{identifier}/versions/1/preview',json=query,timeout=120)
    preview.raise_for_status();preview=preview.json()
    assert preview['counts']==dict(passed=250,rejected=0,unknown=0),preview['counts']
    assert set(preview['datasets'])=={'1h','4h'}
    for dataset in preview['datasets'].values():assert dataset['quality']['missing_count']==0
    for decision in preview['decisions']:
        evidence=decision['entry_evidence']['confirmation']
        assert evidence['passed'] is True and 0<=decision['decision_time']-evidence['bar_end']<4*3600000
    replay=requests.post(root+f'/strategies/{identifier}/versions/1/preview',json=dict(dataset=preview['settings']),timeout=120)
    replay.raise_for_status();assert replay.json()['evaluation_hash']==preview['evaluation_hash']
    assert replay.json()['decisions']==preview['decisions']
    bad=requests.post(root+f'/strategies/{identifier}/versions/1/preview',json=dict(dataset=dict(product='perpetual',interval='1h')),timeout=30)
    assert bad.status_code==422
    (output/'preview.json').write_text(json.dumps(preview,indent=2))
    evidence=dict(strategy_id=identifier,versions=2,content_hash=first['content_hash'],evaluation_hash=preview['evaluation_hash'],
                  decisions=len(preview['decisions']),counts=preview['counts'],provider='real')
    (output/'verification.json').write_text(json.dumps(evidence,indent=2))
    print('PASS immutable versions, idempotency, conflict, exact original version, real higher-timeframe replay and product rejection',evidence)


if __name__=='__main__':main()
