"""Browser acceptance for health, alerts and latency monitoring."""
import argparse,json
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    root=parser.parse_args().base_url.rstrip('/');output=Path('artifacts/monitoring');output.mkdir(parents=True,exist_ok=True)
    requests.get(root+'/api/quant/monitoring',timeout=30);requests.get(root+'/api/quant/live/status',timeout=30)
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(root+'/lab#monitor',wait_until='domcontentloaded')
        page.wait_for_function('document.querySelector("#health-status").textContent.startsWith("Status")',timeout=30000)
        text=page.locator('#health-status').inner_text();assert 'live execution disabled' in text,text
        page.wait_for_function('document.querySelectorAll("#health-latency tbody tr").length>0')
        page.click('#health-probe');page.wait_for_function('document.querySelector("#health-probe-status").textContent.includes("spot:")',timeout=60000)
        probe_text=page.locator('#health-probe-status').inner_text();assert 'round trip' in probe_text,probe_text
        page.wait_for_function('document.querySelectorAll("#health-providers tbody tr").length>=2')
        health=requests.get(root+'/api/quant/monitoring/health',timeout=30).json()
        assert health['provider_stats']['spot']['requests']>=1 and health['provider_stats']['perpetual']['last_success']
        assert 'GET /api/quant/monitoring' in health['latency'] and health['live_execution_enabled'] is False
        page.set_viewport_size({'width':320,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(output/'monitoring-mobile.png'),full_page=True)
        assert not errors,errors;browser.close()
    (output/'verification.json').write_text(json.dumps(dict(status='passed',health_status=health['status'],alerts=health['alerts'],routes=len(health['latency']),probe=probe_text,provider_stats=health['provider_stats'],storage_gaps=len(health['storage_gaps'])),indent=2))
    print('PASS monitoring',health['status'],len(health['alerts']),'alerts |',probe_text,'| gaps',len(health['storage_gaps']))


if __name__=='__main__':main()
