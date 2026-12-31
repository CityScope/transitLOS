//__FM__rank_list#0
(function() {
  var CFG = __RCFG__, DATA = null, level = 'state', method = 'mean', weight = 'population', minPop = 0, maxPop = null;
  // "Rank by": 'score' (the transit score, weight + mean / median), 'transit' (published transit share) or 'col:<i>' (any share / count column
  // of ranking_cols/columns.json; counts summed over the area, the rest population-weighted means of its cells), fetched per level on demand
  window.addEventListener('scoremoney', function() { if (window.__money && __money.mode !== money) { money = __money.mode; try { render(); } catch (e) {} } });
  window.addEventListener('currencychange', function() { try { render(); } catch (e) {} });
  var lvSeen = null, scen = '', rankBy = 'score', per = 'capita', perOwn = false, invFor = 'goal', money = 'real', sortUp = false, COLS = null, colCache = {};
//__FM__ranking#0
  var SN = {}, TOP = null, topTried = false;
  function statsOpen() { var p = document.getElementById('statsPanel'); return !!p && p.style.display !== 'none'; }
  var rkPre = null;   // the table is large: requested when the tab opens
  function prefetch() { if (!rkPre) rkPre = fetch(CFG.dir + '/ranking.json').then(function(r) { return r.json(); }); return rkPre; }
  loadCols();   // the small columns list, so the tab is complete when the panel opens
  function loadTop() {
    if (topTried || CFG.places) return; topTried = true;   // (a list of places has no top-bar tables: no index / top files to ask for)
    fetch(CFG.dir + '/index.json').then(function(r) { return r.json(); }).then(function(ix) { (ix.states || []).forEach(function(x) { SN[x.key] = x.name; }); }).catch(function() {});
    fetch(CFG.dir + '/ranking_top.json').then(function(r) { return r.ok ? r.json() : null; }).then(function(d) { if (d) { TOP = d; window.__rkTOP = d; } }).catch(function() {});
  }
  loadTop();
  function load(cb) {
    if (DATA) return cb();
    var ixp = CFG.places ? Promise.resolve() : fetch(CFG.dir + '/index.json').then(function(r) { return r.json(); }).then(function(ix) { (ix.states || []).forEach(function(x) { SN[x.key] = x.name; }); }).catch(function() {});
    ixp.then(function() { return prefetch(); }).then(function(d) { DATA = d; window.__rkDATA = d; if (!(d.levels[level] || []).length) level = CFG.level0 || Object.keys(d.levels).filter(function(k) { return d.levels[k].length; })[0] || level; if (!window.__rkWeightSet) { window.__rkWeightSet = 1; if (d.weights.indexOf('population+workplaces') >= 0) weight = 'population+workplaces'; } cb(); })
      .catch(function() { document.getElementById('statsTab_ranking').innerHTML = '<div style="color:#a33;font:12px sans-serif;"></div>'; });
  }
  function scopeSel() {   // {state, county, place} of the primary scope bar
    var lv = window.__scopeLevel ? window.__scopeLevel() : 'nation';
    var lab = window.__scopeLabel ? window.__scopeLabel('metro') : '';
    return {lv: lv, label: lab};
  }
  // Top-centre score of a nation-wide map: the editor's baseline needs the whole map's cells in the page, which these maps do not
  // carry, so the bar shows the population-weighted mean score of the scope picked in the scope bar (from the ranking table).
  // The score follows the zoom and ALWAYS the centre of the map (not the majority of the view): nation, then the state / autonomous
  // community under the centre, then its county / province, never finer. Rows come from the ranking table (population-weighted means).
  var TOP_ZOOMS = {nationMax: 6.5, state: CFG.min_zoom || 5, county: 8};
  // The features under the map centre, from the visible fill layers whose source covers it only (a nationwide page has thousands of chunk
  // layers: querying all of them took ~2 s and ran on a timer), cached per view and never recomputed while the map moves.
//__FM__ranking#1
  function natMean(L) {
    var num = 0, den = 0;
    (L.state || []).forEach(function(q) { if (q.mean_population != null && q.w_population > 0) { num += q.mean_population * q.w_population; den += q.w_population; } });
    return den > 0 ? num / den : null;
  }
  function natNet(L) {   // the network of the whole country: the sum of its first level units
    var t = {cap: 0, people: 0};
    (L.state || []).forEach(function(q) { t.cap += q.cap || 0; t.people += q.w_population || 0; });
    return t;
  }
  function rowNet(r) { return r ? {cap: r.cap || 0, people: r.w_population || 0} : null; }
  window.__scopeScore = function() {   // it also leaves the network of the same area in __scopeNet: {cap (million USD at PPP), people}
    var src = DATA || TOP;
    window.__scopeNet = null;
    if (!src) return null;
    var L = src.levels, m = window.__rkMap;
    if (window.__scopeFollows || (window.__scopePicked && window.__scopePicked())) {   // the area on show, or one chosen in the statistics: its own score, wherever the map is
      var lv = window.__scopeLevel(), mt = lv === 'metro' && window.__scopeMetro ? window.__scopeMetro() : null, id = lv === 'county' ? window.__scopeCountyId() : lv === 'place' ? window.__scopePlaceId() : mt ? String(mt.key).replace(/^metro_/, '') : null, key = window.__scopeStateKey();
      var own = lv === 'nation' ? null : (L[lv] || []).filter(function(r) { return lv === 'state' ? r.state === key : String(r.id) === String(id); })[0], baked = !window.__scoreApi || !window.__scoreApi.presetName || window.__scoreApi.presetName() === 'Fit';
      window.__scopeScoreName = own ? own.name : '';
      window.__scopeNet = lv === 'nation' ? natNet(L) : rowNet(own);
      var sv = lv === 'nation' ? natMean(L) : own && baked && own.mean_population != null ? own.mean_population : window.__areaScore ? window.__areaScore() : null;   // another scoring or edited lines: from the area's statistics
      if (sv != null) return sv;
    }
    window.__scopeScoreName = CFG.nation || ''; window.__scopeNet = natNet(L);
    // 2026-11-13 fix: the score follows the scope bar -- at the nation level it is the national value, never the state / community that
    // happens to sit under the map centre at the default view (the default zoom is already past the state threshold)
    if (!m || !m.getZoom || !window.__stateAt) return natMean(L);
    if (m.getZoom() < TOP_ZOOMS.nationMax) return natMean(L);   // low zoom (the whole country in view): the national score
    var z = m.getZoom(), c = m.getCenter();
    if (z < TOP_ZOOMS.state) return natMean(L);
    var st = window.__stateAt(c.lng, c.lat);
    if (!st) return natMean(L);
    var row = null;
    (L.state || []).forEach(function(r) { if (r.state === st) row = r; });
    if (z >= TOP_ZOOMS.county) {
      var ids = centreIds(m), cty = rowByIds(L.county, ids, st);
      if (cty) row = cty;
    }
    if (row && row.mean_population != null) { window.__scopeNet = rowNet(row); window.__scopeScoreName = row.name + (row.state && SN[row.state] && row.name !== SN[row.state] ? ', ' + SN[row.state] : ''); return row.mean_population; }
    return natMean(L);
  };
//__FM__ranking#2
  function netText() {   // the value of the network of the area on show and per 1,000 residents, in the money chosen in the ranking
    var n = window.__scopeNet, mf = (DATA && DATA.money) || (TOP && TOP.money);
    if (!n || !(n.cap > 0) || !mf) return '';
    var k = money === 'income' ? mf.income : 1e6 * mf[money], f = function(v) { return '<b>' + (money === 'income' ? fmtBig(v) : window.__money ? __money.amount(v, 'USD') : '$' + fmtBig(v)) + '</b>'; };
    return ' &nbsp;|&nbsp; network ' + f(n.cap * k) + (n.people > 0 ? ' &middot; ' + f(n.cap * k / n.people) + ' per person' : '');
  }
  window.__scopeNetText = netText;
  function fillTopBar() {   // the editor's own top-bar refresh needs the scenario selector, which these maps do not have: write the score here
    var out = document.getElementById('topBarResults'), sel = document.getElementById('topBarScenarioSelect');
    if (!out || (sel && sel.value !== '')) return;
    var v = window.__scopeScore ? window.__scopeScore() : null;
    if (v != null) { var h = '<b>' + v.toFixed(1) + '</b>' + netText(); if (out.innerHTML !== h) out.innerHTML = h;
      out.title = 'Transit score of ' + (window.__scopeScoreName || (document.getElementById('topBarAreaSelect') || { selectedOptions: [] }).selectedOptions[0]?.textContent || document.title) + ' (population-weighted mean of its cells)'; }
  }
  setInterval(fillTopBar, 700);
  setInterval(function() {   // the stats panel opens on this tab: the table is drawn as soon as the panel is shown (it was skipped while the panel was closed)
    rehook();
    var el = document.getElementById('statsTab_ranking');
    if (el && el.innerHTML === '' && window.__statsTab === 'ranking' && statsOpen()) render();
  }, 250);
  var lastScopeSig = null;
  setInterval(function() {   // the list follows the scope bar (nation <-> state <-> county / municipality) as the map is zoomed or the user picks one
    if (!DATA) return;
    var sig = '';
    try { sig = scopeSel().lv + '|' + (window.__scopeStateKey && window.__scopeStateKey()) + '|' + (window.__scopeCountyId && window.__scopeCountyId()) + '|' + (window.__scopePlaceId && window.__scopePlaceId()); } catch (e) {}
    if (sig === lastScopeSig) return;
    var first = lastScopeSig === null; lastScopeSig = sig;
    if (!first) render();
  }, 700);
  function scnOn() { return !window.__rkHead && !!(window.__scenarioShown && window.__scenarioShown()); }   // a scenario or an edited network is on the map: the predicted share of the base, that of the scenario and the change, instead of the observed one
  window.__rkColumnName = function(i) { return COLS && COLS.columns[i]; };
  var shareName = function(k, t) { return window.__shareName ? window.__shareName(k) : t; };
  function headOf(byTransit, hasPred) {   // the headings of the rows below: the ranked value, the published and the predicted transit share, the rank
    var c = function(w, t, tip) { return '<span style="flex:none;width:' + w + 'px;text-align:right;" title="' + tip + '">' + t + '</span>'; };
    return '<div class="rkHeadRow" style="display:flex;gap:6px;align-items:baseline;font:12px sans-serif;color:#777;padding:0 6px 2px;white-space:nowrap;"><span style="flex:1 1 auto;"></span>' + c(44, byTransit ? 'Observed' : rankBy === 'score' ? 'Level' : rankBy === 'pred' ? 'Predicted' : '', '') +
      (scnOn() && hasPred ? c(56, 'Base', 'Transit share predicted by the level of service') + c(82, 'Scenario', 'Transit share (predicted)') : (byTransit ? '' : c(56, 'Observed', 'Transit share (published)')) + (hasPred && rankBy !== 'pred' ? c(56, 'Predicted', 'Transit share predicted by the level of service') : '')) + c(34, 'Rank', 'Rank without filters') + '</div>';
  }
  function render() {
    var el = document.getElementById('statsTab_ranking'); if (!el) return;
    if (!statsOpen()) return;   // the ranking table loads when the stats panel is opened (the panel's button re-renders the active tab)
    load(function() {
      loadCols();
      if (CFG.places && window.__currentArea && (DATA.levels[window.__currentArea] || []).length) level = window.__currentArea;   // a list of places: the page's area (UN metro, core, region, municipality)
      if (CFG.places) { window.__rkWeight = weight; }
      var L = CFG.labels, s = scopeSel(), h = '';
      // Zoomed into a state / autonomous community the ranking lists its counties / provinces / municipalities (the "state" level only has
      // meaning for the whole nation): a stale 'state' choice moves to the county level, which then only lists the active state.
      var inState = s.lv !== 'nation' && s.lv !== 'none';
      if (!CFG.places && s.lv !== 'none' && s.lv !== lvSeen) {   // another kind of area: metropolitan areas for the country, municipalities for a state, province or municipality, never finer by itself; the user's own choice holds until then
        lvSeen = s.lv; var next = ({nation: ['metro', 'cbsa', 'state'], state: ['place', 'county'], county: ['place', 'tract', 'district', 'section'], metro: ['place', 'county', 'tract'], place: ['place']})[s.lv] || [];
        level = next.filter(function(k) { return (DATA.levels[k] || []).length; })[0] || level;
      }
      if (inState && level === 'state') level = (DATA.levels.county || []).length ? 'county' : 'place';
      if (method === 'transit') { method = 'mean'; rankBy = 'transit'; }
      try { mergeExtra(level); } catch (e) {}   // columns a page adds ( maps: one set per scenario)
      (DATA.levels[level] || []).forEach(function(r) { if (r.__pred0 === undefined) r.__pred0 = r.pred_share; r.pred_share = r.__pred0; });   // the published value; a page's own scoring changes it below
      var hasPred = (DATA.levels[level] || []).some(function(q) { return q.pred_share != null; });   // the share the level of service predicts: real shares are not published everywhere, a prediction is
      if (rankBy === 'pred' && !hasPred) rankBy = 'score';
      var hasTransit = true;   // the transit share of the modal split is always a ranking choice; places without a published share are simply not ranked
      var hasOffer = (DATA.levels[level] || []).some(function(r) { return r.vkm > 0; });   // vehicle-km exist for the states, counties and places
      if (rankBy === 'offer' && !hasOffer) rankBy = 'score';
      var hasInv = (!!DATA.money || (DATA.levels[level] || []).some(function(r) { return r.mf; })) && (DATA.levels[level] || []).some(function(r) { return r.cap > 0 && r.W; });   // the networks' costs exist for this level
      var hasScnCost = !!(scen && window.__rkScenario) && (DATA.levels[level] || []).some(function(r) { return r.money; });   // the costs of the scenario view
      hasInv = hasInv || hasScnCost;
      if (rankBy === 'invest' && !hasInv) rankBy = 'score';
      var colAvail = (COLS && COLS.levels && COLS.levels[level]) || []; colAvail = colAvail.filter(function(i) { return !/_resolution$/.test(COLS.columns[i]); });
      if (rankBy === 'transit' && !hasTransit) rankBy = 'score';
      if (rankBy.indexOf('col:') === 0 && colAvail.indexOf(+rankBy.slice(4)) < 0) rankBy = 'score';
      var colI = rankBy.indexOf('col:') === 0 ? +rankBy.slice(4) : -1, colName = colI >= 0 ? COLS.columns[colI] : null;
      var colLabels = (COLS && window.__fieldLabelsFor) ? window.__fieldLabelsFor(colAvail.map(function(i) { return COLS.columns[i]; })) : {};
      var colLabel = function(i) { var c = COLS.columns[i]; return (COLS.labels && COLS.labels[i]) || colLabels[c] || (c.charAt(0).toUpperCase() + c.slice(1)).replace(/_/g, ' '); };
      var walkI = colAvail.filter(function(i) { return COLS.columns[i] === 'walk_share'; })[0]; if (walkI === undefined) walkI = -1;
      var byOpts = '<option value="score"' + (rankBy === 'score' ? ' selected' : '') + '>Level of service</option>' +
        (hasTransit ? '<option value="transit"' + (rankBy === 'transit' ? ' selected' : '') + '>' + esc(shareName('transit_share', 'Observed transit share')) + '</option>' : '') +
        (hasPred ? '<option value="pred"' + (rankBy === 'pred' ? ' selected' : '') + '>' + esc(shareName('pred_share', 'Predicted transit share')) + '</option>' : '') +
        (walkI >= 0 ? '<option value="col:' + walkI + '" data-col="walk_share"' + (rankBy === 'col:' + walkI ? ' selected' : '') + '>' + esc(colLabel(walkI)) + '</option>' : '') +
        (hasOffer ? '<option value="offer"' + (rankBy === 'offer' ? ' selected' : '') + '>Offer (veh-km per day)</option>' : '') +
        (hasInv ? '<option value="invest"' + (rankBy === 'invest' ? ' selected' : '') + '>' + (hasScnCost ? 'Costs' : 'Investment needed') + '</option>' : '') +
        ((colAvail = colAvail.filter(function(i) { return !(hasPred && COLS.columns[i] === 'predicted_transit_share') && i !== walkI; })).length ? '<optgroup label="Census and other columns">' + colAvail.slice().sort(function(a, b) { return colLabel(a).localeCompare(colLabel(b)); }).map(function(i) {
          return '<option value="col:' + i + '" data-col="' + esc(COLS.columns[i]) + '"' + (rankBy === 'col:' + i ? ' selected' : '') + '>' + esc(colLabel(i)) + '</option>'; }).join('') + '</optgroup>' : '');
      var hwv = window.__goals ? window.__goals.headway() : NaN, hasShare = (DATA.levels[level] || []).some(function(r) { return r.sts; });   // the headway factor the scenarios are set to; places with a fitted share link
      var hasUser = (DATA.levels[level] || []).some(function(r) { return r.custom; });   // a place has `custom` only when the user's own scenario (lines drawn or deleted) was saved with edits
      if (invFor === 'share' && !hasShare) invFor = 'goal';
      if (invFor === 'user' && !hasUser) invFor = 'goal';
      var invOpts = '<option value="goal"' + (invFor === 'goal' ? ' selected' : '') + '>Level of service goal</option>' +
        (hasShare ? '<option value="share"' + (invFor === 'share' ? ' selected' : '') + '>Public transport share goal</option>' : '') +
        '<option value="headway"' + (invFor === 'headway' ? ' selected' : '') + '>Headway \u00d7' + (hwv > 0 ? +hwv.toFixed(2) : 'h') + '</option>' +
        (hasUser ? '<option value="user"' + (invFor === 'user' ? ' selected' : '') + '>User scenario</option>' : '');
      var lvlOpts = ['metro', 'core', 'state', 'cbsa', 'official', 'municipality', 'congressional', 'legislative', 'county', 'place', 'school', 'voting', 'district', 'tract', 'section'].filter(function(k) { return L[k] && (DATA.levels[k] || []).length && !(inState && k === 'state'); }).map(function(k) { return '<option value="' + k + '"' + (k === level ? ' selected' : '') + '>' + L[k] + '</option>'; }).join('');
      var wOpts = DATA.weights.map(function(c) { return '<option value="' + c + '"' + (c === weight ? ' selected' : '') + '>' + (c === 'population' ? 'Population' : c === 'population+workplaces' ? 'Population + workplaces' : c === 'unweighted' ? 'Unweighted (every cell equal)' : esc(c)) + '</option>'; }).join('');
      h += '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap;align-items:flex-end;">' +
        '<label style="flex:2;font:12px sans-serif;">Level<select id="rkLevel" style="width:100%;">' + lvlOpts + '</select></label>' +
        '<label style="flex:2;font:12px sans-serif;">Rank by<select id="rkBy" style="width:100%;">' + byOpts + '</select></label>' +
        '<button type="button" id="rkDir" data-up="' + (sortUp ? 1 : 0) + '" title="' + (sortUp ? 'Lowest first' : 'Highest first') + '" aria-label="' + (sortUp ? 'Lowest first' : 'Highest first') + '" style="flex:none;width:34px;align-self:flex-end;height:32px;padding:0;font:15px sans-serif;line-height:1;border:1px solid rgba(110,125,145,.45);background:transparent;color:inherit;border-radius:6px;cursor:pointer;">' + (sortUp ? '\u2191' : '\u2193') + '</button></div>' +
        '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap;align-items:flex-end;"><label style="flex:1.5;font:12px sans-serif;">Weight column<select id="rkWeight" style="width:100%;">' + wOpts + '</select></label>' +
        '<label style="flex:1;font:12px sans-serif;">Aggregate<select id="rkMethod" style="width:100%;"><option value="mean"' + (method === 'mean' ? ' selected' : '') + '>Mean</option><option value="median"' + (method === 'median' ? ' selected' : '') + '>Median</option></select></label>' +
        '<label style="flex:1.3;font:12px sans-serif;">Per<select id="rkPer" style="width:100%;"><option value="total"' + (per === 'total' ? ' selected' : '') + '>Total</option><option value="pop"' + (per === 'pop' ? ' selected' : '') + '>1k population</option><option value="capita"' + (per === 'capita' ? ' selected' : '') + '>Per capita (1 person)</option>' +
        '<option value="workplaces"' + (per === 'workplaces' ? ' selected' : '') + '>1k workplaces</option><option value="popworkplaces"' + (per === 'popworkplaces' ? ' selected' : '') + '>1k residents + workplaces</option>' + ((hasTransit || hasPred) ? '<option value="user"' + (per === 'user' ? ' selected' : '') + '>Per transit user</option>' : '') + '</select></label></div>' +
        ((rankBy === 'invest' || colName === 'network_value_musd') && !(scen && window.__rkScenario) ? '<div style="display:flex;gap:6px;margin-bottom:6px;">' + (rankBy === 'invest' ? '<label style="flex:2;font:12px sans-serif;">Investment for<select id="rkInvFor" style="width:100%;">' + invOpts + '</select></label>' : '') +
          '<label style="flex:1.3;font:12px sans-serif;">Money<select id="rkMoney" style="width:100%;"><option value="real"' + (money === 'real' ? ' selected' : '') + '>Real</option><option value="price"' + (money === 'price' ? ' selected' : '') + '>Price adjusted</option>' + ((DATA.money && DATA.money.income) || (DATA.levels[level] || []).some(function(r) { return r.mf; }) ? '<option value="income"' + (money === 'income' ? ' selected' : '') + '>Income adjusted</option>' : '') + '</select></label></div>' : '') +
        (CFG.places ? '' : '<div id="rkPopRange" style="margin-bottom:6px;"></div>');
      var SCN = [['dial', 'Headway \u00d7' + (window.__goals && window.__goals.headway ? +window.__goals.headway().toFixed(3) : 0.5)], ['goal', 'Level of service goal'], ['share', 'Transit share goal']].filter(function(g) { return (DATA.levels[level] || []).some(function(r) { return r['g_' + g[0] + '_dlos'] != null; }); });   // the scenarios every row carries the change of (g_<scenario>_dlos / _dsh)
      if (window.__rkScenario && SCN.length > 1) SCN.push(['all', 'All scenarios']);
      if (!SCN.some(function(g) { return g[0] === scen; })) scen = '';
      if (SCN.length) h += '<label style="display:block;font:12px sans-serif;margin-bottom:6px;">Scenario<select id="rkScen" style="width:100%;"><option value=""' + (scen ? '' : ' selected') + '>Base</option>' + SCN.map(function(g) { return '<option value="' + g[0] + '"' + (scen === g[0] ? ' selected' : '') + '>' + g[1] + '</option>'; }).join('') + '</select></label>';
      try { if (window.__rkControlsHTML) h += window.__rkControlsHTML(level) || ''; } catch (e) {}   // controls a page adds under the selectors ( maps: which scenarios to compare)
      var rows = (DATA.levels[level] || []).slice();
      var colArr = colI >= 0 ? colValues(level, colI) : null;
      if (colI >= 0) rows.forEach(function(r, i) { r.__colv = colArr ? colArr[i] : null; });
      if (window.__rkColumnOver) {   // a page whose scoring is not the baked one puts the values of its own
        if (colI >= 0) window.__rkColumnOver(level, colName, rows, '__colv');
        if (hasPred) window.__rkColumnOver(level, 'predicted_transit_share', rows, 'pred_share');
      }
      var isV = colName === 'network_value_musd';   // the value of the network: in the chosen money and per the chosen denominator
      if (isV) {
        var mfV = DATA.money ? (money === 'income' ? DATA.money.income : 1e6 * DATA.money[money]) : null;
        rows.forEach(function(r) {
          var jv = r.w_workplaces || r.w_lodes_wac_workplaces || 0, dv = per === 'capita' ? r.w_population * 1000 : per === 'user' ? 1000 * (r.w_population || 0) * (r.transit_share != null ? r.transit_share : r.pred_share || 0) : per === 'pop' ? r.w_population : per === 'workplaces' ? jv : per === 'popworkplaces' ? (r.w_population || 0) + jv : 1, mv = r.mf ? r.mf[money] : mfV;
          r.__colv = (r.cap > 0 && dv > 0 && mv != null) ? r.cap * mv / (per === 'total' ? 1 : dv / 1000) : null;
        });
      }
      var inScope = rows;
      var selState = null;
      try { selState = (window.__scopeStateKey && window.__scopeStateKey()) || null; } catch (e) {}
      if (s.lv !== 'nation' && s.lv !== 'none' && selState) inScope = rows.filter(function(r) { return (r.states || [r.state]).indexOf(selState) >= 0; });
      var mt = s.lv === 'metro' && window.__scopeMetro ? window.__scopeMetro() : null;
      if (mt) {   // a metropolitan area: its municipalities / counties and everything inside them
        var mem = mt.members || [];
        inScope = rows.filter(function(r) {
          var id = r.id != null ? String(r.id) : '';
          return id && (mem.indexOf(id) >= 0 || (r.muni && mem.indexOf(String(r.muni)) >= 0) || (r.prov && mem.indexOf(String(r.prov)) >= 0) || ('metro_' + id) === mt.key);
        });
      }
      var cid = window.__scopeCountyId && window.__scopeCountyId(), pid = window.__scopePlaceId && window.__scopePlaceId();
      if (s.lv === 'county' && cid) inScope = inScope.filter(function(r) { return r.id === cid || (r.provs ? r.provs.indexOf(cid) >= 0 : r.prov ? r.prov === cid : (r.id || '').indexOf(cid) === 0); });
      if (s.lv === 'place' && pid) inScope = inScope.filter(function(r) { return r.munis ? r.munis.indexOf(pid) >= 0 : r.muni ? r.muni === pid : r.id === pid; });
      window.__rkScope = {level: level, rows: inScope};   // the areas on show, for the Scenarios tab
      var isP = rankBy === 'pred', isT = rankBy === 'transit', isC = colI >= 0, isO = rankBy === 'offer', isI = rankBy === 'invest';
      if (isI) {   // the money needed (+) or no longer needed (-): the capital of the network per person-point of score times the points the goals lack, or the vehicles of a headway change
        var gl0 = window.__goals ? window.__goals.goals() : null, hw = window.__goals ? window.__goals.headway() : NaN, shr = window.__goals && invFor === 'share' ? window.__goals.shares() : null;
        var mf = DATA.money ? (money === 'income' ? DATA.money.income : 1e6 * DATA.money[money]) : null, jw2 = function(r) { return r.w_workplaces || r.w_lodes_wac_workplaces || 0; };
        rows.forEach(function(r) {
          var v = null;
          var gl = gl0;
          if (invFor === 'share') gl = r.sts && shr ? shr.map(function(p) { var x = r.sts[Math.round(p)]; return x == null ? 100 : 100 * x; }) : null;   // the score each class needs for its share, through the place's own link
          var cvu = invFor === 'user' && r.custom ? r.custom[money] : null;   // the user's scenario: its cost in the chosen money, already in that money
          if (invFor === 'user') { v = null; }
          else if (r.cap > 0 && r.W && !r.missing) {   // services missing from the feeds: what the place has is not known
            if (invFor === 'headway') v = hw > 0 ? (1 / hw - 1) * (r.veh || 0) : null;
            else if (gl) {
              var have = 0, lack = 0;
              for (var c = 0; c < 5; c++) for (var b = 0; b < 20; b++) {
                var W = r.W[c * 20 + b], S = r.S[c * 20 + b], hi = 5 * (b + 1), g = gl[c]; have += S;
                if (W > 0 && g > 5 * b) lack += hi <= g ? g * W - S : (g - 5 * b) / 5 * (g * W - S);   // a band wholly below the goal: exact; the band the goal falls in: in proportion
              }
              v = have > 0 && lack <= 10 * have ? r.cap * lack / have : null;   // more than ten times the network of today: too little of it to tell what a point of score costs
            }
          }
          var d = per === 'capita' ? r.w_population * 1000 : per === 'user' ? 1000 * (r.w_population || 0) * (r.transit_share != null ? r.transit_share : r.pred_share || 0) : per === 'pop' ? r.w_population : per === 'workplaces' ? jw2(r) : per === 'popworkplaces' ? (r.w_population || 0) + jw2(r) : 1;
          var mfr = r.mf ? r.mf[money] : mf;   // places of several countries: each row carries its own factors from million USD at PPP to the chosen money
          r.__inv = invFor === 'user' ? ((cvu != null && d > 0) ? cvu / (per === 'total' ? 1 : d / 1000) : null) : ((v != null && mfr != null && d > 0) ? v * mfr / (per === 'total' ? 1 : d / 1000) : null);
        });
      }
      if (isO) {   // the offer: vehicle-km of a day, over the unit's residents, workplaces or both (the weights of the row)
        var jw = function(r) { return r.w_workplaces || r.w_lodes_wac_workplaces || 0; };
        rows.forEach(function(r) {
          var d = per === 'capita' ? r.w_population * 1000 : per === 'user' ? 1000 * (r.w_population || 0) * (r.transit_share != null ? r.transit_share : r.pred_share || 0) : per === 'pop' ? r.w_population : per === 'workplaces' ? jw(r) : per === 'popworkplaces' ? (r.w_population || 0) + jw(r) : 1;
          r.__offer = (r.vkm > 0 && d > 0) ? r.vkm / (per === 'total' ? 1 : d / 1000) : null;
        });
      }
      var key = isT ? 'transit_share' : isP ? 'pred_share' : isC ? '__colv' : isO ? '__offer' : isI ? '__inv' : method + '_' + weight, wNote = '';
      if (!isT && !isP && !isC && !rows.some(function(r) { return r[key] != null; }) && rows.some(function(r) { return r[method + '_population'] != null; })) {
        key = method + '_population';
      }
      if (!isT && !isP && !isC && !isO && !isI && !rows.some(function(r) { return r[key] != null; })) key = 'mean_population';   // a scoring the page computes itself has the mean only
      if (scen && scen !== 'all' && !isC && !isO && !isI && !isP) {   // a scenario: the level of service (or the published transit share) of the place plus the change the scenario gives it
        rows.forEach(function(r) { var dl = r['g_' + scen + '_dlos'], ds = r['g_' + scen + '_dsh']; r.__sv = isT ? (r.transit_share != null && ds != null ? r.transit_share + ds / 100 : null) : (r[key] != null && dl != null ? r[key] + dl : null); });
        key = '__sv';
      }
      var pct = isC ? COLS.pct[colI] : 0, cRel = isC ? COLS.relative[colI] : true;
      var usd = function(v) { return money === 'income' ? fmtBig(v) : window.__money ? __money.amount(v, 'USD') : '$' + fmtBig(v); };
      var fmtCol = function(v) {
        var own = window.__columnText ? window.__columnText(colName, v) : null;
        if (own != null) return own;
        if (pct === 100) return v.toFixed(1) + '%';
        if (pct === 1) return (100 * v).toFixed(1) + '%';
        var a = Math.abs(v);
        return a >= 1e6 ? +(v / 1e6).toPrecision(3) + 'M' : a >= 1e4 ? +(v / 1e3).toPrecision(3) + 'k' : a >= 100 ? String(/year/i.test(colName) && a > 1500 && a < 2200 ? Math.round(v) : +v.toPrecision(3)) : !cRel ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2);
      };
      var sc = function(r) { return (isT || isP) ? (isT && r.transit_share_commute ? '~' : '') + (100 * r[key]).toFixed(1) + '%' : isV ? usd(r[key]) : isC ? fmtCol(r[key]) : isO ? fmtBig(r[key]) : isI ? ((r[key] > 0 ? '+' : '') + usd(r[key])) : r[key].toFixed(1); };
      var colW = window.__rkHead ? 'min-width:56px' : 'width:56px', isPred = !window.__rkHead && isP;
      var tsCol = function(r) {
        var one = function(v, color, tip, about) { return '<span style="flex:none;' + colW + ';text-align:right;color:' + color + ';" title="' + tip + '">' + (v != null ? (about ? '~' : '') + (100 * v).toFixed(1) + '%' : '\u2013') + '</span>'; };
        if (scnOn() && hasPred) { var p0 = r.__pred0, p1 = r.pred_share, d = p0 != null && p1 != null ? 100 * (p1 - p0) : null;
          return one(p0, '#2b6cb0', 'Transit share predicted by the level of service') + '<span style="flex:none;width:82px;text-align:right;color:#8a5a00;">' + (p1 != null ? (100 * p1).toFixed(1) + '%' : '\u2013') + (d != null ? ' <span style="color:' + (d > 0.05 ? '#0072b2' : d < -0.05 ? '#d55e00' : '#888') + '">(' + (d >= 0.05 ? '+' : '') + d.toFixed(1) + ')</span>' : '') + '</span>'; }
        return (isT ? '' : one(r.transit_share, '#2b6cb0', r.transit_share_commute ? 'Estimated from the commuting share' : 'Transit share (published)', r.transit_share_commute)) + (hasPred && !isPred ? one(r.pred_share, '#8a5a00', 'Transit share predicted by the level of service') : '');
      };
//__FM__ranking#3
      function bindControls() {
        try { if (window.__rkControlsBind) window.__rkControlsBind(el); } catch (e) {}
        var turn = document.getElementById('rkDir'); if (turn) turn.addEventListener('click', function() { sortUp = !sortUp; render(); });
        ['rkLevel', 'rkWeight', 'rkMethod', 'rkBy', 'rkPer', 'rkInvFor', 'rkMoney', 'rkScen'].forEach(function(id) {
          if (document.getElementById(id)) document.getElementById(id).addEventListener('change', function(e) {
            if (id === 'rkLevel') { level = e.target.value; if (CFG.places && window.__setArea) window.__setArea(level); } else if (id === 'rkWeight') { weight = e.target.value; if (CFG.places && window.__refreshTopBar) setTimeout(window.__refreshTopBar, 0); } else if (id === 'rkScen') scen = e.target.value; else if (id === 'rkBy') { rankBy = e.target.value; sortUp = false; if (!perOwn) per = rankBy === 'offer' ? 'pop' : 'capita'; } else if (id === 'rkPer') { per = e.target.value; perOwn = true; } else if (id === 'rkInvFor') invFor = e.target.value; else if (id === 'rkMoney') { money = e.target.value; if (window.__money) __money.set(money); } else { method = e.target.value; if (CFG.places && window.__setAggMethod) window.__setAggMethod(method); }
            render();
          });
        });
      }
      if (scen && window.__rkScenario && !isC && !isO || scen && window.__rkScenario && isV) {   // the scenario view: today and what the scenario adds (score_rank.js)
        el.innerHTML = h + '<div id="rkScnBox"></div>'; bindControls();
        document.getElementById('rkDir').remove();   // the scenarios have their own order
        window.__rkScenario(document.getElementById('rkScnBox'), scen, isI || isV ? 'money' : isT || isP ? 'share' : 'los', level, inScope, render);
        window.__rkLast = {level: level, rankBy: rankBy, weight: weight, method: method, values: {}, text: {}, known: rows.map(function(r) { return r.id; })};
        inScope.forEach(function(r) { if (r.id != null) { window.__rkLast.values[r.id] = r[key]; window.__rkLast.text[r.id] = r[key] == null ? '' : sc(r); } });
        if (window.__onRankRendered) { try { window.__onRankRendered(); } catch (e) {} }
        return;
      }
      rankIt(rows.filter(function(r) { return r[key] != null; }).sort(byScore), '__rk0');
      rankIt(rows.filter(function(r) { return r[key] != null && (r.w_population || 0) >= minPop && (maxPop == null || (r.w_population || 0) <= maxPop); }).sort(byScore), '__rk');
      inScope = inScope.filter(function(r) { return r[key] != null && (r.w_population || 0) >= minPop && (maxPop == null || (r.w_population || 0) <= maxPop); }).sort(byScore);
      rankIt(inScope, '__rkf');
      if (sortUp) inScope.reverse();   // the ranks stay: turned round, the list starts with the last one
      window.__rkLast = {level: level, rankBy: rankBy, weight: weight, method: method, values: {}, text: {}, known: rows.map(function(r) { return r.id; })};   // what the list ranks by, per row id: the pages that colour their own map by it (an overview map of several places) read it
      inScope.forEach(function(r) { if (r.id != null) { window.__rkLast.values[r.id] = r[key]; window.__rkLast.text[r.id] = sc(r); } });
      if (window.__onRankRendered) { try { window.__onRankRendered(); } catch (e) {} }   // position among the rows shown (all active filters: scope, population range); __rk0 stays the rank without any filter
      var nAll = rows.filter(function(r) { return r[key] != null; }).length;
      var RH = 30, hl = -1;
      h += '<div style="position:relative;display:' + (CFG.places ? 'none' : 'flex') + ';gap:4px;align-items:center;margin-bottom:6px;"><input id="rkSearch" type="search" autocomplete="off" placeholder="Place or rank..." style="flex:1;min-width:0;box-sizing:border-box;padding:4px 6px;font:12px sans-serif;">' +
        '<button id="rkTop" title="Top" style="width:22px;height:22px;flex:none;padding:0;font:12px sans-serif;line-height:1;border:1px solid #ccc;background:#f5f6f8;color:#666;border-radius:3px;cursor:pointer;">&#10514;</button><button id="rkBot" title="Bottom" style="width:22px;height:22px;flex:none;padding:0;font:12px sans-serif;line-height:1;border:1px solid #ccc;background:#f5f6f8;color:#666;border-radius:3px;cursor:pointer;">&#10515;</button>' +
        '<div id="rkSug" style="display:none;position:absolute;left:0;right:50px;top:100%;z-index:5;background:#fff;border:1px solid #bbb;max-height:200px;overflow-y:auto;font:12px sans-serif;"></div></div>';
      try { h += window.__rkHead ? window.__rkHead(level) || '' : headOf(isT, hasPred); } catch (e) {}   // the column headings
      h += '<div id="rkList" style="position:relative;overflow-y:auto;flex:1 1 auto;min-height:160px;border:1px solid #e3e6ea;"><div id="rkSpacer" style="position:relative;height:' + (inScope.length * RH) + 'px;"></div></div>';
      var max = inScope.length ? Math.max.apply(null, inScope.map(function(r) { return Math.abs(r[key]); }).concat([1e-9])) : 1;
      var lbl = function(r) { return r.name + (level !== 'state' && level !== 'cbsa' && r.state ? ', ' + (SN[r.state] || r.state) : ''); };
      var stLbl = function(r) { return (level !== 'state' && level !== 'cbsa' && r.state) ? (SN[r.state] || r.state) : ''; };
      var stCode = function(n) { return (CFG.codes && CFG.codes[n]) || String(n).normalize('NFD').replace(/[^A-Za-z]/g, '').slice(0, 3).toUpperCase(); };
      var shortName = function(n) {   // a shorter form of a long name; the whole one is on the row's title and its tap
        if (n.length <= 16) return n;
        var part = n.match(/ - district .*$/i), t = (part ? n.slice(0, part.index) : n).split('/')[0], tail = part ? part[0].replace(/ - district 0*(\d+)/i, ' D$1').replace(/ section 0*(\d+)/i, ' S$1') : '';   // a name in two languages keeps the first, and always its district and section
        if (t.length + tail.length > 16) t = t.replace(/^San /, 'S. ').replace(/^Sant /, 'St. ').replace(/^Santa /, 'Sta. ').replace(/^Santo /, 'Sto. ').replace(/^Villanueva /, 'Vva. ').replace(/^Villafranca /, 'Vfca. ').replace(/ (de las|de los|de la|del|de|d'|do|da|des) /gi, ' ');
        return t + tail;
      };
      el.innerHTML = h;
      var list = document.getElementById('rkList'), spacer = document.getElementById('rkSpacer'), sInp = document.getElementById('rkSearch'), sug = document.getElementById('rkSug');
//__FM__ranking#4
      var prHost = document.getElementById('rkPopRange');
      if (prHost && window.__popRange) {
        var pmax = 1; rows.forEach(function(r) { if ((r.w_population || 0) > pmax) pmax = r.w_population; });
        window.__popRange(prHost, { max: pmax, lo: minPop, hi: maxPop, onChange: function(a, b) { minPop = a; maxPop = b; render(); } });
      }
      bindControls();
    });
  }
  if (window.__goals) window.__goals.on(function() { if (window.__statsTab === 'ranking') render(); });   // the goals and the headway are set in the editor's scenarios
  var n = 0, t = setInterval(function() { if (addTab() || ++n > 60) clearInterval(t); }, 500);
  var n2 = 0, t2 = setInterval(function() {
    var m = [window.__map, window.map, window.__mapRef && window.__mapRef()].filter(function(c) { return c && c.on && c.getCenter; })[0];   // `window.map` can be the #map element
    if (m && m.on && m.getCenter) { clearInterval(t2); window.__rkMap = m; var tm = null; m.on('moveend', function() { clearTimeout(tm); tm = setTimeout(function() { if (window.__rkGoCenter) window.__rkGoCenter(); }, 350); }); }
    else if (++n2 > 120) clearInterval(t2);
  }, 500);
})();
