const select = document.getElementById("archive-day");
const content = document.getElementById("archive-content");
function node(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}
function table(headers, rows) {
  const element = document.createElement("table");
  const head = element.createTHead().insertRow();
  headers.forEach(label => head.append(node("th", label)));
  rows.forEach(values => {
    const row = element.createTBody().insertRow();
    values.forEach(value => row.append(node("td", typeof value === 'number'
      ? new Intl.NumberFormat(undefined, {maximumSignificantDigits: 8}).format(value) : value ?? "Unavailable")));
  });
  const wrapper = node('div', '');
  wrapper.className = 'archive-table';
  wrapper.tabIndex = 0;
  wrapper.setAttribute('role', 'region');
  wrapper.setAttribute('aria-label', 'Archive results, scroll horizontally for more columns');
  wrapper.append(element);
  return wrapper;
}
async function showDay() {
  if (!select.value) return;
  const day = select.value;
  content.replaceChildren(node("p", "Loading saved scan…"));
  try {
    const response = await fetch("/api/archive/" + day);
    if (!response.ok) throw Error("Saved scan unavailable");
    const data = await response.json();
    if (select.value !== day) return;
    content.replaceChildren(node("p", "Historical opening and closing snapshots. Dates follow each market's session timezone. Rankings cover the displayed candidate universe, not every listing."));
    if (data.history_status?.running) content.append(node('p', `History updating: ${data.history_status.market} · ${data.history_status.symbols_done || 0}/${data.history_status.symbols_total || '?'} symbols. More dates and markets will appear as downloads complete.`));
    if (data.history_status?.error) content.append(node('p', 'History update issue: ' + data.history_status.error));
    for (const [market, name] of [["crypto", "Crypto"], ["indian_stocks", "NSE"], ["us_stocks", "US"]]) {
      const historical = data.historical?.[market];
      content.append(node('h3', name + ' historical session · ' + day));
      if (!historical) {
        content.append(node('p', 'History not downloaded yet. Refresh after the background update.'));
        continue;
      }
      content.append(node('p', `${historical.source} · ${historical.session_timezone} · ${historical.universe.length} candidates · updated ${new Date(historical.refreshed_at).toLocaleString()} · reconstructed from provider candles. Current candidate selection can introduce survivorship bias.`));
      if (historical.provider_failures.length) content.append(node('p', `${historical.provider_failures.length} symbols failed to download. Rankings have incomplete coverage.`));
      const coverage = node('details', '');
      coverage.append(node('summary', 'Candidate universe and download issues'));
      coverage.append(node('p', historical.universe.join(', ')));
      for (const failure of historical.provider_failures) coverage.append(node('p', `${failure.symbol}: ${failure.error}`));
      content.append(coverage);
      for (const phase of ['opening', 'closing']) {
        const snapshot = historical.phases[phase];
        content.append(node('h4', phase === 'opening' ? 'Opening · first completed 5 minutes' : 'Closing · completed session'));
        content.append(node('p', 'Snapshot source: ' + (snapshot.sources?.join(', ') || 'Not available')));
        content.append(node('p', `${snapshot.compared}/${snapshot.candidates} symbols compared${snapshot.stale ? ' · retained from earlier update' : ''}`));
        content.append(node('p', `${snapshot.volume_coverage ?? 'Unknown'} symbols have positive reported volume. ${snapshot.note || ''}`));
        if (snapshot.status !== 'available') {
          content.append(node('p', snapshot.status === 'pending' ? 'Pending: this snapshot has not completed in the market session timezone.' :
            snapshot.status === 'closed' ? 'Market closed: no regular weekend session reported.' :
            'Unavailable: holiday, missing provider history, or insufficient data. No previous session is substituted.'));
          continue;
        }
        content.append(node('p', 'Session gainers · change versus previous session close'));
        const headers = ['Symbol', 'Price', 'Change %', 'Volume', 'RVOL', 'Turnover', 'High hold %', 'Score', 'As of'];
        const cells = r => [r.symbol, r.price, r.change_pct, r.total_volume, r.rvol, r.turnover, r.high_hold_pct, r.score, r.as_of];
        content.append(table(headers, snapshot.gainers.map(cells)));
        content.append(node('p', 'Five-pillar picks · RVOL uses 14 preceding matching intervals; turnover is INR crores for NSE and USD millions otherwise. Stock turnover estimates price × shares; crypto uses reported quote volume. Opening minimum liquidity is scaled by session duration.'));
        content.append(table(headers, snapshot.pillars.map(cells)));
        if (!snapshot.pillars.length) content.append(node('p', 'No eligible five-pillar picks with sufficient history.'));
      }
      const opening = new Set(historical.phases.opening.gainers.map(r => r.symbol));
      const closing = new Set(historical.phases.closing.gainers.map(r => r.symbol));
      if (historical.phases.opening.status === 'available' && historical.phases.closing.status === 'available') {
        content.append(node('p', 'Gainers stayed: ' + ([...opening].filter(s => closing.has(s)).join(', ') || 'None') +
          ' · Entered by close: ' + ([...closing].filter(s => !opening.has(s)).join(', ') || 'None') +
          ' · Dropped by close: ' + ([...opening].filter(s => !closing.has(s)).join(', ') || 'None')));
        const first = historical.phases.opening;
        const last = historical.phases.closing;
        const firstMetrics = new Map((first.metrics || []).map(r => [r.symbol, r]));
        const lastMetrics = new Map((last.metrics || []).map(r => [r.symbol, r]));
        const leaders = new Set([...first.gainers, ...last.gainers, ...first.pillars, ...last.pillars].map(r => r.symbol));
        const membership = (snapshot, symbol) => [snapshot.gainers.some(r => r.symbol === symbol) ? 'Gainers' : '',
          snapshot.pillars.some(r => r.symbol === symbol) ? 'Five pillars' : ''].filter(Boolean).join(' / ') || 'Outside top lists';
        content.append(node('h4', 'Opening to closing comparison'));
        content.append(table(['Symbol', 'Opening list', 'Closing list', 'Opening change %', 'Closing change %', 'Open snapshot to close %', 'Opening RVOL', 'Closing RVOL'],
          [...leaders].sort().map(symbol => {
            const a = firstMetrics.get(symbol), b = lastMetrics.get(symbol);
            return [symbol, membership(first, symbol), membership(last, symbol), a?.change_pct, b?.change_pct,
              a && b ? ((b.price / a.price - 1) * 100).toFixed(4) : null, a?.rvol, b?.rvol];
          })));
      }
    }
    if (!data.scan) return;
    content.append(node('h3', 'Recorded live scan · ' + new Date(data.saved_at).toLocaleString()));
    for (const [market, name] of [["crypto", "Crypto"], ["indian_stocks", "NSE"], ["us_stocks", "US"]]) {
      content.append(node("h3", name + " session gainers"));
      const scan = data.scan;
      const gainers = scan.gainers?.markets?.[market] || [];
      if (scan.gainers?.errors?.[market]) content.append(node("p", "Provider error · saved rows may be stale"));
      content.append(table(["Symbol", "Price", "Change %", "Quote time"], gainers.map(r => [r.symbol, r.price, r.change_pct, r.as_of])));
      content.append(node("h3", name + " top five · scoring pillars"));
      if (scan.errors?.[market]) content.append(node("p", "Provider error · saved rows may be stale"));
      content.append(table(["Symbol", "Price pillar", "Momentum %", "RVOL pillar", "Liquidity turnover", "High hold %", "Score", "Signals / risks"],
        (scan[market] || []).map(r => [r.symbol, r.price, r.change_pct, r.rvol, r.turnover, r.high_hold_pct, r.score,
          [...(r.signals || []), r.risk_flag].filter(Boolean).join(" · ")])));
    }
  } catch (error) { content.replaceChildren(node("p", error.message)); }
}
async function refresh() {
  try {
    const response = await fetch("/api/archive");
    if (!response.ok) throw Error("Archive unavailable");
    const data = await response.json();
    const previous = select.value;
    select.replaceChildren(...data.days.map(day => {
      const option = node("option", day.day);
      option.value = day.day;
      return option;
    }));
    if (data.days.some(day => day.day === previous)) select.value = previous;
    if (data.days.length) await showDay();
    else content.replaceChildren(node("p", "No saved scans yet. The next completed market scan will be saved."));
  } catch (error) { content.replaceChildren(node("p", error.message)); }
}
select.onchange = showDay;
document.getElementById("archive-refresh").onclick = refresh;
refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 60000);
