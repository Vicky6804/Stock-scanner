"""Every module, both themes, desktop and 320px: labels, names, duplicate ids, text contrast, overflow; API-failure and race handling."""
import argparse,json
from pathlib import Path
from playwright.sync_api import sync_playwright
from verify_navigation import MODULES

AUDIT="""(()=>{const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
 const view=[...document.querySelectorAll('section.q-view')].find(v=>!v.hidden);const scope=[document.querySelector('header'),document.querySelector('nav'),view].filter(Boolean);
 const q=sel=>scope.flatMap(s=>[...s.querySelectorAll(sel)]).filter(vis);
 const name=e=>(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')&&document.getElementById(e.getAttribute('aria-labelledby'))?.textContent||e.labels?.[0]?.textContent||e.closest('label')?.textContent||e.title||'').trim();
 const unlabeled=q('input:not([type=hidden]),select,textarea').filter(e=>!name(e)).map(e=>e.id||e.outerHTML.slice(0,60));
 const unnamed=q('button,a[href]').filter(e=>!(e.textContent.trim()||e.getAttribute('aria-label')||e.title)).map(e=>e.id||e.outerHTML.slice(0,60));
 const ids={};document.querySelectorAll('[id]').forEach(e=>ids[e.id]=(ids[e.id]||0)+1);const dup=Object.keys(ids).filter(k=>ids[k]>1);
 const rgb=c=>{const m=c.match(/[\\d.]+/g);return m?m.map(Number):[0,0,0,0];};
 const lum=([r,g,b])=>{const f=v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4;};return .2126*f(r)+.7152*f(g)+.0722*f(b);};
 const bg=e=>{let stack=[];for(let n=e;n;n=n.parentElement){const c=rgb(getComputedStyle(n).backgroundColor);if(c.length<4||c[3]>0){stack.push(c);if(c.length<4||c[3]>=1)break;}}
   let base=[...(stack.pop()||[255,255,255])].slice(0,3);if(!stack.length&&base.length<3)base=[255,255,255];
   for(const c of stack.reverse()){const a=c.length>3?c[3]:1;base=base.map((v,i)=>v*(1-a)+c[i]*a);}return base;};
 const low=[];for(const e of q('p,span,dt,dd,td,th,label,li,h1,h2,h3,button,a,strong,small,summary')){if(![...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue;
   const s=getComputedStyle(e);if(s.backgroundImage!=='none')continue;const fg=rgb(s.color);const a=fg.length>3?fg[3]:1;if(a<0.3)continue;const b=bg(e);const f=fg.slice(0,3).map((v,i)=>v*a+b[i]*(1-a));
   const L1=lum(f),L2=lum(b),ratio=(Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05);const large=parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.66&&+s.fontWeight>=700);
   if(ratio<(large?3:4.5))low.push(`${e.id||e.tagName}:${e.textContent.trim().slice(0,30)}:${ratio.toFixed(2)}`);}
 return {unlabeled,unnamed,dup,low:low.slice(0,8),lowCount:low.length,overflow:document.documentElement.scrollWidth>document.documentElement.clientWidth};})()"""


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/accessibility');out.mkdir(parents=True,exist_ok=True)
    errors=[];problems=[];report={}
    with sync_playwright() as p:
        b=p.chromium.launch()
        for theme in ('dark','light'):
            for width in (1280,320):
                ctx=b.new_context(viewport={'width':width,'height':900});page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(root+'/lab');page.evaluate(f"localStorage.setItem('strategy-lab-theme','{theme}')");page.reload();page.wait_for_timeout(600)
                assert page.evaluate("document.documentElement.dataset.theme||'dark'")==theme
                for name,route in MODULES:
                    page.evaluate(f"location.hash='#{route}'");page.wait_for_timeout(250)
                    r=page.evaluate(AUDIT);key=f'{theme}/{width}/{route}';report[key]=r
                    for kind in ('unlabeled','unnamed','dup','low'):
                        if r[kind]:problems.append((key,kind,r[kind]))
                    if r['overflow']:problems.append((key,'overflow',True))
                ctx.close()
        ctx=b.new_context(viewport={'width':1280,'height':900});page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#data');page.wait_for_timeout(500)
        page.route('**/api/quant/**',lambda route:route.fulfill(status=503,content_type='application/json',body='{"detail":"Simulated provider outage"}'))
        page.click('#q-load');page.wait_for_function("document.querySelector('#q-provenance').textContent.length>0||document.querySelector('#q-status').textContent.includes('navailable')",timeout=30000)
        failure=page.locator('#q-status').inner_text()+' | '+page.locator('#q-provenance').inner_text()
        page.unroute('**/api/quant/**')
        page.evaluate("location.hash='#data'");page.fill('#q-symbol','BTCUSDT');page.click('#q-load');page.fill('#q-symbol','ETHUSDT');page.click('#q-load')
        page.wait_for_function("document.querySelector('#q-chart-caption').textContent.startsWith('Showing')",timeout=120000)
        title=page.locator('#q-chart-title').inner_text();ctx.close();b.close()
    assert 'ETHUSDT' in title,('last request must win the race',title)
    assert 'Simulated provider outage' in failure or 'navailable' in failure,failure
    assert not errors,errors
    (out/'verification.json').write_text(json.dumps(dict(status='passed' if not problems else 'failed',problems=problems,failure_state=failure,race_winner=title,checks=len(report)),indent=2))
    if problems:
        for pr in problems[:40]:print('PROBLEM',pr)
        raise SystemExit(f'{len(problems)} accessibility problems')
    print('PASS accessibility',len(report),'module/theme/width checks; failure:',failure[:120],'; race:',title)


if __name__=='__main__':main()
