
// ---------------------------------------------------------------------------------------------------------------------------------------------
// "Census" tab: which census variables go with the level of service once density is taken into account (window.__statsData[area].correlation,
// transitlos.stats.correlation). Gain: how much the held-out fit (whole neighbourhoods left out) improves when the variable is added to a curve of density.
// Influence: points of level of service per standard deviation of the variable at the same density, relative to density itself.
// ---------------------------------------------------------------------------------------------------------------------------------------------
function renderCorrelation() {
  var host = document.getElementById('corBars'), sum = document.getElementById('corSummary');
  var area = __mainArea('cor'), d = ((window.__statsData || {})[area] || {}).correlation;
  if (!d || !d.variables || !d.variables.length) {
    sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">Not enough cells or census variables in this area to rank the census correlations.</div>'; return;
  }
  // Comparing with another place or area: the variables both have (the names they share), side by side; otherwise the place's own names.
  var sec = __secondaryScenarioData('corSecondaryScenarioSelect'), d2 = sec && sec.correlation && sec.correlation.variables ? sec.correlation : null;
  var vars = d.variables, other = {};
  if (__compareOn('cor') && sec) {
    if (!d2) { sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">The other place has no census correlations (or is still loading).</div>'; return; }
    d2.variables.forEach(function(v) { other[v.name] = v; });
    vars = d.variables.filter(function(v) { return other[v.name]; });
    if (!vars.length) { sum.innerHTML = ''; host.innerHTML = '<div style="padding:8px;color:#666;">No census variable in common.</div>'; return; }
  } else d2 = null;
  var names = vars.map(function(v) { return v.name; }), labels = __fieldLabelsFor(names);
  if (!d2) window.__r2Order = names.concat((window.__r2Order || []).filter(function(f) { return names.indexOf(f) < 0; }));
  var pct = function(v) { return (100 * v).toFixed(0) + '%'; }, secLabel = d2 ? __secondaryLabel('corSecondaryScenarioSelect', (document.getElementById('corSecondaryScenarioSelect') || {}).value) : '';
  sum.innerHTML = '<div style="margin:4px 0 8px;">R&sup2; <b>' + pct(d.r2_density) + '</b> density alone &rarr; <b>' + pct(d.r2_top) + '</b> with the top five' +
    (d2 ? ' <span style="color:#8833cc;">&middot; ' + secLabel + ': <b>' + pct(d2.r2_density) + '</b> &rarr; <b>' + pct(d2.r2_top) + '</b></span>' : '') + '</div>';
  var all = vars.concat(d2 ? vars.map(function(v) { return other[v.name]; }) : []);
  var gmax = Math.max.apply(null, all.map(function(v) { return Math.max(v.gain, 0); })) || 1, imax = Math.max.apply(null, all.map(function(v) { return Math.min(Math.abs(v.influence), 1.5); })) || 1;
  var lmax = Math.max.apply(null, all.map(function(v) { return Math.max(v.local_gain || 0, 0); })) || 1;
  var measure = (document.getElementById('corMeasureSelect') || {}).value || 'local';   // one measure at a time: what a variable adds to R², or how strongly it moves the score against density
  var bar = function(v, colour) {
    if (measure === 'gain') {
      var gw = Math.max(0, v.gain) / gmax * 100;
      return '<div style="flex:1;"><div style="background:#e8ecf1;border-radius:3px;height:12px;"><div style="background:' + colour + ';border-radius:3px;height:12px;width:' + gw.toFixed(0) + '%;"></div></div>' +
        '<div style="font-size:10px;color:#555;">+' + (100 * v.gain).toFixed(1) + ' R&sup2;</div></div>';
    }
    if (measure === 'local') {   // the effect of the variable at each place, as a factor of density's: the middle bar is the median, the pale band the 10th to 90th percentile of the people
      var q = v.local_influence;
      if (!q) return '<div style="flex:1;font-size:10px;color:#888;">&ndash;</div>';
      var cl = function(x) { return Math.max(-1.5, Math.min(1.5, x)); }, at = function(x) { return 50 + cl(x) / imax * 50; };
      var lo = at(q[0]), hi = at(q[2]), md = at(q[1]);
      return '<div style="flex:1;"><div style="background:#e8ecf1;border-radius:3px;height:12px;position:relative;"><div style="position:absolute;left:50%;top:0;width:1px;height:12px;background:#888;"></div>' +
        '<div style="position:absolute;top:3px;height:6px;border-radius:3px;background:' + colour + ';opacity:.3;left:' + Math.min(lo, hi).toFixed(0) + '%;width:' + Math.abs(hi - lo).toFixed(0) + '%;"></div>' +
        '<div style="position:absolute;top:0;height:12px;width:3px;background:' + (q[1] >= 0 ? '#2e8b57' : '#c0392b') + ';left:' + md.toFixed(0) + '%;"></div></div>' +
        '<div style="font-size:10px;color:#555;">' + (q[1] >= 0 ? '+' : '') + q[1].toFixed(2) + 'x (' + q[0].toFixed(2) + ' to ' + (q[2] >= 0 ? '+' : '') + q[2].toFixed(2) + ') &middot; positive for ' + pct(v.local_positive) + ' of people</div></div>';
    }
    var inf = Math.max(-1.5, Math.min(1.5, v.influence)), iw = Math.abs(inf) / imax * 50, pos = inf >= 0;
    return '<div style="flex:1;"><div style="background:#e8ecf1;border-radius:3px;height:12px;position:relative;"><div style="position:absolute;left:50%;top:0;width:1px;height:12px;background:#888;"></div>' +
      '<div style="position:absolute;top:0;height:12px;border-radius:3px;background:' + (pos ? '#2e8b57' : '#c0392b') + ';' + (pos ? 'left:50%;' : 'right:50%;') + 'width:' + iw.toFixed(0) + '%;"></div></div>' +
      '<div style="font-size:10px;color:#555;">' + (pos ? '+' : '') + v.influence.toFixed(2) + 'x</div></div>';
  };
  // How much of the population the variable can be read for: the share of the people with a value at medium or high resolution (the cells the model uses; a value spread down from a coarse
  // polygon says nothing about the cells inside it), or with a value at all when the variable has no resolution label. The dot is green from 80 %, amber from 50 %.
  var coverChip = function(v) {
    if (v.cover_ok == null) return '';
    var c = v.cover_ok, col = c >= 0.8 ? '#2e8b57' : c >= 0.5 ? '#d89b00' : '#c0392b';
    var tip = v.res_known ? pct(v.cover_ok) + ' of the people have a value at medium or high resolution (' + pct(v.cover) + ' at any resolution); the model reads only those' : pct(v.cover) + ' of the people have a value (the source has no resolution label)';
    return ' <span title="' + tip + '" style="font-size:10px;color:#666;white-space:nowrap;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:' + col + ';margin:0 2px 0 4px;"></span>' + pct(c) + '</span>';
  };
  var html = '<div style="display:flex;gap:8px;font-weight:600;color:#555;margin:2px 0;"><div style="flex:1.3;">Variable</div><div style="flex:2;">' + (measure === 'gain' ? 'Adds to R&sup2;' : measure === 'local' ? 'Effect by place (vs density)' : 'One effect for the whole area') + '</div></div>';
  vars.slice(0, 12).forEach(function(v) {
    html += '<div data-cor="' + v.name + '" style="margin:5px 0;' + (measure === 'local' && window.__corSel === v.name ? 'background:#fff3c4;' : '') + (measure === 'local' ? 'cursor:pointer;' : '') + '"><div style="line-height:1.15;margin-bottom:2px;">' + (labels[v.name] || v.name) + coverChip(v) + '</div>' +
      '<div style="display:flex;gap:8px;align-items:center;"><div style="flex:1.3;font-size:10px;color:#3366cc;">' + (d2 ? 'this place' : '') + '</div><div style="flex:2;display:flex;">' + bar(v, '#3366cc') + '</div></div>' +
      (d2 ? '<div style="display:flex;gap:8px;align-items:center;margin-top:2px;"><div style="flex:1.3;font-size:10px;color:#8833cc;">' + secLabel + '</div><div style="flex:2;display:flex;">' + bar(other[v.name], '#8833cc') + '</div></div>' : '') + '</div>';
  });
  host.innerHTML = html;
  host.onclick = function(e) { var r = e.target.closest('[data-cor]'); if (!r || measure !== 'local') return; window.__corSel = window.__corSel === r.getAttribute('data-cor') ? null : r.getAttribute('data-cor'); renderCorrelation(); };
  var sel = measure === 'local' && window.__corSel ? vars.filter(function(v) { return v.name === window.__corSel; })[0] : null;
  if (sel && sel.local_map) __corShowLocal(sel); else __corClearLocal();
}

// Where the effect of the chosen variable (as a factor of density's) is positive or negative: the points of the local fits on the map, green / red, larger for a stronger effect.
function __corClearLocal() {
  var m = window.__mainMap; if (!m || !m.getLayer) return;
  if (m.getLayer('corLocalLyr')) m.removeLayer('corLocalLyr');
  if (m.getSource('corLocalSrc')) m.removeSource('corLocalSrc');
}
function __corShowLocal(v) {
  var m = window.__mainMap; if (!m || !m.addSource) return;
  __corClearLocal();
  var L = v.local_map, f = L.lon.map(function(x, i) { return {type: 'Feature', properties: {i: L.influence[i]}, geometry: {type: 'Point', coordinates: [x, L.lat[i]]}}; });
  m.addSource('corLocalSrc', {type: 'geojson', data: {type: 'FeatureCollection', features: f}});
  m.addLayer({id: 'corLocalLyr', type: 'circle', source: 'corLocalSrc', paint: {'circle-radius': ['interpolate', ['linear'], ['abs', ['get', 'i']], 0, 4, 1.5, 22], 'circle-color': ['case', ['>=', ['get', 'i'], 0], '#2e8b57', '#c0392b'], 'circle-opacity': 0.55, 'circle-stroke-width': 1, 'circle-stroke-color': '#fff'}});
}
window.__corClearLocal = __corClearLocal;
