function __discDefaultWalkTime() {
  var d = window.__disc;
  return 2 * (d.tPlateauDistanceM / d.walkingSpeedMps / 60.0);
}

// 2026-09-28, explicit user request: "mode, headway, speed and stop scores
// they all should be in 0-100 range instead of 0-1 but the way of
// operating with them is in 0-1 range" -- these two axis ranges
// (`stop_score`'s own x-axis, and `walk_time`'s "Stop score" slider) are
// display-only UI ranges, rescaled to 0-100 to match; `renderDiscretization()`
// still does the actual `stopScoreVal * __jsWalkDecay(...)` math with
// whatever these now-0-100 values are (the composed result naturally comes
// out on the correct 0-100 scale too -- see that function's own comment).
var __discAccessAxisDefs = {
  // xMax/otherMax 120, not 100: stop_score is now (2026-09-29 STRUCTURE
  // revision) the nested form sqrt(MRC*V)*H (stop_score.py), not a flat mean
  // of all three sub-scores -- and speed_score alone can exceed 1.0 (up to
  // 1.15), so stop_score itself is bounded to (0, ~1.0724], not a hard [0,1]
  // -- see stop_score.py's module docstring. The exact ceiling is
  // sqrt(1.0*1.15)*1.0 ~= 1.0724 (all three sub-scores at their max), a
  // genuinely different number from either superseded flat form's ceiling
  // (harmonic mean p=-1: 3/(1/1+1/1.15+1/1)~=1.0455; geometric mean p=0:
  // (1*1.15*1)^(1/3)~=1.0477) since a 2-way geometric mean of (1.0, 1.15)
  // behaves differently from a 3-way flat mean at the top end. 120 (i.e.
  // stop_score = 1.20) still gives comfortable headroom past this real
  // ~1.07 ceiling without stretching the 0-1 "normal" range too thin on the
  // track -- unchanged from before, just re-derived for the new ceiling.
  stop_score: { xLabel: 'Stop score', xMin: 0, xMax: 120, steps: 120,
    otherLabel: 'Walk time (minutes)', otherUnit: ' min',
    // step 0.1, not 0.5: the default is a computed value (~6.4 min) and a
    // coarser step would snap the thumb away from the number the label and
    // curve actually use.
    otherMin: 0, otherMax: 30, otherStep: 0.1, otherDefaultFn: __discDefaultWalkTime },
  walk_time: { xLabel: __PY_10__, xMin: 0, xMax: 30, steps: 180,
    otherLabel: 'Stop score', otherUnit: '',
    otherMin: 0, otherMax: 120, otherStep: 1, otherDefault: 70 },
};

var __discAxisGroups = {
  stop_score: {
    defs: __discStopScoreAxisDefs, axis: 'headway', other: null,
    rowId: 'discStopScoreRow', selectId: 'discStopScoreAxisSelect', sliderId: 'discStopScoreSlider',
    labelId: 'discStopScoreSliderLabel', valueId: 'discStopScoreSliderValue',
  },
  access: {
    defs: __discAccessAxisDefs, axis: 'stop_score', other: null,
    rowId: 'discAccessRow', selectId: 'discAccessAxisSelect', sliderId: 'discAccessSlider',
    labelId: 'discAccessSliderLabel', valueId: 'discAccessSliderValue',
  },
};
// Kept as globals for backwards compatibility with anything (and anyone)
// reading the stop-score axis state by its original names.
window.__discStopScoreAxis = 'headway';
window.__discStopScoreOther = null;

function __discAxisDefault(axisDef) {
  return axisDef.otherDefaultFn ? axisDef.otherDefaultFn() : axisDef.otherDefault;
}

// Sync the group's row (dropdown + slider min/max/step/position + labels) to
// its current state, honoring a non-linear `sliderRaw` mapping when present.
function __discSyncAxisRow(groupKey) {
  var g = __discAxisGroups[groupKey];
  var axisDef = g.defs[g.axis];
  if (g.other == null) g.other = __discAxisDefault(axisDef);
  var sel = document.getElementById(g.selectId);
  if (sel) sel.value = g.axis;
  var slider = document.getElementById(g.sliderId);
  if (slider) {
    var raw = axisDef.sliderRaw;
    slider.min = raw ? raw.min : axisDef.otherMin;
    slider.max = raw ? raw.max : axisDef.otherMax;
    slider.step = raw ? raw.step : axisDef.otherStep;
    slider.value = raw ? raw.toRaw(g.other) : g.other;
  }
  document.getElementById(g.labelId).textContent = axisDef.otherLabel;
  document.getElementById(g.valueId).textContent = g.other.toFixed(1) + (axisDef.otherUnit || '');
  if (groupKey === 'stop_score') {
    window.__discStopScoreAxis = g.axis;
    window.__discStopScoreOther = g.other;
  }
  return axisDef;
}

function renderDiscretization() {
  var def = __discParamDefs[window.__discParam];

  // Exactly one axis-toggle row can be visible at a time (the one belonging
  // to the selected curve, if it has one).
  Object.keys(__discAxisGroups).forEach(function(k) {
    var row = document.getElementById(__discAxisGroups[k].rowId);
    if (row) row.style.display = (def.axisToggle === k) ? 'block' : 'none';
  });
  var group = def.axisToggle ? __discAxisGroups[def.axisToggle] : null;
  var groupAxisDef = group ? __discSyncAxisRow(def.axisToggle) : null;
  var isMultiCurve = !!def.multiCurve;

  var w = 420, h = 280, padL = 45, padB = 34, padT = 12, padR = 12;
  var xMin, xMax, xLabel, yLabel = def.yLabel;
  var series = []; // [{mode, xs, ys, color}] for multiCurve, single entry otherwise
  var summaryText;

  if (isMultiCurve) {
    var axisDef = groupAxisDef;
    xLabel = axisDef.xLabel;
    xMin = axisDef.xMin; xMax = axisDef.xMax;
    ['rail', 'tram', 'bus'].forEach(function(mode) {
      var xs = [], ys = [];
      for (var i = 0; i <= axisDef.steps; i++) {
        var x = xMin + (xMax - xMin) * i / axisDef.steps;
        var speedKmh = group.axis === 'speed' ? x : group.other;
        var headwayMin = group.axis === 'headway' ? x : group.other;
        xs.push(x); ys.push(100 * __jsStopScore(mode, speedKmh, headwayMin));
      }
      series.push({mode: mode, xs: xs, ys: ys, color: __MODE_LINE_COLOR[mode]});
    });
    var otherLabelShort = group.axis === 'speed' ? 'headway' : 'avg_speed_kmh';
    summaryText = yLabel + ' vs ' + xLabel;
  } else if (def.axisToggle === 'access') {
    // level_of_service = stop_score * D(walk_time): whichever of the two is on
    // x sweeps, the other stays at the slider's value.
    var aDef = groupAxisDef;
    xLabel = aDef.xLabel;
    xMin = aDef.xMin; xMax = aDef.xMax;
    var axs = [], ays = [];
    for (var a = 0; a <= aDef.steps; a++) {
      var ax = xMin + (xMax - xMin) * a / aDef.steps;
      var stopScoreVal = group.axis === 'stop_score' ? ax : group.other;
      var walkMinutes = group.axis === 'walk_time' ? ax : group.other;
      // __jsWalkDecay's stopScore param feeds __jsT0OfStopScore's `kQuality *
      // stopScore` term, which is calibrated for the real 0-1(ish) domain
      // (exactly like every other live caller, e.g. the hover-popup code's
      // `s.stopScore01` a few thousand lines down) -- NOT this row's 0-100
      // display scale. Only /100 here, for the curve-shape math; the outer
      // multiply below deliberately keeps the un-scaled 0-100 `stopScoreVal`
      // so the plotted level_of_service comes out already display-scaled.
      axs.push(ax); ays.push(stopScoreVal * __jsWalkDecay(walkMinutes, stopScoreVal / 100));
    }
    series.push({mode: null, xs: axs, ys: ays, color: '#3a6ea8'});
    if (group.axis === 'stop_score') {
      summaryText = yLabel + ' vs stop_score (walk_time = ' + group.other.toFixed(1) + ' min)';
    } else {
      summaryText = yLabel + ' vs walk_time_minutes (stop_score = ' + group.other.toFixed(1) + ')';
    }
  } else {
    var xs = [], ys = [];
    for (var j = 0; j <= def.steps; j++) {
      var xv = def.xMin + (def.xMax - def.xMin) * j / def.steps;
      xs.push(xv); ys.push(100 * def.fn(xv));
    }
    series.push({mode: null, xs: xs, ys: ys, color: '#3a6ea8'});
    xLabel = def.xLabel;
    xMin = def.xMin; xMax = def.xMax;
    summaryText = yLabel + ' vs ' + xLabel;
  }

  document.getElementById('discSummary').textContent = summaryText;

  var allYs = [];
  series.forEach(function(s) { allYs = allYs.concat(s.ys); });
  // The y-axis follows the DATA, it is not pinned to [0, 1]. It used to be
  // hardcoded `yMax = 1`, which silently truncated any curve that went
  // above 1 (the plotted polyline simply ran off the top of the SVG with no
  // indication). The sub-score formulas are all capped at 1.0 in Python
  // now, so in practice this usually still resolves to 1 -- the point is
  // that the chart no longer *asserts* that cap, so a formula change or an
  // out-of-range parameter (e.g. this stop_score curve, which is NOT
  // individually capped -- it's a generalized power mean, p=-1, of
  // sub-scores that are)
  // shows up as a visibly taller curve instead of being hidden. [0, 1] is
  // kept only as a MINIMUM extent so the ordinary curves keep their
  // familiar framing rather than zooming to fill.
  var dataMin = __arrMin(allYs), dataMax = __arrMax(allYs);
  var yMin = Math.min(0, isFinite(dataMin) ? dataMin : 0);
  // 2026-09-29, explicit user request: "make sure any scores on the graph
  // ticks never surpass 100 as this is the maximum score" -- hard-capped
  // at 100 now, NOT data-driven. This used to be `Math.max(100, dataMax *
  // 1.02)`, a MINIMUM extent that let the axis grow past 100 whenever a
  // curve's data did -- and some legitimately do: speed_score alone can
  // reach 1.05-1.15 (105-115 on this 0-100 display scale) above ~30 km/h's
  // ceiling-bonus ramp (see __jsSpeedScore), so even the plain standalone
  // "Speed" curve's default view showed ticks past 100. 100 is the map's
  // own defined maximum score everywhere else (legend, popups, stats
  // panel), so the axis stays fixed there regardless of what a formula's
  // raw output does -- a curve that exceeds it just runs off the top of
  // the plot instead of stretching the axis to fit.
  var yMax = 100;
  var xr = xMax - xMin || 1, yr = yMax - yMin || 1;
  function px(x) { return padL + (x - xMin) / xr * (w - padL - padR); }
  function py(y) { return h - padB - (y - yMin) / yr * (h - padT - padB); }

  var curves = '';
  series.forEach(function(s) {
    var points = '';
    for (var i = 0; i < s.xs.length; i++) {
      points += px(s.xs[i]).toFixed(1) + ',' + py(s.ys[i]).toFixed(1) + ' ';
    }
    curves += '<polyline points="' + points + '" fill="none" stroke="' + s.color + '" stroke-width="2"></polyline>';
  });

  var xTicks = __niceTicks(xMin, xMax, 4), yTicks = __niceTicks(yMin, yMax, 4);
  var axes = '<line x1="' + padL + '" y1="' + (h - padB) + '" x2="' + (w - padR) + '" y2="' + (h - padB) + '" stroke="#999"></line>' +
    '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (h - padB) + '" stroke="#999"></line>';
  xTicks.forEach(function(t) {
    var x = px(t);
    axes += '<line x1="' + x + '" y1="' + (h - padB) + '" x2="' + x + '" y2="' + (h - padB + 4) + '" stroke="#999"></line>';
    axes += '<text x="' + x + '" y="' + (h - padB + 15) + '" font-size="9" text-anchor="middle">' + t.toFixed(1) + '</text>';
  });
  yTicks.forEach(function(t) {
    var y = py(t);
    axes += '<line x1="' + (padL - 4) + '" y1="' + y + '" x2="' + padL + '" y2="' + y + '"stroke="#999"></line>';
    axes += '<text x="' + (padL - 7) + '" y="' + (y + 3) + '" font-size="9" text-anchor="end">' + t.toFixed(1) + '</text>';
    axes += '<line x1="' + padL + '" y1="' + y + '" x2="' + (w - padR) + '" y2="' + y + '" stroke="#eee"></line>';
  });
  var labels = '<text x="' + (padL + (w - padL - padR) / 2) + '" y="' + (h - 4) + '" font-size="10" text-anchor="middle" fill="#444">' + xLabel + '</text>' +
    '<text x="10" y="' + (padT + (h - padT - padB) / 2) + '" font-size="10" text-anchor="middle" fill="#444" transform="rotate(-90 10 ' + (padT + (h - padT - padB) / 2) + ')">' + yLabel + '</text>';

  var legend = '';
  if (isMultiCurve) {
    var lx = padL + 6, ly = padT + 12;
    series.forEach(function(s, idx) {
      var yy = ly + idx * 14;
      legend += '<line x1="' + lx + '" y1="' + yy + '" x2="' + (lx + 16) + '" y2="' + yy + '" stroke="' + s.color + '" stroke-width="2"></line>' +
        '<text x="' + (lx + 20) + '" y="' + (yy + 3) + '" font-size="9" fill="#333">' + s.mode + '</text>';
    });
  }

  var svg = '<svg width="' + w + '" height="' + h + '" style="background:#fafafa;border:1px solid #ddd;">' +
    axes + curves + labels + legend +
    '</svg>';
  document.getElementById('discPlot').innerHTML = svg;
}

// (Re)build ONE "Compare with scenario" dropdown's option list from the live
// editor state every time it might have changed -- 'none' (item 4's fix,
// meaning "no secondary series") always first/default, then the
// reserved/baseline entry, then every user scenario that has been Computed
// at least once (either it's the editor's currently active scenario and
// `lastCompute()` succeeded, or it has an entry in the per-scenario cache
// from a PRIOR Compute while it was active). The previously selected value
// is kept if it's still valid; otherwise falls back to 'none' -- selecting a
// scenario in one tab never silently carries over as a selection in another
// tab's own dropdown, since each is a fully independent <select>/element id.
function __populateSecondaryScenarioSelect(selId) {
  var sel = document.getElementById(selId);
  if (!sel) return;
  var prev = sel.value;
  sel.innerHTML = '<option value="">Base</option><option value="With edits">Custom</option>';
  sel.value = (prev === 'With edits') ? prev : '';
}

function __populateAllSecondaryScenarioSelects() {
  __populateSecondaryScenarioSelect('distSecondaryScenarioSelect');
  __populateSecondaryScenarioSelect('potSecondaryScenarioSelect');
  __populateSecondaryScenarioSelect('corSecondaryScenarioSelect');
  __populatePlaceSelects();
}

// This map's own place key, derived purely from its URL -- every CS city
// lives at `CS_transitLOS/<key>/map.html`, so the last non-empty path
// segment before the filename is `<key>`. No Python-side plumbing needed:
// the alternative (threading a new `place_key` argument through
// `build_city_map` -> `_inject_maplibre_stats_panel_into_saved_html` ->
// `_stats_panel_block`/`_stats_panel_html`/`_stats_panel_js`, plus every
// pipeline.py call site) was a much larger, riskier change for the same
// result this page already has for free at runtime.
function __ownPlaceKey() {
  var parts = location.pathname.split('/').filter(function(p) { return p; });
  if (parts.length && parts[parts.length - 1].indexOf('.') !== -1) parts.pop();
  return parts.length ? parts[parts.length - 1] : '';
}

// Fill every "Compare with" popover's "Place" <select> (`.comparePlaceSelect`,
// only rendered at all when `enable_place_comparison=True`) from
// `CS_PLACE_MANIFEST` -- same roster the Place-rank tab uses, minus this map's
// own place (comparing a place against itself is meaningless). Options
// beyond the default are populated here rather than baked in at build
// time (`_compare_with_control_html`) because the manifest itself only
// exists client-side. Runs once on load and again wherever
// `__populateAllSecondaryScenarioSelects` already runs, matching the
// scenario select's own refresh pattern.
//
// 2026-09-23 fix (verbatim user request: "instead of none by default the
// current active place should be selected (but appear on the dropout box
// by its name and not as None)") -- the default option's VALUE stays `""`
// (every render function's `if (placeKey) return __placeCompareData(...)`
// check still treats it as "no cross-place comparison", so a fresh popover
// draws no secondary series, same as before); only its LABEL changes, from
// "This place only"/"None (this place)" to this map's own real display
// name (falls back to "This place" if the URL's key isn't in the manifest,
// e.g. a standalone study map).
function __populatePlaceSelects() {
  if (!window.__enablePlaceComparison && !window.__scorePlacePack) return;
  var ownKey = __ownPlaceKey();
  var ownEntry = CS_PLACE_MANIFEST.filter(function(c) { return c.key === ownKey; })[0];
  // 2026-09-26 reversal (verbatim user request: "there has to always exist
  // a blank field in compare with in case user wants no comparison and
  // that should be active by default") -- supersedes the 2026-09-25 change
  // recorded here previously, which (for the combined/overview map, whose
  // URL has no per-city path segment for `__ownPlaceKey` to resolve)
  // defaulted the SELECTED VALUE to a real other place's key -- a live
  // reported bug: opening e.g. Beersheba's own map silently auto-activated
  // a comparison against Shanghai. The default option's VALUE must always
  // stay "" (no cross-place comparison, this page's own live data) no
  // matter what -- only its LABEL varies, falling back to the manifest's
  // first entry's name for display purposes on a page with no real "own"
  // place, never changing what's actually selected.
  var ownLabel = ownEntry ? ownEntry.label : (CS_PLACE_MANIFEST[0] ? CS_PLACE_MANIFEST[0].label : 'This place');
  document.querySelectorAll('.comparePlaceSelect').forEach(function(sel) {
    var prev = sel.value;
    var opts = '<option value="" selected>' + ownLabel + '</option>' +
      CS_PLACE_MANIFEST.filter(function(c) { return c.key !== ownKey; })
        .map(function(c) { return '<option value="' + c.key + '">' + c.label + '</option>'; }).join('');
    sel.innerHTML = opts;
    sel.value = prev || '';
  });
}
// This whole block runs inside `_stats_panel_js`'s own `window.addEventListener('load', ...)`
// closure, so a bare reference to this function from ANOTHER injected <script>'s closure
// (e.g. the scenario editor's `_maplibre_compute_access_js`, which calls this after every
// save/load-scenario so the stats panel's "Compare with scenario" dropdowns stay in sync)
// would throw a ReferenceError, not just silently no-op -- publish it on `window` like the
// other cross-script test/automation hooks in this file.
window.__populateAllSecondaryScenarioSelects = __populateAllSecondaryScenarioSelects;

// --- Place rank tab: population-weighted median level_of_service across every
// CS_transitLOS city, read from each city's OWN `results/summary.json`
// (written by `code.pipeline.write_city_summary` in CS_transitLOS/code/).
// This map.html is a standalone static file with no shared JS module
// system, so the manifest below is a plain copy of the CS city key list
// (kept in sync with CS_transitLOS/code/combined_map.py's CITY_MANIFEST
// by hand -- there is no cross-file import to share it through). It
// deliberately does NOT include `boston_city`
// (TransitLOSStudies/boston_city/), which is a separate standalone test
// study OUTSIDE CS_transitLOS/, not a "CS city".
//
// Every CS city lives as a sibling directory under CS_transitLOS/, so from
// ANY city's own `map.html` (itself at `CS_transitLOS/<key>/map.html`),
// `../<key>/results/summary.json` resolves correctly for every city in the
// manifest INCLUDING the current one (`../<own_key>/...` walks back up to
// the shared parent and into the same directory) -- one uniform path
// pattern, no special-casing "self" vs "other".
//
// Fetch only works when served over http(s) (fetch()/CORS blocks local
// `file://` reads); a city that 404s, isn't reachable, or hasn't been
// processed yet (no summary.json written) is shown as unranked/absent
// rather than erroring, same as the earlier combined-map version's
// handling of not-yet-processed cities.
var CS_PLACE_MANIFEST = __PY_11__;

function __renderActiveTab() {
  /* a closed panel is not drawn (its tabs read tens of census columns): it is drawn when it is opened */
  var __sp = document.getElementById('statsPanel');
  if (__sp && !__sp.offsetParent) {
    if (!window.__renderWatch) window.__renderWatch = setInterval(function() { var q = document.getElementById('statsPanel'); if (q && q.offsetParent) { clearInterval(window.__renderWatch); window.__renderWatch = 0; __renderActiveTab(); } }, 400);
    return;
  }
  if (window.__statsTab !== 'correlation' && window.__corClearLocal) window.__corClearLocal();   // the local-effect points belong to the correlation tab
  // Metadata is normally a static table baked in at build time (see
  // `_metadata_tab_html` in build.py) -- nothing to compute/re-render here
  // for a real per-city map, it just needs to not fall through to
  // `renderAnova()` below. `window.__renderMetadataTab` (2026-09-02) is an
  // optional hook for a caller with no per-h3-cell GeoDataFrame at PYTHON
  // build time -- `code.combined_map`'s wrapper page, which instead
  // recomputes the table live from `window.__statsData` in JS, the same
  // pattern `__setRegressionFields`/`__rebuildStatsFieldSelectors` already
  // use for that page's Distribution/Regression/ANOVA field lists. Absent
  // (a real per-city map.html never defines it) is a no-op, same as before.
  if (window.__statsTab === 'metadata') {
    if (window.__renderMetadataTab) window.__renderMetadataTab();
    return;
  }
  __populateAllSecondaryScenarioSelects();
  ['dist', 'pot', 'cor'].forEach(function(p) { __followEditorScenario(p); __syncCompareDefaults(p, false); window.__statsArea = __mainArea(p); });
  if (window.__statsTab === 'distribution') renderDistribution();
  else if (window.__statsTab === 'potential') renderPotential();
  else if (window.__statsTab === 'discretization') renderDiscretization();
  else renderCorrelation();
}

document.getElementById('statsButton').addEventListener('click', function() {
  var panel = document.getElementById('statsPanel');
  var opening = panel.style.display === 'none';
  panel.style.display = opening ? 'block' : 'none';
  if (opening) __renderActiveTab();
});

document.querySelectorAll('.statsTabBtn').forEach(function(btn) {
  btn.addEventListener('click', function() {
    window.__statsTab = btn.dataset.tab;
    document.querySelectorAll('.statsTabBtn').forEach(function(b) { b.classList.remove('active'); });
    btn.classList.add('active');
    document.querySelectorAll('.statsTabPanel').forEach(function(p) { p.style.display = 'none'; });
    document.getElementById('statsTab_' + window.__statsTab).style.display = 'block';
    // The Metro area/City core toggle only means anything for tabs backed
    // by live per-area data (distribution/regression/ANOVA) -- the
    // discretization tab plots a pure formula shape from this map's fixed
    // build-time parameters, unaffected by area, so showing an area toggle
    // there implied a non-existent effect.
    var __er = document.getElementById('extCensusRow'); if (__er) __er.style.display = (window.__statsTab === 'distribution' || window.__statsTab === 'correlation' || window.__statsTab === 'ranking') ? 'block' : 'none';
    document.getElementById('statsAreaBtnRow').style.display =
      (window.__statsTab === 'discretization' || window.__statsTab === 'metadata') ? 'none' : 'flex';
    // The metadata table has 13 columns (source/country/total/mean/share/
    // resampling/description...) -- the panel's normal 460px width is far
    // too cramped for it. Auto-widen on first visit to that tab (only if
    // the user hasn't already dragged the panel's `resize:both` handle to
    // something bigger themselves -- tracked via `__statsPanelUserResized`,
    // set the moment a resize is detected).
    // (the metadata tab is a compact list now -- transitlos.map.buildstamp META_JS -- so the panel keeps its width)
    __renderActiveTab();
  });

// Track manual resizes (native CSS `resize:both` drag handle) so the
// metadata-tab auto-widen above never fights a size the user picked.
(function() {
  var panel = document.getElementById('statsPanel');
  if (!panel || typeof ResizeObserver === 'undefined') return;
  var first = true;
  var ro = new ResizeObserver(function() {
    if (first) { first = false; return; }
    window.__statsPanelUserResized = true;
  });
  ro.observe(panel);
})();
});

document.querySelectorAll('.statsAreaBtn').forEach(function(btn) {
  btn.addEventListener('click', function() {
    window.__statsArea = btn.dataset.area;
    document.querySelectorAll('.statsAreaBtn').forEach(function(b) { b.classList.remove('active'); });
    btn.classList.add('active');
    __renderActiveTab();
  });
});

document.querySelectorAll('.statsParamBtn').forEach(function(btn) {
  btn.addEventListener('click', function() {
    window.__discParam = btn.dataset.param;
    document.querySelectorAll('.statsParamBtn').forEach(function(b) { b.classList.remove('active'); });
    btn.classList.add('active');
    renderDiscretization();
  });
});

// One pair of handlers for BOTH axis-toggle curves (stop_score, access).
Object.keys(__discAxisGroups).forEach(function(key) {
  var g = __discAxisGroups[key];
  document.getElementById(g.selectId).addEventListener('change', function(e) {
    g.axis = e.target.value;
    // Switching axes swaps which variable is free vs fixed -- reset the
    // fixed-slider value to the new axis's own default rather than keeping a
    // now-differently-scaled number (e.g. a headway value of 45 makes no
    // sense as a leftover "speed" slider position after switching).
    g.other = __discAxisDefault(g.defs[g.axis]);
    renderDiscretization();
  });
  document.getElementById(g.sliderId).addEventListener('input', function(e) {
    var axisDef = g.defs[g.axis];
    var raw = parseFloat(e.target.value);
    // The slider's own value is a RAW track position when the axis declares
    // a non-linear mapping (see `__speedSliderRaw`), not the km/h the
    // formula takes -- so it always goes through `toValue` here.
    g.other = axisDef.sliderRaw ? axisDef.sliderRaw.toValue(raw) : raw;
    document.getElementById(g.valueId).textContent = g.other.toFixed(1) + (axisDef.otherUnit || '');
    renderDiscretization();
  });
});


// One Area for the whole map: the main Area selectors of every tab and the download scope always show the same area (the Ranking tab of a list of places follows it: `window.__setArea`, `__currentArea`)
// (the "compare with" selectors keep their own); the drawn outlines follow it (see `window.__applyAreaOutlines`).
(function() {
  var ids = ['distAreaSelect', 'potAreaSelect', 'corAreaSelect', 'legendAreaSelect', 'dlScopeSelect'], busy = false;
  function setAll(val, srcId) {
    if (busy) return; busy = true;
    window.__currentArea = val;
    ids.forEach(function(id) {
      var el = document.getElementById(id);
      if (!el || id === srcId || el.value === val) return;
      if (!Array.prototype.some.call(el.options, function(o) { return o.value === val; })) return;
      el.value = val; el.dispatchEvent(new Event('change', {bubbles: true}));
    });
    if (window.__applyAreaOutlines) window.__applyAreaOutlines(val);
    if (window.__refreshTopBar) window.__refreshTopBar();
    var __lg = document.getElementById('legendAreaSelect');   // the legend only offers UN / Official
    if (__lg) { var __g = (val === 'official' || val === 'municipality') ? 'official' : 'metro'; if (__lg.value !== __g) __lg.value = __g; }
    busy = false;
  }
  ids.forEach(function(id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener('change', function() { setAll(el.value, id); });
  });
  window.__setArea = function(v) { setAll(v, null); };
})();

// The score at the top follows the Area and the aggregation method (mean / median) chosen in the legend and the stats panel.
window.__areaScore = function() {
  try {
    var d = getStatsData(window.__currentArea || 'metro', '');
    if (!d || !d.level_of_service) return null;
    var wc = window.__rkWeight || 'population';   // the weight column of the Ranking tab
    var w = (wc && wc !== 'none' && d[wc]) ? d[wc] : (wc === 'none' ? d.level_of_service.map(function() { return 1; }) : (d.population || null));
    if (!w) return null;
    var v = (window.__aggMethod === 'median') ? __weightedMedian(d.level_of_service, w) : __weightedMean(d.level_of_service, w);
    return (v == null || isNaN(v)) ? null : v;
  } catch (e) { return null; }
};
(function() {
  var aggIds = ['distAggSelect'], busy = false;
  window.__aggMethod = 'mean';
  window.__setAggMethod = function(m) { window.__aggMethod = m; top(); };   // the Ranking tab of a list of places sets it
  function top() { if (window.__refreshTopBar) window.__refreshTopBar(); }
  aggIds.forEach(function(id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener('change', function() {
      if (busy) return; busy = true; window.__aggMethod = el.value;
      aggIds.forEach(function(o) { var e2 = document.getElementById(o); if (e2 && e2 !== el && e2.value !== el.value) { e2.value = el.value; e2.dispatchEvent(new Event('change', {bubbles: true})); } });
      busy = false; top();
    });
  });
  var n = 0, t = setInterval(function() { top(); if (window.__areaScore() != null || ++n > 60) clearInterval(t); }, 1000);   // once the area data has loaded
})();


// Main Area / Scenario selectors, compare selectors (a change made by the user sticks) and the compare checkbox of every tab.
[['dist', renderDistribution], ['pot', renderPotential], ['cor', renderCorrelation]].forEach(function(pair) {
  var prefix = pair[0], render = pair[1];
  ['AreaSelect', 'ScenarioSelect'].forEach(function(n) {
    var el = __ctl(prefix, n);
    if (el) el.addEventListener('change', function(e) {
      if (e.isTrusted && n === 'ScenarioSelect') el.dataset.userSet = '1';
      window.__statsArea = __mainArea(prefix); __syncCompareDefaults(prefix, false); render();
    });
  });
  ['CompareAreaSelect', 'SecondaryScenarioSelect', 'ComparePlaceSelect', 'OverlaySelect'].forEach(function(n) {
    var el = __ctl(prefix, n);
    if (el) el.addEventListener('change', function(e) {
      if (e.isTrusted) el.dataset.userSet = '1';
      var ar = __ctl(prefix, 'CompareAreaSelect'); if (n === 'ComparePlaceSelect' && ar && !ar.dataset.userSet) ar.value = el.value ? __mainArea(prefix) : __otherArea(prefix);   // another place: the same kind of area
      render();
    });
  });
  var en = __ctl(prefix, 'CompareEnable');
  if (en) en.addEventListener('change', function() {
    if (en.checked) {
      ['CompareAreaSelect', 'SecondaryScenarioSelect', 'ComparePlaceSelect', 'OverlaySelect'].forEach(function(n) { var el = __ctl(prefix, n); if (el) delete el.dataset.userSet; });
      __syncCompareDefaults(prefix, true);
    }
    render();
  });
});
var __distMainEl = document.getElementById('distMainSelect');
if (__distMainEl) __distMainEl.addEventListener('change', function() { __syncCompareDefaults('dist', false); });

document.getElementById('distOverlaySelect').addEventListener('change', renderDistribution);
document.getElementById('distMainSelect').addEventListener('change', renderDistribution);
document.getElementById('distSecondaryScenarioSelect').addEventListener('change', renderDistribution);
document.getElementById('distAggSelect').addEventListener('change', renderDistribution);
document.getElementById('distBySelect').addEventListener('change', renderDistribution);

document.getElementById('regFieldSelect').value = __PY_18__;
if (!__PY_19__ && window.__refreshR2Order) {
  window.__refreshR2Order();
  var __bestReg = (window.__r2Order || []).filter(function(f) { return Array.prototype.some.call(document.getElementById('regFieldSelect').options, function(o) { return o.value === f; }); })[0];
  if (__bestReg) document.getElementById('regFieldSelect').value = __bestReg;
}

// --- "Compare with" popover wiring (item 1 redesign, 2026-08-19): each tab's
// popover button toggles ONLY its own popover (closing any other open one,
// so at most one is visible at a time); any change inside an OPEN popover's
// selects re-renders that tab exactly like the old flat selects did (the
// select element ids are unchanged, so this is on TOP of the listeners
// above, not a replacement for them -- the new area/place selects need their
// own listeners since they didn't exist before).
document.querySelectorAll('.compareWithBtn').forEach(function(btn) {
  btn.addEventListener('click', function(e) {
    e.stopPropagation();
    var targetId = btn.getAttribute('data-target');
    document.querySelectorAll('.compareWithPopover').forEach(function(p) {
      p.style.display = (p.id === targetId && p.style.display === 'none') ? 'block' : 'none';
    });
  });
});
// The "Compare with" button shows, very briefly, what is selected in its popover: scenario · place · area.
function __updateCompareButtons() {
  document.querySelectorAll('.compareWithBtn').forEach(function(btn) {
    var prefix = (btn.getAttribute('data-target') || '').replace('ComparePopover', ''), parts = [];
    function txt(id) { var el = document.getElementById(id); return (el && el.selectedIndex >= 0) ? el.options[el.selectedIndex].text.trim() : ''; }
    var scen = txt(prefix + 'SecondaryScenarioSelect'), place = txt(prefix + 'ComparePlaceSelect'), area = txt(prefix + 'CompareAreaSelect');
    if (place) parts.push(place); if (area) parts.push(area); if (scen && scen !== 'Base') parts.push(scen); if (!(document.getElementById(prefix + 'CompareEnable') || {}).checked) parts = [];
    var span = btn.querySelector('.cmpSel'); if (!span) return;
    var t = parts.length ? ': ' + parts.join(' · ') : '';
    if (span.textContent !== t) span.textContent = t;
  });
}
document.addEventListener('change', function() { setTimeout(__updateCompareButtons, 0); });
setInterval(__updateCompareButtons, 1000);   // the selectors are also set by code (they follow the main Area / Scenario), which fires no change event
__updateCompareButtons();
document.addEventListener('click', function() {
  document.querySelectorAll('.compareWithPopover').forEach(function(p) { p.style.display = 'none'; });
});
document.querySelectorAll('.compareWithPopover').forEach(function(p) {
  p.addEventListener('click', function(e) { e.stopPropagation(); });
});
var __compareAreaHandlers = {
  distCompareAreaSelect: renderDistribution,
  potCompareAreaSelect: renderPotential,
  corCompareAreaSelect: renderCorrelation
};
var __comparePlaceHandlers = {
  distComparePlaceSelect: renderDistribution,
  potComparePlaceSelect: renderPotential,
  corComparePlaceSelect: renderCorrelation
};
Object.keys(__compareAreaHandlers).forEach(function(id) {
  var el = document.getElementById(id);
  if (el) el.addEventListener('change', __compareAreaHandlers[id]);
});
Object.keys(__comparePlaceHandlers).forEach(function(id) {
  var el = document.getElementById(id);
  if (el) el.addEventListener('change', __comparePlaceHandlers[id]);
});

// PHASE 4 (scenario editor): publish the formula mirrors + the weighted-mean
// helper as `window` properties. Everything in this file is emitted INSIDE a
// `window.addEventListener('load', function() { ... })` closure, so these
// function declarations are local to it and are NOT reachable from the
// editor's own separate `load` closure (the same cross-script scoping trap
// `__fmtLegendNum` documents). The editor's access recompute reuses these
// exact functions rather than defining a second copy of the same formulas.
window.__jsSpeedScore = __jsSpeedScore;
window.__jsFrequencyScore = __jsFrequencyScore;
window.__jsMrCv = __jsMrCv;
window.__jsMrcScore = __jsMrcScore;
window.__jsWalkDecay = __jsWalkDecay;
window.__jsStopScore = __jsStopScore;
window.__jsModeScores = window.__disc.mrMode;
window.__jsWeightedMean = __weightedMean;
// Test/automation hook -- getStatsData is otherwise local to this closure
// (see the comment above), the same reason __jsStopScore etc. are published.
window.__getStatsData = getStatsData;
window.__renderActiveTab = __renderActiveTab;
// Item 5: the hexagon/circle style functions (`_H3_OVERRIDE_LOOKUP_JS`, a
// different injected <script>) reuse these exact H3-parent helpers to roll
// the editor's per-cell overrides up to whatever resolution is currently on
// screen -- same cross-script `window` publication pattern as the rest of
// this block.
window.__h3ToParent = __h3ToParent;
window.__h3Resolution = __h3Resolution;
