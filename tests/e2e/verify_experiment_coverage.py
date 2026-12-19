"""Real BTC/ETH manual/search/fold census; no synthetic market substitutions."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
import requests
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:8010')
    root = parser.parse_args().base_url.rstrip('/')
    out = Path('artifacts/experiment-coverage')
    out.mkdir(parents=True, exist_ok=True)
    def post(url, body):
        response = requests.post(url, json=body, timeout=180)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result.get('status', 'completed') == 'completed', result
        return result
    manifest = next(s['manifest'] for s in requests.get(root + '/api/quant/validation/studies', timeout=30).json()['studies']
                    if s['manifest']['timeframe'] == '1h' and set(s['manifest']['symbols']) == {'BTCUSDT', 'ETHUSDT'}
                    and s['manifest']['partitions']['train']['bars'] >= 60)
    suffix = uuid4().hex[:12]
    study_id, strategy_id = 'coverage-qa-' + suffix, 'coverage-base-' + suffix
    reference = manifest['registered_strategy']
    definition = deepcopy(requests.get(root + f'/api/quant/strategies/{reference["strategy_id"]}/versions/{reference["version"]}', timeout=30).json()['definition'])
    definition.update(name='Whole study coverage browser QA', cooldown_bars=0, pyramiding_additions=0,
                      entry=dict(kind='condition', timeframe='1h', field='close', operator='gt', value=0),
                      exit=None, regime_filter=None, asset_selection=None, confirmation=None, invalidation_exit=None)
    definition['risk'].update(stop_loss_pct='20', take_profit_pct=None, max_holding_bars=5, min_quote_volume='0', max_positions=2, max_daily_trades=10000)
    post(root + '/api/quant/strategies/versions', dict(strategy_id=strategy_id, definition=definition))
    strategy = dict(strategy_id=strategy_id, version=1)
    execution = dict(manifest['execution_assumptions'])
    execution['dataset'] = dict(product='spot', symbol=manifest['symbols'][0], interval='1h', start=manifest['start'], end=manifest['end'], limit=manifest['total_bars'], closed_only=True)
    post(root + '/api/quant/validation/studies', dict(study_id=study_id, name='Whole study coverage browser QA', strategy=strategy,
        execution=execution, split=dict(train_bars=manifest['partitions']['train']['bars'], validation_bars=manifest['partitions']['validation']['bars'],
        holdout_bars=manifest['partitions']['holdout']['bars'], embargo_bars=manifest['embargo_bars']), prior_data_exposure='previously_inspected'))
    path = root + '/api/quant/validation/studies/' + study_id
    for request_id in ('manual-first', 'manual-repeated'):
        post(path + '/trials', dict(request_id=request_id, strategy=strategy, partition='train'))
    search = dict(request_id='coverage-grid', base_strategy=strategy,
                  search=dict(method='grid', dimensions=[dict(path='/risk/max_holding_bars', values=[3, 6])], max_candidates=2, seed=0))
    post(path + '/optimizer', search)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1000), accept_downloads=True)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(root + '/lab#multiple-testing', wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-study").options].some(o=>o.value===id)', arg=study_id)
        page.locator('#multiple-study').select_option(study_id)
        page.locator('#multiple-study-load').click()
        page.wait_for_function('(id)=>document.querySelector("#multiple-study-detail").textContent.includes(id)', arg=study_id)
        page.locator('#multiple-scope').select_option('study_training')
        assert page.locator('#multiple-source-wrap').is_hidden()
        # Delayed census preview cannot activate a source after scope changes.
        held = []
        preview_pattern = '**/validation/studies/' + study_id + '/experiment-coverage'
        page.route(preview_pattern, lambda route: held.append(route))
        page.locator('#multiple-source-load').click()
        page.wait_for_timeout(100)
        assert held
        preview = requests.get(path + '/experiment-coverage', timeout=30).json()
        page.locator('#multiple-scope').select_option('optimizer')
        held[0].fulfill(status=200, content_type='application/json', body=json.dumps(preview))
        page.wait_for_timeout(100)
        assert page.locator('#multiple-source-detail').inner_text() == ''
        assert page.locator('#multiple-run').is_disabled()
        page.unroute(preview_pattern)
        page.locator('#multiple-scope').select_option('study_training')
        page.locator('#multiple-source-load').click()
        page.wait_for_function('!document.querySelector("#multiple-run").disabled')
        started = perf_counter()
        with page.expect_response(lambda r: r.url == path + '/multiple-testing' and r.request.method == 'POST') as response:
            page.locator('#multiple-run').click()
        assert response.value.status == 200, response.value.text()
        first = response.value.json()
        seconds = perf_counter() - started
        assert first['status'] == 'completed' and first['source_scope'] == 'study_training'
        assert first['counts']['accepted_training_trials'] == 4
        assert first['counts']['unique_hypothesis_contexts'] == 3 and first['counts']['execution_aliases'] == 1
        assert first['complete_recorded_family'] and not first['fixed_family']
        assert 'jointly predeclared' in first['result']['pbo']['reason']
        assert first['result']['pbo']['value'] is None
        group = first['context_groups'][0]
        for candidate in group['candidates']:
            curves = [s['source_equity'] for s in first['source_candidates'] if s['source_candidate']['content_hash'] == candidate['candidate_id']]
            assert all(curve == curves[0] for curve in curves)
            values = np.array([float(p['equity']) for p in candidate['equity']])
            returns = values[1:] / values[:-1] - 1
            assert abs(candidate['moments']['sharpe_native'] - returns.mean() / returns.std(ddof=1)) < 1e-12
        page.wait_for_function('!document.querySelector("#multiple-result").hidden')
        assert page.locator('#multiple-contexts tbody tr').count() == 1
        assert page.locator('#multiple-aliases tbody tr').count() == 3
        with page.expect_download() as download:
            page.locator('#multiple-export').click()
        download.value.save_as(out / 'initial-experiment.json')
        assert json.loads((out / 'initial-experiment.json').read_text(encoding='utf-8')) == first
        # Additional complete/rejected slots and different true execution windows.
        search.update(request_id='coverage-second-grid', search=dict(method='grid', dimensions=[dict(path='/risk/stop_loss_pct', values=['20', 20, '-1'])], max_candidates=3, seed=0))
        post(path + '/optimizer', search)
        post(path + '/trials', dict(request_id='review-tuning', strategy=strategy, partition='validation'))
        post(path + '/walk-forward', dict(request_id='coverage-real-folds', candidates=[strategy], plan=dict(train_bars=30, test_bars=10, folds=2, min_closed_campaigns=0, min_training_score=None)))
        response = requests.post(path + '/multiple-testing/' + first['request_id'] + '/replay', timeout=60)
        assert response.status_code == 200 and response.json()['status'] == 'verified', response.text
        page.locator('#multiple-source-load').click()
        page.wait_for_function('document.querySelector("#multiple-source-detail").textContent.includes("3 financial contexts")')
        page.locator('#multiple-new-id').click()
        with page.expect_response(lambda r: r.url == path + '/multiple-testing' and r.request.method == 'POST') as response:
            page.locator('#multiple-run').click()
        assert response.value.status == 200, response.value.text()
        job = response.value.json()
        assert job['counts']['accepted_training_trials'] == 7 and job['counts']['financial_contexts'] == 3
        assert job['counts']['execution_aliases'] == 2 and job['counts']['unique_hypothesis_contexts'] == 5
        assert job['counts']['optimizer_planned_slots'] == 5 and job['counts']['optimizer_recorded_slots'] == 5
        assert job['counts']['metadata_only_later_trials'] == 3
        assert not job['complete_recorded_family'] and not job['fixed_family']
        assert job['candidate_panel'] == [] and len(job['source_candidates']) == 7
        assert 'different windows' in job['result']['pbo']['reason']
        assert {'duplicate','invalid'} <= {row['status'] for row in job['attempts']}
        page.wait_for_function('(id)=>!document.querySelector("#multiple-result").hidden&&document.querySelector("#multiple-fingerprint").textContent.includes(id)', arg=job['request_id'])
        assert page.locator('#multiple-contexts tbody tr').count() == 3
        assert page.locator('#multiple-aliases tbody tr').count() == 5
        assert page.locator('#multiple-searches tbody tr').count() == 2
        assert page.locator('#multiple-history tbody tr').count() == 10
        with page.expect_download() as download:
            page.locator('#multiple-export').click()
        download.value.save_as(out / 'experiment.json')
        assert json.loads((out / 'experiment.json').read_text(encoding='utf-8')) == job
        page.locator('#multiple-replay').click()
        page.wait_for_function('document.querySelector("#multiple-status").textContent.includes("Replay verified")')
        page.set_viewport_size(dict(width=320, height=850))
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(out / 'mobile.png'), full_page=True)
        post(path + '/selection', dict(strategy=strategy, rationale='Freeze QA selection after reviewed training and tuning; no final reveal.'))
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-study").options].some(o=>o.value===id)', arg=study_id)
        page.locator('#multiple-study').select_option(study_id)
        page.locator('#multiple-study-load').click()
        page.wait_for_function('document.querySelector("#multiple-study-detail").textContent.includes("locked_candidate_not_revealed")')
        page.locator('#multiple-scope').select_option('study_training')
        page.locator('#multiple-source-load').click()
        page.wait_for_function('document.querySelector("#multiple-source-detail").textContent.includes("Whole-study preview")')
        assert page.locator('#multiple-run').is_disabled()
        page.locator('#multiple-jobs').select_option(job['request_id'])
        page.locator('#multiple-job-load').click()
        page.wait_for_function('!document.querySelector("#multiple-result").hidden')
        assert page.locator('#multiple-contexts tbody tr').count() == 3
        assert requests.get(path + '/multiple-testing/' + first['request_id'], timeout=30).json() == first
        assert not errors, errors
        browser.close()
    result = dict(status='passed_main_full' if root.endswith(':8000') else 'passed_isolated', study_id=study_id, request_id=job['request_id'],
                  first_request_id=first['request_id'], request_seconds=round(seconds, 3), errors=errors,
                  scope='Real frozen BTC/ETH manual retries, two searches/all rejected slots, independent native Sharpe, exact aliases, real rolling contexts, metadata-only tuning/forward, cutoff replay/export/reload, mobile, stale scope and final lock')
    (out / 'verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
