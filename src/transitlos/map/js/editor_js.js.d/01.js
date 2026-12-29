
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

