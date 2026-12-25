"""Interactive candles: overlays, wheel/keyboard zoom, pan, multi-timeframe context panel on real data."""
import argparse,json,re
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/chart-interaction');out.mkdir(parents=True,exist_ok=True);errors=[]
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#data');page.fill('#q-limit','500');page.click('#q-load')
        page.wait_for_function("document.querySelector('#q-chart-caption').textContent.startsWith('Showing')",timeout=120000)
        shown=lambda:int(re.search(r'Showing (\d+) of',page.locator('#q-chart-caption').inner_text()).group(1))
        before=shown()
        for box in ('#q-ov-ema200','#q-ov-vwap','#q-ov-bb'):page.check(box)
        cap=page.locator('#q-chart-caption').inner_text();assert all(t in cap for t in ('EMA 200','VWAP','Bollinger')),cap
        page.hover('#q-chart .tvc-canvas');page.mouse.wheel(0,-400);page.wait_for_timeout(200);zoomed=shown();assert zoomed<before,(before,zoomed)
        page.focus('#q-chart .tvc-stage');page.keyboard.press('Shift+ArrowLeft');page.wait_for_timeout(150);cursor1=page.locator('#q-cursor').inner_text();page.keyboard.press('Shift+ArrowLeft');page.wait_for_timeout(150)
        cursor2=page.locator('#q-cursor').inner_text();assert cursor1!=cursor2,'Shift+arrow must read another candle'
        page.keyboard.press('-');page.wait_for_timeout(150);assert shown()>zoomed
        page.select_option('#q-htf','4h');page.wait_for_function("document.querySelector('#q-htf-caption').textContent.includes('completed 4h bars from')",timeout=120000)
        painted=page.evaluate("(()=>{const c=document.getElementById('q-htf-canvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let n=0;for(let i=3;i<d.length;i+=4)if(d[i])n++;return n;})()")
        assert painted>500,painted
        page.locator('.chart-panel').first.screenshot(path=str(out/'chart.png'))
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    evidence=dict(initial_visible=before,zoomed_visible=zoomed,htf_painted_pixels=painted)
    (out/'verification.json').write_text(json.dumps(dict(status='passed',evidence=evidence),indent=2));print('PASS chart',evidence)


if __name__=='__main__':main()
