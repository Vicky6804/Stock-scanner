"""Real-data research-lab browser checks, with causal HTF and safeguard evidence."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright, Error as BrowserError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url',default='http://127.0.0.1:8010')
    parser.add_argument('--output-dir',default='artifacts/research-labs')
    args = parser.parse_args()
    root = args.base_url.rstrip('/')
    output = Path(args.output_dir);output.mkdir(parents=True,exist_ok=True)
    evidence, errors = {}, []
    cases = [('structure','spot','last_swing_high',True),('regime','spot','regime_evidence_coverage',True),('volume','spot','volume_quote',True),('mean-reversion','spot','mr_price_std',False),('trend','spot','trend_sma',True),('breakout','spot','donchian_width_pct',False),
             ('volatility','perpetual','research_atr',True)]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.on('pageerror',lambda error: errors.append(str(error)))
        page.goto(root+'/lab#trend',wait_until='domcontentloaded')
        page.wait_for_function('!document.querySelector("#research-run").disabled')
        for module,product,metric,guard in cases:
            page.locator('[data-module="'+module+'"]').click()
            page.locator('#q-product').select_option(product)
            assert page.locator('#research-export').is_disabled()
            assert not page.locator('#research-hash').inner_text()
            page.locator('#research-metric').select_option(metric)
            page.locator('#research-operator').select_option('gt')
            page.locator('#research-threshold').fill('0')
            page.locator('#research-trigger').select_option('level')
            if module=='mean-reversion':
                assert page.locator('#research-mr-guard').is_checked()
                # Broad threshold checks mechanics, not a trading hypothesis.
                page.get_by_text('Indicator parameters and objective confirmation rules',exact=True).click()
                page.locator('#research-param-mr_max_adx').fill('100')
                page.get_by_text('Indicator parameters and objective confirmation rules',exact=True).click()
            page.locator('#research-confirm').set_checked(guard)
            if guard:
                page.locator('#research-higher-frame').select_option('4h')
                page.locator('#research-higher-metric').select_option('research_atr')
                page.locator('#research-higher-threshold').fill('0')
            with page.expect_response(lambda r:r.url.endswith('/api/quant/labs/research') and r.request.method=='POST',timeout=90000) as pending:
                page.locator('#research-run').click()
            response = pending.value
            assert response.status==200,(module,response.status,response.text())
            result = response.json();dataset=result['dataset'];research=result['research']
            assert dataset['product']==product and len(dataset['bars'])==250
            assert dataset['quality']['missing_count']==0,dataset['quality']
            assert research['settings']['module']==module and research['event_count']>0
            assert research['horizon_summary']['20']['selected']['count']>0
            if module=='structure':
                page.wait_for_function('!document.querySelector("#research-structure-panel").hidden')
                assert page.locator('#research-structure-pivots tbody tr').count()>0
                assert page.locator('#research-structure-events tbody tr').count()>0
                for row in research['observations']:
                    for event in row['structure_zone_events']:
                        assert event['zone_pivot_time']<event['zone_confirmed_at']<=event['break_time']<=event['confirmed_at']==row['end_time']
                        if event['kind']!='break':assert event['confirmed_at']>event['break_time']
            if module=='regime':
                page.wait_for_function('!document.querySelector("#research-regime-panel").hidden')
                assert research['regime_transitions']
                for transition in research['regime_transitions']:
                    assert transition['confirmed_at']==transition['effective_since']
                    assert dataset['start']<transition['confirmed_at']<=dataset['end']
                assert page.locator('#research-regime-evidence tbody tr').count()==5
                assert all(0<=row['regime_evidence_agreement']<=row['regime_evidence_coverage']<=1 for row in research['observations'])
            if module=='volume':
                assert research['volume_capacity_gate']['enabled']
                assert all(event['features']['volume_capacity_pass']==1 for event in research['events'])
                profile=research['volume_profile']
                assert profile['approximation'] is True
                from decimal import Decimal
                assert sum(Decimal(bin['base_volume']) for bin in profile['bins'])==Decimal(profile['total_base_volume'])
                page.wait_for_function('!document.querySelector("#research-volume-panel").hidden')
            if module=='mean-reversion':
                assert research['mean_reversion_guard']['enabled'] is True
                assert all(event['features']['mr_trend_guard']==1 for event in research['events'])
                assert any(row['mr_adf_pvalue'] is not None for row in research['observations'])
            if guard:
                higher=result['confirmation_dataset']
                assert higher['product']==product and higher['interval']=='4h'
                assert higher['quality']['missing_count']==0,higher['quality']
                for event in research['events']:
                    observation=event['features']['higher_timeframe_evidence']
                    assert observation['passed'] is True
                    assert 0<=event['decision_time']-observation['bar_end']<4*3600000
            else:
                assert result['confirmation_dataset'] is None
            for observation in research['observations']:
                for pivot in observation['pivot_events']:
                    assert pivot['confirmed_at']==observation['end_time']
                    assert pivot['pivot_time']<pivot['confirmed_at']
            labels=[o['label'] for event in research['events'] for o in event['outcomes'].values() if o['label']]
            assert labels and all(label['cost_adjusted_return_pct']<label['gross_return_pct'] for label in labels)
            page.wait_for_function('!document.querySelector("#research-export").disabled')
            assert result['analysis_hash'] in page.locator('#research-hash').inner_text()
            assert page.locator('#research-summary tbody tr').count()==4
            with page.expect_download() as downloaded:
                page.locator('#research-export').click()
            target=output/(module+'-'+product+'.json');downloaded.value.save_as(target)
            assert json.loads(target.read_text())['analysis_hash']==result['analysis_hash']
            replay=requests.post(root+'/api/quant/labs/research',json=research['settings'],timeout=90)
            replay.raise_for_status()
            assert replay.json()['analysis_hash']==result['analysis_hash']
            evidence[module]=dict(product=product,events=research['event_count'],dataset_hash=dataset['dataset_hash'],
                analysis_hash=result['analysis_hash'],confirmation_hash=result['confirmation_dataset']['dataset_hash'] if guard else None)
            print('PASS',module,evidence[module])
            page.set_viewport_size({'width':320,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),module
            if module=='structure':page.screenshot(path=str(output/'structure-mobile.png'),full_page=True)
            page.set_viewport_size({'width':1440,'height':1000})
            if module=='mean-reversion':
                page.locator('#research-mr-guard').uncheck()
                assert page.locator('#research-export').is_disabled()
                page.locator('#research-mr-guard').check()
        page.screenshot(path=str(output/'desktop.png'),full_page=True)
        page.set_viewport_size({'width':320,'height':844})
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        # A late old-module response must not appear under a newly selected lab.
        held=[]
        page.route('**/api/quant/labs/research',lambda route: held.append(route))
        with page.expect_request('**/api/quant/labs/research'):
            page.locator('#research-run').click()
        page.locator('[data-module="trend"]').click()
        for route in held:
            try:route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
            except BrowserError as error:
                if not any(word in str(error).lower() for word in ('aborted','canceled','cancelled')):raise
        assert held
        page.unroute('**/api/quant/labs/research')
        page.wait_for_load_state('networkidle')
        assert page.locator('#research-export').is_disabled()
        assert not page.locator('#research-hash').inner_text()
        assert not errors,errors
        browser.close()
    (output/'verification.json').write_text(json.dumps(dict(provider_mode='real',evidence=evidence,browser_errors=errors),indent=2))
    print('PASS all research lab flows, exact exports, frozen-window replay, higher-timeframe causality, module race and 320px containment')


if __name__=='__main__':main()
