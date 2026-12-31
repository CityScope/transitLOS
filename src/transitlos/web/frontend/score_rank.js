/* The columns of the city maps' Ranking tab (the shared tab, ranking/): the offer of the network (veh-km per day, its value, its maintenance or its annual investment, in total or per 1,000 people or per km2)
 * and, when a scenario is chosen, the places as bars with what it adds (window.__rkScenario, drawn by score_donut.js). */
(function () {
  'use strict';
  const st = { off: 'vkm', per: 'pop' }, sn = { per: 'capita' };
  const OFF = { vkm: 'Offer (veh-km per day)', value: 'Network value', annual: 'Value per year', maint: 'Maintenance per year', run: 'Operation per year' };
  const KEY = { vkm: 'vkm', value: 'o_value', maint: 'o_maint', annual: 'o_annual', run: 'o_run' };
  const PER = { total: 'Total', pop: 'Per 1,000 people', capita: 'Per capita (1 person)', km2: 'Per km²', user: 'Per transit user' };
  const rows = (lvl) => ((window.__rkDATA && window.__rkDATA.levels && window.__rkDATA.levels[lvl]) || []);
  const compact = (v) => { const a = Math.abs(v); return a >= 1e9 ? (v / 1e9).toFixed(2) + 'G' : a >= 1e6 ? (v / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M' : a >= 1e4 ? (v / 1e3).toFixed(0) + 'k' : a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2); };
  const cell = (w, t, tip, col) => '<span style="flex:none;width:' + w + 'px;text-align:right;' + (col ? 'color:' + col + ';' : '') + '"' + (tip ? ' title="' + tip + '"' : '') + '>' + t + '</span>';
  /* money: the network value, maintenance and annual investment are million USD at PPP, the goals' investment million market USD; the row's factors (mf) turn them into the money chosen in the page */
  const MM = () => (window.__money ? __money.mode : 'price');
  const mtext = (vM, r, isReal) => {
    if (vM == null) return '–';
    const f = r.mf || {}, pl = f.real != null ? f.real / 1e6 : 1, m = MM(), ppp = isReal ? vM / pl : vM;   // million USD at PPP
    const x = m === 'income' ? (f.income == null ? null : ppp * f.income) : m === 'real' ? ppp * pl * 1e6 : ppp * 1e6;
    return x == null ? '–' : (m === 'income' ? compact(x) : window.__money ? __money.amount(x, 'USD') : '$' + compact(x));
  };
  function offerVal(r) {
    const v = r[KEY[st.off]]; if (v == null) return null;
    const d = perDiv(r);
    if (!(d > 0)) return null;
    return st.off === 'vkm' ? v / d : 1e6 * v / d;
  }
  const perDiv = (r) => (st.per === 'pop' ? (r.w_population || 0) / 1000 : st.per === 'capita' ? (r.w_population || 0) : st.per === 'km2' ? r.km2 : st.per === 'user' ? (r.w_population || 0) * (r.transit_share != null ? r.transit_share : r.pred_share || 0) : 1);   // transit users: the residents times the published transit share, or the predicted one
  const offerText = (r) => { const v = offerVal(r); if (v == null) return '–'; if (st.off === 'vkm') return compact(v); const d = perDiv(r), raw = r[KEY[st.off]]; return mtext(raw / d, r, false); };
  function offerHead() { return (st.off === 'vkm' ? 'Veh-km' : { value: 'Network', maint: 'Maint./yr', annual: 'Value/yr', run: 'Oper./yr' }[st.off]) + (st.per === 'pop' ? ' /1k' : st.per === 'capita' ? ' /person' : st.per === 'km2' ? ' /km²' : st.per === 'user' ? ' /user' : ''); }
  window.addEventListener('scoremoney', () => { if (window.__renderActiveTab) window.__renderActiveTab(); });
  if (!window.NATION_CFG) {   // a page of a country keeps the columns and controls of the shared tab
  window.__rkControlsHTML = function (level) {
    const lb = 'style="flex:1;font:12px sans-serif;min-width:80px"', opt = (v, t, s) => '<option value="' + v + '"' + (s ? ' selected' : '') + '>' + t + '</option>';
    return '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap;align-items:flex-end">' +
      '<label ' + lb + '>Offer<select id="rkOffer" style="width:100%">' + Object.keys(OFF).map((k) => opt(k, OFF[k], st.off === k)).join('') + '</select></label>' +
      '<label ' + lb + '>Offer per<select id="rkOfferPer" style="width:100%">' + Object.keys(PER).map((k) => opt(k, PER[k], st.per === k)).join('') + '</select></label>' +
      (st.off !== 'vkm' ? '<label ' + lb + '>Money<select id="rkMoneyScore" style="width:100%">' + opt('real', 'Real', MM() === 'real') + opt('price', 'Price adjusted', MM() === 'price') + opt('income', 'Income adjusted', MM() === 'income') + '</select></label>' : '') + '</div>';
  };
  window.__rkControlsBind = function (el) {
    const again = () => { if (window.__renderActiveTab) window.__renderActiveTab(); };
    const on = (id, f) => { const e = el.querySelector(id); if (e) e.addEventListener('change', () => { f(e.value); again(); }); };
    const mo = el.querySelector('#rkMoneyScore'); if (mo) mo.addEventListener('change', () => { if (window.__money) __money.set(mo.value); });   // the page re-renders on the scoremoney event
    on('#rkOffer', (v) => { if (!st.own) st.per = v === 'vkm' ? 'pop' : 'capita'; st.off = v; }); on('#rkOfferPer', (v) => { st.per = v; st.own = true; });   // money per person, vehicle-km per 1,000 people, until another is chosen
  };
  window.__rkHead = function (level) {
    const byTransit = window.__rkLast && window.__rkLast.rankBy === 'transit';   // the same columns as the rows (see tsCol in the shared tab)
    return '<div style="display:flex;gap:6px;align-items:baseline;font:11.5px sans-serif;color:#777;padding:0 6px 2px;white-space:nowrap"><span style="flex:1 1 auto"></span>' + cell(40, 'Level', 'Level of service') + (byTransit ? '' : cell(56, (window.__modeSplit ? __modeSplit.icon : 'Share'), 'Transit share (published)')) + (rows(level).some((r) => r.pred_share != null) ? cell(56, 'Predicted', 'Transit share predicted by the level of service') : '') +
      cell(62, offerHead(), OFF[st.off] + ' · ' + PER[st.per]) + cell(30, 'Rank', 'Rank without filters') + '</div>';
  };
  window.__rkRowCols = function (r) {
    return cell(62, offerText(r), '', '#555');
  };
  }
  /* The scenario view of the tab: `box` the element, `scen` a scenario or all, `show` what is ranked by (los | share | money), `level` and its rows. The rows of the UN metro areas come from the page (window.__scnContext: both
   * scorings, scenarios with other settings), the other levels from the ranking table. */
  let cfgBox = null;
  window.__scnSettings = () => { sn.cfg = true; };   // open them with the next drawing
  window.__rkScenario = function (box, scen, show, level, list, again) {
    const C = window.__scnContext && window.__scnContext(), metro = level === 'metro' && window.__scoreRows, names = {};
    const DM = (window.__rkDATA && __rkDATA.money) || null, all = DM ? { real: 1e6 * DM.real, income: DM.income } : {};   // the factors of the money of a country's page, the same for every row
    const table = metro ? window.__scoreRows : list.map((r) => {
      const f = r.mf || all, base = { los: r.mean_population, share: r.pred_share != null ? r.pred_share : r.transit_share, people: r.w_population }, e = { base }; names[r.id] = r.name;
      ['dial', 'goal', 'share'].forEach((k) => { if (r['g_' + k + '_dlos'] != null) e[k] = { los: base.los + r['g_' + k + '_dlos'], share: base.share == null || r['g_' + k + '_dsh'] == null ? null : base.share + r['g_' + k + '_dsh'] / 100, veh: r['g_' + k + '_veh'] }; });
      return { city: r.id, people_all: r.w_population, km2: r.km2, value_musd: r.o_value, money: r.money, price_level: f.real != null ? f.real / 1e6 : null, mean_income: f.income ? 1e6 / f.income : null, scen: { Fit: e } };
    });
    const sc = metro && C ? C.sc : 'Fit', hw = window.__goals && window.__goals.headway ? +window.__goals.headway().toFixed(3) : 0.5;
    sn.scen = scen; sn.show = show;
    const g = scen === 'all' ? 'dial' : scen; if (window.__scoreRankGoal !== g) { window.__scoreRankGoal = g; window.dispatchEvent(new Event('scorerankgoal')); }   // live.js works out the share change of the headway scenario only when it is on show
    const draw = () => {
      box.innerHTML = window.__scoreCities.html(table, (c) => names[c] || (window.__scoreNm ? __scoreNm(c) : c), sn, { sc, head: { dial: 'Headway ×' + hw, goal: 'Level goal', share: 'Share goal' }, me: window.__scoreMe, override: metro && C ? C.override : null, cfg: window.__scoreScnCfg ? 'Configure' : window.__scnEdit ? 'Custom scenario' : '' });
      window.__scoreCities.bind(box, sn, draw);
      if (sn.cfg && !window.__scoreScnCfg) { sn.cfg = false; window.__scnEdit(); return; }   // no settings here: the map editor (a country) or the page of the city (all cities)
      const at = box.querySelector('[data-cfgbox]'); if (!sn.cfg || !window.__scoreScnCfg) return;
      if (!cfgBox) { cfgBox = document.createElement('div'); cfgBox.id = 'scoreScnCfg'; }
      const fresh = !cfgBox.firstChild; at.appendChild(cfgBox); if (fresh) window.__scoreScnCfg.draw();
    };
    draw();
    if (level === 'metro' && !window.__scoreRows && window.__scoreNeedRows) window.__scoreNeedRows().then((g) => { if (g && box.isConnected) again(); });
  };
})();
