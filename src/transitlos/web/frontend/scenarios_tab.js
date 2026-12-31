/* The Scenarios tab of the statistics: the areas of the ranking today and under the scenarios (window.__rkScenario, score_rank.js), at the level chosen in the Ranking.
 * window.__scenariosTab.add() puts it after Correlation; draw() draws it again while it is open. A city's page adds it itself, a country's when its scenarios are loaded (national_scenarios.js). */
(function () {
  'use strict';
  const st = { scen: 'all', show: 'los' };
  let panel = null;
  const opt = (v, t, s) => '<option value="' + v + '"' + (s ? ' selected' : '') + '>' + t + '</option>';
  const sel = (id, t, os, v) => '<label style="flex:1;min-width:110px;font:12px sans-serif">' + t + '<select id="' + id + '" style="width:100%">' + os.map((o) => opt(o[0], o[1], o[0] === v)).join('') + '</select></label>';
  function draw() {
    const now = window.__rkScope, lv = document.getElementById('rkLevel');
    if (!panel || !now || !lv) return;
    const levels = [...lv.options].filter((o) => (window.__rkDATA.levels[o.value] || []).some((r) => r.g_dial_dlos != null)).map((o) => [o.value, o.textContent]), money = now.rows.some((r) => r.money);
    if (st.show === 'money' && !money) st.show = 'los';
    panel.innerHTML = '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap">' + sel('nsLevel', 'Level', levels, now.level) + sel('nsScen', 'Scenario', [['all', 'All scenarios'], ['dial', 'Headway ×' + (window.__goals ? +__goals.headway().toFixed(3) : 0.5)], ['goal', 'Level of service goal'], ['share', 'Transit share goal']], st.scen) +
      sel('nsShow', 'Rank by', [['los', 'Level of service'], ['share', 'Predicted transit share']].concat(money ? [['money', 'Costs']] : []), st.show) + '</div><div id="nsBox"></div>';
    panel.querySelector('#nsLevel').addEventListener('change', (e) => { lv.value = e.target.value; lv.dispatchEvent(new Event('change')); draw(); });   // one level for the whole page
    [['#nsScen', 'scen'], ['#nsShow', 'show']].forEach(([q, k]) => panel.querySelector(q).addEventListener('change', (e) => { st[k] = e.target.value; draw(); }));
    window.__rkScenario(panel.querySelector('#nsBox'), st.scen, st.show, now.level, now.rows, draw);
  }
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
  const redraw = () => { if (window.__statsTab === 'scenarios') draw(); };
  ['scoremoney', 'scoringchange'].forEach((e) => window.addEventListener(e, redraw));
  window.__scenariosTab = { add: addTab, draw: redraw };
  if (window.NATION_CFG) return;
  const some = () => Object.values((window.__rkDATA || {}).levels || {}).some((L) => (L || []).some((r) => r.g_dial_dlos != null));
  let n = 0; const wait = setInterval(() => { if (window.__rkScenario && document.getElementById('statsTab_ranking') && some()) { clearInterval(wait); addTab(); if (window.__goals) window.__goals.on(redraw); } else if (++n > 1500) clearInterval(wait); }, 200);
})();
