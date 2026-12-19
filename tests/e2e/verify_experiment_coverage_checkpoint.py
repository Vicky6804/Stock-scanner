"""Persisted whole-study census, historical cutoff, aliases and main UI."""
import argparse
import json
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    root = parser.parse_args().base_url.rstrip('/')
    out = Path('artifacts/experiment-coverage')
    job = json.loads((out / 'experiment.json').read_text(encoding='utf-8'))
    first = json.loads((out / 'initial-experiment.json').read_text(encoding='utf-8'))
    path = root + '/api/quant/validation/studies/' + job['study_id']
    for expected in (first, job):
        response = requests.get(path + '/multiple-testing/' + expected['request_id'], timeout=30)
        assert response.status_code == 200 and response.json() == expected, response.text
        response = requests.post(path + '/multiple-testing/' + expected['request_id'] + '/replay', timeout=60)
        assert response.status_code == 200 and response.json()['status'] == 'verified', response.text
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1000), accept_downloads=True)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(root + '/lab#multiple-testing', wait_until='domcontentloaded')
        page.wait_for_function('(id)=>[...document.querySelector("#multiple-study").options].some(o=>o.value===id)', arg=job['study_id'])
        page.locator('#multiple-study').select_option(job['study_id'])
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
        assert page.locator('#multiple-aliases tbody tr').count() == 5
        assert page.locator('#multiple-history tbody tr').count() == 10
        assert 'different windows' in page.locator('#multiple-metrics').inner_text()
        page.locator('#multiple-replay').click()
        page.wait_for_function('document.querySelector("#multiple-status").textContent.includes("Replay verified")')
        assert '7 accepted training executions reconciled; 0 pooled candidate columns' in page.locator('#multiple-status').inner_text()
        with page.expect_download() as download:
            page.locator('#multiple-export').click()
        download.value.save_as(out / 'main-export.json')
        assert json.loads((out / 'main-export.json').read_text(encoding='utf-8')) == job
        page.set_viewport_size(dict(width=320, height=850))
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(out / 'main-mobile.png'), full_page=True)
        assert not errors, errors
        browser.close()
    result = dict(status='passed_main' if root.endswith(':8000') else 'passed_isolated_checkpoint', base_url=root,
                  study_id=job['study_id'], request_id=job['request_id'], errors=errors,
                  scope='Both accepted cutoffs replayed, all7 training executions reconciled,5 hypothesis-contexts/2aliases/3contexts, exact export, metadata-only later records, sealed320px workflow')
    (out / 'main-verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
