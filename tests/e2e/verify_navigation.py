"""All 26 required modules: independent route, meaningful heading, visible view, no JS errors, 320px; risk/live views exercised."""
import argparse,json
import requests
from pathlib import Path
from playwright.sync_api import sync_playwright

MODULES=[('Market Overview','overview'),('Market Scanner','scanner'),('Momentum Lab','momentum'),('Trend Lab','trend'),('Mean Reversion Lab','mean-reversion'),
    ('Breakout Lab','breakout'),('Volatility Lab','volatility'),('Volume and Liquidity Lab','volume'),('Market Structure Lab','structure'),('Relative Strength Lab','relative'),
    ('Order Flow Lab','orderflow'),('Derivatives Lab','derivatives'),('Statistical Arbitrage Lab','pairs'),('Market Regime Engine','regime'),('Factor Research Lab','factors'),
    ('Strategy Builder','builder'),('Backtesting Engine','backtest'),('Strategy Optimizer','optimizer'),('Strategy Validation','validation'),('Risk Management','risk'),
    ('Portfolio Manager','portfolio'),('Paper Trading','paper'),('Live Trading','live'),('Trade Journal','journal'),('Performance Analytics','performance'),('System Monitoring','monitor')]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');out=Path('artifacts/navigation');out.mkdir(parents=True,exist_ok=True);errors=[];report={}
    with sync_playwright() as p:
        b=p.chromium.launch();page=b.new_page(viewport={'width':1280,'height':900})
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab');page.wait_for_function("document.querySelector('#q-health-chip').dataset.level!=='unknown'",timeout=30000)
        chip=page.locator('#q-health-chip').inner_text();level=page.locator('#q-health-chip').get_attribute('data-level')
        health=requests.get(root+'/api/quant/monitoring/health',timeout=30).json()
        assert ('no alerts' in chip)==(not health['alerts']),(chip,health['alerts']);assert chip.startswith('Data:'),chip
        for name,route in MODULES:
            page.evaluate(f"location.hash='#{route}'");page.wait_for_timeout(350)
            heading=page.locator('#q-heading').inner_text().strip()
            visible=[v for v in page.locator('section.q-view').evaluate_all('e=>e.filter(x=>!x.hidden).map(x=>x.id)')]
            linked=page.locator(f'a[href="#{route}"]').count()
            report[name]=dict(route=route,heading=heading,visible=visible,links=linked)
            assert len(visible)==1,(name,visible);assert heading,(name,'empty heading');assert linked>=1,(name,'no navigation link')
        page.evaluate("location.hash='#risk'");page.wait_for_function("!document.querySelector('#risk-kill').textContent.includes('loading')")
        page.click('#risk-spot-form button[type=submit]');page.wait_for_function("document.querySelectorAll('#risk-spot-result .trade-metric').length===9")
        spot=page.locator('#risk-spot-result').inner_text()
        page.fill('#risk-lev','50');page.fill('#risk-pstop','95');page.click('#risk-perp-form button[type=submit]')
        page.wait_for_function("document.querySelector('#risk-perp-status').textContent.startsWith('Blocked')")
        blocked=page.locator('#risk-perp-status').inner_text()
        page.evaluate("location.hash='#live'");page.wait_for_function("document.querySelector('#live-status').textContent.includes('DISABLED')")
        assert page.locator('#live-prereqs li').count()>=5
        page.set_viewport_size({'width':320,'height':900})
        overflow=[]
        for name,route in MODULES:
            page.evaluate(f"location.hash='#{route}'");page.wait_for_timeout(250)
            if page.evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth'):overflow.append(route)
        b.close()
    assert not overflow,overflow
    assert not errors,errors
    headings={k:v['heading'] for k,v in report.items()}
    (out/'verification.json').write_text(json.dumps(dict(status='passed',health_chip=dict(text=chip,level=level),modules=report,spot_example=spot,perp_blocked=blocked),indent=2))
    print('PASS navigation',len(report),'modules');print('chip:',level,chip);print(json.dumps(headings,indent=0)[:2500]);print(blocked)


if __name__=='__main__':main()
