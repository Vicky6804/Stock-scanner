const views = {
  overview: { title: "Market overview", heading: "The market, in focus.", subtitle: "Track momentum. Inspect the setup." },
  research: { title: "Symbol research", heading: "Know the setup.", subtitle: "Session levels, liquidity and sourced research." },
  risk: { title: "Position sizing", heading: "Plan the risk first.", subtitle: "Model size, costs and reward against your own limits." },
  strategy: { title: "Strategy lab", heading: "Rules you can measure.", subtitle: "Evaluate signals and inspect simulated performance." },
  history: { title: "Daily archive", heading: "Your market record.", subtitle: "Compare session openings and closes across the last 30 days." },
};
const sections = [
  [".market-bar", ["overview", "research", "risk", "strategy"]],
  ["#market-overview", ["overview", "research"]],
  [".watchlist", ["overview", "research"]],
  ["#price-chart", ["overview", "research"]],
  [".trade-grid", ["research"]],
  [".planning-panel", ["risk"]],
  ["#strategy-lab", ["strategy"]],
  ['[aria-labelledby="archive-title"]', ["history"]],
  [".list-heading", ["overview"]],
  [".mover-filters", ["overview"]],
  [".market-lists", ["overview"]],
  [".momentum-panel", ["overview"]],
];
let activeView = "overview";
function activate(view, scroll = true) {
  if (!views[view]) return;
  activeView = view;
  document.title = views[view].title + " · Momentum Desk";
  for (const [selector, allowed] of sections) {
    const section = document.querySelector(selector);
    if (section) section.hidden = !allowed.includes(view);
  }
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  document.getElementById("workspace-title").textContent = views[view].title;
  document.getElementById("view-heading").textContent = views[view].heading;
  document.getElementById("workspace-subtitle").textContent = views[view].subtitle;
  if (scroll) window.scrollTo({ top: 0, behavior: "instant" });
  window.dispatchEvent(new Event("resize"));
}
function viewForHash(hash) {
  if (["#trade-title", "#research-title"].includes(hash)) return "research";
  if (hash === "#plan-title") return "risk";
  if (["#strategy-title", "#strategy-lab"].includes(hash)) return "strategy";
  if (["#archive-title", "#history"].includes(hash)) return "history";
  return hash.slice(1) in views ? hash.slice(1) : "overview";
}
document.querySelectorAll("[data-view]").forEach(button => {
  button.addEventListener("click", () => {
    activate(button.dataset.view);
    history.replaceState(null, "", "#" + button.dataset.view);
  });
});
document.addEventListener("click", event => {
  const anchor = event.target.closest('a[href^="#"]');
  if (anchor && anchor.hash !== "#workspace-main") activate(viewForHash(anchor.hash), false);
  if (event.target.closest(".symbol-button") && activeView !== "overview") activate("overview");
});
window.addEventListener("hashchange", () => activate(viewForHash(location.hash), false));
document.getElementById("workspace-date").textContent = new Intl.DateTimeFormat(undefined, {
  weekday: "short", month: "short", day: "numeric", year: "numeric",
}).format(new Date());
activate(viewForHash(location.hash), false);
