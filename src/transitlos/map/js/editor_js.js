
window.__editParams = __PARAMS__;
// Where the client fetches the H3 res-11 population/baseline-access chunks
// from, and the degree size of one chunk -- both written by
// `transitlos.map.pop_chunks.build_population_chunks`, so the two sides can
// never disagree about the partitioning scheme.
window.__popChunkCfg = __POPCHUNKS__;
// Item 6 (2026-08-16): GEOID<->h3-cell chunks, same grid/partitioning as the
// population chunks above (see `transitlos.map.pop_chunks.build_geoid_chunks`)
// -- lets `computeAccess()` find which census block group each touched h3
// cell belongs to without ever downloading a full metro-wide mapping. A
// study with no census data (or that hasn't run the chunk generator) simply
// has no `geoid_chunks/index.json` to fetch; `loadGeoidChunkIndex()` treats
// that identically to a missing pop-chunks index (degrades to a no-op).
window.__geoidChunkCfg = __GEOIDCHUNKS__;

// ---------------------------------------------------------------------------
// DATA MODEL (in memory only; the JSON export/import below is the persistence)
//
//   window.__editorState = {
//     active:          bool,                 // edit mode on/off
//     scenarios:       [Scenario, ...],      // user-created only
//     activeScenario:  string|null,          // scenario NAME, or the reserved
//                                            // "current" (never editable)
//     activeRouteId:   string|null,
//     mode:            'idle'|'draw'|'move'|'addnode'|'delnode'|
//                      'extend'|'addstation'|'delstation',
//     restore:         {...}                 // pre-edit-mode layer state
//   }
//
//   Scenario = { name: string, routes: [Route, ...] }
//
//   Route = {
//     id:               string,              // 'r<counter>'
//     name:             string,              // GTFS route_short_name-ish
//     mode:             'rail'|'tram'|'brt'|'bus',
//     color:            '#rrggbb',
//     headway_minutes:  number,
//     user_created:     true,                // false => read-only (real network)
//     points: [ { lat, lng, is_station:bool }, ... ],
//     // one entry per SEGMENT, i.e. points.length - 1 entries, kept in sync
//     // by `syncSegments()`:
//     segments: [ { grade_separation: 'mixed'|...|null,
//                   speed_kmh_override?: number }, ... ],   // PHASE 3
//     cost_musd: number|null,        // PHASE 3: null while any segment is
//                                    // still unassigned (i.e. "partial")
//     cost_breakdown: {...}          // PHASE 3: routeCost()'s full result
//   }
//
// PHASE 3: segments[i].grade_separation drawn from
// __editParams.grade_separations[mode], an optional per-segment
// speed_kmh_override on top of the computed speed, and route.cost_musd from
// __editParams.costs (per-km by grade separation + per-station, a station
// charged at the more expensive of its two adjacent segments).
// `mode: 'gradesep'` is the assignment mode; while it is active the route
// renders in grade-separation colors instead of route.color.
//
// PHASE 4 adds no new persisted route fields -- the recompute's output is
// scenario-level and transient, held in the closure's `lastCompute` (readable
// via `window.__editor.lastCompute()`):
//
//   lastCompute = {
//     ok, reason,
//     n_stations, n_stations_scored,        // stations found / actually scored
//     n_chunks, chunk_keys,                 // population chunks fetched
//     n_cells_in_buffer, n_cells_improved,
//     impact,                               // sum((new - old) * population)
//     cost_musd, cost_partial,
//     baseline_access, new_access,          // metro population-weighted means
//     impact_per_musd, total_population,
//     max_gain_cell,                        // the single most-improved cell,
//                                           // with every input of its own
//                                           // score (for hand-checking)
//     signature                             // staleness key, see scenarioSignature
//   }
// ---------------------------------------------------------------------------

(function() {
  var mapRef = __MAP_REF__;
  if (!mapRef || !window.L) return;
  var P = window.__editParams || {};
  var MODES = P.modes || {};
  var RESERVED = ((P.scenarios || {}).reserved_current_name) || 'current';
  // Distance (metres) within which a click while drawing/extending counts as
  // "on" an existing transit stop and triggers the make-it-a-station prompt.
  var STOP_SNAP_M = 60;
  // Phase 3: how a segment with no grade separation assigned yet is drawn --
  // gray and dashed, so "still needs assignment" is unmistakable next to the
  // solid, colored assigned segments.
  var GS_UNSET_COLOR = '#9aa0a6';
  var GS_UNSET_DASH = '6,7';

  var S = {
    active: false,
    scenarios: [],
    activeScenario: null,
    activeRouteId: null,
    mode: 'idle',
    restore: {},
    _routeCounter: 0
  };
  window.__editorState = S;

  // The edited route gets its own pane ABOVE the real transit-line panes
  // (448/449/450, see `_routes_layer_block`) and below `markerPane` (600):
  // in the default overlay pane (400) the real network drew on top of the
  // line the user was actively editing.
  if (!mapRef.getPane('editorPane')) {
    mapRef.createPane('editorPane');
    mapRef.getPane('editorPane').style.zIndex = 460;
  }
  var editLayer = L.layerGroup();
  // Item 6/4: EVERY route the user has drawn (in the current scenario),
  // other than the one actively selected/being edited, is drawn here in a
  // plain, non-highlighted style -- always on the map, in and out of edit
  // mode, so a route never "disappears" after Draw finishes or the panel is
  // closed. Only actual stations get a marker; plain nodes get none (no
  // Geoman-style vertex dots on the always-visible display).
  var otherRoutesLayer = L.layerGroup();
  otherRoutesLayer.addTo(mapRef);
  // Item 7: one shared station-marker builder for every route (active or
  // not) -- always the real mode icon, never a plain dot. Falls back to a
  // black-ringed circle only if the stops layer's helper never published
  // (e.g. a page with no stops data at all).
  // Item 4: once a Compute has run, `p.__stopScore` (set below by
  // `computeAccess()`) holds THIS point's own computed stop_score -- tint
  // the marker with it via the exact same blue scale real GTFS stops use
  // (`window.__blueFor`, normalized against the same `window.__stopScoreDomain`
  // published by `_stops_layer_block`), so a drawn stop reads identically to
  // a real one. Before the first Compute (or if a point has no score yet,
  // e.g. missing headway/grade separation), falls back to the route's own
  // color -- the old fixed behavior -- so an uncomputed route still looks
  // reasonable rather than a uniform "no data" tint.
  function stationTint(p, r) {
    if (p.__stopScore != null && isFinite(p.__stopScore) && window.__blueFor && window.__stopScoreDomain) {
      var domain = window.__stopScoreDomain, sMin = domain[0], sMax = domain[1];
      var t = (p.__stopScore - sMin) / Math.max(sMax - sMin, 1e-9);
      return window.__blueFor(t);
    }
    return r.color;
  }
  // Item 5: a station-marker popup mirroring the real-GTFS-stop popup's
  // table layout (`_stops_layer_block`'s `popupHtml`, above) -- same rows
  // (route/mode/headway/speed/stop score), built from the drawn route's own
  // live data instead of `window.__stopsData`. Built lazily, same reason as
  // the real one: reflects whatever's current (e.g. a just-run Compute's
  // `p.__stopScore`) at open time rather than being stale from marker build.
  function stationPopupHtml(p, r) {
    return function() {
      var tint = stationTint(p, r);
      var rows = '';
      rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;vertical-align:top;">route</td>' +
        '<td style="padding:2px 0;">' + (window.__routeBadgeHtml ? window.__routeBadgeHtml(r.name || '(unnamed)', r.mode, 10) : (r.name || '(unnamed)')) + '</td></tr>';
      rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;">mode</td><td style="padding:2px 0;">' + r.mode + '</td></tr>';
      if (r.headway_minutes != null) {
        rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;">headway</td><td style="padding:2px 0;">' + r.headway_minutes + ' min</td></tr>';
      }
      var spd = routeAvgSpeedKmh(r);
      if (spd != null) {
        rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;">speed</td><td style="padding:2px 0;">' + spd.toFixed(1) + ' km/h</td></tr>';
      }
      rows += '<tr><td style="font-weight:700;padding:4px 8px 0 0;border-top:1px solid #eee;white-space:nowrap;">stop score</td>' +
        '<td style="padding:4px 0 0;border-top:1px solid #eee;font-weight:700;white-space:nowrap;color:' + (p.__stopScore != null ? tint : '#333') + ';">' +
        (p.__stopScore != null && isFinite(p.__stopScore) ? p.__stopScore.toFixed(1) : '-') + '</td></tr>';
      return '<div style="font:12px sans-serif;">' +
        '<div style="font-weight:700;margin-bottom:4px;white-space:nowrap;">' + (r.name || 'Station') + ' (' + r.mode + ')</div>' +
        '<table style="border-collapse:collapse;width:100%;">' + rows + '</table></div>';
    };
  }
  function stationMarker(p, r) {
    var m;
    if (window.__modeBadgeHtml) {
      var tint = stationTint(p, r);
      var html = '<div style="text-align:center;">' + window.__modeBadgeHtml(r.mode, tint, 20) +
        (p.__stopScore != null && isFinite(p.__stopScore) && window.__scoreBadgeHtml
          ? window.__scoreBadgeHtml(p.__stopScore.toFixed(1), tint) : '') +
        '</div>';
      var icon = L.divIcon({
        html: html,
        className: 'editor-station-icon', iconSize: [20, 26]
      });
      m = L.marker([p.lat, p.lng], {icon: icon});
    } else {
      m = L.circleMarker([p.lat, p.lng], {radius: 5, color: '#111', weight: 2, fillColor: '#fff', fillOpacity: 1});
    }
    // Item 5: same click-to-open popup interaction real GTFS stops have
    // (`marker.bindPopup(popupHtml, ...)` in `_stops_layer_block`) -- not a
    // stripped-down alternative.
    m.bindPopup(stationPopupHtml(p, r), {minWidth: 210, maxWidth: 260});
    return m;
  }
  function renderOtherRoutes() {
    otherRoutesLayer.clearLayers();
    var sc = activeScenarioObj();
    if (!sc) return;
    sc.routes.forEach(function(r) {
      if (S.active && r.id === S.activeRouteId) return;   // that one gets the highlight style instead
      if (!r.points || r.points.length < 2) return;
      var latlngs = r.points.map(function(p) { return [p.lat, p.lng]; });
      var line = L.polyline(latlngs, {color: r.color, weight: 4, opacity: 0.85, interactive: true, bubblingMouseEvents: false});
      // Item 5: same hover-tooltip interaction real routes have
      // (`line.bindTooltip(r.l, {sticky:true, direction:'top'})` in
      // `_routes_layer_block`) -- a freshly drawn route reads identically.
      line.bindTooltip(r.name || '(unnamed route)', {sticky: true, direction: 'top'});
      line.addTo(otherRoutesLayer);
      r.points.forEach(function(p) {
        if (!p.is_station) return;   // no dot for plain nodes -- stations only
        // Item 7: a station marker ALWAYS shows the route's mode-specific
        // icon (rail/tram/bus), in and out of edit mode, on every route --
        // never a generic dot -- same helper `_stops_layer_block` uses for
        // real GTFS stops (`window.__modeBadgeHtml`, published above).
        stationMarker(p, r).addTo(otherRoutesLayer);
      });
    });
  }
  window.__renderOtherRoutes = renderOtherRoutes;
  var routeLine = null;          // L.polyline for the active route
  var vertexMarkers = [];        // one per point, index kept in marker.__idx
  var extendFrom = null;         // 'start' | 'end' | null (extend mode only)
  var segLayers = [];            // Phase 3: per-segment polylines, index in layer.__seg
  var selectedSeg = -1;          // Phase 3: segment index picked for assignment

  function $(id) { return document.getElementById(id); }
  function setHint(t) { $('editorHint').textContent = t || ''; }

  // --- helpers ------------------------------------------------------------
  function scenarioByName(n) {
    for (var i = 0; i < S.scenarios.length; i++) if (S.scenarios[i].name === n) return S.scenarios[i];
    return null;
  }
  function activeScenarioObj() { return scenarioByName(S.activeScenario); }
  function isReserved(n) { return String(n || '').trim().toLowerCase() === RESERVED.toLowerCase(); }
  function activeRoute() {
    var sc = activeScenarioObj();
    if (!sc || !S.activeRouteId) return null;
    for (var i = 0; i < sc.routes.length; i++) if (sc.routes[i].id === S.activeRouteId) return sc.routes[i];
    return null;
  }
  // One segment record per adjacent point pair -- created empty here,
  // populated by Phase 3's grade-separation UI.
  // Item 9: a brand-new segment starts with its mode's configured default
  // grade separation (`__editParams.default_grade_separation[mode]`) rather
  // than unset, so a freshly-drawn route already costs and scores something
  // sensible before the user has touched the grade-separation panel at all.
  function defaultGradeSep(mode, r) {
    // A route-level live override (item 12's always-interactive "Grade
    // separation" select) wins over the mode's static config default.
    if (r && r._defaultGradeSepOverride && gradeSepOptions(mode).indexOf(r._defaultGradeSepOverride) >= 0) {
      return r._defaultGradeSepOverride;
    }
    var d = (P.default_grade_separation || {})[mode];
    if (!d) return null;
    return (gradeSepOptions(mode).indexOf(d) >= 0) ? d : null;
  }
  function syncSegments(r) {
    var want = Math.max(0, r.points.length - 1);
    while (r.segments.length < want) r.segments.push({grade_separation: defaultGradeSep(r.mode, r)});
    while (r.segments.length > want) r.segments.pop();
  }

  // -------------------------------------------------------------------------
  // PHASE 3: grade separation, speed, cost.
  //
  // Every number below comes from `default_edit_params.json` (`window.__editParams`),
  // never hardcoded here -- same discipline as the Discretization tab's
  // `__jsSpeedScore`/`__jsStopScore` mirrors, which take their constants from
  // `window.__disc` rather than a second hand-copied set.
  // -------------------------------------------------------------------------

  // Which grade separations this route's mode allows (rail: elevated/normal/
  // underground; tram/BRT/bus: elevated/separated/mixed/underground).
  function gradeSepOptions(mode) {
    return ((P.grade_separations || {})[mode]) || [];
  }
  function gradeSepColor(gs) {
    if (!gs) return GS_UNSET_COLOR;
    return ((P.grade_separation_colors || {})[gs]) || GS_UNSET_COLOR;
  }

  // Mirrors `default_edit_params.json`'s `speeds` block, which is fixed by
  // explicit instruction rather than derived: rail runs at a flat 40 km/h
  // whatever its grade separation (only its 45 s/stop dwell applies), while
  // tram/BRT/bus speed is a pure function of grade separation
  // (mixed 10 / separated 15 / elevated|underground 20 km/h) plus a 15 s/stop
  // dwell. Returns null when the segment has no grade separation yet and the
  // mode needs one to answer.
  function computedSegmentSpeedKmh(mode, gradeSep) {
    var sp = (P.speeds || {})[mode];
    if (!sp) return null;
    if (typeof sp.kmh === 'number') return sp.kmh;          // rail: grade-separation-independent
    var by = sp.kmh_by_grade_separation || {};
    if (!gradeSep) return null;
    return (typeof by[gradeSep] === 'number') ? by[gradeSep] : null;
  }
  function dwellSecondsPerStop(mode) {
    var sp = (P.speeds || {})[mode];
    return sp && typeof sp.dwell_seconds_per_stop === 'number' ? sp.dwell_seconds_per_stop : 0;
  }
  // The speed actually in force for a segment: the user's per-segment
  // override when one is set, otherwise the computed value. (Ambiguity call:
  // the spec's "a box with the speed just in case user wants to edit it too"
  // is applied PER SEGMENT, mirroring grade separation itself -- see the
  // report/docstring reasoning.)
  function effectiveSegmentSpeedKmh(r, i) {
    var seg = r.segments[i];
    if (seg && typeof seg.speed_kmh_override === 'number' && isFinite(seg.speed_kmh_override)) {
      return seg.speed_kmh_override;
    }
    return computedSegmentSpeedKmh(r.mode, seg ? seg.grade_separation : null);
  }

  function segmentLengthKm(r, i) {
    if (i < 0 || i + 1 >= r.points.length) return 0;
    var a = L.latLng(r.points[i].lat, r.points[i].lng);
    var b = L.latLng(r.points[i + 1].lat, r.points[i + 1].lng);
    return mapRef.distance(a, b) / 1000.0;
  }

  // A station's cost is charged at "the most expensive grade separation of
  // its two adjacent segments" (per spec and costs.md) -- "most expensive"
  // compared by that mode's own `station_musd` table, not by a fixed
  // ordering, so the rule stays correct if the numbers are re-tuned. An
  // endpoint station has only one adjacent segment, so that one decides.
  function stationGradeSep(r, i) {
    var st = ((P.costs || {})[r.mode] || {}).station_musd || {};
    var cands = [];
    if (i - 1 >= 0 && r.segments[i - 1] && r.segments[i - 1].grade_separation) cands.push(r.segments[i - 1].grade_separation);
    if (i < r.segments.length && r.segments[i] && r.segments[i].grade_separation) cands.push(r.segments[i].grade_separation);
    var best = null, bestC = -Infinity;
    cands.forEach(function(gs) {
      var c = (typeof st[gs] === 'number') ? st[gs] : -Infinity;
      if (c > bestC) { bestC = c; best = gs; }
    });
    return best;
  }

  // Route cost = sum over segments of length_km * cost_per_km_musd[mode][gs]
  //            + sum over stations of station_musd[mode][station's gs].
  // Segments with no grade separation yet contribute nothing and are counted
  // in `n_uncosted`, so the readout can say "partial" instead of quietly
  // reporting a wrong total.
  function routeCost(r) {
    var c = (P.costs || {})[r.mode] || {};
    var perKm = c.cost_per_km_musd || {}, stCost = c.station_musd || {};
    var segTotal = 0, nCosted = 0, nSeg = Math.max(0, r.points.length - 1);
    for (var i = 0; i < nSeg; i++) {
      var gs = r.segments[i] && r.segments[i].grade_separation;
      if (!gs || typeof perKm[gs] !== 'number') continue;
      segTotal += segmentLengthKm(r, i) * perKm[gs];
      nCosted += 1;
    }
    var stTotal = 0, nStations = 0, nStationsCosted = 0;
    for (var j = 0; j < r.points.length; j++) {
      if (!r.points[j].is_station) continue;
      nStations += 1;
      var sgs = stationGradeSep(r, j);
      if (sgs && typeof stCost[sgs] === 'number') { stTotal += stCost[sgs]; nStationsCosted += 1; }
    }
    // Item 7: fleet-size / vehicle cost estimate. One-way travel time = sum of
    // segment run times (length / effective speed) + dwell time at every
    // station; the classic fleet-size formula is
    //   vehicles_needed = ceil(round_trip_minutes / headway_minutes)
    // round_trip_minutes = 2 x one-way minutes (there and back). A route with
    // no headway set, or no costed (speed-bearing) segments, can't estimate a
    // fleet, so it's left null rather than silently reported as zero.
    var oneWayMin = 0, speedKnown = (nSeg > 0);
    var dwellS = dwellSecondsPerStop(r.mode);
    for (var si = 0; si < nSeg; si++) {
      var spKmh = effectiveSegmentSpeedKmh(r, si);
      if (!spKmh || spKmh <= 0) { speedKnown = false; continue; }
      oneWayMin += (segmentLengthKm(r, si) / spKmh) * 60;
    }
    oneWayMin += nStations * (dwellS / 60);
    var vehicleCostPerUnit = (P.vehicle_cost_musd || {})[r.mode];
    var headwayMin = parseFloat(r.headway_minutes);
    var vehiclesNeeded = null, vehicleFleetMusd = null;
    if (speedKnown && oneWayMin > 0 && isFinite(headwayMin) && headwayMin > 0) {
      vehiclesNeeded = Math.max(1, Math.ceil((2 * oneWayMin) / headwayMin));
      if (typeof vehicleCostPerUnit === 'number') vehicleFleetMusd = vehiclesNeeded * vehicleCostPerUnit;
    }
    var infraTotal = segTotal + stTotal;
    return {
      segments_musd: segTotal, stations_musd: stTotal,
      vehicles_needed: vehiclesNeeded, vehicle_fleet_musd: vehicleFleetMusd,
      infrastructure_musd: infraTotal,
      total_musd: infraTotal + (vehicleFleetMusd || 0),
      n_segments: nSeg, n_costed: nCosted, n_uncosted: nSeg - nCosted,
      n_stations: nStations, n_stations_costed: nStationsCosted,
      length_km: (function() { var t = 0; for (var k = 0; k < nSeg; k++) t += segmentLengthKm(r, k); return t; })(),
      round_trip_minutes: (speedKnown && oneWayMin > 0) ? 2 * oneWayMin : null,
      partial: nCosted < nSeg
    };
  }

  // Headway aggregation, per `default_edit_params.json`'s `headway_aggregation`
  // block: frequencies add, so 1/H = 1/h1 + 1/h2 (+ ...). Callers are
  // responsible for only passing headways of the SAME mode -- the params'
  // `combine_across_modes: false` says different-mode routes sharing a stop
  // are scored independently, never merged. Phase 4 consumes this in the
  // live stop-score recompute; Phase 3 only defines it.
  function aggregateHeadway(headways) {
    if (!headways || !headways.length) return null;
    var invSum = 0, n = 0;
    for (var i = 0; i < headways.length; i++) {
      var h = parseFloat(headways[i]);
      if (!isFinite(h) || h <= 0) continue;
      invSum += 1.0 / h;
      n += 1;
    }
    if (!n || invSum <= 0) return null;
    return 1.0 / invSum;
  }
  window.__aggregateHeadway = aggregateHeadway;

  // -------------------------------------------------------------------------
  // PHASE 4: client-side access-score recompute + the top-center summary bar.
  //
  // Everything here runs in the browser off plain static files -- no server
  // logic, by explicit architectural decision. The population/baseline-access
  // grid it needs (H3 res 11, ~1.6M cells for Boston -- far too much to inline
  // into map.html) is pre-partitioned by `transitlos.map.pop_chunks` into small
  // per-lat/lon-square JSON files, and only the handful of squares covering the
  // buffer around the scenario's own stops are ever fetched. See that module's
  // docstring for why the partition key is a degree grid and not an H3 parent
  // (the client would otherwise need an H3 library just to name a chunk).
  //
  // The scoring itself does NOT reimplement anything: it calls the exact same
  // `__jsStopScore` / `__jsWalkDecay` mirrors of `transitlos.scoring` the
  // Discretization tab already uses (published onto `window` at the end of
  // `_stats_panel_js` -- they are function declarations inside that script's
  // own `load` closure and are otherwise unreachable from here).
  // -------------------------------------------------------------------------

  var PC = window.__popChunkCfg || {dir: 'pop_chunks', deg: 0.04, res: 11};
  var AR = P.access_recompute || {};
  // Outer straight-line catchment radius. `walk_decay` is an offset-power
  // curve that never reaches zero, so without a cutoff a single stop would
  // touch the whole metro; 2000 m is the real pipeline's own outer
  // walk-distance step (see the params file's comment).
  var ACCESS_R_M = (typeof AR.max_walk_distance_m === 'number') ? AR.max_walk_distance_m : 2000;
  var HEADWAY_CV = (typeof AR.headway_cv === 'number') ? AR.headway_cv : 0.3;

  var chunkCache = {};        // key -> rows array, once fetched
  var chunkIndex = null;      // {key: 1} of chunks that actually exist
  // Test/inspection hooks: which chunk files this page has actually pulled.
  window.__fetchedChunks = [];
  window.__popChunkCache = chunkCache;

  function popChunkKey(lat, lng) {
    return Math.floor(lat / PC.deg) + '_' + Math.floor(lng / PC.deg);
  }

  function loadChunkIndex() {
    if (chunkIndex) return Promise.resolve(chunkIndex);
    return fetch(PC.dir + '/index.json').then(function(r) {
      if (!r.ok) throw new Error('no index');
      return r.json();
    }).then(function(j) {
      chunkIndex = {};
      (j.keys || []).forEach(function(k) { chunkIndex[k] = 1; });
      window.__popChunkIndexMeta = {n_chunks: j.n_chunks, n_cells: j.n_cells, deg: j.deg, res: j.res};
      return chunkIndex;
    }).catch(function() {
      // No index (population chunks were never generated for this study):
      // the recompute degrades to "unavailable" rather than throwing, and
      // the summary bar says so.
      chunkIndex = null;
      return null;
    });
  }

  function loadChunk(key) {
    if (chunkCache[key]) return Promise.resolve(chunkCache[key]);
    return fetch(PC.dir + '/' + key + '.json').then(function(r) {
      if (!r.ok) throw new Error('missing chunk ' + key);
      return r.json();
    }).then(function(j) {
      chunkCache[key] = j.cells || [];
      window.__fetchedChunks.push(key);
      return chunkCache[key];
    }).catch(function() {
      chunkCache[key] = [];
      return chunkCache[key];
    });
  }

  // Item 6 (2026-08-16): the GEOID<->h3-cell chunk loaders, mirroring
  // loadChunkIndex/loadChunk above exactly but for `window.__geoidChunkCfg`
  // -- same chunk keys, so a chunk fetched here always matches the same
  // geographic square already loaded through `loadChunk()`.
  var GC = window.__geoidChunkCfg || {dir: 'geoid_chunks', deg: 0.04, level: 'blockgroup'};
  var geoidChunkCache = {};
  var geoidChunkIndex = null;

  function loadGeoidChunkIndex() {
    if (geoidChunkIndex) return Promise.resolve(geoidChunkIndex);
    return fetch(GC.dir + '/index.json').then(function(r) {
      if (!r.ok) throw new Error('no geoid index');
      return r.json();
    }).then(function(j) {
      geoidChunkIndex = {};
      (j.keys || []).forEach(function(k) { geoidChunkIndex[k] = 1; });
      return geoidChunkIndex;
    }).catch(function() {
      geoidChunkIndex = null;
      return null;
    });
  }

  function loadGeoidChunk(key) {
    if (geoidChunkCache[key]) return Promise.resolve(geoidChunkCache[key]);
    return fetch(GC.dir + '/' + key + '.json').then(function(r) {
      if (!r.ok) throw new Error('missing geoid chunk ' + key);
      return r.json();
    }).then(function(j) {
      geoidChunkCache[key] = (j && j.map) || {};
      return geoidChunkCache[key];
    }).catch(function() {
      geoidChunkCache[key] = {};
      return geoidChunkCache[key];
    });
  }

  // Great-circle distance in metres. Leaflet's `map.distance` would do the
  // same thing, but it allocates an L.LatLng per call and this runs once per
  // (cell, station) pair over tens of thousands of cells.
  function haversineM(lat1, lng1, lat2, lng2) {
    var R = 6371008.8;   // mean Earth radius, same value Leaflet's spherical CRS uses
    var d2r = Math.PI / 180;
    var dLat = (lat2 - lat1) * d2r, dLng = (lng2 - lng1) * d2r;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(lat1 * d2r) * Math.cos(lat2 * d2r) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  // BRT is drawn/labelled as its own mode but SCORES exactly as tram
  // (`modes.brt.scores_as` in the params file, mirroring
  // `transitlos.scoring.mrc.MR_mode`' rail/tram/bus tiers).
  function scoringMode(m) { return ((MODES[m] || {}).scores_as) || m; }

  // Commercial (door-to-door) average speed of the whole route: track time
  // from each segment's own effective speed, plus this mode's dwell at every
  // station except the terminus. This is the route-level number
  // `stop_score`'s `speed_score` factor wants -- the real pipeline's
  // `avg_speed_kmh` is likewise a per-route, dwell-inclusive figure, not an
  // instantaneous per-segment one. Returns null while any segment still has
  // no grade separation (and therefore no speed) assigned.
  function routeAvgSpeedKmh(r) {
    var nSeg = Math.max(0, r.points.length - 1);
    if (!nSeg) return null;
    var km = 0, hours = 0;
    for (var i = 0; i < nSeg; i++) {
      var v = effectiveSegmentSpeedKmh(r, i);
      if (!v || !isFinite(v) || v <= 0) return null;
      var l = segmentLengthKm(r, i);
      km += l; hours += l / v;
    }
    var nSt = r.points.filter(function(p) { return p.is_station; }).length;
    hours += Math.max(0, nSt - 1) * dwellSecondsPerStop(r.mode) / 3600.0;
    if (hours <= 0 || km <= 0) return null;
    return km / hours;
  }

  // 2026-09-22, explicit user request ("never take into account for the
  // new stop scores any headways of any other lines"): this used to ALSO
  // blend in every OTHER route in the active scenario whose station fell
  // within `STOP_SNAP_M` of this one -- removed. A new stop's score now
  // depends only on its own route's headway plus the real current
  // network's already-existing service at that location
  // (`window.__stopsData`, still included -- that's real, already-there
  // service a rider would actually experience, not another drawn line),
  // matching the MapLibre port's `resolvedLines()`, which never blended
  // across lines to begin with.
  function headwaysAt(lat, lng, route) {
    var out = [];
    if (route.headway_minutes > 0) out.push(route.headway_minutes);
    var want = scoringMode(route.mode);
    var recs = (window.__stopsData && window.__stopsData.records) || [];
    for (var i = 0; i < recs.length; i++) {
      var rec = recs[i];
      if (String(rec.mode || '').toLowerCase() !== want) continue;
      if (!(rec.headway_minutes > 0)) continue;
      if (haversineM(lat, lng, rec.lat, rec.lon) > STOP_SNAP_M) continue;
      out.push(rec.headway_minutes);
    }
    return out;
  }

  // The study-area baseline the bar reports: the population-weighted mean
  // level_of_service over the whole metro, straight from the stats panel's own
  // data (`window.__statsData`) rather than recomputed here. Note that a
  // population-weighted mean of population-weighted means over a partition is
  // exactly the population-weighted mean over the underlying res-11 cells, so
  // reading it off the coarser stats resolution is exact, not an
  // approximation -- and it means the recompute's `impact` (sum of
  // gain*population over res-11 cells) converts to a metro-wide access delta
  // by a single division by the same total population.
  var _baseline = undefined;
  function baselineStats() {
    if (_baseline !== undefined) return _baseline;
    _baseline = null;
    var sd = window.__statsData;
    if (sd) {
      var d = sd.metro || sd[Object.keys(sd)[0]];
      if (d && d.level_of_service && d.population) {
        // 2026-09-23, explicit user request (item 4): the ranking/
        // distribution summary and the top-center bar's overall score must
        // be a population-weighted MEAN, not a median -- supersedes the
        // 2026-09-02 "top bar should be median not mean" decision recorded
        // here previously. Reverted back to a population-weighted mean,
        // now consistently with the Distribution tab's summary line and
        // the Place-rank tab's default "Mean" aggregate (both also
        // switched to mean the same day).
        var num = 0, den = 0;
        for (var i = 0; i < d.level_of_service.length; i++) {
          var a = d.level_of_service[i], p = d.population[i];
          if (a == null || p == null || isNaN(a) || isNaN(p) || p < 0) continue;
          num += a * p; den += p;
        }
        if (den > 0) {
          _baseline = {access: num / den, population: den};
        }
      }
    }
    return _baseline;
  }

  // Changed-since-last-Compute detection: everything the recompute reads off
  // a route (geometry, station flags, mode, headway, grade separations,
  // speed overrides), and nothing it doesn't (name, color).
  function scenarioSignature(sc) {
    if (!sc) return '';
    return JSON.stringify((sc.routes || []).map(function(r) {
      return [r.mode, r.headway_minutes,
        r.points.map(function(p) { return [p.lat.toFixed(6), p.lng.toFixed(6), p.is_station ? 1 : 0]; }),
        (r.segments || []).map(function(s) { return [s.grade_separation || null, s.speed_kmh_override || null]; })];
    }));
  }

  // impact_per_million_dollar -> emoji, from the params' `impact_score`
  // block. AMBIGUITY RESOLVED: the spec asks for three emoji at 100/200/300
  // AND for linear interpolation between them, which cannot both be literally
  // true of a discrete glyph. Both halves are honored: `score01` is the
  // genuine linear interpolation between the sad and happy thresholds (shown
  // in the bar's tooltip), and the glyph shown is the nearest of the three
  // configured anchors on that same linear scale, with >= happy and <= sad
  // pinned exactly.
  function impactEmoji(x) {
    var cfg = P.impact_score || {}, em = cfg.emoji || {};
    var happy = cfg.happy_threshold, sad = cfg.sad_threshold, med = cfg.medium_value;
    if (x == null || !isFinite(x) || typeof happy !== 'number' || typeof sad !== 'number') {
      return {emoji: '', score01: null};
    }
    var score01 = Math.max(0, Math.min(1, (x - sad) / (happy - sad)));
    if (x >= happy) return {emoji: em.happy || '', score01: score01};
    if (x <= sad) return {emoji: em.sad || '', score01: score01};
    var anchors = [[sad, em.sad], [(typeof med === 'number' ? med : (sad + happy) / 2), em.medium], [happy, em.happy]];
    var best = anchors[1], bestD = Infinity;
    anchors.forEach(function(a) { var d = Math.abs(x - a[0]); if (d < bestD) { bestD = d; best = a; } });
    return {emoji: best[1] || '', score01: score01};
  }
  window.__impactEmoji = impactEmoji;

  var lastCompute = null;
  // Per-scenario history of the last successful Compute, keyed by scenario
  // name -- `lastCompute` alone only ever reflects whichever scenario was
  // active the moment Compute was last pressed, so the stats panel's
  // scenario dropdown (item 1) needs this separate map to know which OTHER
  // scenarios have ever been computed, and to fetch their own results
  // without disturbing the currently active one.
  var computeResultsByScenario = {};

  function scenarioCostMusd(sc) {
    var total = 0, partial = false;
    (sc ? sc.routes : []).forEach(function(r) {
      var c = routeCost(r);
      total += c.total_musd;
      if (c.partial) partial = true;
    });
    return {total_musd: total, partial: partial};
  }

  // The recompute proper. Returns a Promise resolving to the result object
  // (also stashed on `window.__editor.lastCompute`).
  function computeAccess() {
    var sc = activeScenarioObj();
    var res = {
      ok: false, reason: '', n_stations: 0, n_stations_scored: 0,
      n_chunks: 0, n_cells_in_buffer: 0, n_cells_improved: 0,
      impact: 0, cost_musd: 0, cost_partial: false,
      baseline_access: null, new_access: null, impact_per_musd: null,
      signature: scenarioSignature(sc)
    };
    var base = baselineStats();
    res.baseline_access = base ? base.access : null;
    res.new_access = res.baseline_access;
    var cost = scenarioCostMusd(sc);
    res.cost_musd = cost.total_musd; res.cost_partial = cost.partial;

    if (!window.__jsStopScore || !window.__jsWalkDecay || !window.__disc) {
      res.reason = 'scoring mirrors unavailable (no stats panel on this map)';
      lastCompute = res; renderSummary(); return Promise.resolve(res);
    }
    if (!base) { res.reason = 'no baseline stats'; lastCompute = res; renderSummary(); return Promise.resolve(res); }

    // Every station of EVERY route in the scenario (spec: the whole current
    // scenario, not just the selected route).
    var stations = [];
    (sc ? sc.routes : []).forEach(function(r) {
      var spd = routeAvgSpeedKmh(r);
      r.points.forEach(function(p) {
        if (!p.is_station) return;
        var st = {lat: p.lat, lng: p.lng, route: r, point: p, speed_kmh: spd, stop_score: null, mode: scoringMode(r.mode)};
        st.headway_minutes = aggregateHeadway(headwaysAt(p.lat, p.lng, r));
        if (spd && st.headway_minutes) {
          // x100: `window.__jsStopScore` (shared with the Discretization
          // tab's own 0-1 plot, deliberately left at that scale) returns
          // 0-1, but real access comparisons here are against 0-100
          // `level_of_service` -- same fix as the MapLibre editor's own
          // local `__jsStopScore` copy. `st.stopScore01` keeps the raw 0-1
          // value too, since `__jsWalkDecay`'s D(t; stop_score) coupling
          // (2026-09-28) needs the same [0,1]-ish scale `walk_access.py`
          // itself uses, not the x100 display scale.
          st.stopScore01 = window.__jsStopScore(st.mode, spd, st.headway_minutes, HEADWAY_CV);
          st.stop_score = 100 * st.stopScore01;
        }
        // Item 4: stash the computed score directly on the route's own point
        // object (not just this transient `stations` array) -- `stationMarker`
        // reads `p.__stopScore` from there so a marker rebuilt at ANY later
        // time (route re-render, re-entering edit mode, etc.) keeps showing
        // its last-computed color without needing `lastCompute` at hand.
        p.__stopScore = st.stop_score;
        stations.push(st);
      });
    });
    res.n_stations = stations.length;
    var usable = stations.filter(function(s) { return s.stop_score != null && isFinite(s.stop_score); });
    res.n_stations_scored = usable.length;
    res.stations = stations;
    if (!usable.length) {
      res.reason = stations.length
        ? 'stations need a headway and a grade separation on every segment'
        : 'no stations yet';
      lastCompute = res; renderSummary(); return Promise.resolve(res);
    }

    return loadChunkIndex().then(function(idx) {
      if (!idx) {
        res.reason = 'population chunks not available (run pop_chunks generator)';
        lastCompute = res; renderSummary(); return res;
      }
      // Which chunk squares the union of the stations' buffers covers.
      var keys = {};
      usable.forEach(function(s) {
        var dLat = ACCESS_R_M / 111320.0;
        var dLng = ACCESS_R_M / (111320.0 * Math.max(0.05, Math.cos(s.lat * Math.PI / 180)));
        var i0 = Math.floor((s.lat - dLat) / PC.deg), i1 = Math.floor((s.lat + dLat) / PC.deg);
        var j0 = Math.floor((s.lng - dLng) / PC.deg), j1 = Math.floor((s.lng + dLng) / PC.deg);
        for (var i = i0; i <= i1; i++) for (var j = j0; j <= j1; j++) {
          var k = i + '_' + j;
          if (idx[k]) keys[k] = 1;
        }
      });
      var keyList = Object.keys(keys);
      res.n_chunks = keyList.length;
      res.chunk_keys = keyList;
      // Item 6: fetch the matching GEOID chunks (same keys, see `loadGeoidChunk`)
      // alongside the population chunks -- bounded by the same "just the
      // drawn area" locality, never the whole metro. `loadGeoidChunkIndex()`
      // degrades to `null` (no fetches) for a study with no census chunks.
      var geoidChunksReady = loadGeoidChunkIndex().then(function(gIdx) {
        if (!gIdx) return [];
        return Promise.all(keyList.filter(function(k) { return gIdx[k]; }).map(loadGeoidChunk));
      });
      return Promise.all([Promise.all(keyList.map(loadChunk)), geoidChunksReady]).then(function(both) {
        var chunks = both[0];
        var speedMps = window.__disc.walkingSpeedMps;
        var impact = 0, nBuf = 0, nImp = 0;
        var sample = null;
        // h3_cell -> recomputed level_of_service for every chunk row this
        // scenario's stations reach, whether or not that station raised the
        // cell's score. Consumed by the stats panel's `getStatsData` (see
        // `_stats_panel_js`) to swap recomputed values into the
        // regression/R^2/ANOVA math for the active scenario's metro/core
        // rows -- joined on `h3_cell`, which `_stats_json_data` includes in
        // `window.__statsData` for exactly this purpose. equity_flag /
        // development percentages are never read through this map, so they
        // stay pinned to the static baseline per spec.
        var h3AccessOverrides = {};
        chunks.forEach(function(rows) {
          for (var ci = 0; ci < rows.length; ci++) {
            var row = rows[ci];                       // [h3, lat, lng, pop, access]
            var lat = row[1], lng = row[2], pop = row[3], oldA = row[4];
            var best = oldA, inBuf = false, bestStop = null, bestD = null;
            for (var si = 0; si < usable.length; si++) {
              var s = usable[si];
              var d = haversineM(lat, lng, s.lat, s.lng);
              if (d > ACCESS_R_M) continue;
              inBuf = true;
              // accessibility_score = stop_score * D(walk_time), exactly
              // accessibility_score.py -- with walk_time derived from the
              // straight-line distance at the region's own walking speed
              // (`parameters.walking_speed_mps`, via window.__disc), NOT a
              // street-network distance. That simplification is the explicit
              // instruction for this what-if tool.
              var a = s.stop_score * window.__jsWalkDecay(d / speedMps / 60.0, s.stopScore01, s.mode);
              // "Best nearby stop wins": accessibility_score is a per-cell
              // max over stops, so a new stop only ever raises a cell's score
              // (never lowers it), and the pre-edit value stands in for every
              // stop of the real network already serving that cell.
              if (a > best) { best = a; bestStop = s; bestD = d; }
            }
            if (!inBuf) continue;
            nBuf += 1;
            h3AccessOverrides[row[0]] = {access: best, gainBase: oldA, population: pop};
            if (best > oldA) {
              nImp += 1;
              // See the MapLibre `computeAccess()`'s identical fix for why
              // /100: best/oldA are 0-100 scale, impact is defined in 0-1
              // scale points.
              impact += (best - oldA) / 100 * pop;
              if (!sample || (best - oldA) > (sample.gain)) {
                sample = {h3_cell: row[0], lat: lat, lng: lng, population: pop,
                          old_access: oldA, new_access: best, gain: best - oldA,
                          distance_m: bestD, walk_minutes: bestD / speedMps / 60.0,
                          stop_score: bestStop ? bestStop.stop_score : null,
                          stop_headway_minutes: bestStop ? bestStop.headway_minutes : null,
                          stop_speed_kmh: bestStop ? bestStop.speed_kmh : null};
              }
            }
          }
        });
        res.n_cells_in_buffer = nBuf;
        res.n_cells_improved = nImp;
        res.impact = impact;
        res.h3AccessOverrides = h3AccessOverrides;
        res.max_gain_cell = sample;
        res.new_access = base.access + impact / base.population;
        res.total_population = base.population;
        res.impact_per_musd = (res.cost_musd > 0) ? (impact / res.cost_musd) : null;
        res.ok = true;
        lastCompute = res;
        if (S.activeScenario) computeResultsByScenario[S.activeScenario] = res;
        // Item 5: feed the base map's own hexagon/circle fill color the same
        // recomputed values the stats panel already reads (see
        // `_H3_OVERRIDE_LOOKUP_JS`) -- a plain global rather than something
        // threaded through Leaflet, since the style functions are ordinary
        // JS closures with no other channel back to this one. Left in place
        // (not cleared) after a failed Compute or a route edit that hasn't
        // been re-Computed yet, same staleness tolerance `lastCompute`
        // itself already has.
        window.__h3AccessOverrides = h3AccessOverrides;
        redrawH3Shapes();
        // Item 6: derive GEOID-level deltas from the exact same
        // `h3AccessOverrides` just computed -- for every touched h3 cell,
        // if a fetched geoid chunk says which GEOID it belongs to, add its
        // population-weighted (new - old) contribution to that GEOID's
        // running sum. `_census_geoid_override_lookup_js` (build.py) divides
        // this sum by the polygon's OWN total population and adds it to the
        // baked `level_of_service` -- i.e. only the touched cells' share of the
        // population-weighted mean is updated; untouched member cells keep
        // contributing their original baked share implicitly, since they
        // never appear in this sum. See `pop_chunks.build_geoid_chunks_from_h3_and_census`'s
        // docstring for the one simplification this makes (no nearest-match
        // fallback at polygon edges).
        var geoidAccessOverrides = {};
        Object.keys(geoidChunkCache).forEach(function(k) {
          var m = geoidChunkCache[k];
          for (var cellId in m) {
            var ov = h3AccessOverrides[cellId];
            if (!ov || ov.access == null || ov.gainBase == null) continue;
            var gid = m[cellId];
            var pop = (ov.population != null && ov.population >= 0) ? ov.population : 0;
            geoidAccessOverrides[gid] = (geoidAccessOverrides[gid] || 0) + (ov.access - ov.gainBase) * pop;
          }
        });
        window.__geoidAccessOverrides = geoidAccessOverrides;
        redrawCensusShapes();
        // Item 4: `p.__stopScore` was just (re)written on every station point
        // above -- rebuild the markers so the new stop-score tint actually
        // shows. Both the always-visible "other routes" layer and (if one is
        // active) the highlighted edit-mode route need it; `renderActiveRoute`
        // is declared further down this closure but hoisted, so it's callable
        // here.
        renderOtherRoutes();
        if (S.active && S.activeRouteId) renderActiveRoute();
        renderSummary();
        return res;
      });
    });
  }

  // Only the h3_cell-keyed shape layers can possibly change color from
  // `window.__h3AccessOverrides` (see `_H3_OVERRIDE_LOOKUP_JS` -- census is
  // GEOID-keyed and silently no-ops, streets/development have their own
  // unrelated style functions) -- redrawing those two is enough to pick up
  // a fresh Compute's overrides, without the cost of also redrawing every
  // other vector-tile layer on the page.
  function redrawH3Shapes() {
    if (!window.__vgLayers) return;
    Object.keys(window.__vgLayers).forEach(function(k) {
      if (k.indexOf('hexagons:') !== 0 && k.indexOf('circles:') !== 0) return;
      if (window.__vgLayers[k].redraw) window.__vgLayers[k].redraw();
    });
  }

  // Item 6: the census "blockgroup" level's style function is the only one
  // that reads `window.__geoidAccessOverrides` (see `CENSUS_LIVE_RECOLOR_LEVEL`
  // in build.py); other census levels' style function is the old GEOID-agnostic
  // no-op, but redrawing all `census:*` layers is cheap and simplest, and a
  // no-op style change is a harmless repaint for the other levels.
  function redrawCensusShapes() {
    if (!window.__vgLayers) return;
    Object.keys(window.__vgLayers).forEach(function(k) {
      if (k.indexOf('census:') !== 0) return;
      if (window.__vgLayers[k].redraw) window.__vgLayers[k].redraw();
    });
  }

  function fmtNum(v, dp) {
    if (v == null || !isFinite(v)) return '-';
    return v.toLocaleString(undefined, {minimumFractionDigits: dp, maximumFractionDigits: dp});
  }

  // The one-line top-center bar. Order (spec): name, level of service, then --
  // custom scenarios only -- cost, impact, impact/$M and the emoji. Labels
  // abbreviated so it fits on one line.
  function renderSummary() {
    var barName = $('editSummaryName'), rest = $('editSummaryRest');
    if (!barName || !rest) return;
    var shown = S.activeScenario || RESERVED;
    barName.textContent = shown;
    var base = baselineStats();
    var parts = [];
    function push(k, v, cls) {
      // Empty `k` (used for the top-line score, item 3: "instead of access
      // xx I would like to have just the number xxx") omits the label span
      // entirely -- just the separator dot and the bare value.
      parts.push('<span class="sep">&middot;</span>' + (k ? '<span class="k">' + k + '</span> ' : '') +
                 '<span class="v' + (cls ? ' ' + cls : '') + '">' + v + '</span>');
    }
    if (isReserved(shown)) {
      // The real network: level of service only -- there is nothing to cost and
      // no impact to attribute, since it is not editable.
      push('', base ? fmtNum(base.access, 2) : '-');
      rest.innerHTML = parts.join('');
      rest.title = base ? ('Population-weighted mean transit level of service over the metro study area (' +
                           fmtNum(base.population, 0) + ' people)') : '';
      return;
    }
    var sc = activeScenarioObj();
    var stale = !lastCompute || lastCompute.signature !== scenarioSignature(sc);
    var c = scenarioCostMusd(sc);
    var acc = (!stale && lastCompute && lastCompute.new_access != null) ? lastCompute.new_access
              : (base ? base.access : null);
    push('', acc == null ? '-' : fmtNum(acc, 2));
    if (!stale && lastCompute && lastCompute.ok && base) {
      var dv = lastCompute.new_access - base.access;
      parts.push(' <span class="k">(' + (dv >= 0 ? '+' : '') + fmtNum(dv, 2) + ')</span>');
    }
    push('cost', fmtMusd(c.total_musd) + (c.partial ? '*' : ''));
    if (stale) {
      parts.push('<span class="sep">&middot;</span><span class="stale">press Compute</span>');
      rest.innerHTML = parts.join('');
      rest.title = 'The scenario changed since the last Compute.';
      return;
    }
    if (!lastCompute.ok) {
      parts.push('<span class="sep">&middot;</span><span class="stale">' + lastCompute.reason + '</span>');
      rest.innerHTML = parts.join('');
      rest.title = lastCompute.reason;
      return;
    }
    // Impact is population-weighted, and the res-11 grid's per-cell
    // population is fractional (dasymetric), so a small scenario's impact can
    // legitimately be < 1 -- rounding it to a whole number there would print a
    // bare "0" for a real, non-zero result.
    push('impact', fmtNum(lastCompute.impact, Math.abs(lastCompute.impact) < 100 ? 1 : 0));
    var ipm = lastCompute.impact_per_musd;
    push('impact/$M', ipm == null ? '-' : fmtNum(ipm, 1));
    var e = impactEmoji(ipm);
    if (e.emoji) parts.push('<span class="emoji">' + e.emoji + '</span>');
    rest.innerHTML = parts.join('');
    rest.title = 'score = metro population-weighted mean transit level of service (baseline mean plus this scenario\'s population-weighted delta)' +
      ' | impact = sum over affected res-' + PC.res + ' cells of (new - old) access x population' +
      ' | impact/$M = impact per million USD' +
      (e.score01 == null ? '' : ' | impact_score (0-1, linear between the sad/happy thresholds) = ' + e.score01.toFixed(2)) +
      ' | ' + lastCompute.n_cells_improved + ' cells improved, ' + lastCompute.n_chunks + ' population chunks fetched';
  }
  window.__renderEditSummary = renderSummary;

  function runCompute() {
    var st = $('editorComputeStatus');
    if (st) st.textContent = 'Computing...';
    var btn = $('editorCompute');
    if (btn) btn.disabled = true;
    return computeAccess().then(function(r) {
      if (btn) btn.disabled = false;
      if (!st) return r;
      st.textContent = r.ok
        ? (r.n_stations_scored + ' stations, ' + r.n_chunks + ' chunks, ' +
           r.n_cells_improved.toLocaleString() + ' cells improved')
        : ('Not computed: ' + r.reason);
      return r;
    }).catch(function(err) {
      if (btn) btn.disabled = false;
      if (st) st.textContent = 'Compute failed: ' + err;
      return null;
    });
  }

  // --- enter / exit edit mode --------------------------------------------
  // Redraw of the vector-tile shape layers. `_control_panel_js`'s own
  // `__redrawMatching` is closure-local to that script's `load` handler and
  // therefore unreachable from here (see `__fmtLegendNum`'s comment on why
  // cross-script helpers must live on `window`) -- so this block keeps its
  // own two-line copy rather than reaching for it.
  function redrawShapes() {
    if (!window.__vgLayers) return;
    Object.keys(window.__vgLayers).forEach(function(k) {
      if (k.indexOf('streets:') === 0 || k.indexOf('development:') === 0) return;
      if (window.__vgLayers[k].redraw) window.__vgLayers[k].redraw();
    });
  }

  // Every Leaflet.VectorGrid tile canvas writes `pointerEvents = 'auto'` onto
  // ITSELF (`L.Canvas.Tile.initialize`), and whichever canvas is topmost at a
  // pixel receives the DOM click and discards it if it finds no feature --
  // exactly the bug `__makeStreetsClickThrough` exists to work around for the
  // streets layer. In edit mode the same thing happened to the hexagon/
  // circle/census canvas: neither Leaflet's `map click` nor Geoman's
  // `pm:vertexadded` ever fired, so drawing was silently impossible
  // (reproduced headless: `document.elementFromPoint` returned the shape
  // canvas with `pointer-events: auto`). While editing, ALL vector-tile
  // canvases opt out of hit-testing so clicks reach the map/drawing layer;
  // shape popups are not wanted mid-edit anyway. A CSS class on the map
  // container (not per-canvas JS) so lazily-created tiles are covered too,
  // and `!important` to beat VectorGrid's inline value.
  //
  // The same applies to the two other interactive overlays a click can land
  // on: the real transit-line polylines (their own `routeLinesPane_*` panes,
  // SVG paths that DO consume clicks) and the stop markers / cluster bubbles
  // in `markerPane`. Headless probing of `document.elementFromPoint` at the
  // click coordinates showed both stealing points mid-draw, so both go
  // click-through while editing as well. The stop layers are targeted by
  // their OWN classes (`stop-cluster-icon` / `stop-marker-icon` / the two
  // annotation classes, all from `_stops_layer_block`) rather than by
  // "everything in markerPane": Geoman's vertex markers live in that same
  // pane and must stay clickable/draggable for "Move node", and they also
  // carry Leaflet's generic `leaflet-marker-icon` class, so any selector
  // written in terms of that class hits both (an earlier attempt did
  // exactly that and silently disabled nothing). Descendants are listed
  // explicitly because Leaflet.markercluster's inner div sets its own
  // `pointer-events`, which an inherited value from the icon cannot
  // override -- headless probing found a cluster's INNER div receiving the
  // click and firing `zoomToBoundsOnClick`, jumping the map two zoom
  // levels mid-edit.
  var __editClickThroughStyle = document.createElement('style');
  __editClickThroughStyle.textContent = [
    '.transitlos-editing .leaflet-tile-pane canvas.leaflet-tile,',
    '.transitlos-editing .leaflet-pane[class*="routeLines"],',
    // NB the selector is `routeLines`, not `routeLinesPane`: Leaflet's
    // `createPane('routeLinesPane_bus')` STRIPS the literal "Pane" from the
    // name when building the class, yielding
    // `leaflet-routeLines_bus-pane`.
    // leaflet.css gives every interactive SVG path an explicit
    // `pointer-events: auto`, which an inherited `none` from its pane div
    // cannot override -- the real transit lines kept eating draw clicks
    // until the paths themselves were targeted.
    '.transitlos-editing .leaflet-pane[class*="routeLines"] path,',
    '.transitlos-editing .stop-cluster-icon, .transitlos-editing .stop-cluster-icon *,',
    '.transitlos-editing .stop-marker-icon, .transitlos-editing .stop-marker-icon *,',
    '.transitlos-editing .stop-name-anno, .transitlos-editing .stop-routes-anno',
    '  { pointer-events: none !important; }'
  ].join('\n');
  document.head.appendChild(__editClickThroughStyle);

  // Geoman toggles the map's own interaction handlers while a draw is in
  // progress and RE-ENABLES doubleClickZoom when the draw ends, undoing the
  // one-shot disable done on entering edit mode -- so this is re-applied
  // after every draw and on every mode change, not just once.
  function suspendDblClickZoom() {
    if (S.active && mapRef.doubleClickZoom && mapRef.doubleClickZoom.enabled()) {
      mapRef.doubleClickZoom.disable();
    }
  }

  function enterEditMode() {
    if (S.active) return;
    S.active = true;
    $('editModeButton').classList.add('active');
    mapRef.getContainer().classList.add('transitlos-editing');
    // Geoman finishes a line on double-click, and that same double-click
    // otherwise ALSO fires Leaflet's doubleClickZoom -- the map jumped a
    // zoom level the instant a route was finished, dragging every node out
    // from under the cursor (caught headless: nodes ended up at negative
    // container coordinates right after drawing). Suspended for the whole
    // edit session and restored on exit.
    S.restore.dblClickZoom = !!(mapRef.doubleClickZoom && mapRef.doubleClickZoom.enabled());
    suspendDblClickZoom();
    editLayer.addTo(mapRef);

    // (a) streets off, remembering whether they were on. Driven through the
    // checkbox's own change event so the single source of truth for that
    // layer stays `_control_panel_js`'s handler.
    var streetsCb = $('streetsCheckbox');
    S.restore.streetsWasOn = !!(streetsCb && streetsCb.checked);
    if (streetsCb && streetsCb.checked) {
      streetsCb.checked = false;
      streetsCb.dispatchEvent(new Event('change'));
    }
    // (b) halve whatever shape opacity is currently in effect. This is the
    // global multiplier the "Hex/circle/census opacity" slider drives; the
    // data-driven opacity-by-field/contrast system multiplies on top of it
    // inside `opacityFromField`, so a 0.5x here halves the *rendered*
    // opacity of every shape feature whatever the field settings are.
    var shapeSel = $('shapeSelect');
    var shapeVisible = !shapeSel || shapeSel.value !== 'none';
    S.restore.shapeOpacity = (typeof window.__shapeOpacity === 'number') ? window.__shapeOpacity : 1;
    S.restore.shapeHalved = false;
    if (shapeVisible) {
      window.__shapeOpacity = S.restore.shapeOpacity * 0.5;
      S.restore.shapeHalved = true;
      var lbl = $('shapeOpacityValue');
      if (lbl) lbl.textContent = Math.round(window.__shapeOpacity * 100) + '%';
      redrawShapes();
    }

    if (S.activeScenario) { $('editorPanel').style.display = 'block'; refreshPanel(); }
    else openScenarioModal();
  }

  function exitEditMode() {
    if (!S.active) return;
    setMode('idle');
    S.active = false;
    $('editModeButton').classList.remove('active');
    mapRef.getContainer().classList.remove('transitlos-editing');
    if (S.restore.dblClickZoom && mapRef.doubleClickZoom) mapRef.doubleClickZoom.enable();
    $('editorPanel').style.display = 'none';
    $('editorScenarioModal').style.display = 'none';
    // The summary bar is NOT hidden here: the spec wants it visible in AND
    // out of edit mode. Outside edit mode it reports whatever scenario is
    // still selected, or the reserved "current" one.
    renderSummary();
    mapRef.removeLayer(editLayer);
    renderOtherRoutes();   // the just-active route rejoins the plain always-visible layer

    var streetsCb = $('streetsCheckbox');
    if (S.restore.streetsWasOn && streetsCb && !streetsCb.checked) {
      streetsCb.checked = true;
      streetsCb.dispatchEvent(new Event('change'));
    }
    if (S.restore.shapeHalved) {
      window.__shapeOpacity = S.restore.shapeOpacity;
      var lbl = $('shapeOpacityValue');
      if (lbl) lbl.textContent = Math.round(window.__shapeOpacity * 100) + '%';
      redrawShapes();
    }
  }

  // --- scenario modal -----------------------------------------------------
  function openScenarioModal() {
    var sel = $('editorScenarioSelect');
    sel.innerHTML = '';
    // The reserved "current" scenario always exists as a read-only baseline.
    var opt = document.createElement('option');
    opt.value = RESERVED;
    opt.textContent = RESERVED + " (today's network, read-only)";
    sel.appendChild(opt);
    S.scenarios.forEach(function(sc) {
      var o = document.createElement('option');
      o.value = sc.name; o.textContent = sc.name;
      sel.appendChild(o);
    });
    // First time (no user scenarios yet) the picker is hidden entirely: the
    // only ways out are naming a new scenario or cancelling out of edit mode.
    $('editorPickExisting').style.display = S.scenarios.length ? 'block' : 'none';
    $('editorScenarioModalTitle').textContent = S.scenarios.length ? 'Choose a scenario' : 'Name your first scenario';
    $('editorScenarioError').textContent = '';
    $('editorNewScenarioName').value = '';
    $('editorScenarioModal').style.display = 'flex';
    $('editorPanel').style.display = 'none';
  }

  function createScenario() {
    var name = ($('editorNewScenarioName').value || '').trim();
    var err = $('editorScenarioError');
    if (!name) { err.textContent = 'Please enter a scenario name.'; return; }
    if (isReserved(name)) { err.textContent = '"' + RESERVED + '" is reserved for the real network.'; return; }
    if (scenarioByName(name)) { err.textContent = 'A scenario with that name already exists.'; return; }
    S.scenarios.push({name: name, routes: []});
    S.activeScenario = name;
    S.activeRouteId = null;
    $('editorScenarioModal').style.display = 'none';
    // Creating a scenario (unlike merely switching to one, item 9) is
    // inherently an editing action -- entering edit mode here is the
    // intended behavior, not a side effect to avoid.
    if (!S.active) { enterEditMode(); return; }
    $('editorPanel').style.display = 'block';
    refreshPanel();
  }

  function continueScenario() {
    S.activeScenario = $('editorScenarioSelect').value;
    S.activeRouteId = null;
    $('editorScenarioModal').style.display = 'none';
    // Item 9: switching scenarios is a pure view change -- it must not
    // itself flip `S.active`/enter edit mode. If edit mode is already on,
    // behave as before (open the panel on the newly-selected scenario); if
    // not, just re-render the view (summary bar + always-visible routes)
    // for the new scenario and leave edit mode alone.
    if (S.active) {
      $('editorPanel').style.display = 'block';
      refreshPanel();
    } else {
      renderSummary();
      renderOtherRoutes();
    }
  }

  // --- panel rendering ----------------------------------------------------
  function refreshPanel() {
    var readOnly = isReserved(S.activeScenario);
    // Item 10: the scenario name itself is clickable and opens the same
    // switcher as the "Switch scenario" button.
    $('editorScenarioLine').innerHTML = 'Scenario: <b id="editorScenarioNameClick" style="cursor:pointer;text-decoration:underline dotted;" title="Click to switch scenario">' +
      (S.activeScenario || '-') + '</b>' + (readOnly ? ' <span style="color:#888;">(read-only)</span>' : '');
    var nameEl = $('editorScenarioNameClick');
    if (nameEl) nameEl.addEventListener('click', function() { setMode('idle'); openScenarioModal(); });
    renderSummary();
    var list = $('editorRouteList');
    list.innerHTML = '';
    var sc = activeScenarioObj();
    if (sc) {
      sc.routes.forEach(function(r) { list.appendChild(routeRow(r)); });
      if (!sc.routes.length) list.innerHTML = '<div style="color:#888;">No routes yet.</div>';
    }
    // Real-network routes, listed read-only for context from the data the
    // transit-lines overlay already publishes (`window.__routesData`). They
    // carry no Edit/Delete: only user-created routes are ever editable.
    var real = (window.__routesData && window.__routesData.routes) || [];
    if (real.length) {
      var d = document.createElement('div');
      d.className = 'editor-route-row readonly';
      d.id = 'editorRealRouteCount';
      d.style.marginTop = '4px';
      d.textContent = 'Current network: ' + real.length + ' routes (read-only)';
      list.appendChild(d);
    }
    $('editorNewRoute').style.display = readOnly ? 'none' : 'inline-block';
    $('editorRouteEditor').style.display = (S.activeRouteId && !readOnly) ? 'block' : 'none';
    renderActiveRoute();
    refreshGeomButtons();
    renderOtherRoutes();
  }

  function routeRow(r) {
    var row = document.createElement('div');
    row.className = 'editor-route-row';
    var sw = document.createElement('span');
    sw.className = 'swatch'; sw.style.background = r.color;
    var nm = document.createElement('span');
    nm.className = 'name';
    nm.textContent = r.name + ' (' + r.mode + ', ' + r.points.length + ' pts)';
    row.appendChild(sw); row.appendChild(nm);
    if (r.user_created) {
      var e = document.createElement('button');
      e.textContent = 'Edit'; e.setAttribute('data-edit-route', r.id);
      e.addEventListener('click', function() { selectRoute(r.id); });
      var d = document.createElement('button');
      d.textContent = 'Delete'; d.setAttribute('data-delete-route', r.id);
      d.addEventListener('click', function() { deleteRoute(r.id); });
      row.appendChild(e); row.appendChild(d);
    } else {
      row.classList.add('readonly');
    }
    return row;
  }

  function newRoute() {
    if (isReserved(S.activeScenario)) return;
    var sc = activeScenarioObj();
    if (!sc) return;
    S._routeCounter += 1;
    var mode = 'bus';
    var r = {
      id: 'r' + S._routeCounter,
      name: 'Route ' + S._routeCounter,
      mode: mode,
      color: (MODES[mode] || {}).default_color || '#8b0000',
      headway_minutes: 10,
      user_created: true,
      points: [],
      segments: [],
      cost_musd: null,
      _colorTouched: false
    };
    sc.routes.push(r);
    selectRoute(r.id);
  }

  function selectRoute(id) {
    setMode('idle');
    S.activeRouteId = id;
    var r = activeRoute();
    if (r) {
      $('editRouteName').value = r.name;
      $('editRouteMode').value = r.mode;
      $('editRouteColor').value = r.color;
      $('editRouteHeadway').value = r.headway_minutes;
    }
    refreshPanel();
  }

  function deleteRoute(id) {
    var sc = activeScenarioObj();
    if (!sc) return;
    sc.routes = sc.routes.filter(function(r) { return !(r.id === id && r.user_created); });
    if (S.activeRouteId === id) S.activeRouteId = null;
    setMode('idle');
    refreshPanel();
  }

  // --- geometry rendering -------------------------------------------------
  function clearGeom() {
    editLayer.clearLayers();
    routeLine = null;
    vertexMarkers = [];
    segLayers = [];
  }

  function renderActiveRoute() {
    clearGeom();
    var r = activeRoute();
    // Grade-separation panel is independent of whether the route has any
    // geometry yet -- it must auto-show (default highlighted) the instant
    // draw/extend mode starts, even for a brand-new route with zero points,
    // so it can't sit behind the `!r.points.length` early return below.
    renderGradeSepPanel();
    if (!r || !r.points.length) return;
    var latlngs = r.points.map(function(p) { return [p.lat, p.lng]; });
    if (latlngs.length >= 2) {
      // The edited route always reads as "the one being edited": a black
      // casing underneath (weight 9) with a thinner colored line on top,
      // in its own pane above the real network (see `editorPane`, z 460).
      // What the inner line is colored BY is the mode switch: in
      // grade-separation mode each segment takes its grade-separation color
      // (unset = gray dashed), otherwise the whole route is just route.color.
      editLayer.addLayer(L.polyline(latlngs, {
        color: '#000', weight: 9, opacity: 0.9, pane: 'editorPane', interactive: false
      }));
      routeLine = L.polyline(latlngs, {color: r.color, weight: 5, opacity: 0.95, pane: 'editorPane'});
      routeLine.on('click', onLineClick);
      editLayer.addLayer(routeLine);
      if (S.mode === 'gradesep') {
        // One clickable polyline per segment, drawn on top of `routeLine`
        // so a click lands on a specific segment; `routeLine` itself stays
        // in place (Geoman's "Move node" is attached to it) but is visually
        // covered here.
        for (var si = 0; si < r.points.length - 1; si++) {
          var gs = r.segments[si] ? r.segments[si].grade_separation : null;
          var seg = L.polyline([latlngs[si], latlngs[si + 1]], {
            color: gradeSepColor(gs),
            weight: (si === selectedSeg) ? 8 : 5,
            opacity: 1,
            dashArray: gs ? null : GS_UNSET_DASH,
            pane: 'editorPane'
          });
          seg.__seg = si;
          seg.on('click', onSegmentClick);
          editLayer.addLayer(seg);
          segLayers.push(seg);
        }
      }
    }
    r.points.forEach(function(p, i) {
      var m;
      if (p.is_station) {
        // Item 7: the active route's stations get the same real mode icon
        // as everywhere else -- never a generic dot.
        m = stationMarker(p, r);
        m.setZIndexOffset && m.setZIndexOffset(1000);
      } else {
        // Item 6: a plain (non-station) node is a small black dot, and ONLY
        // ever drawn here -- on the currently-active, edit-mode route. No
        // other layer (`renderOtherRoutes`) draws plain-node markers at all.
        m = L.circleMarker([p.lat, p.lng], {radius: 4, color: '#000', weight: 1, fillColor: '#000', fillOpacity: 1, pane: 'editorPane'});
      }
      m.__idx = i;
      m.on('click', onVertexClick);
      editLayer.addLayer(m);
      vertexMarkers.push(m);
    });
    if (S.mode === 'move') startMove();   // re-attach Geoman after a re-render
    var nSt = r.points.filter(function(p) { return p.is_station; }).length;
    $('editorRouteStats').textContent = r.points.length + ' nodes, ' + nSt + ' stations';
    renderGradeSepPanel();
    renderCost();
  }

  // --- grade-separation panel + live cost readout -------------------------
  function fmtMusd(v) {
    if (v >= 1000) return '$' + (v / 1000).toFixed(2) + 'B';
    return '$' + (Math.round(v * 10) / 10) + 'M';
  }

  function renderCost() {
    var r = activeRoute();
    var el = $('editorCostReadout');
    if (!el) return;
    if (!r || r.points.length < 2) { el.innerHTML = ''; return; }
    var c = routeCost(r);
    // Cached onto the route so export/import and Phase 4's impact-per-$
    // read the same number the panel shows. Null while still partial.
    r.cost_musd = c.partial ? null : c.total_musd;
    r.cost_breakdown = c;
    var head = '<b>Route cost: ' + fmtMusd(c.total_musd) + '</b>';
    if (c.partial) {
      head = '<b>Route cost (partial): ' + fmtMusd(c.total_musd) + '</b>' +
        '<span style="color:#c0392b;"> &mdash; ' + c.n_costed + ' of ' + c.n_segments +
        ' segments costed</span>';
    }
    var vehicleLine = (c.vehicles_needed != null)
      ? (c.vehicles_needed + ' vehicle' + (c.vehicles_needed === 1 ? '' : 's') +
         (c.vehicle_fleet_musd != null ? ' (' + fmtMusd(c.vehicle_fleet_musd) + ')' : '') +
         ' &middot; round trip ' + Math.round(c.round_trip_minutes) + ' min')
      : 'vehicles: set headway to estimate';
    el.innerHTML = head +
      '<div style="color:#666;">' + c.length_km.toFixed(2) + ' km &middot; track ' +
      fmtMusd(c.segments_musd) + ' + stations ' + fmtMusd(c.stations_musd) +
      ' (' + c.n_stations_costed + '/' + c.n_stations + ')</div>' +
      '<div style="color:#666;">' + vehicleLine + '</div>';
  }

  // Single grade-separation control, serving two contexts (replaces the
  // old separate `#editDefaultGradeSep` <select>, deleted as a duplicate):
  //
  //  - "default" mode, while DRAWING a new route or EXTENDING an existing
  //    one (`S.mode === 'draw' || 'extend'`): auto-shown, highlights the
  //    route's current default grade separation, and clicking a button
  //    changes that default live (mirrors what the old dropdown did --
  //    newly-added segments pick it up, and any segment still at the OLD
  //    default is retargeted to the new one; explicit per-segment choices
  //    are left alone).
  //  - "per-segment" mode, while in the dedicated "Grade separation" mode
  //    (`S.mode === 'gradesep'`) with a segment selected: unchanged from
  //    before -- clicking a button assigns just that segment.
  function isDefaultGradeSepMode() {
    return S.mode === 'draw' || S.mode === 'extend';
  }
  // Item 4: outside draw/extend, grade separation is assigned with a
  // "paint bucket" flow -- arm a grade-separation button, then either click
  // segments on the map one at a time or hit "Apply to all route". `armedGradeSep`
  // is the currently-armed value (null = nothing armed); it is reset whenever
  // gradesep mode is entered/left (see `setMode`).
  var armedGradeSep = null;
  function renderGradeSepPanel() {
    var wrap = $('editorGradeSepWrap');
    if (!wrap) return;
    var r = activeRoute();
    var defaultMode = !!(r && isDefaultGradeSepMode());
    var segMode = !!(r && S.mode === 'gradesep');
    var on = defaultMode || segMode;
    wrap.style.display = on ? 'block' : 'none';
    wrap.className = defaultMode ? 'default-mode' : (segMode ? 'paint-mode' : '');
    var applyAllBtn = $('editorGradeSepApplyAll');
    if (applyAllBtn) applyAllBtn.style.display = segMode ? 'block' : 'none';
    if (!on) return;
    var opts = gradeSepOptions(r.mode);
    var host = $('editorGradeSepButtons');
    host.innerHTML = '';
    // In default mode, the highlighted button is the route's live default.
    // In paint mode, the highlighted button is whatever is currently ARMED
    // (not any one segment's value -- segments can each hold different
    // values, so there is nothing single-valued to reflect there).
    var cur = defaultMode ? (r._defaultGradeSepOverride || defaultGradeSep(r.mode, r)) : armedGradeSep;
    opts.forEach(function(gs) {
      var b = document.createElement('button');
      var speed = computedSegmentSpeedKmh(r.mode, gs);
      b.innerHTML = gs + (speed != null ? '<span class="gradesep-btn-speed">' + speed + ' km/h</span>' : '');
      b.setAttribute('data-gradesep', gs);
      b.style.borderLeft = '6px solid ' + gradeSepColor(gs);
      if (gs === cur) b.className = 'on';
      b.addEventListener('click', function() { assignGradeSep(gs); });
      host.appendChild(b);
    });
    $('editorSegLabel').textContent = defaultMode
      ? 'default (applies to new nodes -- live while drawing)'
      : (armedGradeSep
        ? ('armed: ' + armedGradeSep + ' -- click segments to paint, or "Apply to all route"')
        : 'pick a grade separation, then click segments on the map');
    $('editorGradeSepLegend').textContent = 'Dashed gray = not assigned yet.';
    // Speed box: defaults to the computed value for this segment, and shows
    // whether the displayed number is computed or a manual override. Not
    // meaningful in "default" mode (no single segment is selected).
    var sp = $('editorSegSpeed'), note = $('editorSegSpeedNote');
    var seg = (!defaultMode && selectedSeg >= 0) ? r.segments[selectedSeg] : null;
    var computed = seg ? computedSegmentSpeedKmh(r.mode, seg.grade_separation) : null;
    var eff = seg ? effectiveSegmentSpeedKmh(r, selectedSeg) : null;
    sp.disabled = !seg;
    sp.value = (eff === null || eff === undefined) ? '' : eff;
    var overridden = !!(seg && typeof seg.speed_kmh_override === 'number');
    if (!seg) note.textContent = '';
    else if (computed === null) note.textContent = 'Assign a grade separation to get a computed speed (+' + dwellSecondsPerStop(r.mode) + ' s dwell/stop).';
    else note.innerHTML = (overridden ? '<b>Manual override</b> (computed: ' + computed + ' km/h)' : 'Computed from grade separation') +
      ' &middot; +' + dwellSecondsPerStop(r.mode) + ' s dwell/stop';
  }

  // Sets the route's live "default" grade separation (draw/extend mode).
  // Item 3: FORWARD ONLY -- this only changes what `syncSegments` hands to
  // segments created AFTER this point (via `defaultGradeSep(r.mode, r)`
  // reading `r._defaultGradeSepOverride`). It must NOT retroactively touch
  // any segment that already exists (even one that happens to already equal
  // the old default): each segment's `grade_separation` is a value recorded
  // at creation time, not something recomputed from "the current default" on
  // every render. (Earlier behavior here also retargeted already-placed
  // segments still at the old default -- that's exactly the retroactive
  // rewrite the user reported as wrong and this fix removes.)
  function setDefaultGradeSep(r, gs) {
    r._defaultGradeSepOverride = gs || null;
    renderActiveRoute();
  }

  // Item 4: outside draw/extend, clicking a grade-separation button ARMS it
  // ("paint bucket") rather than immediately assigning anything -- clicking
  // the same button again disarms it. Actual assignment happens via
  // `onSegmentClick` (click a segment on the map) or "Apply to all route".
  function assignGradeSep(gs) {
    var r = activeRoute();
    if (!r) return;
    if (isDefaultGradeSepMode()) { setDefaultGradeSep(r, gs); return; }
    armedGradeSep = (armedGradeSep === gs) ? null : gs;
    renderGradeSepPanel();
  }

  function applyGradeSepToSegment(r, i, gs) {
    if (!r.segments[i]) return;
    r.segments[i].grade_separation = gs;
    // A speed override belongs to the user, not the grade separation, so it
    // survives a re-assignment; the note in the panel makes clear the shown
    // number is no longer the computed one.
  }

  function onSegmentClick(e) {
    if (S.mode !== 'gradesep') return;
    L.DomEvent.stop(e);
    var r = activeRoute();
    selectedSeg = e.target.__seg;
    if (r && armedGradeSep) applyGradeSepToSegment(r, selectedSeg, armedGradeSep);
    renderActiveRoute();
  }

  function exitGradeSepPaint() {
    armedGradeSep = null;
    if (S.mode === 'gradesep') setMode('idle');
    else renderGradeSepPanel();
  }

  // --- modes --------------------------------------------------------------
  var GEOM_BUTTONS = {
    draw: 'editBtnDraw', move: 'editBtnMove', addnode: 'editBtnAddNode',
    delnode: 'editBtnDelNode', extend: 'editBtnExtend',
    addstation: 'editBtnAddStation', delstation: 'editBtnDelStation',
    gradesep: 'editBtnGradeSep'
  };
  var HINTS = {
    draw: 'Click the map to add points; click "Finish" when done.',
    move: 'Drag a node to move it. Click "Move node" again to stop.',
    addnode: 'Click ON the route line to insert a node there.',
    delnode: 'Click a node to delete it.',
    extend: 'Click the FIRST or LAST node to pick which end to extend from.',
    addstation: 'Click a node (or a point on the line) to make it a station.',
    delstation: 'Click a station to turn it back into a plain node.',
    gradesep: 'Click a SEGMENT (between two nodes), then pick its grade separation.'
  };

  function setMode(m) {
    // leaving the old mode
    if (S.mode === 'move' && routeLine && routeLine.pm) routeLine.pm.disable();
    extendFrom = null;
    var wasGradeSep = (S.mode === 'gradesep');
    var m0 = S.mode;
    S.mode = m || 'idle';
    // Leaving grade-separation paint mode always disarms it -- re-entering
    // starts from a clean, unarmed state rather than remembering the last
    // color (spec: needs "a clear way to exit paint mode").
    if (wasGradeSep && S.mode !== 'gradesep') armedGradeSep = null;
    if (S.mode !== 'gradesep') selectedSeg = -1;
    Object.keys(GEOM_BUTTONS).forEach(function(k) {
      var b = $(GEOM_BUTTONS[k]);
      if (b) b.className = (k === S.mode) ? 'on' : '';
    });
    setHint(HINTS[S.mode] || '');
    suspendDblClickZoom();
    // Item 1: while actively drawing OR extending, the toolbar shows ONLY
    // "Finish" and "Delete last node" -- every other geometry button
    // (Move/Add node/Delete node/Add station/Delete station, plus "Draw"
    // itself) and the outer "Done"/"Delete route" buttons are hidden until
    // drawing ends. The grade-separation panel is handled separately by
    // `renderGradeSepPanel` (auto-shown via `isDefaultGradeSepMode`).
    // `refreshGeomButtons` runs right after this and would otherwise re-show
    // "Draw" (or the has-geometry set) on top of this.
    var drawing = (S.mode === 'draw' || S.mode === 'extend');
    var finishBtn = $('editBtnFinishDraw');
    if (finishBtn) finishBtn.style.display = drawing ? 'inline-block' : 'none';
    var delLastBtn = $('editBtnDeleteLastNode');
    if (delLastBtn) delLastBtn.style.display = drawing ? 'inline-block' : 'none';
    var doneBtn = $('editorDoneRoute'), delRouteBtn = $('editorDeleteRoute');
    if (doneBtn) doneBtn.style.display = drawing ? 'none' : 'inline-block';
    if (delRouteBtn) delRouteBtn.style.display = drawing ? 'none' : 'inline-block';
    if (drawing) {
      Object.keys(GEOM_BUTTONS).forEach(function(k) { var b = $(GEOM_BUTTONS[k]); if (b) b.style.display = 'none'; });
    }
    if (S.mode === 'move') startMove();
    // Entering or leaving grade-separation mode changes how the route is
    // drawn (grade-separation colors vs. plain route.color) and whether the
    // assignment buttons show, so re-render on either transition. Entering
    // or leaving draw/extend also needs a re-render: the grade-separation
    // button panel now auto-shows (highlighting the current default) in
    // those modes too, not just in dedicated "Grade separation" mode.
    var wasDefaultMode = (m0 === 'draw' || m0 === 'extend');
    if (S.mode === 'gradesep' || wasGradeSep || isDefaultGradeSepMode() || wasDefaultMode) renderActiveRoute();
    if (!drawing) refreshGeomButtons();
  }

  function toggleMode(m) { setMode(S.mode === m ? 'idle' : m); }

  // Which buttons exist depends on whether the route has geometry yet: a
  // brand-new route offers ONLY "Draw" (per spec); everything else appears
  // once the route has a drawn line.
  function refreshGeomButtons() {
    var r = activeRoute();
    var has = !!(r && r.points.length >= 2);
    var drawBtn = $('editBtnDraw');
    drawBtn.style.display = has ? 'none' : 'inline-block';
    // Item 2: "Draw" is THE thing to do on a brand-new route -- give it the
    // same visual prominence as "Compute" (see `#editorCompute`/`.draw-prominent`)
    // whenever it's the offered action, i.e. whenever it's shown at all.
    drawBtn.className = has ? '' : 'draw-prominent';
    ['editBtnMove', 'editBtnAddNode', 'editBtnDelNode', 'editBtnExtend',
     'editBtnAddStation', 'editBtnDelStation', 'editBtnGradeSep'].forEach(function(id) {
      $(id).style.display = has ? 'inline-block' : 'none';
    });
  }

  // --- drawing --------------------------------------------------------
  // Item 3/4: a brand-new route is drawn with the exact same click-to-add
  // mechanism as EXTENDING an existing one (see the map `'click'` handler
  // below) rather than Leaflet-Geoman's own draw tool. Geoman only committed
  // points to `r.points`/`r.segments` when the shape finished (`pm:create`),
  // so `r.segments` did not exist yet while actively drawing -- meaning the
  // live grade-separation default control had nothing to apply to. Routing
  // new-route drawing through the same
  // incremental `r.points.push()` + `syncSegments()` path extend uses keeps
  // both flows visually and behaviorally identical, and keeps `r.segments`
  // live from the very first click.

  function startMove() {
    if (!routeLine || !routeLine.pm) { setHint('Draw the route first.'); return; }
    // `hideMiddleMarkers` keeps Geoman's edit mode strictly a MOVE tool --
    // inserting nodes is the separate "Add node" button, so the two
    // operations stay independent (and independently testable).
    routeLine.pm.enable({allowSelfIntersection: true, hideMiddleMarkers: true, removeLayerBelowMinVertexCount: false});
    routeLine.off('pm:markerdragend pm:edit', syncFromLine);
    routeLine.on('pm:markerdragend pm:edit', syncFromLine);
  }

  function syncFromLine() {
    var r = activeRoute();
    if (!r || !routeLine) return;
    var lls = routeLine.getLatLngs();
    // Station flags are preserved positionally (a move never changes the
    // node count or their order).
    r.points = lls.map(function(ll, i) {
      return {lat: ll.lat, lng: ll.lng, is_station: !!(r.points[i] && r.points[i].is_station)};
    });
    syncSegments(r);
    $('editorRouteStats').textContent = r.points.length + ' nodes, ' +
      r.points.filter(function(p) { return p.is_station; }).length + ' stations';
    // Moving a node changes segment lengths and therefore the route cost.
    renderCost();
  }

  // --- click handling -----------------------------------------------------
  function onVertexClick(e) {
    var r = activeRoute();
    if (!r) return;
    L.DomEvent.stop(e);
    var i = e.target.__idx;
    if (S.mode === 'delnode') {
      r.points.splice(i, 1);
      // Deleting node i merges its two adjacent segments (or drops the single
      // adjacent one at an endpoint): the surviving record keeps its own
      // assignment, and the merged-away one is removed IN PLACE so later
      // segments keep theirs (see the mirror-image comment in insertOnSegment).
      if (r.segments.length) r.segments.splice(Math.min(i, r.segments.length - 1), 1);
      syncSegments(r);
      selectedSeg = -1;
      refreshPanel();
    } else if (S.mode === 'extend') {
      // No branching, ever: only the two endpoints are valid extension
      // points, and a mid-route node is explicitly refused here.
      if (i === 0) { extendFrom = 'start'; setHint('Extending from the START. Click the map to add points.'); }
      else if (i === r.points.length - 1) { extendFrom = 'end'; setHint('Extending from the END. Click the map to add points.'); }
      else { extendFrom = null; setHint('Only the first or last node can be extended (no branching).'); }
    } else if (S.mode === 'addstation') {
      r.points[i].is_station = true;
      refreshPanel();
    } else if (S.mode === 'delstation') {
      // Deliberate choice: "Delete station" removes only the STATION status
      // and leaves the node in place -- removing geometry is what "Delete
      // node" is for, and conflating the two makes a misclick destructive.
      if (r.points[i].is_station) { r.points[i].is_station = false; refreshPanel(); }
      else setHint('That node is not a station.');
    }
  }

  function onLineClick(e) {
    var r = activeRoute();
    if (!r) return;
    if (S.mode === 'gradesep') {
      // Fallback for a click that lands on the underlying route line rather
      // than on one of the per-segment overlays: pick the nearest segment.
      L.DomEvent.stop(e);
      selectedSeg = nearestSegment(r, e.latlng);
      renderActiveRoute();
      return;
    }
    if (S.mode !== 'addnode' && S.mode !== 'addstation') return;
    L.DomEvent.stop(e);
    var ins = insertOnSegment(r, e.latlng);
    if (ins < 0) return;
    if (S.mode === 'addstation') r.points[ins].is_station = true;
    refreshPanel();
  }

  // Project `latlng` onto the closest segment of the route and splice a new
  // point in at that position, so "add node" always SPLITS an existing
  // segment rather than appending. Returns the inserted index (or -1).
  function closestOnRoute(r, latlng) {
    if (r.points.length < 2) return {idx: -1, point: null};
    var p = mapRef.latLngToLayerPoint(latlng);
    var best = -1, bestD = Infinity, bestPt = null;
    for (var i = 0; i < r.points.length - 1; i++) {
      var a = mapRef.latLngToLayerPoint(L.latLng(r.points[i].lat, r.points[i].lng));
      var b = mapRef.latLngToLayerPoint(L.latLng(r.points[i + 1].lat, r.points[i + 1].lng));
      var cp = L.LineUtil.closestPointOnSegment(p, a, b);
      var d = p.distanceTo(cp);
      if (d < bestD) { bestD = d; best = i; bestPt = cp; }
    }
    return {idx: best, point: bestPt};
  }
  // Phase 3: which segment a click is on (used by grade-separation mode).
  function nearestSegment(r, latlng) { return closestOnRoute(r, latlng).idx; }

  function insertOnSegment(r, latlng) {
    if (r.points.length < 2) return -1;
    var hit = closestOnRoute(r, latlng);
    var best = hit.idx, bestPt = hit.point;
    if (best < 0) return -1;
    var ll = mapRef.layerPointToLatLng(bestPt);
    r.points.splice(best + 1, 0, {lat: ll.lat, lng: ll.lng, is_station: false});
    // Phase 3: inserting a node SPLITS segment `best` in two, and both halves
    // inherit its grade separation (and speed override) -- without this the
    // extra segment record `syncSegments` appends would land at the END of
    // the array, silently shifting every later segment's assignment.
    var src = r.segments[best] || {grade_separation: null};
    r.segments.splice(best, 0, {
      grade_separation: src.grade_separation,
      speed_kmh_override: src.speed_kmh_override
    });
    syncSegments(r);
    return best + 1;
  }

  // 2026-09-22, explicit user request ("Delete the functionality of when
  // adding a stop adding it to an original stop"): `nearbyStop`/
  // `askStation`/`maybePromptStations` (the "there's an existing stop
  // here -- stop there?" `confirm()` prompt that snapped a new point onto
  // an existing stop's exact coordinates) are removed entirely -- a newly
  // drawn point is always placed exactly where the user clicked, never
  // silently relocated. `maybePromptStations` had no remaining call site
  // even before this (dead code), confirming this was already on its way
  // out. Matches the MapLibre port, which never had this snap behavior to
  // begin with.

  mapRef.on('click', function(e) {
    if (!S.active) return;
    // Item 3/4: a fresh draw always appends at the END, same as extending
    // from the end -- no `extendFrom` gate needed since there is only one
    // valid direction to grow a route that doesn't have geometry yet.
    if (S.mode === 'draw' || (S.mode === 'extend' && extendFrom)) {
      var r = activeRoute();
      if (!r) return;
      var pt = {lat: e.latlng.lat, lng: e.latlng.lng, is_station: false};
      if (S.mode === 'extend' && extendFrom === 'start') r.points.unshift(pt);
      else r.points.push(pt);
      syncSegments(r);
      refreshPanel();
    }
  });

  // Item 5/1: undoes the last-placed node during active drawing (fresh draw
  // OR extend), standard "undo last point" behavior. Exposed both as a
  // right-click shortcut (`contextmenu`, unchanged) AND as an explicit
  // visible "Delete last node" toolbar button (item 1) -- same function
  // either way, since the button is just another way to trigger it.
  function deleteLastNode() {
    if (S.mode === 'draw') {
      var r = activeRoute();
      if (!r || !r.points.length) return;
      r.points.pop();
      syncSegments(r);
      refreshPanel();
    } else if (S.mode === 'extend' && extendFrom) {
      var r2 = activeRoute();
      if (!r2 || r2.points.length < 2) return;
      if (extendFrom === 'start') r2.points.shift(); else r2.points.pop();
      syncSegments(r2);
      refreshPanel();
    }
  }
  mapRef.on('contextmenu', function(e) {
    if (!S.active) return;
    if (S.mode === 'draw' || (S.mode === 'extend' && extendFrom)) L.DomEvent.stop(e);
    deleteLastNode();
  });
  var delLastNodeBtn = $('editBtnDeleteLastNode');
  if (delLastNodeBtn) delLastNodeBtn.addEventListener('click', deleteLastNode);

  // Item 4: paint mode's other application path -- apply the currently
  // armed grade separation to EVERY segment of the active route at once.
  var applyAllBtn = $('editorGradeSepApplyAll');
  if (applyAllBtn) applyAllBtn.addEventListener('click', function() {
    var r = activeRoute();
    if (!r || !armedGradeSep) return;
    r.segments.forEach(function(seg) { seg.grade_separation = armedGradeSep; });
    renderActiveRoute();
  });

  // Item 4: Escape exits grade-separation paint mode (a "clear way to exit"
  // besides re-clicking the armed button).
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && S.mode === 'gradesep') exitGradeSepPaint();
  });

  // --- metadata form ------------------------------------------------------
  $('editRouteName').addEventListener('input', function(e) {
    var r = activeRoute(); if (!r) return;
    r.name = e.target.value;
  });
  $('editRouteHeadway').addEventListener('input', function(e) {
    var r = activeRoute(); if (!r) return;
    var v = parseFloat(e.target.value);
    r.headway_minutes = isFinite(v) ? v : null;
  });
  $('editRouteColor').addEventListener('input', function(e) {
    var r = activeRoute(); if (!r) return;
    r.color = e.target.value;
    r._colorTouched = true;   // an explicit pick is never overwritten by mode
    renderActiveRoute();
  });
  $('editRouteMode').addEventListener('change', function(e) {
    var r = activeRoute(); if (!r) return;
    r.mode = e.target.value;
    if (!r._colorTouched) {
      r.color = (MODES[r.mode] || {}).default_color || r.color;
      $('editRouteColor').value = r.color;
      renderActiveRoute();
    }
    // Changing the mode changes the valid grade separations
    // (`__editParams.grade_separations[mode]`) and therefore the cost model:
    // any assignment the new mode does not offer (e.g. rail after switching
    // from bus's "mixed") is reset to the new mode's configured default
    // grade separation (`__editParams.default_grade_separation[mode]`)
    // rather than left as an invalid value (or cleared to null), either of
    // which has no cost/speed table entry and would silently drop the
    // segment's cost to $0.
    var valid = gradeSepOptions(r.mode);
    if (r._defaultGradeSepOverride && valid.indexOf(r._defaultGradeSepOverride) < 0) {
      r._defaultGradeSepOverride = null;
    }
    var fallback = (P.default_grade_separation || {})[r.mode];
    if (!fallback || valid.indexOf(fallback) < 0) fallback = valid[0] || null;
    r.segments.forEach(function(seg) {
      if (seg.grade_separation && valid.indexOf(seg.grade_separation) < 0) {
        seg.grade_separation = defaultGradeSep(r.mode, r) || fallback;
      }
    });
    renderActiveRoute();
  });

  // Per-segment speed override. Applied to the SELECTED SEGMENT only (the
  // spec's "a box with the speed just in case user wants to edit it too" does
  // not say per-segment or route-wide; per-segment is the reading consistent
  // with grade separation itself being per-segment, and it is what the box
  // shows -- it is labelled "this segment"). Blank/invalid clears the
  // override and falls back to the computed value.
  $('editorSegSpeed').addEventListener('input', function(e) {
    var r = activeRoute();
    if (!r || selectedSeg < 0 || !r.segments[selectedSeg]) return;
    var v = parseFloat(e.target.value);
    if (isFinite(v) && v > 0) r.segments[selectedSeg].speed_kmh_override = v;
    else delete r.segments[selectedSeg].speed_kmh_override;
  });
  $('editorSegSpeedReset').addEventListener('click', function() {
    var r = activeRoute();
    if (!r || selectedSeg < 0 || !r.segments[selectedSeg]) return;
    delete r.segments[selectedSeg].speed_kmh_override;
    renderGradeSepPanel();
  });

  // --- wiring -------------------------------------------------------------
  Object.keys(GEOM_BUTTONS).forEach(function(k) {
    $(GEOM_BUTTONS[k]).addEventListener('click', function() { toggleMode(k); });
  });
  $('editorNewRoute').addEventListener('click', newRoute);
  // Item 2/3: an explicit "Finish" control for ending a new-route draw --
  // the route stays on the map exactly as drawn (points already committed
  // live to `r.points`/`r.segments` on every click, same as extend), only
  // draw-mode itself stops.
  var finishDrawBtn = $('editBtnFinishDraw');
  if (finishDrawBtn) finishDrawBtn.addEventListener('click', function() {
    setMode('idle');
    refreshPanel();
  });
  $('editorCompute').addEventListener('click', runCompute);
  $('editorDoneRoute').addEventListener('click', function() {
    var r = activeRoute();
    // Item 5: a route with fewer than 2 stations cannot be scored (no
    // catchment pair to walk between), so saving/finishing it is blocked
    // with a clear inline warning instead of silently letting it through.
    var nSt = r ? r.points.filter(function(p) { return p.is_station; }).length : 0;
    if (r && nSt < 2) {
      setHint('This route needs at least 2 stations before it can be saved (currently ' + nSt + '). Use "Add station" to mark stops.');
      return;
    }
    setMode('idle'); S.activeRouteId = null; refreshPanel();
  });
  $('editorDeleteRoute').addEventListener('click', function() { deleteRoute(S.activeRouteId); });
  $('editorSwitchScenario').addEventListener('click', function() { setMode('idle'); openScenarioModal(); });
  $('editorCreateScenario').addEventListener('click', createScenario);
  $('editorContinueScenario').addEventListener('click', continueScenario);
  $('editorCancelScenario').addEventListener('click', function() {
    $('editorScenarioModal').style.display = 'none';
    exitEditMode();
  });

  // JSON export / import -- the only persistence, by spec (no localStorage).
  $('editorExport').addEventListener('click', function() {
    var blob = new Blob([JSON.stringify({scenarios: S.scenarios}, null, 2)], {type: 'application/json'});
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'transitlos_scenarios.json';
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $('editorImport').addEventListener('click', function() { $('editorImportFile').click(); });
  $('editorImportFile').addEventListener('change', function(e) {
    var f = e.target.files && e.target.files[0];
    if (!f) return;
    var rd = new FileReader();
    rd.onload = function() {
      try {
        var data = JSON.parse(rd.result);
        if (data && data.scenarios) {
          S.scenarios = data.scenarios.filter(function(sc) { return sc && !isReserved(sc.name); });
          S.scenarios.forEach(function(sc) {
            sc.routes = (sc.routes || []).map(function(r) {
              r.user_created = true; r.segments = r.segments || []; syncSegments(r);
              S._routeCounter = Math.max(S._routeCounter, parseInt(String(r.id).replace(/\D/g, ''), 10) || 0);
              return r;
            });
          });
          S.activeScenario = S.scenarios.length ? S.scenarios[0].name : null;
          S.activeRouteId = null;
          refreshPanel();
        }
      } catch (err) { window.alert('Could not read that scenario file.'); }
    };
    rd.readAsText(f);
  });

  // --- the edit toggle button ----------------------------------------------
  // Item 11: a plain absolute div grouped with #statsButton (bottom-left),
  // not a Leaflet corner control -- matches how #statsButton itself is wired.
  var editBtnEl = document.getElementById('editModeButton');
  if (editBtnEl) {
    L.DomEvent.disableClickPropagation(editBtnEl);
    L.DomEvent.on(editBtnEl, 'click', function() { S.active ? exitEditMode() : enterEditMode(); });
  }
  // Item 10: the top-center summary bar's scenario name is also clickable --
  // enters edit mode (if needed) and opens the scenario switcher.
  var summaryNameEl = document.getElementById('editSummaryName');
  if (summaryNameEl) {
    L.DomEvent.disableClickPropagation(summaryNameEl);
    L.DomEvent.on(summaryNameEl, 'click', function() {
      // Item 9: switching scenarios (which is what this click opens the
      // picker for) must be a pure view change -- it must NOT enter edit
      // mode as a side effect. `openScenarioModal`/`continueScenario` work
      // fine whether or not `S.active` is true (see `continueScenario`).
      if (S.active) setMode('idle');
      openScenarioModal();
    });
  }
  L.DomEvent.disableClickPropagation(document.getElementById('editorPanel'));
  L.DomEvent.disableClickPropagation(document.getElementById('editorScenarioModal'));

  // Test/automation hook -- and the seam Phase 3/4 code should use rather
  // than reaching into this closure.
  window.__editor = {
    state: S, enter: enterEditMode, exit: exitEditMode, setMode: setMode,
    newRoute: newRoute, selectRoute: selectRoute, refresh: refreshPanel,
    activeRoute: activeRoute, insertOnSegment: insertOnSegment,
    // Phase 3 seam (Phase 4 consumes the speed/cost/headway helpers).
    selectSegment: function(i) { selectedSeg = i; renderActiveRoute(); },
    selectedSegment: function() { return selectedSeg; },
    assignGradeSep: assignGradeSep,
    gradeSepOptions: gradeSepOptions,
    segmentLengthKm: segmentLengthKm,
    computedSegmentSpeedKmh: computedSegmentSpeedKmh,
    effectiveSegmentSpeedKmh: effectiveSegmentSpeedKmh,
    stationGradeSep: stationGradeSep,
    routeCost: routeCost,
    aggregateHeadway: aggregateHeadway,
    // Phase 4 seam.
    compute: runCompute,
    computeAccess: computeAccess,
    lastCompute: function() { return lastCompute; },
    computeResultForScenario: function(name) { return computeResultsByScenario[name] || null; },
    renderSummary: renderSummary,
    baselineStats: baselineStats,
    routeAvgSpeedKmh: routeAvgSpeedKmh,
    headwaysAt: headwaysAt,
    scoringMode: scoringMode,
    scenarioCostMusd: scenarioCostMusd,
    impactEmoji: impactEmoji,
    popChunkKey: popChunkKey,
    haversineM: haversineM,
    accessRadiusM: ACCESS_R_M,
    headwayCv: HEADWAY_CV,
    segmentStyles: function() {
      return segLayers.map(function(s) {
        return {idx: s.__seg, color: s.options.color, weight: s.options.weight, dash: s.options.dashArray || null};
      });
    }
  };

  // Initial paint: the bar is on screen from page load, before edit mode has
  // ever been entered, showing the "current" (real network) level of service.
  renderSummary();
})();
