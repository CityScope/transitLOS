
window.__enablePlaceComparison = __PY_0__;
window.__hasMultiArea = __PY_1__;
window.__statsArea = 'metro';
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

function __weightedMean(values, weights) {
  var num = 0, den = 0;
  for (var i = 0; i < values.length; i++) {
    var v = values[i], w = weights[i];
    if (v == null || w == null || isNaN(v) || isNaN(w) || w < 0) continue;
    num += v * w; den += w;
  }
  return den > 0 ? num / den : NaN;
}

function __weightedMedian(values, weights) {
  var pairs = [];
  for (var i = 0; i < values.length; i++) {
    var v = values[i], w = weights[i];
    if (v == null || w == null || isNaN(v) || isNaN(w) || w < 0) continue;
    pairs.push([v, w]);
  }
  if (!pairs.length) return NaN;
  pairs.sort(function(a, b) { return a[0] - b[0]; });
  var total = pairs.reduce(function(s, p) { return s + p[1]; }, 0);
  var cum = 0, cutoff = total / 2;
  for (var j = 0; j < pairs.length; j++) {
    cum += pairs[j][1];
    if (cum >= cutoff) return pairs[j][0];
  }
  return pairs[pairs.length - 1][0];
}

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
function __h3Resolution(h3Hex) {
  return Number((BigInt('0x' + h3Hex) >> 52n) & 0xFn);
}
function __h3ToParent(h3Hex, parentRes) {
  var v = BigInt('0x' + h3Hex);
  var childRes = Number((v >> 52n) & 0xFn);
  if (parentRes >= childRes) return h3Hex;
  v = v & ~(0xFn << 52n);
  v = v | (BigInt(parentRes) << 52n);
  for (var r = parentRes + 1; r <= childRes; r++) {
    v = v | (0x7n << BigInt(45 - 3 * r));
  }
  return v.toString(16);
}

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
function __ctl(prefix, name) { return document.getElementById(prefix + name); }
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
function __hasOption(el, value) { return [].some.call(el.options, function(o) { return o.value === value; }); }
// Compare selectors follow the main ones until the user changes them (re-synced whenever the comparison is switched on).
function __syncCompareDefaults(prefix, force) {
  var sync = function(id, value) {
    var el = document.getElementById(id);
    if (!el || value === undefined || value === null) return;
    if ((force || !el.dataset.userSet) && __hasOption(el, value)) el.value = value;
  };
  sync(prefix + 'CompareAreaSelect', __mainArea(prefix));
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

function __fmt(n) { return n.toLocaleString(undefined, {maximumFractionDigits: 0}); }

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
  if (!__compareOn(prefix)) return null;
  var scenSel = document.getElementById(selId), scen = scenSel ? scenSel.value : '';
  if (window.__scopeActive) return getStatsData('core', scen);          // nationwide map: compare scope picked in the scope bar
  var areaSel = __ctl(prefix, 'CompareAreaSelect'), area = areaSel ? areaSel.value : __mainArea(prefix);
  var placeSel = __ctl(prefix, 'ComparePlaceSelect'), placeKey = placeSel ? placeSel.value : '';
  if (placeKey && placeKey !== __currentPlaceKey()) return __placeCompareData(placeKey, area);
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
// Column names are the place's own (local) unless the tab compares with another place: then only the names both places have are offered.
window.__compareHas = function(prefix, col) {
  if (!__compareOn(prefix)) return true;
  var placeSel = __ctl(prefix, 'ComparePlaceSelect'), key = placeSel ? placeSel.value : '';
  if (!key || key === __currentPlaceKey()) return true;           // the same place: the same names
  var area = (__ctl(prefix, 'CompareAreaSelect') || {}).value || __mainArea(prefix), other = __placeCompareData(key, area), main = __mainData(prefix);
  if (!other || !main) return true;                               // still loading
  return Array.isArray(other[col]) && Array.isArray(main[col]);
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
  var mainData = __mainData('dist');   // the naming space both places share
  var keys = Object.keys(data).filter(function(k) { return k !== 'h3_cell' && k !== 'level_of_service' && (!mainData || Array.isArray(mainData[k])); });
  if (!keys.length) return;
  var prev = sel.value;
  var __distLabels = __fieldLabelsFor(keys);
  sel.innerHTML = keys.map(function(k) { return '<option value="' + k + '">' + __distLabels[k] + '</option>'; }).join('');
  sel.value = (keys.indexOf(prev) !== -1) ? prev : (keys.indexOf((document.getElementById('distMainSelect') || {}).value) !== -1 ? document.getElementById('distMainSelect').value : keys[0]);
}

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
  var mainField = document.getElementById('distMainSelect').value;
  var overlayField = document.getElementById('distOverlaySelect').value;
  var scenSel = __secondaryScenarioValue('distSecondaryScenarioSelect');
  var score = data.level_of_service, pop = data[mainField] || [];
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
  var hasSecondary = __compareOn('dist');
  var secData = hasSecondary ? __secondaryScenarioData('distSecondaryScenarioSelect') : data;
  var secLabel = __secondaryLabel('distSecondaryScenarioSelect', scenSel) + (secField !== mainField ? ' · ' + __fieldLabel(secField) : '');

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
    var b = __accessBin(s);
    popSums[b] += p; totalPop += p;
  }
  if (secSums) {
    var secScore = secData.level_of_service, secVals = secData[secField] || [];
    for (var j = 0; j < secScore.length; j++) {
      var ss = secScore[j], sv = secVals[j];
      if (ss == null || sv == null || isNaN(ss) || isNaN(sv)) continue;
      secSums[__accessBin(ss)] += sv; totalSec += sv;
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
  var weightedAccessSec = secSums ? aggFn(secData.level_of_service, secData[secField]) : null;
  var aggWord = (distAgg === 'median') ? '-weighted median level of service: <b>' : '-weighted level of service: <b>';
  // 2026-09-25, explicit user request: one line per value -- a line break
  // before each "...-weighted level of service" reading, not the whole
  // summary crammed onto a single " | "-separated line.
  var summary = 'Total <span>' + mainLabel + '</span>: <b>' + __fmt(totalPop) + '</b><br>' +
    mainLabel + aggWord + weightedAccess.toFixed(1) + '</b>';
  if (weightedAccessSec != null) {
    summary += '<br><span style="color:#8833cc;"><span>' + secLabel + '</span>: total <b>' + __fmt(totalSec) + '</b> · weighted level of service <b>' + weightedAccessSec.toFixed(1) + '</b></span>';
  }

  // Rescale check: compare the RAW value ranges of mainField (from the main
  // scenario) and secField (from the secondary series' scenario) -- e.g.
  // population spans 0..hundreds of thousands while level_of_service spans 0..1.
  // If the secondary series' range is meaningfully larger (or smaller) than
  // the main column's, note it -- the bar WIDTH scale below is switched from
  // "each series independently stretched to its own peak" to "both series
  // share one peak-derived scale" specifically so a tightly-concentrated
  // column and a spread-out column don't draw with the same peak width
  // regardless of how differently shaped their real distributions are
  // (which is what would make the smaller-range column read as
  // flat/invisible next to the larger one). When the secondary series is
  // the SAME column (scenario-only comparison), the two ranges are close
  // enough in practice that this rarely fires, but it's still computed
  // against the secondary series' own data (not assumed identical) since a
  // different scenario's recomputed values can shift the range.
  var rescaled = false;
  if (secSums) {
    var secVals2 = secData[secField] || [];
    var mainMin = Infinity, mainMax = -Infinity, secMin = Infinity, secMax = -Infinity;
    for (var r = 0; r < pop.length; r++) { var v = pop[r]; if (v != null && !isNaN(v)) { if (v < mainMin) mainMin = v; if (v > mainMax) mainMax = v; } }
    for (var r2 = 0; r2 < secVals2.length; r2++) { var v2 = secVals2[r2]; if (v2 != null && !isNaN(v2)) { if (v2 < secMin) secMin = v2; if (v2 > secMax) secMax = v2; } }
    var mainRange = isFinite(mainMax) ? (mainMax - mainMin) : 0;
    var secRange = isFinite(secMax) ? (secMax - secMin) : 0;
    // "Meaningfully different" = at least 1.5x the other column's span.
    rescaled = mainRange > 0 && secRange > 0 && (secRange > mainRange * 1.5 || mainRange > secRange * 1.5);
    if (rescaled) {
      summary += ' &nbsp;<span style="font-weight:400;color:#888;" title="' +
        mainLabel + ' spans ' + __fmt(mainMin) + '\u2013' + __fmt(mainMax) + '; ' +
        secLabel + ' spans ' + __fmt(secMin) + '\u2013' + __fmt(secMax) +
        ' -- raw magnitudes are not comparable, so bars below are rescaled to a shared width scale instead.">(bars rescaled to a shared scale)</span>';
    }
  }
  document.getElementById('distSummary').innerHTML = summary;

  // Bars are normalized against the LARGEST bin in this chart, not against
  // the 0-100% of-total scale the printed percentages use: with 11 bins, a
  // realistic distribution peaks around 20-30% of total population, so an
  // absolute scale left every bar stuck in the left quarter of the panel and
  // wasted most of the width. Normalizing means the tallest bin always fills
  // the full width and the rest read as proportions of it, while the
  // printed "(x.x%)" labels still report the true share of the total.
  //
  // Exception: once `rescaled` is true (see above), popPct/ovPct are ALREADY
  // on a common axis (each is "% of that column's own total", which is
  // unit-free and directly comparable regardless of population being in the
  // hundreds-of-thousands and level_of_service summing to a handful) -- but
  // independently stretching each to its OWN peak would still erase any
  // real difference in how concentrated one distribution is vs. the other.
  // So when rescaled, both series share ONE peak-derived scale instead.
  var maxPopPct = 0, maxSecPct = 0;
  for (var m = 0; m <= 10; m++) {
    if (totalPop > 0) maxPopPct = Math.max(maxPopPct, popSums[m] / totalPop * 100);
    if (secSums && totalSec > 0) maxSecPct = Math.max(maxSecPct, secSums[m] / totalSec * 100);
  }
  if (rescaled) {
    var sharedMaxPct = Math.max(maxPopPct, maxSecPct);
    maxPopPct = sharedMaxPct; maxSecPct = sharedMaxPct;
  }

  var html = '';
  for (var k = 10; k >= 0; k--) {
    var binColor = rdylgn(k / 10);
    var popPct = totalPop > 0 ? (popSums[k] / totalPop * 100) : 0;
    var popBarPct = maxPopPct > 0 ? (popPct / maxPopPct * 100) : 0;
    // Bin spacing vs. within-pair spacing: the bars of one bin are drawn
    // flush (1px apart, and the secondary series' count moved up into the
    // shared header line instead of sitting BETWEEN the bars, where it used
    // to push them apart), while the gap BETWEEN bins is larger than either
    // -- that contrast is what makes each bin's group read as a single unit.
    var secPct = 0, secBarPct = 0;
    if (secSums) {
      secPct = totalSec > 0 ? (secSums[k] / totalSec * 100) : 0;
      secBarPct = maxSecPct > 0 ? (secPct / maxSecPct * 100) : 0;
    }
    html += '<div style="margin-bottom:13px;">';
    html += '<div style="display:flex;justify-content:space-between;gap:8px;font-size:10.5px;color:#444;margin-bottom:2px;">' +
      '<span style="font-weight:600;">' + __binLabels[k] + '</span>' +
      '<span style="white-space:nowrap;">' + __fmt(popSums[k]) + ' (' + popPct.toFixed(1) + '%)' +
      (secSums ? '<span style="color:#8833cc;"> &nbsp;|&nbsp; ' + __fmt(secSums[k]) + ' (' + secPct.toFixed(1) + '%)</span>' : '') +
      '</span></div>';
    html += '<div style="background:#eef1f4;border-radius:4px;height:11px;overflow:hidden;">' +
      '<div style="background:' + binColor + ';height:100%;border-radius:4px;width:' + popBarPct + '%;"></div></div>';
    if (secSums) {
      html += '<div style="background:#f5eefc;border-radius:3px;height:8px;overflow:hidden;margin-top:1px;">' +
        '<div style="background:#8833cc;opacity:0.65;height:100%;border-radius:3px;width:' + secBarPct + '%;"></div></div>';
    }
    html += '</div>';
  }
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

function __niceTicks(min, max, n) {
  if (max <= min) return [min];
  var ticks = [];
  for (var i = 0; i <= n; i++) ticks.push(min + (max - min) * i / n);
  return ticks;
}

function __arrMin(arr) {
  // NOT `Math.min.apply(null, arr)` -- that throws "Maximum call stack size
  // exceeded" once `arr` has more than a few tens of thousands of elements
  // (a real H3 grid easily does), which used to silently abort
  // renderRegression() right after regSummary's R^2 text was already set
  // but before the SVG plot was ever built -- exactly the "shows R^2, no
  // graph" bug this loop fixes (2026-08-12).
  var m = Infinity;
  for (var i = 0; i < arr.length; i++) { if (arr[i] < m) m = arr[i]; }
  return m;
}

function __arrMax(arr) {
  var m = -Infinity;
  for (var i = 0; i < arr.length; i++) { if (arr[i] > m) m = arr[i]; }
  return m;
}

function __secondaryScenarioLabel(sel) {
  return sel === '' ? 'baseline' : sel;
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
  if ((sel || '') !== mainScen) parts.push(sel === '' ? 'Original' : sel);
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
    xMin: 0.5, xMax: 60, steps: 180,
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
  headway: { xLabel: __PY_8__, xMin: 0.5, xMax: 60, steps: 180,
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
  sel.innerHTML = '<option value="">Original</option><option value="With edits">With edits</option>';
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
  if (!window.__enablePlaceComparison) return;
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
    if (el) el.addEventListener('change', function(e) { if (e.isTrusted) el.dataset.userSet = '1'; render(); });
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
    if (scen) parts.push(scen); if (place) parts.push(place); if (area) parts.push(area);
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
