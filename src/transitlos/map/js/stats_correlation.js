//__FM__correlation#8

// ---------------------------------------------------------------------------------------------------------------------------------------------
// "Census" tab: which census variables go with the level of service once density is taken into account (window.__statsData[area].correlation,
// transitlos.stats.correlation). Gain: how much the held-out fit (whole neighbourhoods left out) improves when the variable is added to a curve of density.
// Influence: points of level of service per standard deviation of the variable at the same density, relative to density itself.
// ---------------------------------------------------------------------------------------------------------------------------------------------
// The columns the panel offers to bin or correlate by (those with a value at medium or high resolution for most of the people), level of service first.
function __byColumns(area) {
  var d = __areaTable(area).correlation, cols = d && d.columns ? d.columns : [];
  return ['level_of_service'].concat(cols.filter(function(f) { return f !== 'level_of_service'; }));
}
function __fillByColumn(selId, area) {
  var sel = document.getElementById(selId); if (!sel) return;
  var names = __byColumns(area), have = Array.prototype.map.call(sel.options, function(o) { return o.value; });
  if (names.join('|') === have.join('|')) return;
  var cur = sel.value, labels = __fieldLabelsFor(names);
  sel.innerHTML = names.map(function(n) { return '<option value="' + n + '">' + (labels[n] || n) + '</option>'; }).join('');
  sel.value = names.indexOf(cur) >= 0 ? cur : 'level_of_service';
}
// Weighted Pearson correlation of two columns over the cells where both have a value, and the partial correlation at the same density.
//__FM__correlation#0
var __corCache = {};
function __corAgainst(area, target) {
  var data = getStatsData(area, __mainScenario('cor')) || {}, key = area + '|' + target + '|' + __mainScenario('cor') + '|' + (window.__statsVersion || 0);   // the version moves with the scoring on show
  if (__corCache[key]) return __corCache[key];
  var w = data.population, df = ['population_per_km2_buffer_3km', 'pop_workplaces_density', 'workplaces_and_population_density', 'population_density'].filter(function(f) { return data[f]; })[0];
  var rows = __corRows(data, target, __byColumns(area), w, df);
  return rows ? (__corCache[key] = rows) : null;
}
//__FM__correlation#1
function __renderCorrelationBy(area, target) {
  var host = document.getElementById('corBars'), sum = document.getElementById('corSummary'), rows = __corAgainst(area, target);
  var measSel = document.getElementById('corMeasureSelect'), measure = measSel && measSel.value === 'partial' ? 'partial' : 'r';
  if (!rows || !rows.length) { sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">No column to correlate with.</div>'; return; }
  var key = measure === 'partial' ? 'partial' : 'r';
  var list = rows.filter(function(v) { return v[key] != null; }).sort(function(a, b) { return Math.abs(b[key]) - Math.abs(a[key]); }), labels = __fieldLabelsFor(list.map(function(v) { return v.name; }));
  sum.innerHTML = '';
  var html = __corSignedList(list, key, labels, 'Variable', measure === 'partial' ? 'Correlation at the same density (3 km)' : 'Correlation');
  host.innerHTML = html; host.onclick = null;
  if (typeof __corClearLocal === 'function') __corClearLocal();
}
function __corMeasureOptions(custom) {
  var sel = document.getElementById('corMeasureSelect'); if (!sel) return;
  var want = custom ? 'r|partial' : 'local|gain|influence', have = Array.prototype.map.call(sel.options, function(o) { return o.value; }).join('|');
  if (want === have) return;
  sel.innerHTML = custom ? '<option value="r" selected>Correlation</option><option value="partial">Correlation at the same density (3 km)</option>'
    : '<option value="local" selected>Effect by place (vs density)</option><option value="gain">Adds to R&sup2;</option><option value="influence">One effect for the whole area</option>';
}
window.__renderCorrelationBy = __renderCorrelationBy; window.__byColumns = __byColumns;   // for the page's loader of the lazy columns
//__FM__correlation#3
//__FM__correlation#4
//__FM__correlation#5
//__FM__correlation#6
//__FM__correlation#7

function renderCorrelation() {
  var host = document.getElementById('corBars'), sum = document.getElementById('corSummary');
  var area = __mainArea('cor'), d = __areaTable(area).correlation;
  __fillByColumn('corTargetSelect', area);
  var target = (document.getElementById('corTargetSelect') || {}).value || 'level_of_service';
  __corMeasureOptions(target !== 'level_of_service');
  [((document.getElementById('corCompareEnable') || {}).parentElement), window.__statsTab === 'correlation' ? document.querySelector('.scopeSide[data-side="compare"]') : null].forEach(function(e) { if (e) e.style.setProperty('display', target === 'level_of_service' ? '' : 'none', target === 'level_of_service' ? '' : 'important'); });   // two areas are compared on the level of service only
  if (target !== 'level_of_service') { (window.__renderCorrelationBy || __renderCorrelationBy)(area, target); return; }   // the page may wrap it (the columns are fetched first)
  /* a page that offers the model of all its places together (window.__corrAllUrl: corr_all.json) gets a "This place / All places" choice */
  if (window.__corrAllUrl) {
    if (!document.getElementById('corModelSelect')) {
      var ms = document.createElement('select'); ms.id = 'corModelSelect'; ms.style.cssText = 'width:100%;box-sizing:border-box;margin:4px 0;padding:3px 6px;font:12px sans-serif;';
      ms.innerHTML = '<option value="place">This place</option><option value="all">All cities</option>'; ms.addEventListener('change', function() { renderCorrelation(); });
      host.parentNode.insertBefore(ms, host);
    }
    if (document.getElementById('corModelSelect').value === 'all') {
      if (!window.__corrAll) { if (!window.__corrAllLoading) { window.__corrAllLoading = true; fetch(window.__corrAllUrl).then(function(r) { return r.json(); }).then(function(j) { window.__corrAll = j; renderCorrelation(); }); } sum.innerHTML = ''; host.innerHTML = ''; return; }
      var src = (window.__corrAll.sources || []).filter(function(x) { return x.id === 'all'; })[0]; d = src && src.correlation;
      window.__corrAllLabels = window.__corrAll.labels || {};
    }
  }
  if (d && d.pending) { sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">Computing\u2026</div>'; return; }
  if (!d || !d.variables || !d.variables.length) {
    sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">Not enough cells or census variables in this area to rank the census correlations.</div>'; return;
  }
  // Comparing with another place or area: the variables both have (the names they share), side by side; otherwise the place's own names.
  var sec = __secondaryScenarioData('corSecondaryScenarioSelect'), d2 = sec && sec.correlation && sec.correlation.variables ? sec.correlation : null;
  var vars = d.variables, other = {};
  if (__compareOn('cor') && __compareDiffers('cor') && sec) {
    if (!d2) { sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">The other place has no census correlations (or is still loading).</div>'; return; }
    d2.variables.forEach(function(v) { other[v.name] = v; });
    vars = d.variables.filter(function(v) { return other[v.name] && window.__compareHas('cor', v.name); });
    if (!vars.length) { sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">No census variable in common.</div>'; return; }
  } else d2 = null;
  if (!window.__extendedCensus && window.__colVisible && !(d2 && window.__comparePlace('cor'))) vars = vars.filter(function(v) { return v.name === 'workplaces_density' || window.__colVisible(v.name); });   // simplified census (and always the density of workplaces): its columns only (one radius per source, the left / right / other blocs instead of the parties ...)
  var m0 = (document.getElementById('corMeasureSelect') || {}).value || 'local';   // biggest effect first (unsigned), by the measure on show
  var eff = function(v) { var x = m0 === 'gain' ? v.gain : m0 === 'influence' ? v.influence : (v.local_influence ? v.local_influence[1] : v.influence); return x == null || !isFinite(x) ? -1 : Math.abs(x); };
  vars = vars.slice().sort(function(a, b) { return eff(b) - eff(a); });
  var names = vars.map(function(v) { return v.name; }), labels = __fieldLabelsFor(names);
  if (!window.__extendedCensus) {   // the simplified census lists a column once: the same name from two sources (derived / Decennial census ...) keeps the one with the biggest effect (the list is sorted); the same column at several buffer radii ("within 2 km", "within 5 km") lists only the radius with the biggest effect
    var seenLab = {};
    vars = vars.filter(function(v) { var k = String(labels[v.name] || v.name).replace(/\s*\u00b7\s.*$/, '').replace(/\s+within\s+[\d.,]+\s*(km|m)\b/i, '').trim().toLowerCase(); if (seenLab[k]) return false; seenLab[k] = 1; return true; });
    names = vars.map(function(v) { return v.name; });
  }
  vars = __dropSameColumns(vars, getStatsData(area, __mainScenario('cor')) || {}); names = vars.map(function(v) { return v.name; });
  if (!document.getElementById('corFilter')) {   // a text box to find a column among the many
    var fi = document.createElement('input'); fi.id = 'corFilter'; fi.type = 'search'; fi.placeholder = 'Search a column...';
    fi.style.cssText = 'width:100%;box-sizing:border-box;margin:4px 0;padding:3px 6px;font:12px sans-serif;border:1px solid #ccc;border-radius:4px;';
    fi.addEventListener('input', function() { renderCorrelation(); });
    host.parentNode.insertBefore(fi, host);
  }
  var q = ((document.getElementById('corFilter') || {}).value || '').trim().toLowerCase();   // the matches are highlighted and the list goes to the first
  if (!d2) window.__r2Order = names.concat((window.__r2Order || []).filter(function(f) { return names.indexOf(f) < 0; }));
  var pct = function(v) { return (100 * v).toFixed(0) + '%'; }, sides = d2 ? __sideLabels('cor') : []; if (d2 && window.__corrAllUrl && document.getElementById('corModelSelect').value === 'all') sides[0] = 'All cities';
  sum.innerHTML = __r2Summary(d, d2, sides, function(x) { return 'R&sup2; <b>' + pct(x.r2_density) + '</b> density alone &rarr; <b>' + pct(x.r2_top) + '</b> with the top five'; });
  var measure = (document.getElementById('corMeasureSelect') || {}).value || 'local';   // one measure at a time: what a variable adds to R², or how strongly it moves the score against density
  var scale = __corScale(vars, d2 ? other : null, measure), gmax = scale.gmax, imax = scale.imax;
  var bar = function(v, colour) {
    return __corBar(v, colour, {measure: measure, gmax: gmax, imax: imax, two: !!d2, r2: ' R&sup2;', times: 'x', to: ' to ', share: pct,
      positive: function(share) { return 'positive for ' + share + ' of people'; }});
  };
  var coverChip = function(v) {
    return __coverChip(v, pct, function() {
      return v.res_known ? pct(v.cover_ok) + ' of the people have a value at medium or high resolution (' + pct(v.cover) + ' at any resolution); the model reads only those' : pct(v.cover) + ' of the people have a value (the source has no resolution label)';
    });
  };
  var ends = measure === 'gain' ? ['0', '+' + (50 * gmax).toFixed(1), '+' + (100 * gmax).toFixed(1) + ' R&sup2;'] : ['&minus;' + imax.toFixed(2) + 'x', '0', '+' + imax.toFixed(2) + 'x'];   // the scale of the bars, always in view
  var html = __corHead('Variable', measure === 'gain' ? 'Adds to R&sup2;' : measure === 'local' ? 'Effect by place (vs density)' : 'One effect for the whole area', ends);
  html += __corList(vars, d2 ? other : null, labels, coverChip, bar, measure);
  host.innerHTML = html;
  if (q) __corHighlight(host, q, labels);
  host.onclick = function(e) { var r = e.target.closest('[data-cor]'); if (!r || measure !== 'local') return; window.__corSel = window.__corSel === r.getAttribute('data-cor') ? null : r.getAttribute('data-cor'); renderCorrelation(); };
  var sel = measure === 'local' && window.__corSel ? vars.filter(function(v) { return v.name === window.__corSel; })[0] : null;
  if (sel && sel.local_map) __corShowLocal(sel); else __corClearLocal();
}

//__FM__correlation#2
window.__corClearLocal = __corClearLocal;

['corTargetSelect', 'corMeasureSelect'].forEach(function(id) { var el = document.getElementById(id); if (el) el.addEventListener('change', function() { __corClearLocal(); renderCorrelation(); }); });
