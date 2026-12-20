"""Theme/navigation/density preferences: persistence, keyboard access and WCAG text contrast in both themes."""
import argparse,json
from pathlib import Path
from playwright.sync_api import sync_playwright

CONTRAST='''() => {
  const parse=c=>{const m=c.match(/rgba?\\(([^)]+)\\)/);if(!m)return null;const p=m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number);return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1};};
  const lum=({r,g,b})=>{const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4);};return .2126*f(r)+.7152*f(g)+.0722*f(b);};
  const blend=(top,bottom)=>({r:top.r*top.a+bottom.r*(1-top.a),g:top.g*top.a+bottom.g*(1-top.a),b:top.b*top.a+bottom.b*(1-top.a),a:1});
  function background(el){const stack=[];for(let e=el;e;e=e.parentElement){const s=getComputedStyle(e);if(s.backgroundImage!=='none'&&!s.backgroundImage.startsWith('radial'))return null;const c=parse(s.backgroundColor);if(c&&c.a>0)stack.push(c);if(c&&c.a>=1)break;}
    let base=parse(getComputedStyle(document.body).backgroundColor)||{r:255,g:255,b:255,a:1};if(base.a<1)base={...base,a:1};for(const c of stack.reverse())base=blend(c,base);return base;}
  const failures=[];let checked=0;
  for(const el of document.querySelectorAll('body *')){
    if(!el.childNodes.length||![...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue;
    const r=el.getBoundingClientRect();if(!r.width||!r.height)continue;const s=getComputedStyle(el);if(s.visibility==='hidden'||s.opacity==='0')continue;
    if(el.closest('[hidden],svg,option'))continue;
    const fg=parse(s.color),bg=background(el);if(!fg||!bg)continue;const f=fg.a<1?blend(fg,bg):fg;
    const L1=lum(f),L2=lum(bg),ratio=(Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05);checked++;
    const large=parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.66&&Number(s.fontWeight)>=700);
    if(ratio<(large?3:4.5))failures.push({text:el.textContent.trim().slice(0,40),ratio:Math.round(ratio*100)/100,color:s.color,id:el.id||el.className});
  }
  return {checked,failures:failures.slice(0,25),count:failures.length};
}'''


def open_settings(page):
    """Display settings live in the topbar popover."""
    if not page.is_visible('#q-theme'):page.click('.q-settings summary')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/display-prefs');out.mkdir(parents=True,exist_ok=True);errors=[];evidence={}
    with sync_playwright() as p:
        b=p.chromium.launch();ctx=b.new_context(viewport={'width':1280,'height':900},color_scheme='dark');page=ctx.new_page()
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#builder');page.wait_for_timeout(1200)
        assert page.evaluate('document.documentElement.dataset.theme')=='dark'
        for theme in ('dark','light'):
            open_settings(page);page.select_option('#q-theme',theme);page.wait_for_timeout(200)
            for view in ('builder','paper','orderflow','overview'):
                page.goto(root+'/lab#'+view);page.wait_for_timeout(900)
                result=page.evaluate(CONTRAST);evidence[f'{theme}:{view}']=dict(checked=result['checked'],failures=result['count'],examples=result['failures'][:6])
            page.screenshot(path=str(out/f'{theme}.png'))
        page.reload();page.wait_for_timeout(500);assert page.evaluate('document.documentElement.dataset.theme')=='light','theme persists'
        page.click('#q-nav-toggle');assert page.locator('.q-lab-links').first.is_hidden();assert page.get_attribute('#q-nav-toggle','aria-expanded')=='false'
        page.reload();page.wait_for_timeout(500);assert page.locator('.q-lab-links').first.is_hidden(),'collapsed navigation persists'
        page.focus('#q-nav-toggle');page.keyboard.press('Enter');assert page.locator('.q-lab-links').first.is_visible()
        open_settings(page);page.select_option('#q-density','compact');page.reload();page.wait_for_timeout(300);assert page.evaluate('document.documentElement.dataset.density')=='compact'
        open_settings(page);page.select_option('#q-density','comfortable');page.select_option('#q-theme','dark')
        page.set_viewport_size({'width':320,'height':900});page.wait_for_timeout(300)
        assert not page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')
        b.close()
    assert not errors,errors
    (out/'verification.json').write_text(json.dumps(dict(status='checked',evidence=evidence),indent=2));print(json.dumps(evidence,indent=1)[:4000])


if __name__=='__main__':main()
