"""Display timezone: persisted, applied by the shared formatter, used across modules (no raw ISO-Z display)."""
import argparse,json,re
from pathlib import Path
from playwright.sync_api import sync_playwright
from verify_navigation import MODULES

ISO=re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/timezone');out.mkdir(parents=True,exist_ok=True);errors=[]
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1280,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab');page.click('.q-settings summary') if not page.is_visible('#q-timezone') else None;page.select_option('#q-timezone','Asia/Tokyo');page.reload();page.wait_for_timeout(500)
        assert page.locator('#q-timezone').input_value()=='Asia/Tokyo','timezone not persisted'
        epoch=page.evaluate('window.labTime(0)');assert '09:00:00' in epoch and ('GMT+9' in epoch or 'JST' in epoch),epoch
        page.evaluate("location.hash='#data'");page.click('#q-load')
        page.wait_for_function("document.querySelector('#q-cursor').textContent.length>0",timeout=120000)
        cursor=page.locator('#q-cursor').inner_text();assert 'GMT+9' in cursor or 'JST' in cursor,cursor
        page.click('.q-settings summary') if not page.is_visible('#q-timezone') else None;page.select_option('#q-timezone','UTC');page.wait_for_timeout(200);utc=page.locator('#q-cursor').inner_text();assert 'UTC' in utc,utc
        page.click('.q-settings summary') if not page.is_visible('#q-timezone') else None;page.select_option('#q-timezone','Asia/Tokyo')
        iso=[]
        for name,route in MODULES:
            page.evaluate(f"location.hash='#{route}'");page.wait_for_timeout(700)
            text=page.evaluate("[...document.querySelectorAll('section.q-view')].find(v=>!v.hidden)?.innerText||''")
            for m in ISO.finditer(text):iso.append((route,m.group(0)))
        b.close()
    assert not errors,errors
    assert not iso,iso[:10]
    evidence=dict(epoch_in_tokyo=epoch,cursor_tokyo=cursor[:80],cursor_utc=utc[:80],modules_scanned=len(MODULES))
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS timezone',evidence)


if __name__=='__main__':main()
