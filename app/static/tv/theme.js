// One light/dark choice for every page. Loaded in <head> so the page never flashes the wrong colours.
(() => {
  const read = k => { try { return localStorage.getItem(k); } catch { return null; } };
  const set = t => { document.documentElement.dataset.theme = t; try { localStorage.setItem('md.theme', t); } catch { /* private window */ } };
  document.documentElement.dataset.theme = read('md.theme') || read('nse.theme') || 'dark';
  window.mdTheme = { set, toggle: () => set(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light') };
  addEventListener('storage', e => { if (e.key === 'md.theme' && e.newValue) document.documentElement.dataset.theme = e.newValue; });
  document.addEventListener('click', e => { if (e.target.closest?.('[data-theme-toggle]')) window.mdTheme.toggle(); });
})();
