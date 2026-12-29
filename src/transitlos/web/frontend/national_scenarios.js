/* The scenarios of a country's page: twice the frequency, the level of service goals and the transit share goals in every area of the ranking (country/scenarios.py: stats_chunks/scenarios.json).
 * The Ranking tab gets its Scenario list from them, and the Scenarios tab draws the same areas (score_rank.js, score_donut.js) at the level and in the area chosen in the Ranking. */
(function () {
  'use strict';
  const st = { scen: 'all', show: 'los' }, KS = ['dial', 'goal', 'share'];
  let panel = null, asked = null;
  const redraw = () => { if (window.__statsTab === 'scenarios') draw(); else if (window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); };
  const KEY = () => JSON.stringify([__goals.headway(), __goals.goals(), __goals.shares()]), own = {};   // the settings each level's rows are worked out for
  let base = null;
  /* the columns of the file, one per level and in the order of its rows, onto the rows */
  function put(d) {
    Object.entries(d.levels).forEach(([level, c]) => ((window.__rkDATA.levels || {})[level] || []).forEach((r, i) => {
      KS.forEach((k) => ['dlos', 'dsh', 'veh'].forEach((x) => { const v = c[k + '_' + x] && c[k + '_' + x][i]; if (v != null) r['g_' + k + '_' + x] = v; }));
      if (c.net && c.net[i]) { const [build, value, maint, run] = c.net[i], today = c.today[i]; r.money = { build, value, maint, run, today, modes: d.unit.map((m, k) => m.map((x) => x * today[k])) }; }   // scenario_money (costs/network.py)
    }));
  }
  function load() { return asked || (asked = fetch('stats_chunks/scenarios.json').then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((d) => { base = d.levels; put(d); hook(); addTab(); redraw(); })); }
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
  const opt = (v, t, s) => '<option value="' + v + '"' + (s ? ' selected' : '') + '>' + t + '</option>';
  const sel = (id, t, os, v) => '<label style="flex:1;min-width:110px;font:11px sans-serif">' + t + '<select id="' + id + '" style="width:100%">' + os.map((o) => opt(o[0], o[1], o[0] === v)).join('') + '</select></label>';
  function draw() {
    const now = window.__rkScope, lv = document.getElementById('rkLevel');
    if (!panel || !now || !lv) return;
    const levels = [...lv.options].filter((o) => (window.__rkDATA.levels[o.value] || []).some((r) => r.g_dial_dlos != null)).map((o) => [o.value, o.textContent]), money = now.rows.some((r) => r.money);
    if (st.show === 'money' && !money) st.show = 'los';
    panel.innerHTML = '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap">' + sel('nsLevel', 'Level', levels, now.level) + sel('nsScen', 'Scenario', [['all', 'All scenarios'], ['dial', 'Headway ×' + (window.__goals ? +__goals.headway().toFixed(3) : 0.5)], ['goal', 'Level of service goal'], ['share', 'Transit share goal']], st.scen) +
      sel('nsShow', 'Rank by', [['los', 'Level of service'], ['share', 'Transit share']].concat(money ? [['money', 'Costs']] : []), st.show) + '</div><div id="nsBox"></div>';
    panel.querySelector('#nsLevel').addEventListener('change', (e) => { lv.value = e.target.value; lv.dispatchEvent(new Event('change')); draw(); });   // one level for the whole page
    [['#nsScen', 'scen'], ['#nsShow', 'show']].forEach(([q, k]) => panel.querySelector(q).addEventListener('change', (e) => { st[k] = e.target.value; draw(); }));
    window.__rkScenario(panel.querySelector('#nsBox'), st.scen, st.show, now.level, now.rows, draw);
  }
  window.__scnEdit = () => { const b = document.getElementById('routeEditToggleBtn'); if (b) b.click(); };
  function addTab() {
    const rank = document.querySelector('#statsPanel .statsTabBtn[data-tab="ranking"]');
    if (!rank || panel) return;
    const b = document.createElement('button'); b.className = 'statsTabBtn'; b.setAttribute('data-tab', 'scenarios'); b.textContent = 'Scenarios'; (document.querySelector('#statsPanel .statsTabBtn[data-tab="correlation"]') || rank).after(b);
    panel = document.createElement('div'); panel.id = 'statsTab_scenarios'; panel.className = 'statsTabPanel'; panel.style.display = 'none'; document.getElementById('statsTab_ranking').after(panel);
    b.addEventListener('click', () => {
      window.__statsTab = 'scenarios';
      document.querySelectorAll('.statsTabBtn').forEach((x) => x.classList.toggle('active', x === b));
      document.querySelectorAll('.statsTabPanel').forEach((p) => { p.style.display = p === panel ? 'block' : 'none'; });
      draw();
    });
  }
  window.addEventListener('scoremoney', () => { if (window.__statsTab === 'scenarios') draw(); });
  /* the ranking's table is there once the statistics are open; a table made again keeps no scenario */
  const wait = setInterval(() => { if (window.__rkDATA && document.getElementById('statsTab_ranking')) { clearInterval(wait); load().catch(() => {}); } }, 200);
})();
