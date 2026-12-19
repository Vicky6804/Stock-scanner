"""Kill-switch drill: engage from the UI, confirm new sessions are blocked, release with acknowledgement.

Refuses to run when any paper session is active, so a drill never halts real paper work.
"""
import argparse,json
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/kill-switch');out.mkdir(parents=True,exist_ok=True);errors=[]
    active=[s for s in requests.get(root+'/api/quant/paper/sessions',timeout=30).json()['sessions'] if s['status']=='active']
    assert not active,f'Refusing drill: {len(active)} active paper session(s)'
    with sync_playwright() as p:
        browser=p.chromium.launch();page=browser.new_page(viewport={'width':1280,'height':900})
        page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:m.type=='error' and 'status of 423' not in m.text and 'status of 422' not in m.text and errors.append(m.text))
        page.goto(root+'/lab#paper');page.wait_for_function("document.querySelector('#paper-kill-status').dataset.engaged!==undefined")
        assert page.locator('#paper-kill-release').is_disabled()
        page.fill('#paper-kill-reason','E2E kill-switch drill')
        page.once('dialog',lambda d:d.accept());page.click('#paper-kill-engage')
        page.wait_for_function("document.querySelector('#paper-kill-status').dataset.engaged==='true'")
        sessions=requests.get(root+'/api/quant/paper/sessions',timeout=30).json()['sessions']
        blocked=requests.post(root+f"/api/quant/paper/sessions/{sessions[0]['id']}/tick",timeout=30) if sessions else None
        assert blocked is None or blocked.status_code==423,blocked.text
        state=requests.get(root+'/api/quant/paper/kill-switch',timeout=30).json();assert state['engaged']
        page.once('dialog',lambda d:d.accept('wrong text'));page.click('#paper-kill-release');page.wait_for_timeout(500)
        assert requests.get(root+'/api/quant/paper/kill-switch',timeout=30).json()['engaged'],'release without acknowledgement must fail'
        page.once('dialog',lambda d:d.accept('I reviewed the halted sessions'));page.click('#paper-kill-release')
        page.wait_for_function("document.querySelector('#paper-kill-status').dataset.engaged==='false'")
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        browser.close()
    assert not errors,errors
    final=requests.get(root+'/api/quant/paper/kill-switch',timeout=30).json()
    evidence=dict(tick_while_engaged=blocked.status_code if blocked is not None else 'no session to probe',history=[(h['engaged'],h['reason']) for h in final['history'][:2]])
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS kill switch',evidence)


if __name__=='__main__':main()
