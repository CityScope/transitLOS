
window.__enablePlaceComparison = __PY_0__;
window.__hasMultiArea = __PY_1__;
window.__statsArea = 'metro';
/* The statistics of the other areas are separate files (results/stats_<area>.js, listed in window.__statsAreaFiles): the page starts with the first area only and loads the others the first time they are asked for. */
window.__statsLoading = window.__statsLoading || {};
window.__ensureStatsArea = function(area) {
  var f = (window.__statsAreaFiles || {})[area];
  if (!f || (window.__statsData || {})[area] || window.__statsLoading[area]) return false;
  window.__statsLoading[area] = true;
  var sc = document.createElement('script');
  sc.src = f;
  var done = function() { delete window.__statsLoading[area]; try { window.dispatchEvent(new Event('statsarealoaded')); if (typeof __renderActiveTab === 'function') __renderActiveTab(); } catch (e) {} };
  sc.onload = done; sc.onerror = function() { delete window.__statsLoading[area]; delete window.__statsAreaFiles[area]; };
  document.head.appendChild(sc);
  return true;
};
// The place-rank-only page (combined map) does not ship the popup helper script that defines __fieldLabelsFor; fall back to raw names.
if (typeof __fieldLabelsFor === 'undefined') { window.__fieldLabelsFor = function(fields) { var o = {}; fields.forEach(function(f) { o[f] = f; }); return o; }; }
window.__statsTab = __PY_2__;
// The MAIN column always follows the editor's active scenario (i.e. plain
// `getStatsData(area)`, no override) -- there is no independent "main
// scenario" state here anymore.
//
// Each tab's OWN "Compare with scenario" <select>
// (distSecondaryScenarioSelect/regSecondaryScenarioSelect/anovaSecondaryScenarioSelect)
// is read directly at render time instead of through one shared global --
// 'none' (the default, item 4's fix) means "no secondary series at all", ''
// means the explicit baseline/current network, and any other string names a
// scenario to pull recomputed level_of_service values for. See getStatsData's
// `scenario` param and `__secondaryScenarioValue` below.

//__FM__num#0
//__FM__math#0
function __accessBin(s) {
  // 2026-09-23: level_of_service is now stored on a 0-100 scale (was 0-1) --
  // bin edges rescaled to match `code.stats.access_distribution`.
  if (s <= 1e-7) return 0;
  var upper = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100.0001];
  for (var i = 0; i < upper.length; i++) { if (s <= upper[i] + 1e-7) return i + 1; }
  return upper.length;
}
var __binLabels = ['0', '0-10', '10-20', '20-30', '30-40', '40-50', '50-60', '60-70', '70-80', '80-90', '90-100'];

// Regression/R^2/ANOVA read `window.__statsData[area]` through this helper
// instead of directly, so a scenario that has been Computed at least once
// can swap in recomputed per-cell level_of_service values without touching the
// baked-in baseline blob itself. equity_flag/development percentages are
// NOT read through this path (see `_development_style_js`'s consumer and
// the distribution tab, both of which still read `window.__statsData`
// directly) -- they stay static regardless of any scenario edit, per spec.
//
// A scenario counts as "active and computed" once its Compute has
// succeeded at least once; a scenario edited again without re-pressing
// Compute still shows the last computed numbers (same staleness tolerance
// the summary bar's own `stale` badge already communicates elsewhere in the
// UI) rather than silently reverting to the baseline blob.
// H3 index bit layout (v3/v4, unchanged across resolutions): bit63 reserved,
// bits62-59 mode, bits58-56 reserved, bits55-52 resolution, bits51-45 base
// cell, then 15 x 3-bit digit groups (res1's digit at bits44-42 down to
// res15's at bits2-0; digits past a cell's own resolution are already
// 0b111/"unused"). Converting a *child* cell to its *coarser* ancestor
// needs no lookup table -- overwrite the resolution field and force every
// digit group between the new (coarser) resolution and the old one to
// 0b111, leaving the shared path prefix untouched. This is exactly libh3's
// own `cellToParent` algorithm; ported here (rather than pulled in as a
// dependency) for the same reason the population-chunk partition key is a
// plain degree grid and not an H3 parent -- see PHASE 4's own comment in
// `_editor_js`.
//__FM__h3#0

// Regression/R^2/ANOVA read `window.__statsData[area]` through this helper
// instead of directly, so a scenario that has been Computed at least once
// can swap in recomputed per-cell level_of_service values without touching the
// baked-in baseline blob itself. equity_flag/development percentages are
// NOT read through this path (see `_development_style_js`'s consumer and
// the distribution tab, both of which still read `window.__statsData`
// directly) -- they stay static regardless of any scenario edit, per spec.
//
// A scenario counts as "active and computed" once its Compute has
// succeeded at least once; a scenario edited again without re-pressing
// Compute still shows the last computed numbers (same staleness tolerance
// the summary bar's own `stale` badge already communicates elsewhere in the
// UI) rather than silently reverting to the baseline blob.
//
// The stats grid's own `h3_cell` rows are a much coarser H3 resolution than
// the recompute's per-cell overrides (population chunks are `PC.res`, e.g.
// 11, for a fine-grained what-if buffer; the stats grid is aggregated for a
// stable regression sample size) -- a direct id-for-id join would silently
// match nothing. Overrides are instead rolled up to each stats row's own
// resolution as a population-weighted mean before joining.
function __statsReservedName() {
  return ((window.__editParams || {}).scenarios || {}).reserved_current_name || 'current';
}


// ---- per-tab main controls (Area / Scenario) and the "Compare with" control (enable checkbox + Column / Scenario / Area / Place) ----
//__FM__compare#0
// What a statistics table carries beside its columns (`correlation`, `equity_curve`): that of the area on show, where the page changes the area with the place in view (`__scopeData`).
function __areaTable(area) { return (window.__scopeData && window.__scopeData(area)) || (window.__statsData || {})[area] || {}; }
function __mainArea(prefix) { var el = __ctl(prefix, 'AreaSelect'); return (el && el.value) ? el.value : 'metro'; }
function __mainScenario(prefix) { var el = __ctl(prefix, 'ScenarioSelect'); return el ? el.value : undefined; }
function __mainData(prefix) { return getStatsData(__mainArea(prefix), __mainScenario(prefix)); }
function __compareOn(prefix) { if (window.__scopeActive && window.__scopeCompareOn) return !!window.__scopeCompareOn(); var el = __ctl(prefix, 'CompareEnable'); return !!(el && el.checked); }
// The place this page is showing (`<place>/map.html`), '' when it is not one of the roster's places.
function __currentPlaceKey() {
  try {
    // combined (multi-place) page: the place currently shown in its map frame
    if (typeof currentKey !== 'undefined' && currentKey) return currentKey;
    var parts = window.location.pathname.split('/').filter(Boolean);
    var keys = (typeof CS_PLACE_MANIFEST !== 'undefined' ? CS_PLACE_MANIFEST : []).map(function(c) { return c.key; });
    for (var i = parts.length - 1; i >= 0; i--) if (keys.indexOf(parts[i]) >= 0) return parts[i];
  } catch (e) {}
  return '';
}
//__FM__compare#1
// The area a comparison starts with: the urban core for the metropolitan area, else the metropolitan area.
function __otherArea(prefix) {
  var main = __mainArea(prefix), el = __ctl(prefix, 'CompareAreaSelect'), want = main === 'metro' ? 'core' : 'metro';
  return el && __hasOption(el, want) ? want : main;
}
// Whether the two sides of a comparison are different things; the same area twice draws nothing.
function __compareDiffers(prefix) {
  if (window.__scopeActive) return window.__scopeLabel('core') !== window.__scopeLabel('metro') || (__ctl(prefix, 'SecondaryScenarioSelect') || {}).value !== (__mainScenario(prefix) || '');
  var place = (__ctl(prefix, 'ComparePlaceSelect') || {}).value || '', area = (__ctl(prefix, 'CompareAreaSelect') || {}).value || __mainArea(prefix), scen = (__ctl(prefix, 'SecondaryScenarioSelect') || {}).value || '';
  return (!!place && place !== __currentPlaceKey()) || area !== __mainArea(prefix) || scen !== (__mainScenario(prefix) || '');
}
//__FM__compare#2
function __sideLabels(prefix) {   // what tells the two sides apart: the place, else the area, else the scenario
  var text = function(n) { var e = __ctl(prefix, n); return e && e.selectedIndex >= 0 ? e.options[e.selectedIndex].text.trim() : ''; };
  if (window.__scopeActive) return [window.__scopeLabel('metro'), window.__scopeLabel('core')];
  var ps = __ctl(prefix, 'ComparePlaceSelect'), other = ps && ps.value && ps.value !== __currentPlaceKey(), a = [], b = [];
  if (other) { a.push(ps.options[0].text); b.push(text('ComparePlaceSelect')); }
  if (!other || text('AreaSelect') !== text('CompareAreaSelect')) { a.push(text('AreaSelect')); b.push(text('CompareAreaSelect')); }
  if ((__ctl(prefix, 'SecondaryScenarioSelect') || {}).value !== (__mainScenario(prefix) || '')) { a.push(text('ScenarioSelect') || 'Base'); b.push(text('SecondaryScenarioSelect')); }
  return [a.join(' \u00b7 '), b.join(' \u00b7 ')];
}
//__FM__compare#3
// Compare selectors follow the main ones until the user changes them (re-synced whenever the comparison is switched on).
function __syncCompareDefaults(prefix, force) {
  var sync = function(id, value) {
    var el = document.getElementById(id);
    if (!el || value === undefined || value === null) return;
    if ((force || !el.dataset.userSet) && __hasOption(el, value)) el.value = value;
  };
  sync(prefix + 'CompareAreaSelect', window.__comparePlace(prefix) ? __mainArea(prefix) : __otherArea(prefix));   // another place: the same kind of area
  var ms = __mainScenario(prefix); sync(prefix + 'SecondaryScenarioSelect', ms === undefined ? '' : ms);
  sync(prefix + 'ComparePlaceSelect', __currentPlaceKey());
  if (prefix === 'dist') { var mf = document.getElementById('distMainSelect'); if (mf) sync('distOverlaySelect', mf.value); }
}
// The main Scenario follows the editor's active scenario (top bar) until the user picks one in the tab.
function __followEditorScenario(prefix) {
  var el = __ctl(prefix, 'ScenarioSelect');
  if (!el || el.dataset.userSet) return;
  var ed = window.__editor, act = ed && ed.state && ed.state.activeScenario;
  var v = (!act || act === __statsReservedName()) ? '' : act;
  if (__hasOption(el, v)) el.value = v;
}

// `scenario` is an explicit override, used only when resolving the stats
// panel's OPTIONAL SECONDARY column (see `__secondaryScenarioData` below) --
// '' or the reserved name both mean "baseline", any other string names a
// scenario to pull recomputed level_of_service values for REGARDLESS of which
// scenario happens to be active in the editor panel right now. Omitting
// `scenario` entirely (undefined) preserves the original behavior of
// following the editor's own active scenario -- the MAIN column always
// calls `getStatsData(area)` with just one argument for exactly this reason.
function getStatsData(area, scenario) {
  var base = (window.__scopeData ? window.__scopeData(area) : window.__statsData[area]);
  if (!base && window.__ensureStatsArea) window.__ensureStatsArea(area);   // an area not loaded yet: its file is fetched, the tab draws again when it arrives
  if (window.__scopeNoEdits && window.__scopeNoEdits(area)) return base;  // nation scope: no edit mode
  try {
    var ed = window.__editor;
    if (!ed || !base || !base.h3_cell || !base.h3_cell.length) return base;
    var reserved = __statsReservedName();
    var st = ed.state;
    var explicit = (scenario !== undefined);
    var name = explicit ? scenario : (st && st.activeScenario);
    if (!name || name === reserved) return base;
    var lc;
    if (explicit && st && name !== st.activeScenario) {
      // A scenario other than the editor's currently-active one: only its
      // own last successful Compute (if any) counts, via the per-scenario
      // cache -- `ed.lastCompute()` always reflects whichever scenario was
      // active when Compute was last pressed, which may be a different one.
      lc = ed.computeResultForScenario ? ed.computeResultForScenario(name) : null;
    } else {
      lc = ed.lastCompute && ed.lastCompute();
    }
    if (!lc || !lc.ok || !lc.h3AccessOverrides) return base;
    var overrides = lc.h3AccessOverrides;    // childH3 -> {access, population}
    var baseRes = __h3Resolution(base.h3_cell[0]);

    // The overrides only cover the buffer around the scenario's stations --
    // a small, population-biased subset of each coarse parent cell's
    // children -- so REPLACING a parent's level_of_service with the touched
    // subset's own mean would be wrong (it silently drops every untouched
    // child, which can swing the parent's value either direction regardless
    // of whether the edit actually helped). Instead, roll up each touched
    // child's (new - old) *gain*, population-weighted, and add that as a
    // delta against the parent's own already-population-weighted baseline
    // level_of_service -- exactly the same "gain x population, divided by total
    // population" identity `computeAccess` already uses for the metro-wide
    // summary bar's `new_access`, just applied per stats-grid cell instead
    // of over the whole study area.
    var deltaPop = {};
    for (var childId in overrides) {
      var ov = overrides[childId];
      var pop = (ov.population != null && isFinite(ov.population) && ov.population >= 0) ? ov.population : 0;
      if (ov.access == null || !isFinite(ov.access) || ov.gainBase == null || !isFinite(ov.gainBase)) continue;
      var parentId = __h3ToParent(childId, baseRes);
      deltaPop[parentId] = (deltaPop[parentId] || 0) + (ov.access - ov.gainBase) * pop;
    }

    var ids = base.h3_cell, oldAccess = base.level_of_service, pops = base.population;
    var newAccess = null;
    for (var i = 0; i < ids.length; i++) {
      var dp = deltaPop[ids[i]];
      var totalPop = pops ? pops[i] : null;
      if (dp && totalPop != null && isFinite(totalPop) && totalPop > 0) {
        var rolled = Math.max(0, Math.min(100, oldAccess[i] + dp / totalPop));  // level_of_service is 0-100
        if (rolled !== oldAccess[i]) {
          if (!newAccess) newAccess = oldAccess.slice();
          newAccess[i] = rolled;
        }
      }
    }
    if (!newAccess) return base;
    var clone = {};
    for (var k in base) clone[k] = base[k];
    clone.level_of_service = newAccess;
    return clone;
  } catch (e) {
    return base;
  }
}

//__FM__math#1

// Reads a "Compare with scenario" <select>'s current value. 'none' (the
// default, item 4's fix) means "no secondary series" -- distinct from ''
// (baseline) and from any real scenario name -- so it's checked separately
// from just falsiness (`''` is a legitimate, selectable choice).
function __secondaryScenarioValue(selId) {
  var prefix = __comparePrefix(selId);
  if (!__compareOn(prefix)) return 'none';
  if (window.__scopeActive && !window.__scopeCompareOn()) return 'none';
  var sel = document.getElementById(selId);
  return sel ? sel.value : '';
}

// Cross-place secondary-series cache: key -> fetched `results/stats_data.json`
// payload (`{metro:{...}, core:{...}}`), `null` while a fetch is pending,
// absent before the first request. Same relative-sibling-path fetch pattern
// as the Place-rank tab's `__fetchPlaceRank`, but per-place/on-demand instead
// of fetching the whole roster up front (a "Compare with" popover only ever
// needs the ONE place a user picks).
var __placeCompareCache = {};
function __placeCompareData(placeKey, area) {
  if (!(placeKey in __placeCompareCache)) {
    __placeCompareCache[placeKey] = null;
    // 2026-09-02 (re-adding the per-tab "Compare with place" control this
    // fetch already supported, per explicit user request -- see
    // `_compare_with_control_html`'s own comment): was hardcoded `'../'`,
    // correct for a per-city `map.html` (one level below its siblings) but
    // WRONG for `code.combined_map`'s page (lives at the CS_transitLOS
    // ROOT, directly alongside every city directory, no `../` needed) --
    // exactly the same city-root-vs-per-city-subdir distinction
    // `place_rank_fetch_prefix` already exists to handle for the Place-rank
    // tab's own fetches (`__fetchAllPlaceRankData`), reused here instead of
    // a second hardcoded assumption.
    fetch(__PY_3__ + placeKey + '/results/stats_data.json')
      .then(function(resp) { return resp.ok ? resp.json() : null; })
      .catch(function() { return null; })
      .then(function(json) {
        __placeCompareCache[placeKey] = json || false;
        __renderActiveTab();
      });
    return null;
  }
  var cached = __placeCompareCache[placeKey];
  if (!cached) return null;
  return cached[area] || cached.metro || null;
}

// The prefix a "Compare with" popover's element ids share, e.g.
// 'distSecondaryScenarioSelect' -> 'dist'.
function __comparePrefix(selId) {
  return selId.replace('SecondaryScenarioSelect', '');
}

// Data for the OPTIONAL secondary series chosen in a tab's "Compare with"
// popover, or null when nothing applicable is selected yet. Precedence: an
// explicit "Place" selection wins over "Scenario" (a cross-place series is
// necessarily the OTHER place's baseline network, not a scenario on THIS
// place's editor) -- both read the popover's own "City core / metro area"
// sub-select when present, falling back to the main panel's current area.
function __secondaryScenarioData(selId) {
  var prefix = __comparePrefix(selId);
  if (!__compareOn(prefix) || !__compareDiffers(prefix)) return null;
  var scenSel = document.getElementById(selId), scen = scenSel ? scenSel.value : '';
  if (window.__scopeActive) return getStatsData('core', scen);          // nationwide map: compare scope picked in the scope bar
  var areaSel = __ctl(prefix, 'CompareAreaSelect'), area = areaSel ? areaSel.value : __mainArea(prefix);
  var placeSel = __ctl(prefix, 'ComparePlaceSelect'), placeKey = placeSel ? placeSel.value : '';
  if (placeKey && placeKey !== __currentPlaceKey()) { var other = __placeCompareData(placeKey, area); return scen === 'With edits' && window.__scoreCustomOf ? window.__scoreCustomOf(placeKey, area, other) : other; }   // Custom: that place's own edits, else its base
  return getStatsData(area, scen);
}

// 2026-09-23 addition (verbatim user request, item 3: Distribution's own
// "Compare with" Column select should list THAT place's own columns when a
// Place is picked, not stay stuck on this map's own columns). `null`
// placeKey (this place's own default) restores the original build-time
// option list, captured once on first call. A real placeKey reuses
// `__placeCompareData` -- the exact same cross-place `stats_data.json`
// fetch/cache every other "Compare with place" lookup already goes
// through -- so a place still mid-fetch just leaves the select as-is for
// this pass; `__placeCompareData`'s own resolve handler already calls
// `__renderActiveTab()`, which re-enters `renderDistribution()` (and thus
// this function) once the data lands.
// The key of the other place a tab compares with, '' when it compares areas or scenarios of this one (or nothing).
window.__comparePlace = function(prefix) {
  var el = __compareOn(prefix) && !window.__scopeActive ? __ctl(prefix, 'ComparePlaceSelect') : null, key = el ? el.value : '';
  return key && key !== __currentPlaceKey() ? key : '';
};
// Whether a column can be compared: both sides have it, and its name belongs to a naming both share: the worldwide names for places of two countries, also the names of the country for two
// places of one. The columns are not limited to the simplified census.
window.__compareHas = function(prefix, col) {
  if (!__compareOn(prefix)) return true;
  if (window.__scopeActive) return !window.__colTierOf || window.__colTierOf(col) !== 'local' || !window.__scopeSameState || window.__scopeSameState();
  var key = window.__comparePlace(prefix);
  if (!key) return true;                                          // the same place: the same names
  var area = (__ctl(prefix, 'CompareAreaSelect') || {}).value || __mainArea(prefix), other = __placeCompareData(key, area), main = __mainData(prefix);
  if (!other || !main) return true;                               // still loading
  if (!(col in other) || !(col in main)) return false;
  var names = (window.__scorePlaceNames && window.__scorePlaceNames(key, area)) || {}, tier = (names.not_worldwide || {})[col];
  return !tier || (tier === 'country' && (names.same_country || []).indexOf(__currentPlaceKey()) >= 0);
};
var __distOwnOverlayOptionsHtml = null;
function __rebuildDistColumnOptions(placeKey, area) {
  var sel = document.getElementById('distOverlaySelect');
  if (!sel) return;
  if (__distOwnOverlayOptionsHtml === null) __distOwnOverlayOptionsHtml = sel.innerHTML;
  if (!placeKey) {
    if (sel.innerHTML !== __distOwnOverlayOptionsHtml) sel.innerHTML = __distOwnOverlayOptionsHtml;
    return;
  }
  var data = __placeCompareData(placeKey, area);
  if (!data) return; // still loading -- __renderActiveTab() re-runs this once it resolves
  if (!data.population) return;
  var own = document.createElement('select'); own.innerHTML = __distOwnOverlayOptionsHtml;
  var keys = [].map.call(own.options, function(o) { return o.value; }).filter(function(k) { return k && window.__compareHas('dist', k); });   // the counts of this place that the other has too
  if (!keys.length) return;
  var prev = sel.value;
  var __distLabels = __fieldLabelsFor(keys);
  sel.innerHTML = keys.map(function(k) { return '<option value="' + k + '">' + __distLabels[k] + '</option>'; }).join('');
  sel.value = (keys.indexOf(prev) !== -1) ? prev : (keys.indexOf((document.getElementById('distMainSelect') || {}).value) !== -1 ? document.getElementById('distMainSelect').value : keys[0]);
}

//__FM__distribution#0
//__FM__distribution#1
//__FM__distribution#2

function renderDistribution() {
  // 2026-09-23 fix (verbatim user request: "the list of columns should
  // change when user changes the place on the lower dropout box") -- rebuild
  // `distOverlaySelect`'s own option list from whichever place is currently
  // picked BEFORE reading its `.value` below, so a place switch is reflected
  // immediately (or as soon as that place's `stats_data.json` finishes
  // fetching -- see `__rebuildDistColumnOptions`, which reuses
  // `__placeCompareData`'s cache/re-render-on-resolve mechanism, same one
  // the Place-rank tab and every other cross-place "Compare with" lookup
  // already use).
  var __distPlaceSelForCols = document.getElementById('distComparePlaceSelect');
  __rebuildDistColumnOptions((__distPlaceSelForCols && __distPlaceSelForCols.value !== __currentPlaceKey()) ? __distPlaceSelForCols.value : '', (__ctl('dist', 'CompareAreaSelect') || {}).value || __mainArea('dist'));
  // Main column: always the active scenario, exactly like every other panel
  // that reads `window.__statsData` -- no override here.
  var data = __mainData('dist');
  if (!data) return;   // the data of this area has not arrived yet
  __fillByColumn('distBySelect', __mainArea('dist'));
  var byField = (document.getElementById('distBySelect') || {}).value || 'level_of_service';
  if (window.__comparePlace('dist') && !window.__compareHas('dist', byField)) byField = 'level_of_service';
  var byLabel = byField === 'level_of_service' ? 'level of service' : __fieldLabel(byField);
  var mainField = document.getElementById('distMainSelect').value;
  var overlayField = document.getElementById('distOverlaySelect').value;
  var scenSel = __secondaryScenarioValue('distSecondaryScenarioSelect');
  var score = data[byField] || data.level_of_service, pop = data[mainField] || [];
  // Another column than the level of service: eleven bins of equal width between its 2nd and 98th percentile of the people (the ends take what lies beyond).
  var binOf = __accessBin, binLabels = __binLabels;
  if (byField !== 'level_of_service') {
    var __bins = __quantileBins(score, pop, 11); binOf = __bins.binOf; binLabels = __bins.labels;
  }
  var mainLabel = __fieldLabel(mainField);

  // "Compare with column" and "Compare with scenario" TOGETHER define at
  // most ONE secondary series, not two independent ones: the column picker
  // says which field the secondary series reads, the scenario picker says
  // which scenario it reads that field from, and each defaults
  // independently to "same as main" when left at None/none --
  //   - column left at None  -> secondary series uses mainField (so a
  //     scenario-only comparison shows the SAME column from a different
  //     scenario, matching how regression/ANOVA's secondary-scenario
  //     control works).
  //   - scenario left at none -> secondary series uses the active scenario
  //     (so a column-only comparison shows a different column from the
  //     SAME scenario's own level_of_service axis).
  // A secondary series exists iff at least one of the two pickers is set;
  // if BOTH are left at their defaults there is no secondary series at all.
  var distPlaceSel = document.getElementById('distComparePlaceSelect');
  var distPlaceKey = (distPlaceSel && distPlaceSel.value !== __currentPlaceKey()) ? distPlaceSel.value : '';
  var secField = overlayField !== 'none' ? overlayField : mainField;
  var hasSecondary = __compareOn('dist') && (__compareDiffers('dist') || secField !== mainField);
  var secData = hasSecondary ? (__compareDiffers('dist') ? __secondaryScenarioData('distSecondaryScenarioSelect') : data) : data;
  if (hasSecondary && secData && byField !== 'level_of_service' && !Array.isArray(secData[byField])) hasSecondary = false;   // the other place has no such column
  var sides = __sideLabels('dist'); if (secField !== mainField) sides = [sides[0] + ' \u00b7 ' + __fieldLabel(mainField), (__compareDiffers('dist') ? sides[1] : sides[0]) + ' \u00b7 ' + __fieldLabel(secField)];

  var popSums = new Array(11).fill(0);
  // `secData` can be null while a cross-place fetch (`__placeCompareData`) is
  // still in flight -- `__renderActiveTab()` re-runs once it resolves, so
  // treat "hasSecondary but no data yet" the same as "no secondary series"
  // for THIS render pass rather than throwing.
  var secSums = (hasSecondary && secData) ? new Array(11).fill(0) : null;
  var totalPop = 0, totalSec = 0;
  for (var i = 0; i < score.length; i++) {
    var s = score[i], p = pop[i];
    if (s == null || p == null || isNaN(s) || isNaN(p)) continue;
    var b = binOf(s);
    popSums[b] += p; totalPop += p;
  }
  if (secSums) {
    var secScore = secData[byField] || secData.level_of_service, secVals = secData[secField] || [];
    for (var j = 0; j < secScore.length; j++) {
      var ss = secScore[j], sv = secVals[j];
      if (ss == null || sv == null || isNaN(ss) || isNaN(sv)) continue;
      secSums[binOf(ss)] += sv; totalSec += sv;
    }
  }
  // 2026-09-24, explicit user request: the OVERALL city/place score (top-
  // center bar, see `__topBarScore`) is always a population-weighted MEAN,
  // never user-switchable -- but Distribution's own summary line (and
  // Place rank's ranking, see `placeRankAggSelect`) gets an explicit
  // "Aggregate" dropdown (`distAggSelect`, mean/median, defaulting to
  // mean) since a HISTOGRAM view is exactly where seeing the same number
  // both ways is useful. Label dynamic to whichever column is actually
  // driving the weight (`mainLabel`/`secLabel`), never hardcoded to
  // "Population".
  var distAggSel = document.getElementById('distAggSelect');
  var distAgg = distAggSel ? distAggSel.value : 'mean';
  var aggFn = (distAgg === 'median') ? __weightedMedian : __weightedMean;
  var weightedAccess = aggFn(score, pop);
  var weightedAccessSec = secSums ? aggFn(secData[byField] || secData.level_of_service, secData[secField]) : null;
  var aggWord = (distAgg === 'median') ? '-weighted median ' + byLabel + ': <b>' : '-weighted ' + byLabel + ': <b>';
  // 2026-09-25, explicit user request: one line per value -- a line break
  // before each "...-weighted level of service" reading, not the whole
  // summary crammed onto a single " | "-separated line.
  var summary = 'Total <span>' + mainLabel + '</span>: <b>' + __fmt(totalPop) + '</b><br>' +
    mainLabel + aggWord + weightedAccess.toFixed(1) + '</b>';
  if (weightedAccessSec != null) {   // two areas: a line each, in the colour of its bars
    summary = __sidesTable(sides, [totalPop, totalSec], [weightedAccess, weightedAccessSec], mainLabel, byLabel.charAt(0).toUpperCase() + byLabel.slice(1));
  }
  document.getElementById('distSummary').innerHTML = summary;

  var html = __distBars({labels: binLabels, sums: popSums, total: totalPop, secSums: secSums, totalSec: totalSec, colour: function(k) { return rdylgn(k / 10); }});
  document.getElementById('distBars').innerHTML = html;
}

function __weightedLinReg(xs, ys, ws) {
  var sx = [], sy = [], sw = [];
  for (var i = 0; i < xs.length; i++) {
    var x = xs[i], y = ys[i], w = ws ? ws[i] : 1;
    // Item 2 fix: `!x` already dropped a zero SELECTED-COLUMN (x) value from
    // both the fit and the plotted scatter (`fit.xs`/`fit.ys` feed
    // scatterAndFit directly) -- but `w <= 0` (was `w < 0`) is the actual
    // gap: a zero-population weight is a WorldPop/census nodata artifact,
    // not a legitimately-weighted real zero, and it used to slip through
    // (only strictly negative weights were rejected) contributing 0 to the
    // fit math while still inflating `n` and cluttering the scatter with a
    // point that has no real weight behind it.
    // 2026-09-25, explicit user request ("take away any cell with 0 level
    // of service... same for the more housing, more transit cells"): `y`
    // is level_of_service at every call site of this function (main
    // regression, its secondary-scenario/place comparison, AND the
    // more-housing/more-transit std-dotted-line mirror at `eqFit` below)
    // -- a LOS of exactly 0 is a real "no access at all" outlier that
    // shouldn't pull the fit (and therefore the equity-flag thresholds
    // derived from it), same spirit as the existing zero-x/zero-weight
    // exclusions just above.
    if (x == null || y == null || !x || !y || isNaN(x) || isNaN(y) || w == null || isNaN(w) || w <= 0) continue;
    sx.push(x); sy.push(y); sw.push(w);
  }
  // A handful of extreme x values (a few huge-density cells) used to dominate the fit and stretch the chart: the top 1% of x is left out.
  if (sx.length > 50) {
    var sorted = sx.slice().sort(function(a, b) { return a - b; });
    var cutoff = sorted[Math.floor(0.99 * (sorted.length - 1))];
    var kx = [], ky = [], kw = [];
    for (var q = 0; q < sx.length; q++) if (sx[q] <= cutoff) { kx.push(sx[q]); ky.push(sy[q]); kw.push(sw[q]); }
    sx = kx; sy = ky; sw = kw;
  }
  var n = sx.length;
  var distinctPts = {}, nDistinct = 0;   // a regression needs at least 5 different points
  for (i = 0; i < n; i++) { var kk = sx[i] + '|' + sy[i]; if (!distinctPts[kk]) { distinctPts[kk] = 1; nDistinct++; } }
  if (n < 2 || nDistinct < 5) return {slope: NaN, intercept: NaN, r2: NaN, n: n, xs: sx, ys: sy, ws: sw};
  var W = sw.reduce(function(a, b) { return a + b; }, 0);
  var xMean = 0, yMean = 0;
  for (i = 0; i < n; i++) { xMean += sw[i] * sx[i]; yMean += sw[i] * sy[i]; }
  xMean /= W; yMean /= W;
  var sxx = 0, sxy = 0;
  for (i = 0; i < n; i++) { sxx += sw[i] * Math.pow(sx[i] - xMean, 2); sxy += sw[i] * (sx[i] - xMean) * (sy[i] - yMean); }
  var slope = sxx > 0 ? sxy / sxx : NaN;
  var intercept = yMean - slope * xMean;
  var ssRes = 0, ssTot = 0;
  for (i = 0; i < n; i++) {
    var pred = slope * sx[i] + intercept;
    ssRes += sw[i] * Math.pow(sy[i] - pred, 2);
    ssTot += sw[i] * Math.pow(sy[i] - yMean, 2);
  }
  var r2 = ssTot > 0 ? 1 - ssRes / ssTot : NaN;
  return {slope: slope, intercept: intercept, r2: r2, n: n, xs: sx, ys: sy, ws: sw};
}

//__FM__math#2
function __secondaryScenarioLabel(sel) {
  return sel === '' ? 'Base' : sel === 'With edits' ? 'Custom' : sel;
}

// 2026-09-02 (fix alongside re-adding the "Compare with place" row --
// see `_compare_with_control_html`'s own comment): the secondary series'
// displayed label used to always be `__secondaryScenarioLabel(secSel)`,
// i.e. always describing a SCENARIO even when the secondary series is
// actually a whole different PLACE's baseline network -- summaries read as
// e.g. "none: R²=0.13" instead of "Concepción: R²=0.13".
// Mirrors `__secondaryScenarioData`'s own precedence (place wins over
// scenario) so the label always describes whichever source the number
// actually came from.
function __secondaryLabel(selId, sel) {
  // Short: only what DIFFERS from the main series (other place / other area / other scenario), e.g. "City core" or "Boston . With edits".
  var prefix = __comparePrefix(selId), parts = [];
  if (window.__scopeActive) {
    parts.push(window.__scopeLabel('core'));
  } else {
    var placeSel = __ctl(prefix, 'ComparePlaceSelect');
    if (placeSel && placeSel.value && placeSel.value !== __currentPlaceKey()) parts.push(placeSel.options[placeSel.selectedIndex].text);
    var areaSel = __ctl(prefix, 'CompareAreaSelect');
    if (areaSel && areaSel.value !== __mainArea(prefix)) parts.push(areaSel.options[areaSel.selectedIndex].text);
  }
  var mainScen = __mainScenario(prefix) || '';
  if ((sel || '') !== mainScen) parts.push(sel === '' ? 'Base' : sel === 'With edits' ? 'Custom' : sel);
  return parts.length ? parts.join(' · ') : 'Compare';
}

// Best-of-{raw, log} R^2 for one field -- exactly the choice renderRegression
// makes for the plotted fit, so a bar can never disagree with the headline
// R^2 shown above for the same variable.
function __bestR2(data, field) {
  var rawX = data[field];
  if (!rawX) return null;
  var rawFit = __weightedLinReg(rawX, data.level_of_service, data.population);
  var logFit = __weightedLinReg(
    rawX.map(function(v) { return (v != null && v > 0) ? Math.log(v) : null; }),
    data.level_of_service, data.population);
  var useLog = isFinite(logFit.r2) && (!isFinite(rawFit.r2) || logFit.r2 > rawFit.r2);
  var fit = useLog ? logFit : rawFit;
  return isFinite(fit.r2) ? {r2: fit.r2, useLog: useLog, n: fit.n} : null;
}

// Same bar visual language as renderAnova (label + value above a rounded
// track), minus the centered zero line: R^2 is one-directional, so the bar
// simply fills from the left. Non-positive fits are excluded outright rather
// than drawn as empty rows.
// R^2 order of every visible column for the active scope, recomputed whenever a column dropdown opens (so the dropdown order always
// equals the Regression tab's bars, even before that tab was ever rendered).
window.__refreshR2Order = function() {
  try {
    var data = __mainData('pot'), res = [];
    __anovaFields.forEach(function(field) {
      if (window.__colVisible && !window.__colVisible(field)) return;
      var hit = __bestR2(data, field);
      if (hit && hit.r2 > 0) res.push({field: field, r2: hit.r2});
    });
    res.sort(function(a, b) { return b.r2 - a.r2; });
    window.__r2Order = res.map(function(r) { return r.field; }).concat(__anovaFields.filter(function(f) { return !res.some(function(r) { return r.field === f; }); }));
  } catch (e) {}
};

var __anovaFields = __PY_4__;

// Sanctioned way for an OUTSIDE script to change the Regression/ANOVA
// variable list after the page has loaded. `__anovaFields` above is a
// plain `var` scoped to this whole block's own enclosing closure (the
// `window.addEventListener('load', ...)` callback `_stats_panel_js`
// wraps everything in) -- despite the `var` keyword, that makes it
// function-local, NOT a `window` property, so an external caller assigning
// `window.__anovaFields = [...]` creates an unrelated same-named global
// that `renderAnova`/`renderRegression` never read (a real bug found live:
// `CS_transitLOS/code/combined_map.py`'s per-city dynamic field rebuild did
// exactly that and silently had no effect -- `window.__anovaFields` looked
// right when inspected, but the rendered ANOVA/Regression tabs kept using
// the original build-time list). This setter runs INSIDE the closure, so
// it can actually reassign the real variable, and also keeps
// `#regFieldSelect`'s `<option>`s (baked server-side at build time from
// the same original list) in sync with the new one.
function __setRegressionFields(fields) {
  __anovaFields = fields;
  var sel = document.getElementById('regFieldSelect');
  if (sel) {
    var prev = sel.value;
    var __setRegLabels = __fieldLabelsFor(fields);
    sel.innerHTML = fields.map(function(f) { return '<option value="' + f + '">' + __setRegLabels[f] + '</option>'; }).join('');
    sel.value = fields.indexOf(prev) !== -1 ? prev : (fields[0] || '');
  }
}
window.__setRegressionFields = __setRegressionFields;

// High vs. low half (split by `field`'s own median), difference in mean
// level_of_service, for whichever `data` blob is passed in -- shared by the main
// and optional secondary-scenario series so both are computed identically.
function __anovaDiff(data, field) {
  if (!data[field]) return null;
  var xs = data[field], scores = data.level_of_service, ws = data.population;
  var pairsX = [], pairsS = [], pairsW = [];
  for (var i = 0; i < xs.length; i++) {
    var x = xs[i], s = scores[i], w = ws[i];
    // Unlike `__weightedLinReg` (regression tab), ANOVA does NOT drop a
    // zero `x` value here: some real share/rate columns are genuinely
    // binary or zero-heavy (e.g. `cbs_jewish_share`/`cbs_muslim_share`,
    // derived from a per-locality dominant-classification code -- a
    // locality with 0% Muslim residents has a real, meaningful x=0, not a
    // nodata artifact). Treating every real zero as missing silently threw
    // away one whole side of exactly the comparison ANOVA exists to make,
    // and left ONLY x=1 rows for a variable like that -- which then made
    // the median split below degenerate to one empty group and the whole
    // row's diff evaluate to NaN (no bar rendered). `x == null`/`isNaN(x)`
    // below still correctly drops real missing data (an uncovered h3 cell
    // with no census join at all, `null`/`NaN`, not `0`).
    if (x == null || s == null || w == null || isNaN(x) || isNaN(s) || isNaN(w) || w <= 0) continue;
    pairsX.push(x); pairsS.push(s); pairsW.push(w);
  }
  if (pairsX.length < 4) return null;
  var median = __weightedMedian(pairsX, pairsW);
  // A skewed/near-binary field (e.g. a locality-level classification like
  // `cbs_jewish_share`, which after the zero-drop above only ever holds
  // 1.0) can put the median AT the field's max (or min) value -- splitting
  // with a fixed `<=`/`>` boundary then puts every point in one group and
  // leaves the other empty, so `__weightedMean([], [])` divides 0/0 and
  // the whole ANOVA row comes back NaN (no bar renders for it). Try both
  // boundary conventions (`<` / `>=` first, then `<=` / `>`) and use
  // whichever actually produces two non-empty groups; only truly
  // degenerate data (every surviving value identical) fails both.
  function split(lowCmp) {
    var lowS = [], lowW = [], highS = [], highW = [];
    for (var j = 0; j < pairsX.length; j++) {
      if (lowCmp(pairsX[j], median)) { lowS.push(pairsS[j]); lowW.push(pairsW[j]); }
      else { highS.push(pairsS[j]); highW.push(pairsW[j]); }
    }
    return (lowS.length && highS.length) ? {lowS: lowS, lowW: lowW, highS: highS, highW: highW} : null;
  }
  var groups = split(function(x, m) { return x < m; }) || split(function(x, m) { return x <= m; });
  if (!groups) return null;
  var lowMean = __weightedMean(groups.lowS, groups.lowW), highMean = __weightedMean(groups.highS, groups.highW);
  return highMean - lowMean;
}

//__NEW_TABS__

// --- Discretization tab: pure formula-shape mirrors of transitlos.scoring's
// Python functions (speed_score, frequency_score, reliability_score,
// walk_decay), parameterized by window.__disc (this map's own REGIONS[region]
// defaults, baked in at build time -- see _discretization_params_js). These
// intentionally duplicate only the *shape*, matching this file's existing
// client-side-stats pattern (see renderRegression above) -- kept in sync by
// construction since the constants come from the real Python dataclass, not
// a second hand-copied set of numbers.

function __jsSpeedScore(avgSpeedKmh) {
  // Mirrors speed.py's V(speed) (2026-09-29 THIRD
  // SHAPE-FIX revision): a single smooth Hill-function curve
  // V(v)=M*v^n/(v^n+K^n). M=1+vCeilingBonus is the asymptote -- an explicit
  // design-judgment ceiling, NOT pinned to any second named speed (an
  // earlier same-day revision tried pinning it to German Regional-Express's
  // speed at 80 km/h and was reverted after review -- see speed.py's module
  // docstring, Revision 4). K is solved so V(vAnchorKmh)=1.0 exactly
  // (30 km/h, re-derived from real metro commercial-speed data); n
  // (vShapeN) is a fixed shape parameter correcting a low-speed defect
  // found in this curve's n=1 (plain Michaelis-Menten) predecessor.
  var d = window.__disc;
  var m = 1.0 + d.vCeilingBonus;
  var n = d.vShapeN;
  avgSpeedKmh = Math.max(avgSpeedKmh, 5);   // slower services score as 5 km/h
  var k = d.vAnchorKmh * Math.pow(m - 1.0, 1.0 / n);
  return m * Math.pow(avgSpeedKmh, n) / (Math.pow(avgSpeedKmh, n) + Math.pow(k, n));
}

function __jsFrequencyScore(headwayMinutes) {
  // Mirrors frequency.py's H(headway) log-linear
  // variable-elasticity closed form, eps(h) = p + q*ln(h).
  var d = window.__disc, sat = d.hSaturationMinutes, p = d.hElasticityP, q = d.hElasticityQ;
  if (headwayMinutes <= sat) return 1.0;
  var epsSat = p + q * Math.log(sat);
  var logRatio = Math.log(headwayMinutes / sat);
  var lnH = -epsSat * logRatio - (q / 2.0) * logRatio * logRatio;
  return Math.exp(lnH);
}

function __jsMrCv(headwayCv) {
  // Mirrors mrc.py's MR_CV(CV) algebraic
  // inverse of the (1+CV^2) wait-inflation factor.
  return 1.0 / (1.0 + headwayCv * headwayCv);
}

// Mirrors mrc.py's MR_mode table -- fixed per-category constants, threaded
// through window.__disc (mrMode) rather than a second hand-copied literal.
var __MODE_LINE_COLOR = { rail: '#006400', tram: '#e0b400', bus: '#8b0000' };

// A fixed, representative headway_cv for the optional MR_CV refinement
// whenever it isn't one of the two axes the "Stop score" curve toggles
// between (speed and headway per the user's explicit request) -- CV itself
// has no third slider here, it's just held steady so the two requested axes
// are the only things moving. `null` (the common, load-bearing GTFS-static
// case) uses the mode-categorical MR_mode default instead of MR_CV, per
//
var __DISC_STOP_SCORE_DEFAULT_CV = null;

// `headwayCv` is optional; `null` (the default at every existing call site)
// uses the mode-categorical MR_mode default rather than the optional MR_CV
// refinement, matching mrc_score()'s own "MR_CV only if headway_cv supplied"
// behavior.
function __jsMrcScore(mode, headwayCv) {
  var cv = headwayCv == null ? __DISC_STOP_SCORE_DEFAULT_CV : headwayCv;
  return cv == null ? window.__disc.mrMode[mode] : __jsMrCv(cv);
}

function __jsStopScore(mode, speedKmh, headwayMinutes, headwayCv) {
  // 2026-09-29 aggregation-STRUCTURE revision (stop_score.py):
  // nested form sqrt(MRC*V)*H -- MRC and V pooled via a plain, equal, unweighted
  // 2-way geometric mean (substitutable: both describe ride quality once the
  // vehicle arrives), then gated multiplicatively by H (not substitutable: whether
  // the vehicle comes in a useful timeframe at all). Supersedes the immediately-
  // prior flat p=-1 weighted-harmonic-mean form (which itself superseded the
  // original flat p=0 geometric mean) -- no `weights` parameter applies here by
  // construction, matching stop_score.py's mode="nested" (the Python default).
  var mrc = __jsMrcScore(mode, headwayCv);
  var s = __jsSpeedScore(speedKmh);
  var f = __jsFrequencyScore(headwayMinutes);
  if (mrc === 0 || s === 0 || f === 0) return 0.0;
  return Math.sqrt(mrc * s) * f;
}

function __jsT0OfStopScore(mode, stopScore) {
  // Falls back to "bus" (the most conservative/shortest t0_base) when no
  // mode context is available, e.g. the standalone Distance-tab curve,
  // which plots D(t) in isolation rather than for one specific stop.
  var d = window.__disc;
  return d.t0BaseMinutesByMode[mode || 'bus'] * (1.0 + d.kQuality * (stopScore == null ? 0.0 : stopScore));
}

function __jsWalkDecay(walkTimeMinutes, stopScore, mode) {
  // Mirrors walk_access.py's D(t; stop_score)
  // t0 is itself mode- and stop_score-scaled, restoring the joint-function
  // coupling (2026-09-28).
  var d = window.__disc;
  var tPlateau = d.tPlateauDistanceM / d.walkingSpeedMps / 60.0;
  if (walkTimeMinutes <= tPlateau) return 1.0;
  var t0 = __jsT0OfStopScore(mode, stopScore == null ? 0.0 : stopScore);
  return Math.pow(1.0 + (walkTimeMinutes - tPlateau) / t0, -d.pShape);
}

var __discParamDefs = {
  speed: {
    xLabel: __PY_5__, yLabel: 'Speed score',
    // 50 km/h, not 90: the curve reaches its 1.0 plateau at the third mode
    // speed breakpoint well below that, so the extra 40 km/h was a flat
    // line squeezing the informative part of the shape into the left half.
    // (This is the standalone Speed tab only -- the Stop score tab's own
    // speed axis keeps its wider range, since there speed is one input of a
    // product that keeps varying past this point.)
    xMin: 0, xMax: 50, steps: 180,
    fn: function(x) { return __jsSpeedScore(x); },
  },
  frequency: {
    xLabel: __PY_6__, yLabel: 'Frequency score',
    xMin: 3, xMax: 60, steps: 180,
    fn: function(x) { return __jsFrequencyScore(x); },
  },
  distance: {
    xLabel: __PY_7__, yLabel: 'Walk decay',
    xMin: 0, xMax: 30, steps: 180,
    fn: function(x) { return __jsWalkDecay(x); },
  },
  // level_of_service = stop_score * D(walk_time), per accessibility_score.py.
  // Its two inputs are symmetrical in exactly the way the stop_score curve's
  // speed/headway pair is, so it uses the SAME axis-toggle mechanism
  // (`axisToggle`): whichever of stop_score / walk_time the dropdown picks
  // becomes x, the other is held fixed at the slider's value. That replaced
  // the old walk-time-only slider, which could only ever show this curve
  // from one of its two sides.
  access: {
    axisToggle: 'access', yLabel: 'Level of service',
  },
  // One curve per mode (MR_mode fixed per curve, per window.__disc.mrMode). X is
  // whichever of speed/headway `#discStopScoreAxisSelect` picks (default
  // headway, per explicit request); the other one is held fixed at
  // `#discStopScoreSlider`'s value. Handled specially in renderDiscretization
  // (multiCurve) rather than through the single-curve `fn` path every other
  // entry here uses.
  stop_score: {
    multiCurve: true, axisToggle: 'stop_score',
    yLabel: 'Stop score',
  },
};

window.__discParam = 'speed';

// --- Axis-toggle curves ----------------------------------------------------
// Two curves (stop_score, level_of_service) are functions of two inputs each, and
// both use the identical UI: a dropdown picking which input is the x axis,
// plus a slider holding the OTHER one fixed. `__discAxisGroups` is the single
// registry of that pattern (element ids + per-axis config + live state) so the
// two share one implementation rather than each growing its own row/handlers.

// A slider whose raw track position is NOT the value it represents. The
// stop-score curve's fixed SPEED slider needs this: the interesting range is
// 0-30 km/h (where speed_score actually moves), but the axis must still reach
// 200 km/h for high-speed rail. A linear 0-200 track would compress every
// realistic bus/tram speed into its first 15%. Two linear segments instead --
// 0-30 km/h across the first 75% of the track, 30-200 km/h across the last
// 25% -- keep ordinary speeds precisely selectable while the tail stays
// reachable. `toRaw` is the exact inverse, needed to place the thumb when the
// value is set programmatically (axis switch / initial render).
var __SPEED_SLIDER_BREAK_RAW = 750, __SPEED_SLIDER_RAW_MAX = 1000;
var __SPEED_SLIDER_BREAK_KMH = 30, __SPEED_SLIDER_MAX_KMH = 200;
var __speedSliderRaw = {
  min: 0, max: __SPEED_SLIDER_RAW_MAX, step: 1,
  toValue: function(raw) {
    if (raw <= __SPEED_SLIDER_BREAK_RAW) return raw / __SPEED_SLIDER_BREAK_RAW * __SPEED_SLIDER_BREAK_KMH;
    return __SPEED_SLIDER_BREAK_KMH +
      (raw - __SPEED_SLIDER_BREAK_RAW) / (__SPEED_SLIDER_RAW_MAX - __SPEED_SLIDER_BREAK_RAW) *
      (__SPEED_SLIDER_MAX_KMH - __SPEED_SLIDER_BREAK_KMH);
  },
  toRaw: function(v) {
    if (v <= __SPEED_SLIDER_BREAK_KMH) return v / __SPEED_SLIDER_BREAK_KMH * __SPEED_SLIDER_BREAK_RAW;
    return __SPEED_SLIDER_BREAK_RAW +
      (v - __SPEED_SLIDER_BREAK_KMH) / (__SPEED_SLIDER_MAX_KMH - __SPEED_SLIDER_BREAK_KMH) *
      (__SPEED_SLIDER_RAW_MAX - __SPEED_SLIDER_BREAK_RAW);
  },
};

// Axis config for the two things the "Stop score" curve can plot on x
// (mirrors the frequency/speed entries above's own ranges, so switching
// between this curve and the standalone Frequency/Speed ones feels
// consistent).
var __discStopScoreAxisDefs = {
  headway: { xLabel: __PY_8__, xMin: 3, xMax: 60, steps: 180,
    otherLabel: 'Speed (avg_speed_kmh)', otherUnit: ' km/h', otherDefault: 20,
    sliderRaw: __speedSliderRaw },
  speed: { xLabel: __PY_9__, xMin: 0, xMax: 90, steps: 180,
    otherLabel: 'Headway (headway_minutes)', otherUnit: ' min',
    otherMin: 0.5, otherMax: 60, otherStep: 0.5, otherDefault: 10 },
};

// The walk-time default is 2x the walk-decay saturation boundary -- the same
// representative, deliberately non-saturated value the access curve used
// before it had any slider, so the default view is unchanged. It depends on
// window.__disc, hence a function rather than a literal.
