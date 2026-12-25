from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
import asyncio
from playwright.async_api import async_playwright
B = 'http://127.0.0.1:8010'
CHECKS = {
    '/': ("dashboard", "document.getElementById('chart-canvas') && !document.getElementById('chart-plot').hidden", "document.getElementById('chart-title').textContent.trim()"),
    '/lab': ("lab", "document.getElementById('q-canvas') && document.getElementById('q-status')", "document.getElementById('q-status').textContent.trim().slice(0,90)"),
    '/nse': ("nse desk", "document.querySelectorAll('#d-setups tbody tr').length > 0 && document.querySelectorAll('.watch-row').length > 0",
             "document.querySelectorAll('.watch-row').length + ' watchlist rows, ' + document.querySelectorAll('#d-setups tbody tr').length + ' setup rows, ' + document.getElementById('p-chip').textContent"),
    '/nse/paper-admin': ("paper admin", "document.querySelectorAll('#a-status .kpi').length > 0 && document.querySelectorAll('#s-charges .ch-table tbody tr').length === 2",
                         "'leverage ' + document.getElementById('s-lev').value + 'x, square-off ' + document.getElementById('s-sq').value"),
}
async def one(b, path, name, ready, info):
    pg = await b.new_page(viewport={'width': 1440, 'height': 900}); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)[:160]))
    try:
        await pg.goto(B + path, wait_until='domcontentloaded')
        try: await pg.wait_for_function(ready, timeout=45000); ok = 'filled'
        except Exception: ok = 'NOT FILLED after 45s'
        print(f'{name:12} {ok:22} {await pg.evaluate(info)} | script errors: {errs or "none"}')
    except Exception as e: print(f'{name:12} FAILED {str(e)[:160]}')
    if path == '/nse': await pg.screenshot(path=OUT + 'up_nse.png')
    await pg.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        await asyncio.gather(*(one(b, k, *v) for k, v in CHECKS.items())); await b.close()
asyncio.run(main())
