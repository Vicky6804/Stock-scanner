const views = {
  overview: { title: "Market overview", eyebrow: "01 / MARKET INTELLIGENCE", subtitle: "Follow the market. Find momentum. Inspect the setup.", shortcut: ["Explore market movers", "#movers-title"] },
  research: { title: "Symbol research", eyebrow: "02 / THE COMPLETE PICTURE", subtitle: "Price action, session levels and the context behind a symbol.", shortcut: ["Inspect session details", "#trade-title"] },
  risk: { title: "Position sizing", eyebrow: "03 / RISK BEFORE REWARD", subtitle: "Define the downside. Build a position around your limits.", shortcut: ["Build a position plan", "#plan-title"] },
  strategy: { title: "Strategy lab", eyebrow: "04 / SYSTEMATIC RESEARCH", subtitle: "Turn your rules into a strategy you can evaluate and refine.", shortcut: ["Configure your strategy", "#strategy-title"] },
  history: { title: "Daily archive", eyebrow: "05 / YOUR MARKET RECORD", subtitle: "Revisit session openings and closes across the last 30 days.", shortcut: ["Browse saved sessions", "#archive-title"] },
};
const sections = [
  [".market-bar", ["overview", "research", "risk", "strategy"]],
  ["#market-overview", ["overview"]],
  [".watchlist", ["overview", "research"]],
  ["#price-chart", ["overview", "research"]],
  [".trade-grid", ["research"]],
  [".planning-panel", ["risk"]],
  ["#strategy-lab", ["strategy"]],
  ['[aria-labelledby="archive-title"]', ["history"]],
  [".list-heading", ["overview"]],
  [".mover-filters:not(#nse-filters)", ["overview"]],
  [".market-lists", ["overview"]],
  [".momentum-panel", ["overview"]],
];
let activeView = "overview";

function activate(view, scroll = true, focus = false) {
  if (!Object.hasOwn(views, view)) return;
  activeView = view;
  document.body.dataset.workspace = view;
  document.title = views[view].title + " · Momentum Desk";
  for (const [selector, allowed] of sections) {
    for (const section of document.querySelectorAll(selector)) section.hidden = !allowed.includes(view);
  }
  for (const link of document.querySelectorAll("[data-view]")) {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.getElementById("workspace-title").textContent = views[view].title;
  document.getElementById("view-heading").textContent = views[view].title;
  document.getElementById("view-eyebrow").textContent = views[view].eyebrow;
  document.getElementById("workspace-subtitle").textContent = views[view].subtitle;
  const shortcut = document.getElementById("view-shortcut");
  shortcut.href = views[view].shortcut[1];
  shortcut.replaceChildren(document.createTextNode(views[view].shortcut[0] + " "));
  const arrow = document.createElement("span");
  arrow.setAttribute("aria-hidden", "true");
  arrow.textContent = "↘";
  shortcut.append(arrow);
  if (scroll) window.scrollTo({ top: 0, behavior: "instant" });
  if (focus) document.getElementById("view-heading").focus({ preventScroll: true });
  window.dispatchEvent(new Event("resize"));
}

function viewForHash(hash) {
  if (["#trade-title", "#research-title"].includes(hash)) return "research";
  if (hash === "#plan-title") return "risk";
  if (["#strategy-title", "#strategy-lab"].includes(hash)) return "strategy";
  if (["#archive-title", "#history"].includes(hash)) return "history";
  return Object.hasOwn(views, hash.slice(1)) ? hash.slice(1) : "overview";
}

document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const anchor = event.target.closest('a[href^="#"]');
  if (anchor && Object.hasOwn(views, anchor.hash.slice(1))) {
    event.preventDefault();
    if (location.hash !== anchor.hash) history.pushState(null, "", anchor.hash);
    activate(anchor.hash.slice(1), true, true);
    return;
  }
  if (anchor && anchor.hash !== "#workspace-main") activate(viewForHash(anchor.hash), false);
  if (event.target.closest(".symbol-button") && activeView !== "overview") activate("overview");
});

document.querySelector(".primary-nav").addEventListener("keydown", event => {
  const links = [...document.querySelectorAll(".primary-nav [data-view]")];
  const index = links.indexOf(document.activeElement);
  if (index < 0) return;
  let target;
  if (event.key === "ArrowRight") target = (index + 1) % links.length;
  if (event.key === "ArrowLeft") target = (index + links.length - 1) % links.length;
  if (event.key === "Home") target = 0;
  if (event.key === "End") target = links.length - 1;
  if (target !== undefined) {
    event.preventDefault();
    links[target].focus();
  }
});
window.addEventListener("hashchange", () => activate(viewForHash(location.hash), false));
window.addEventListener("popstate", () => activate(viewForHash(location.hash), true, true));

// Allow keyboard scrolling of tables without changing their visual layout.
for (const container of document.querySelectorAll(".scroll")) {
  container.tabIndex = 0;
  container.setAttribute("role", "region");
  const heading = container.closest("section")?.querySelector("h2[id], h3[id]");
  if (heading) container.setAttribute("aria-labelledby", heading.id);
}
document.getElementById("workspace-date").textContent = new Intl.DateTimeFormat(undefined, {
  weekday: "short", month: "short", day: "numeric", year: "numeric",
}).format(new Date());
activate(viewForHash(location.hash), false);
