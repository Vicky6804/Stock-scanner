// Display preferences (theme, lab navigation, density), persisted locally; no server state.
const root = document.documentElement;
// Shared timestamp display honoring the global timezone selector (DATA.14). Stored values stay UTC epoch ms.
window.labTime = value => {
  if (value == null) return 'Unavailable';
  const zone = document.getElementById('q-timezone')?.value || 'UTC';
  try { return new Intl.DateTimeFormat(undefined, { timeZone: zone, year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', timeZoneName: 'short' }).format(new Date(value)); }
  catch { return new Date(value).toISOString(); }
};
const stored = key => { try { return localStorage.getItem('strategy-lab-' + key); } catch { return null; } };
const save = (key, value) => { try { localStorage.setItem('strategy-lab-' + key, value); } catch { /* private mode: session only */ } };
const preferred = () => stored('theme') || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');

function apply() {
  root.dataset.theme = preferred();
  root.dataset.nav = stored('nav') || 'expanded';
  root.dataset.density = stored('density') || 'comfortable';
  const theme = document.getElementById('q-theme'), density = document.getElementById('q-density'), toggle = document.getElementById('q-nav-toggle');
  if (theme) theme.value = root.dataset.theme;
  if (density) density.value = root.dataset.density;
  if (toggle) {
    const collapsed = root.dataset.nav === 'collapsed';
    toggle.setAttribute('aria-expanded', String(!collapsed));
    const label = toggle.querySelector('.sr-only') || toggle; label.textContent = collapsed ? 'Show all labs' : 'Hide lab list';
  }
}
apply();
document.getElementById('q-theme')?.addEventListener('change', event => { save('theme', event.target.value); apply(); });
document.getElementById('q-density')?.addEventListener('change', event => { save('density', event.target.value); apply(); });
document.getElementById('q-nav-toggle')?.addEventListener('click', () => { save('nav', root.dataset.nav === 'collapsed' ? 'expanded' : 'collapsed'); apply(); });
matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => { if (!stored('theme')) apply(); });
// Persist the display timezone; stored timestamps are unchanged, only their display.
const zone = document.getElementById('q-timezone');
if (zone) {
  const local = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (local && ![...zone.options].some(o => o.value === local)) zone.add(new Option(`Browser local (${local})`, local));
  const saved = stored('timezone');
  if (saved && [...zone.options].some(o => o.value === saved)) zone.value = saved;
  zone.addEventListener('change', () => save('timezone', zone.value));
}
