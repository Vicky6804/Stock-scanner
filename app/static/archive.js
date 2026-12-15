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
    values.forEach(value => row.append(node("td", value ?? "Unavailable")));
  });
  return element;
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
    content.replaceChildren(node("p", "Saved " + new Date(data.saved_at).toLocaleString()));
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
