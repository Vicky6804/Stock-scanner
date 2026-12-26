// Practice a past day: on /nse/practice every price, list and order comes from a chosen past session, cut at the practice clock.
// Loaded before the page's own scripts. Those scripts stay the same: this file answers their requests and tells them the time.
(() => {
  if (location.pathname !== '/nse/practice') return;
  const BASE = '/api/nse/practice', realFetch = window.fetch.bind(window), RealDate = Date, $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const fmt = (n, d = 2) => Number(n).toLocaleString('en-IN', {minimumFractionDigits: d, maximumFractionDigits: d}), money = n => (n > 0 ? '+' : n < 0 ? '−' : '') + '₹' + fmt(Math.abs(n)), cls = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
  let S = null, playing = false, speed = Number(localStorage.getItem('practice.speed')) || 6, since = 0, busy = false, next = 0, begin; const ready = new Promise(done => begin = done);
  window.practice = true; window.realNow = () => RealDate.now();
  // chart settings start as a copy of the live chart; drawings do not, because a line from a later day would give the future away
  if (!localStorage.getItem('practice.copied')) { for (const k of Object.keys(localStorage)) if (k.startsWith('tv.nse.') && !k.includes('.draw.')) localStorage.setItem(k.replace('tv.nse.', 'tv.practice.'), localStorage.getItem(k)); localStorage.setItem('practice.copied', '1'); }

  // ---------------------------------------------------------- time: the page's clock is the practice clock
  const simNow = () => S?.active ? S.now + (playing ? Math.min(59000, (performance.now() - since) * speed) : 0) : RealDate.now();
  window.Date = class extends RealDate { constructor(...a) { if (a.length) super(...a); else super(simNow()); } static now() { return simNow(); } };

  // ---------------------------------------------------------- data: requests for live prices go to the practice day, anything unknown is refused
  const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {'Content-Type': 'application/json'}});
  const keep = ['/api/nse/meta', '/api/nse/desk/calc', '/api/nse/paper/symbols'], moved = ['desk', 'chart', 'dashboard-lists', 'screeners', 'screen', 'recorder'];
  window.fetch = async (url, opts) => {
    const u = String(url); if (!u.startsWith('/api/') || u.startsWith(BASE)) return realFetch(url, opts);
    await ready; const path = u.split('?')[0];
    if (keep.includes(path)) return realFetch(url, opts);
    if (path === '/api/scan') return realFetch(BASE + '/scan', opts);
    if (path === '/api/nse/backtests' && opts?.method === 'POST') return realFetch(BASE + '/backtests', {...opts, body: JSON.stringify({...JSON.parse(opts.body), whole_day: $('b-until').value === 'day'})});
    if (path === '/api/nse/shortlist/last-session') return json({date: S.day});
    if (/^\/api\/nse\/(algos|backtests|charges|shortlist)(\/|$)/.test(path)) return realFetch(url, opts);           // your saved strategies and reports
    if (path.startsWith('/api/nse/paper/')) return realFetch(u.replace('/api/nse/paper', BASE + '/paper'), opts);
    if (moved.some(x => path === '/api/nse/' + x)) return realFetch(u.replace('/api/nse', BASE), opts);
    return json({detail: 'Not available on a practice day.'}, 404);
  };
  const call = async (path, body) => { const r = await realFetch(BASE + path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {cache: 'no-store'}), d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Check the date, time and balance.'); return d; };
  const toast = text => { const t = $('toast'); t.textContent = text; t.hidden = false; clearTimeout(t._p); t._p = setTimeout(() => t.hidden = true, 5000); };

  // Back goes to the page you came from (home or NSE); opened directly, it goes to NSE
  const from = (() => { try { const u = new URL(document.referrer); if (u.origin === location.origin && u.pathname !== location.pathname) sessionStorage.setItem('practice.from', u.pathname + u.search + u.hash); } catch { /* opened directly */ } return sessionStorage.getItem('practice.from') || '/nse'; })();
  const back = `<a class="btn sm pr-back" href="${esc(from)}" title="Leave practice. Your practice day is kept.">← Back</a>`;

  // ---------------------------------------------------------- the clock
  const dayText = d => new RealDate(d + 'T12:00:00Z').toLocaleDateString('en-IN', {weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
  const minuteOf = t => { const [h, m] = t.split(':').map(Number); return h * 60 + m - 555; };
  async function step(to) {
    if (!S?.active || S.ended) return; if (busy) { next = Math.max(next, to); return; } busy = true; next = 0;
    try {
      S = await call('/step', {run: S.run, to: Math.min(375, to)}); since = performance.now(); bar();
      if (S.events.length) toast(S.events.slice(-3).map(e => `${e.time} ${e.side === 'BUY' ? 'Bought' : 'Sold'} ${e.qty} ${e.symbol} at ₹${fmt(e.price)}${e.note ? ' · ' + e.note : ''}`).join('\n'));
      await realFetch(BASE + '/desk').catch(() => {}); dispatchEvent(new Event('practice:tick'));
      if (S.ended) { play(false); review(); }
    } catch (e) { play(false); toast(e.message); }
    busy = false; if (next > S.minute) step(next);
  }
  function play(on) { playing = on && !S.ended; since = performance.now(); bar(); }
  setInterval(() => {
    if (playing && !busy && (performance.now() - since) * speed >= 60000) step(S.minute + 1);
    const c = $('pr-time'); if (c && S?.active) c.textContent = new Date().toLocaleTimeString('en-GB', {timeZone: 'Asia/Kolkata'});
  }, 200);

  function bar() {
    const el = $('practice-bar'); el.hidden = false;
    if (!el.firstChild) {
      el.innerHTML = back + `<b class="pr-tag">Practice</b><span id="pr-day"></span><b id="pr-time"></b><button class="btn primary sm" id="pr-play"></button><button class="btn sm" id="pr-1">+1 min</button><button class="btn sm" id="pr-5">+5 min</button>
        <label>Speed<select id="pr-speed"><option value="1">1x (live)</option><option value="6">6x</option><option value="12">12x</option><option value="30">30x</option></select></label>
        <label>Go to<input type="time" id="pr-to" min="09:15" max="15:30"></label><button class="btn sm" id="pr-go">Go</button><span class="grow"></span><button class="btn sm" id="pr-review">My trades</button><button class="btn sm" id="pr-new">New day</button>`;
      $('pr-speed').value = speed; if (!$('pr-speed').value) $('pr-speed').value = speed = 6;
      $('pr-play').onclick = () => play(!playing); $('pr-1').onclick = () => step(S.minute + 1); $('pr-5').onclick = () => step(S.minute + 5);
      $('pr-speed').onchange = e => { speed = Number(e.target.value); since = performance.now(); localStorage.setItem('practice.speed', speed); };
      $('pr-go').onclick = () => { const v = $('pr-to').value, m = v ? minuteOf(v) : -1; if (m < 0 || m > 375) return toast('Choose a time from 09:15 to 15:30.');
        if (m > S.minute) return step(m); if (m === S.minute) return;
        if (confirm(`Go back to ${v}? The day starts again from there with a fresh balance, because your trades happened later.`)) start(S.day, v, S.capital).catch(e => toast(e.message)); };
      $('pr-review').onclick = review; $('pr-new').onclick = () => { play(false); setup(); };
    }
    $('pr-day').textContent = dayText(S.day); $('pr-play').textContent = S.ended ? 'Day over' : playing ? '❚❚ Pause' : '▶ Play'; for (const id of ['pr-play', 'pr-1', 'pr-5']) $(id).disabled = S.ended;
  }

  // ---------------------------------------------------------- choose a day
  function dialog(id, html) { let d = $(id); if (!d) { d = document.createElement('dialog'); d.id = id; d.className = 'practice-dialog'; document.body.append(d); } d.innerHTML = html; if (!d.open) d.showModal(); return d; }
  async function start(day, time, capital) { await call('/start', {day, time, capital}); localStorage.removeItem('practice.guard'); localStorage.setItem('nse.g-cap', capital); location.reload(); }
  async function setup() {
    const d = dialog('pr-setup', `<h2>Practice a past market day</h2><p class="muted">The page goes back to the day and time you pick. You see only what was known at that minute, and you trade with practice money.</p><p class="muted" id="pr-load">Reading the trading days…</p>${S?.active ? '' : back}`);
    d.oncancel = e => { if (!S?.active) e.preventDefault(); };
    let info; try { info = await call('/days'); } catch (e) { $('pr-load').textContent = e.message; return; }
    const {days, results} = info, last = days.at(-1);
    d.innerHTML = `<h2>Practice a past market day</h2><p class="muted">The page goes back to the day and time you pick. You see only what was known at that minute, and you trade with practice money.</p>
      <form><div class="grid3"><label>Day<input type="date" id="pr-date" min="${days[0]}" max="${last}" value="${last}" required></label><label>Start time<input type="time" id="pr-start" min="09:15" max="15:29" value="09:15" required></label><label>Practice balance (₹)<input type="number" id="pr-cap" min="1000" step="1" value="${S?.capital || 100000}" required></label></div>
      <p class="msg err" id="pr-err"></p><p class="muted small" id="pr-note"></p><div class="form-actions"><button type="button" class="btn" id="pr-random">Random day</button><span class="grow"></span>${S?.active ? '<button type="button" class="btn" id="pr-cancel">Cancel</button>' : back.replace(' sm', '')}<button type="submit" class="btn primary" id="pr-begin">Start the day</button></div></form>
      <p class="muted small">${days.length} market days, ${dayText(days[0])} to ${dayText(last)}.</p>
      ${results.length ? `<h3>Your practice days</h3><div class="table-scroll"><table><thead><tr><th>Day</th><th>From</th><th>To</th><th>Trades</th><th>Won</th><th>Net P&amp;L</th><th>% of balance</th></tr></thead><tbody>${results.map(r => `<tr><td>${dayText(r.day)}</td><td>${clock(r.start)}</td><td>${clock(r.minute)}</td><td>${r.trades}</td><td>${r.wins}</td><td class="${cls(r.net)}">${money(r.net)}</td><td class="${cls(r.net)}">${fmt(r.net / r.capital * 100)}%</td></tr>`).join('')}</tbody></table></div>` : ''}`;
    $('pr-random').onclick = () => { $('pr-date').value = days[Math.floor(Math.random() * days.length)]; };
    if ($('pr-cancel')) $('pr-cancel').onclick = () => d.close();
    d.querySelector('form').onsubmit = async e => { e.preventDefault(); const b = $('pr-begin'); b.disabled = true; b.textContent = 'Loading the day…'; $('pr-err').textContent = '';
      const watch = setInterval(async () => { try { const p = await call('/progress'); if (/^Down/.test(p.text) && b.disabled) $('pr-note').textContent = `${p.text}: ${p.done} of ${p.total}. This happens once for a day; after that it opens in seconds.`; } catch { /* only a hint */ } }, 1500);
      try { await start($('pr-date').value, $('pr-start').value, Number($('pr-cap').value)); } catch (err) { $('pr-err').textContent = err.message; b.disabled = false; b.textContent = 'Start the day'; $('pr-note').textContent = ''; } finally { clearInterval(watch); } };
  }
  const clock = m => `${String(Math.floor((555 + m) / 60)).padStart(2, '0')}:${String((555 + m) % 60).padStart(2, '0')}`;
  async function review() {
    play(false); let r; try { r = await call('/review'); } catch (e) { return toast(e.message); }
    const d = dialog('pr-result', `<h2>${dayText(r.day)}, ${clock(r.start)} to ${clock(r.minute)}</h2>
      ${r.trades.length ? `<p><b class="${cls(r.net)}" style="font-size:20px">${money(r.net)}</b> <span class="muted">${fmt(r.pct)}% of your balance · won ${r.wins} of ${r.trades.length} · charges ₹${fmt(r.charges)}</span></p>
      <div class="table-scroll"><table><thead><tr><th>Symbol</th><th>Side</th><th>Qty</th><th>In</th><th>Entry</th><th>Out</th><th>Exit</th><th>Charges</th><th>Net P&amp;L</th><th>Why it closed</th></tr></thead><tbody>${r.trades.map(t => `<tr><td><b>${esc(t.symbol)}</b></td><td>${t.side}</td><td>${t.qty}</td><td>${t.entry_time}</td><td>${fmt(t.entry)}</td><td>${t.exit_time}</td><td>${fmt(t.exit)}</td><td>${fmt(t.charges)}</td><td class="${cls(t.net)}">${money(t.net)}</td><td>${esc(t.why)}</td></tr>`).join('')}</tbody></table></div>`
      : '<p class="muted">No closed trades yet on this day.</p>'}<div class="form-actions"><span class="grow"></span><button class="btn" id="pr-again">New day</button><button class="btn primary" id="pr-close">Close</button></div>`);
    $('pr-close').onclick = () => d.close(); $('pr-again').onclick = () => { d.close(); setup(); };
  }

  async function opening() {
    const el = $('practice-bar'); el.hidden = false; el.innerHTML = back + '<span></span>'; const note = el.lastChild; note.textContent = `Opening ${dayText(S.day)}…`;
    const watch = setInterval(async () => { try { const p = await call('/progress'); if (/^Down/.test(p.text)) note.textContent = `Opening ${dayText(S.day)}. ${p.text}: ${p.done} of ${p.total}`; } catch { /* only a hint */ } }, 1500);
    try { await call('/scan'); } finally { clearInterval(watch); el.textContent = ''; }
  }

  // ---------------------------------------------------------- start
  addEventListener('DOMContentLoaded', async () => {
    document.body.classList.add('practice-page'); document.title = 'Practice day · Momentum Desk';
    // the practice tab takes the place of Overview: it is the same page on the past day
    const link = document.querySelector('.practice-link'), over = document.querySelector('.tabs [data-tab=chart]'), mark = () => { const on = over.classList.contains('active'); link.classList.toggle('active', on); link.toggleAttribute('aria-current', on); };
    for (const t of ['screener', 'chart']) document.querySelector(`.tabs [data-tab=${t}]`).hidden = true;
    link.onclick = e => { e.preventDefault(); over.click(); }; new MutationObserver(mark).observe(over, {attributes: true, attributeFilter: ['class']}); mark();
    $('b-last-day').textContent = 'Practice day'; $('b-until-box').hidden = $('b-until-note').hidden = false; $('b-until').value = localStorage.getItem('practice.until') || 'day';
    const until = () => { localStorage.setItem('practice.until', $('b-until').value); $('b-until-note').textContent = $('b-until').value === 'day' ? 'The report shows what happened after your practice clock.' : 'Only prices before your practice clock are used. Entries that start later give no trades.'; }; $('b-until').onchange = until; until(); document.querySelectorAll('#o-pick button:not([data-v=dash-session])').forEach(b => b.hidden = true);
    document.querySelector('.tabs [data-tab=paper]').textContent = 'Practice trading'; $('tab-paper').querySelector('h2').textContent = 'Practice trading'; $('tab-paper').querySelector('h2 + span').textContent = 'Simulated orders at the prices of this past day, with real NSE charges. Your paper account is not touched.';
    $('t-product').querySelector('[value=CNC]').remove(); $('t-foot').textContent = 'Fills at the first price traded after the practice clock, plus slippage. Nothing is sent to the exchange.';
    try { S = await call('/state'); if (!S.active) return setup(); await opening(); } catch (e) { S = null; await setup(); return toast(e.message); }
    bar(); begin();
  });
})();
