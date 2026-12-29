
(function() {
  function fmtNum(v, d) {
    if (v == null || !isFinite(v)) return '-';
    d = (d == null) ? 2 : d;
    return Number(v).toFixed(d);
  }
  // The network of the place (results/network_costs.json: capital value of the infrastructure and vehicles by mode, million USD of the area) and its residents: the top bar
  // shows the value of the network, the population-weighted level of service and the value per resident; a scenario adds the investment it needs and per person.
  var NETCOST = null;
  fetch('results/network_costs.json').then(function(r) { return r.ok ? r.json() : null; }).then(function(j) { NETCOST = j || false; if (window.__refreshTopBar) window.__refreshTopBar(); }).catch(function() { NETCOST = false; });
  function topArea() { return window.__statsArea || ((window.__statsData || {}).metro ? 'metro' : Object.keys(window.__statsData || {})[0]) || 'metro'; }
  function networkValueMusd() {   // infrastructure plus vehicles of every mode in the area, million USD
    var a = NETCOST && NETCOST.areas && NETCOST.areas[topArea()];
    if (!a) return null;
    var v = ((a.all || {}).construction || {}).price || 0;   // at PPP; the vehicles are in it
    return v > 0 ? v : null;
  }
  function areaPeople() {
    var d = (window.__statsData || {})[topArea()], p = d && d.population;
    if (!p) return null;
    var t = 0; for (var i = 0; i < p.length; i++) if (p[i] > 0) t += p[i];
    return t > 0 ? t : null;
  }
  function fmtMusd(v) { if (window.__money && v != null && isFinite(v)) return __money.usd(v * 1e6); return v == null || !isFinite(v) ? '-' : Math.abs(v) >= 1000 ? '$' + fmtNum(v / 1000, 2) + 'B' : '$' + fmtNum(v, Math.abs(v) < 10 ? 1 : 0) + 'M'; }
  function fmtUsd(v) { if (window.__money && v != null && isFinite(v)) return __money.usd(v); return v == null || !isFinite(v) ? '-' : Math.abs(v) >= 1e6 ? '$' + fmtNum(v / 1e6, 2) + 'M' : Math.abs(v) >= 1e4 ? '$' + fmtNum(v / 1e3, 0) + 'k' : '$' + fmtNum(v, 0); }
  //  pages: the bar lists the scenarios of the Scenarios panel (the base and the ones made there), showing one recolours the map, and its numbers are those of the whole area.
  var scoreSum = { id: null, key: null, sm: null, busy: false };
  function scoreBar(sel, out) {
    var fx = window.__scoreScenarios && window.__scoreScenarios.topBar;
    if (fx && fx.still && !fx.ready()) {   // the scenarios are not loaded: the base of the level on show, from the build
      fx.still().then(function(q) {
        if (!q || fx.ready() || (window.__scoreNeedRows && !window.__scoreRows && !scoreSum.money)) return;
        var v = q.money && q.money.build; out.innerHTML = '<b>' + fmtNum(q.score, 2) + '</b>' + (v ? ' &nbsp;|&nbsp; network <b>' + fmtMusd(v) + '</b> &middot; <b>' + fmtUsd(v * 1e6 / q.people) + '</b> per person' : '');
      });
      if (window.__scoreNeedRows && !window.__scoreRows && !scoreSum.rows) { scoreSum.rows = true; window.__scoreNeedRows().then(function() { scoreSum.money = true; refreshTopBar(); }).catch(function() {}); }   // the price level of the city
    }
    if (!fx || !fx.ready()) return false;
    var opts = fx.options(), want = fx.shown();
    var html = opts.map(function(o) { return '<option value="' + o.id + '"' + (o.id === want ? ' selected' : '') + '>' + o.name + '</option>'; }).join('');
    if (sel.getAttribute('data-html') !== html) { sel.innerHTML = html; sel.setAttribute('data-html', html); }
    sel.value = want;
    var sig = want + '|' + (fx.sig ? fx.sig() : '') + '|' + JSON.stringify(window.__scoreApi && window.__scoreApi.params ? window.__scoreApi.params() : '');   // the whole scoring: a change of one value of the same length must count too
    if (!scoreSum.busy && (scoreSum.id !== want || scoreSum.key !== sig)) {
      scoreSum.busy = true;
      fx.summary(want).then(function(sm) { scoreSum = { id: want, key: sig, sm: sm, busy: false, rows: scoreSum.rows, money: scoreSum.money }; refreshTopBar(); }).catch(function() { scoreSum.busy = false; });
    }
    var sm = scoreSum.id === want ? scoreSum.sm : null, f = [], nv = networkValueMusd(), pop = areaPeople() || (sm && sm.people);
    if (sm) f.push('<b>' + fmtNum(sm.score, 2) + '</b>');
    if (sm && want !== 'base' && sm.change != null && isFinite(sm.change)) f.push((sm.change >= 0 ? '+' : '') + fmtNum(sm.change, 1) + ' points');
    if (window.__scoreNeedRows && !window.__scoreRows && !scoreSum.rows) { scoreSum.rows = true; var known = function() { scoreSum.money = true; refreshTopBar(); }; window.__scoreNeedRows().then(known).catch(known); }   // the price level and the fleet of the city, or the same money would read differently once the Ranking tab is open
    var plv = (window.__money && __money.me && __money.me.price_level > 0) ? __money.me.price_level : 1, row = (window.__scoreRows || []).filter(function(r) { return r.city === window.__scoreMe; })[0], fleet = sm && sm.money || (topArea() === 'metro' && row && row.money), own = sm && !sm.local && sm.vehicles && fleet && window.__money ? __money.scenario(fleet, sm.vehicles).invest : null,
      add = !sm || want === 'base' ? 0 : own != null ? own : sm.invest / 1e6 / plv;   // the same figure as the Ranking tab; else the vehicles at their market price, to PPP like the network value
    if (window.__scoreNeedRows && !window.__scoreRows && !scoreSum.money) nv = null;   // the price level is not known yet: no money for a moment, instead of a wrong one
    if (nv != null) f.push('network <b>' + fmtMusd(nv + add) + '</b>' + (pop ? ' &middot; <b>' + fmtUsd((nv + add) * 1e6 / pop) + '</b> per person' : ''));
    if (nv != null && sm && want !== 'base') f.push('investment <b>' + fmtMusd(add) + '</b>' + (pop ? ' &middot; <b>' + fmtUsd(add * 1e6 / pop) + '</b> per person' : ''));
    out.innerHTML = f.length ? f.join(' &nbsp;|&nbsp; ') : '<span style="color:#888;">computing</span>';
    return true;
  }
  window.addEventListener('scoremoney', function() { try { refreshTopBar(); } catch (e) {} });
  function refreshTopBar() {
    var ed = window.__editor;
    var sel = document.getElementById('topBarScenarioSelect');
    var out = document.getElementById('topBarResults');
    if (sel && out && scoreBar(sel, out)) return;
    if (window.SCORE_CFG) return;   // a  page shows only the numbers of its own scenarios (no figure of the editor's bar while they load)
    if (!ed || !sel || !out) return;
    // 2026-09-22, explicit user request ("instead of scenarios I just want
    // to have 'original' and 'with edits'"): the baseline option now reads
    // as plain "Original" (was `reservedName + ' (baseline)'`, e.g. "current
    // (baseline)") -- `ed.reservedName` is still the real internal value
    // this option's `<option value="">` maps to (empty string = baseline),
    // only the user-facing label changed.
    var options = [{value: '', label: 'Base'}].concat(
      (ed.state.scenarios || []).map(function(sc) { return {value: sc.name, label: sc.name}; })
    );
    var want = (ed.state.activeScenario != null) ? ed.state.activeScenario : '';
    var optionsHtml = options.map(function(o) {
      return '<option value="' + o.value + '"' + (o.value === want ? ' selected' : '') + '>' + o.label + '</option>';
    }).join('');
    if (sel.getAttribute('data-html') !== optionsHtml) {
      sel.innerHTML = optionsHtml;
      sel.setAttribute('data-html', optionsHtml);
    }
    sel.value = want;

    // Item 2 (verbatim user request): fields with a null value (e.g. cost/
    // impact on the read-only baseline, which has no edits to attribute
    // them to) are OMITTED entirely, not shown as "-" -- build a list of
    // only the fields that actually have a value, then join with the same
    // separator.
    var isBaseline = !ed.state.activeScenario;
    var fields = [];
    if (isBaseline) {
      var base = ed.baselineStats ? ed.baselineStats() : null;
      // Item 3 (verbatim user request): "instead of access xx I would like
      // to have just the number xxx" -- bare value, no "access" label.
      var sv = window.__scopeScore ? window.__scopeScore() : null;   // scope maps: the score follows the map centre
      if (sv != null) fields.push('<b>' + fmtNum(sv, 2) + '</b>' + (window.__scopeNetText ? window.__scopeNetText() : ''));
      else if (window.__areaScore && window.__areaScore() != null) fields.push('<b>' + fmtNum(window.__areaScore(), 2) + '</b>');
      else if (base && base.access != null) fields.push('<b>' + fmtNum(base.access, 2) + '</b>');
      var nv = networkValueMusd(), pop = areaPeople();
      if (nv != null) fields.push('network <b>' + fmtMusd(nv) + '</b>');
      if (nv != null && pop) fields.push('<b>' + fmtUsd(nv * 1e6 / pop) + '</b> per person');
      // cost/impact are never applicable to the baseline (no edits) -- omitted, not "-".
    } else {
      var lc = ed.lastCompute ? ed.lastCompute() : null;
      if (lc && lc.ok) {
        if (lc.new_access != null) fields.push('<b>' + fmtNum(lc.new_access, 2) + '</b>');
        var nv2 = networkValueMusd(), pop2 = areaPeople();
        if (nv2 != null) fields.push('network <b>' + fmtMusd(nv2 + (lc.cost_musd || 0)) + '</b>' + (pop2 ? ' &middot; <b>' + fmtUsd((nv2 + (lc.cost_musd || 0)) * 1e6 / pop2) + '</b> per person' : ''));
        if (lc.cost_musd != null) fields.push('investment <b>' + fmtMusd(lc.cost_musd) + '</b>' + (pop2 ? ' &middot; <b>' + fmtUsd(lc.cost_musd * 1e6 / pop2) + '</b> per person' : ''));
        // 2026-09-25, explicit user request: impact (population-weighted
        // sum of level_of_service INCREASE across every touched cell --
        // e.g. 10 people * +10 LOS-points + 20 people * +20 LOS-points --
        // shown in thousands ("k", i.e. divided by 1000), plus the M$/k
        // cost-per-impact ratio and a happy/sad face that scales linearly
        // with that ratio. Calibrated from the user's own worked example:
        // at a $400M cost, 50k impact is "good", half that (25k) is "bad",
        // and the face's happiness interpolates linearly IN THE RATIO
        // between those two anchors (400/50=8 M$/k -> happiest, 400/25=16
        // M$/k -> saddest) -- a ratio, not a raw impact number, so the same
        // calibration applies at any cost magnitude, not just $400M.
        if (lc.impact != null) {
          var impactK = lc.impact / 1000;
          fields.push('impact <b>' + fmtNum(impactK, Math.abs(impactK) < 10 ? 1 : 0) + 'k</b>');
          if (lc.cost_musd != null && impactK > 0) {
            var ratio = lc.cost_musd / impactK;
            var GOOD_RATIO = 8, BAD_RATIO = 16;
            var happiness = Math.max(0, Math.min(1, (BAD_RATIO - ratio) / (BAD_RATIO - GOOD_RATIO)));
            var face = happiness >= 0.8 ? '😄' : happiness >= 0.6 ? '🙂' :
              happiness >= 0.4 ? '😐' : happiness >= 0.2 ? '🙁' : '😢';
            fields.push(fmtNum(ratio, 1) + ' $/k ' + face);
          }
        }
      }
    }
    var html = fields.length ? fields.join(' &nbsp;|&nbsp; ') : '<span style="color:#888;">not computed yet</span>';
    out.innerHTML = html;
  }
  window.__refreshTopBar = refreshTopBar;
  document.addEventListener('change', function(e) {
    if (e.target && e.target.id === 'topBarScenarioSelect') {
      var fx = window.__scoreScenarios && window.__scoreScenarios.topBar;
      if (fx && fx.ready()) { fx.show(e.target.value).then(refreshTopBar); return; }   //  pages: the scenarios of the Scenarios panel
      var ed = window.__editor;
      if (ed && ed.loadScenario) ed.loadScenario(e.target.value);
      refreshTopBar();
    }
  });
  // "Draw a new line" only exists once zoomed into the place (a few zoom levels around the view the map opens on).
  (function() {
    var minZ = null;
    function apply() {
      var m = window.__mainMap, btn = document.getElementById('routeEditToggleBtn'), tb = document.getElementById('route-toolbar');
      if (!m || !btn || window.__scopeActive) return;   // the US map decides this in its scope script
      if (minZ === null) minZ = m.getZoom() - 2;
      var ok = m.getZoom() >= minZ;
      if (!ok && tb && tb.classList.contains('rt-open')) btn.click();
      btn.style.display = ok ? '' : 'none'; if (tb) tb.style.display = ok ? '' : 'none';
    }
    var t = setInterval(function() { if (window.__mainMap && document.getElementById('routeEditToggleBtn')) { clearInterval(t); window.__mainMap.on('zoom', apply); apply(); } }, 300);
  })();
  setInterval(refreshTopBar, 800);
  if (document.readyState === 'complete' || document.readyState === 'interactive') {
    refreshTopBar();
  } else {
    document.addEventListener('DOMContentLoaded', refreshTopBar);
  }
  window.__refreshTopBar = refreshTopBar;
})();
