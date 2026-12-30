/* The scenarios of a country's page: twice the frequency, the level of service goals and the transit share goals in every area of the ranking (country/scenarios.py: stats_chunks/scenarios.json).
 * The Ranking tab gets its Scenario list from them, and the Scenarios tab (scenarios_tab.js) draws the same areas. */
(function () {
  'use strict';
  const KS = ['dial', 'goal', 'share'];
  let asked = null;
  const redraw = () => { if (window.__statsTab === 'scenarios') window.__scenariosTab.draw(); else if (window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); };
  const KEY = () => JSON.stringify([__goals.headway(), __goals.goals(), __goals.shares()]), own = {};   // the settings each level's rows are worked out for
  let base = null;
  /* the columns of the file, one per level and in the order of its rows, onto the rows */
  function put(d) {
    Object.entries(d.levels).forEach(([level, c]) => ((window.__rkDATA.levels || {})[level] || []).forEach((r, i) => {
      KS.forEach((k) => ['dlos', 'dsh', 'veh'].forEach((x) => { const v = c[k + '_' + x] && c[k + '_' + x][i]; if (v != null) r['g_' + k + '_' + x] = v; }));
      if (c.net && c.net[i]) { const [build, value, maint, run] = c.net[i], today = c.today[i]; r.money = { build, value, maint, run, today, modes: d.unit.map((m, k) => m.map((x) => x * today[k])) }; }   // scenario_money (costs/network.py)
    }));
  }
  function load() { return asked || (asked = fetch('stats_chunks/scenarios.json').then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((d) => { base = d.levels; put(d); hook(); window.__scenariosTab.add(); redraw(); })); }
  /* the rows of a level under the reader's settings (national_grid.js); null: they are already */
  function settle(level) {
    const c = base && base[level], rows = c && window.__rkDATA.levels[level];
    if (!c || !window.__goals || !window.__natGrid) return null;
    const key = __natGrid.custom() ? KEY() : '';
    if ((own[level] || '') === key) return null;
    const set = (add) => rows.forEach((r, i) => KS.forEach((k) => ['dlos', 'dsh', 'veh'].forEach((x) => {
      const v = c[k + '_' + x] && c[k + '_' + x][i], d = add && add[k] && add[k][x] && add[k][x][i], low = k === 'dial' ? -Infinity : 0;
      if (v != null) r['g_' + k + '_' + x] = d == null ? v : Array.isArray(v) ? v.map((n, m) => Math.max(low, n + d[m])) : Math.max(low, v + d);
    })));
    if (!key) { own[level] = ''; set(null); return null; }
    return __natGrid.level(level).then((g) => { if (KEY() !== key) return; own[level] = key; set(__natGrid.change(g, c.today)); });
  }
  /* both tabs draw through this: first as they are, again once the settings are worked out */
  function hook() {
    const plain = window.__rkScenario;
    window.__rkScenario = (box, scen, show, level, list, again) => { const p = settle(level); if (p) p.then(() => { if (box.isConnected) again(); }).catch(() => {}); plain(box, scen, show, level, list, again); };
    if (window.__goals) __goals.on(redraw);
  }
  window.__scnEdit = () => { const b = document.getElementById('routeEditToggleBtn'); if (b) b.click(); };
  /* the ranking's table is there once the statistics are open; a table made again keeps no scenario */
  const wait = setInterval(() => { if (window.__rkDATA && document.getElementById('statsTab_ranking')) { clearInterval(wait); load().catch(() => {}); } }, 200);
})();
