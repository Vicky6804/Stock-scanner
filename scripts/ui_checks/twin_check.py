from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('http://127.0.0.1:8010/'); pg.wait_for_timeout(4000)
    print('missing:', pg.evaluate('[...(window.__helpMissing||[])]'))
    print(pg.evaluate("""() => {
      const out = [];
      for (const tw of document.querySelectorAll('.help-twin')) {
        const inp = tw.previousElementSibling, pts = tw.querySelector('.help-pts'), ref = tw.querySelector('.help-ref');
        const lab = inp.closest('label').childNodes[0].textContent.trim();
        ref.value = '2000'; ref.dispatchEvent(new Event('input'));
        pts.value = '10'; pts.dispatchEvent(new Event('input'));
        const pct = inp.value;
        inp.value = '1'; inp.dispatchEvent(new Event('input'));
        out.push(`${lab}: 10 pts @2000 -> ${pct}; 1 -> ${pts.value} pts`);
      }
      return out; }"""))
    pg.set_viewport_size({'width': 360, 'height': 800}); pg.goto('http://127.0.0.1:8010/lab'); pg.wait_for_timeout(3000)
    q = pg.locator('main .help-q:visible').nth(2); q.scroll_into_view_if_needed(); q.click(force=True); pg.wait_for_timeout(200)
    box = pg.locator('.help-tip').bounding_box(); print('mobile tap tip visible:', pg.locator('.help-tip').is_visible(), 'within screen:', box['x'] >= 0 and box['x'] + box['width'] <= 360)
    print('JS errors:', errs); b.close()
