"""Real frozen BTC/ETH family: immutable audit, unavailable inference and UI."""
import argparse
from copy import deepcopy
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

import requests
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.quant.multiple_testing import MultipleTestingPlan, analyze_multiple_testing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:8010')
    root = parser.parse_args().base_url.rstrip('/')
    out = Path('artifacts/multiple-testing')
    out.mkdir(parents=True, exist_ok=True)
    manifest = next(row['manifest'] for row in requests.get(root + '/api/quant/validation/studies', timeout=30).json()['studies']
                    if row['manifest']['timeframe'] == '1h' and set(row['manifest']['symbols']) == {'BTCUSDT', 'ETHUSDT'}
                    and row['manifest']['partitions']['train']['bars'] >= 60)
    suffix = uuid4().hex[:12]
    study_id, strategy_id, source_id = 'multiple-qa-' + suffix, 'multiple-base-' + suffix, 'multiple-source-' + suffix
    original = manifest['registered_strategy']
    definition = requests.get(root + f'/api/quant/strategies/{original["strategy_id"]}/versions/{original["version"]}', timeout=30).json()['definition']
    definition = deepcopy(definition)
    definition.update(name='Repeated experiment browser QA', cooldown_bars=0, pyramiding_additions=0,
                      entry=dict(kind='condition', timeframe='1h', field='close', operator='gt', value=0),
                      exit=None, regime_filter=None, asset_selection=None, confirmation=None, invalidation_exit=None)
    definition['risk'].update(stop_loss_pct='20', take_profit_pct=None, max_holding_bars=5,
                              min_quote_volume='0', max_positions=2, max_daily_trades=10000)
    response = requests.post(root + '/api/quant/strategies/versions', json=dict(strategy_id=strategy_id, definition=definition), timeout=30)
    assert response.status_code == 200, response.text
    execution = dict(manifest['execution_assumptions'])
    execution['dataset'] = dict(product=manifest['product'], symbol=manifest['symbols'][0], interval='1h',
                                start=manifest['start'], end=manifest['end'], limit=manifest['total_bars'], closed_only=True)
    registration = dict(study_id=study_id, name='Repeated experiment browser QA', strategy=dict(strategy_id=strategy_id, version=1),
                        execution=execution, split=dict(train_bars=manifest['partitions']['train']['bars'],
                                                       validation_bars=manifest['partitions']['validation']['bars'],
                                                       holdout_bars=manifest['partitions']['holdout']['bars'], embargo_bars=manifest['embargo_bars']),
                        prior_data_exposure='previously_inspected')
    response = requests.post(root + '/api/quant/validation/studies', json=registration, timeout=120)
    assert response.status_code == 200, response.text
    path = root + '/api/quant/validation/studies/' + study_id
    search = dict(request_id=source_id, base_strategy=registration['strategy'],
                  search=dict(method='grid', dimensions=[dict(path='/risk/max_holding_bars', values=[3, 6])], max_candidates=2, seed=0))
    response = requests.post(path + '/optimizer', json=search, timeout=180)
    assert response.status_code == 200, response.text
    assert response.json()['result']['verified_configurations'] == 2, response.text
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1000), accept_downloads=True)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(root + '/lab#multiple-testing', wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-study").options].some(o=>o.value===id)', arg=study_id)
        assert page.locator('#q-heading').inner_text() == 'Repeated-experiment Audit'
        assert page.locator('#q-request').is_hidden() and page.locator('#q-status').is_hidden()
        page.locator('#multiple-study').select_option(study_id)
        held_study = []
        study_pattern = '**/validation/studies/' + study_id
        page.route(study_pattern, lambda route: held_study.append(route))
        page.locator('#multiple-study-load').click()
        page.wait_for_timeout(100)
        assert held_study
        assert page.locator('#multiple-study-detail').inner_text() == ''
        assert page.locator('#multiple-source').is_disabled() and page.locator('#multiple-jobs').is_disabled()
        assert page.locator('#multiple-source option').count() == 0
        held_study[0].fulfill(status=200, content_type='application/json', body=json.dumps(requests.get(path, timeout=30).json()))
        page.unroute(study_pattern)
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-source").options].some(o=>o.value===id)', arg=source_id)
        page.locator('#multiple-source-load').click()
        page.wait_for_function('!document.querySelector("#multiple-run").disabled')
        assert page.locator('#multiple-trials').input_value() == ''
        started = perf_counter()
        with page.expect_response(lambda r: r.url == path + '/multiple-testing' and r.request.method == 'POST', timeout=120000) as response:
            page.locator('#multiple-run').click()
        assert response.value.status == 200, response.value.text()
        job = response.value.json()
        seconds = perf_counter() - started
        assert job['status'] == 'completed' and job['complete_recorded_family'] and job['fixed_family']
        assert job['result']['deflated_sharpe']['value'] is None and job['result']['pbo']['value'] is None
        assert '30 calendar' in job['result']['deflated_sharpe']['reason']
        assert len(job['candidate_panel']) == 2
        for source in job['source_candidates']:
            assert source['source_equity'][0]['time'] == manifest['partitions']['train']['start']
            assert len(source['source_equity']) == manifest['partitions']['train']['bars'] + 1
        page.wait_for_function('!document.querySelector("#multiple-result").hidden')
        assert page.locator('#multiple-attempts tbody tr').count() == 2
        assert 'unavailable' in page.locator('#multiple-metrics').inner_text()
        assert page.locator('#multiple-candidates tbody tr').count() == 2
        assert page.locator('#multiple-next').is_disabled()
        with page.expect_download() as download:
            page.locator('#multiple-export').click()
        download.value.save_as(out / 'experiment.json')
        assert json.loads((out / 'experiment.json').read_text(encoding='utf-8')) == job
        page.wait_for_function('!document.querySelector("#multiple-replay").disabled')
        page.locator('#multiple-replay').click()
        page.wait_for_function('document.querySelector("#multiple-status").textContent.includes("Replay verified")')
        exact = dict(request_id=job['request_id'], source_optimizer_id=source_id, plan=job['plan'])
        assert requests.post(path + '/multiple-testing', json=exact, timeout=30).json() == job
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-study").options].some(o=>o.value===id)', arg=study_id)
        page.locator('#multiple-study').select_option(study_id)
        page.locator('#multiple-study-load').click()
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-jobs").options].some(o=>o.value===id)', arg=job['request_id'])
        page.locator('#multiple-job-load').click()
        page.wait_for_function('!document.querySelector("#multiple-result").hidden')
        page.set_viewport_size(dict(width=320, height=850))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile viewport overflow'
        page.screenshot(path=str(out / 'mobile.png'), full_page=True)
        # Separate, explicitly synthetic rendering fixture exercises available
        # statistics/pagination without pretending short market data are adequate.
        family = []
        with localcontext() as context:
            context.prec = 50
            for j in range(10):
                equity = Decimal(10000)
                points = [dict(time=0, equity=str(equity))]
                for i in range(240):
                    change = Decimal((i * 17 + j * 11) % 29 - 14) / 1000 + Decimal(j) / 100000
                    equity *= 1 + change
                    points.append(dict(time=(i + 1) * 86400000, equity=str(equity)))
                family.append(dict(candidate_id=f'synthetic-{j:02}', equity=points))
        fixture = deepcopy(job)
        fixture.update(request_id='synthetic-ui-fixture', source_optimizer_id='Synthetic UI fixture, not market evidence',
                       source_method='synthetic_ui_fixture', plan=dict(blocks=8, independent_trials=10),
                       result=analyze_multiple_testing(family, '1d', MultipleTestingPlan(independent_trials=10), complete_family=True))
        assert fixture['result']['deflated_sharpe']['status'] == 'available'
        assert fixture['result']['pbo']['status'] == 'available'
        fixture_path = '**/multiple-testing/synthetic-ui-fixture'
        page.route(fixture_path, lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps(fixture)))
        page.evaluate('()=>{const o=document.createElement("option");o.value="synthetic-ui-fixture";o.textContent="Synthetic UI fixture";document.querySelector("#multiple-jobs").append(o)}')
        page.locator('#multiple-jobs').select_option('synthetic-ui-fixture')
        page.locator('#multiple-job-load').click()
        page.wait_for_function('document.querySelector("#multiple-fingerprint").textContent.includes("synthetic-ui-fixture")')
        assert page.locator('#multiple-folds tbody tr').count() == 25
        assert '1–25 of 70' in page.locator('#multiple-page').inner_text()
        page.locator('#multiple-next').click()
        assert '26–50 of 70' in page.locator('#multiple-page').inner_text()
        page.locator('#multiple-next').click()
        assert page.locator('#multiple-folds tbody tr').count() == 20
        assert page.locator('#multiple-next').is_disabled()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=str(out / 'synthetic-available-mobile.png'), full_page=True)
        page.unroute(fixture_path)
        page.locator('#multiple-jobs').select_option(job['request_id'])
        # Resolve an older response only after the user invalidates its context.
        held = []
        pattern = '**/multiple-testing/' + job['request_id']
        page.route(pattern, lambda route: held.append(route))
        page.locator('#multiple-job-load').click()
        page.wait_for_timeout(100)
        assert held
        page.locator('#multiple-new-id').click()
        held[0].fulfill(status=200, content_type='application/json', body=json.dumps(job))
        page.wait_for_timeout(100)
        assert page.locator('#multiple-result').is_hidden()
        page.unroute(pattern)
        for partition in ('train', 'validation'):
            response = requests.post(path + '/trials', json=dict(request_id='seal-' + partition, strategy=registration['strategy'], partition=partition), timeout=180)
            assert response.status_code == 200 and response.json()['status'] == 'completed', response.text
        response = requests.post(path + '/selection', json=dict(strategy=registration['strategy'], rationale='Freeze QA selection after reviewed training and tuning; no final reveal.'), timeout=30)
        assert response.status_code == 200, response.text
        page.locator('#multiple-study-load').click()
        page.wait_for_function('document.querySelector("#multiple-study-detail").textContent.includes("locked_candidate_not_revealed")')
        page.locator('#multiple-source-load').click()
        page.wait_for_function('document.querySelector("#multiple-source-detail").textContent.includes("planned")')
        assert page.locator('#multiple-run').is_disabled()
        page.locator('#multiple-job-load').click()
        page.wait_for_function('!document.querySelector("#multiple-result").hidden')
        assert not page.locator('#multiple-replay').is_disabled()
        page.screenshot(path=str(out / 'sealed-mobile.png'), full_page=True)
        assert not errors, errors
        browser.close()
    result = dict(status='passed_main_full' if root.endswith(':8000') else 'passed_isolated', study_id=study_id, request_id=job['request_id'], source_optimizer_id=source_id,
                  candidate_series=2, request_seconds=round(seconds, 3), errors=errors,
                  scope='Real frozen BTC/ETH short training family; explicitly unavailable DSR/PBO, exact export/replay/retry/reload, mobile, pending-study selector guards, stale response and sealed selection. Separately labeled synthetic available-statistics rendering and all70 split pagination.')
    (out / 'verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
