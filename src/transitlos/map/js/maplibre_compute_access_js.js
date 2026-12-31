
window.__editParams = __PY_0__;
window.__popChunkCfg = __PY_1__;
window.__geoidChunkCfg = __PY_2__;
// window.__statsData is defined once by the stats panel's own script (the same data was embedded twice before)
__PY_3__

(function() {
  var P = window.__editParams || {};
  var MODES = P.modes || {};
  var PC = window.__popChunkCfg || {dir: 'pop_chunks', deg: 0.04, res: 11};
  var HEX_LEVEL = 'hexagons:h3_' + PC.res;
  var AR = P.access_recompute || {};
  var ACCESS_R_M = (typeof AR.max_walk_distance_m === 'number') ? AR.max_walk_distance_m : 2000;
  var HEADWAY_CV = (typeof AR.headway_cv === 'number') ? AR.headway_cv : 0.3;

  // --- formula mirrors, copied verbatim from `_stats_panel_js` (kept in
  // sync via `window.__disc`, baked from the same Python dataclass) ---
  function __jsSpeedScore(avgSpeedKmh) {
    // V(speed) (2026-09-29 THIRD SHAPE-FIX
    // revision): smooth Hill-function curve V(v)=M*v^n/(v^n+K^n).
    // M=1+vCeilingBonus is an explicit design-judgment asymptote, not
    // pinned to any second named speed (a same-day revision tried and
    // reverted pinning it to German Regional-Express's 80 km/h). K solved
    // from V(vAnchorKmh)=1.0, n=vShapeN a fixed shape parameter -- see the
    // other __jsSpeedScore copy (_stats_panel_js) and speed.py for the
    // derivation.
    var d = window.__disc;
    var m = 1.0 + d.vCeilingBonus;
    var n = d.vShapeN;
    avgSpeedKmh = Math.max(avgSpeedKmh, 5);   // slower services score as 5 km/h
  var k = d.vAnchorKmh * Math.pow(m - 1.0, 1.0 / n);
    return m * Math.pow(avgSpeedKmh, n) / (Math.pow(avgSpeedKmh, n) + Math.pow(k, n));
  }
  function __jsFrequencyScore(headwayMinutes) {
    // H(headway) (2026-09-28): log-linear
    // variable-elasticity closed form.
    var d = window.__disc, sat = d.hSaturationMinutes, p = d.hElasticityP, q = d.hElasticityQ;
    if (headwayMinutes <= sat) return 1.0;
    var epsSat = p + q * Math.log(sat);
    var logRatio = Math.log(headwayMinutes / sat);
    var lnH = -epsSat * logRatio - (q / 2.0) * logRatio * logRatio;
    return Math.exp(lnH);
  }
  function __jsMrCv(headwayCv) {
    return 1.0 / (1.0 + headwayCv * headwayCv);
  }
  function scoringMode(m) { return ((MODES[m] || {}).scores_as) || m; }
  function __jsMrcScore(mode, headwayCv) {
    // headwayCv == null uses the mode-categorical MR_mode default (the
    // primary GTFS-static-only path); a real CV prefers the optional MR_CV refinement.
    return headwayCv == null ? window.__disc.mrMode[scoringMode(mode)] : __jsMrCv(headwayCv);
  }
  function __jsStopScore(mode, speedKmh, headwayMinutes, headwayCv) {
    // 2026-09-29 aggregation-STRUCTURE revision (// stop_score.py): nested form sqrt(MRC*V)*H, matching the Discretization
    // panel's own __jsStopScore mirror -- this copy had been left on the
    // original flat p=0 geometric mean through the intervening p=-1 harmonic-
    // mean revision (a real staleness bug, now fixed here alongside the
    // structure change) and no longer takes a `weights` parameter by
    // construction (MRC/V pool unweighted; H is gated, not weighted).
    var mrc = __jsMrcScore(mode, headwayCv);
    var s = __jsSpeedScore(speedKmh);
    var f = __jsFrequencyScore(headwayMinutes);
    // x100: `level_of_service` (and every cached population-chunk `oldA`
    // this is compared/blended against in computeAccess()) is 0-100 since
    // the 2026-09 scoring rescale -- this formula mirror's own sub-scores
    // (mrc/s/f) intentionally stay 0-1-ish internally, only the FINAL stop
    // score needs to land in the same 0-100 units as everything it's
    // compared/colored against, or a newly-computed `best` silently reads as
    // ~100x too low against the map's 0-100 color domain -- exactly the
    // "Compute doesn't visibly change any colors" bug this originally fixed.
    if (mrc === 0 || s === 0 || f === 0) return 0.0;
    return 100 * Math.sqrt(mrc * s) * f;
  }
  function __jsT0OfStopScore(mode, stopScore) {
    var d = window.__disc;
    return d.t0BaseMinutesByMode[scoringMode(mode) || 'bus'] * (1.0 + d.kQuality * (stopScore == null ? 0.0 : stopScore));
  }
  function __jsWalkDecay(walkTimeMinutes, stopScore, mode) {
    // D(t; stop_score) (2026-09-28 restored
    // coupling): t0 is itself mode- and stop_score-scaled.
    var d = window.__disc;
    var tPlateau = d.tPlateauDistanceM / d.walkingSpeedMps / 60.0;
    if (walkTimeMinutes <= tPlateau) return 1.0;
    var t0 = __jsT0OfStopScore(mode, stopScore);
    return Math.pow(1.0 + (walkTimeMinutes - tPlateau) / t0, -d.pShape);
  }

  function haversineM(lat1, lng1, lat2, lng2) {
    var R = 6371008.8, d2r = Math.PI / 180;
    var dLat = (lat2 - lat1) * d2r, dLng = (lng2 - lng1) * d2r;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(lat1 * d2r) * Math.cos(lat2 * d2r) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  // --- chunk loading, copied verbatim from `_editor_js` ---
  var chunkCache = {}, chunkIndex = null;
  window.__fetchedChunks = [];
  function loadChunkIndex() {
    if (chunkIndex) return Promise.resolve(chunkIndex);
    return fetch(PC.dir + '/index.json').then(function(r) {
      if (!r.ok) throw new Error('no index'); return r.json();
    }).then(function(j) {
      chunkIndex = {};
      (j.keys || []).forEach(function(k) { chunkIndex[k] = 1; });
      return chunkIndex;
    }).catch(function() { chunkIndex = null; return null; });
  }
  function loadChunk(key) {
    if (chunkCache[key]) return Promise.resolve(chunkCache[key]);
    return fetch(PC.dir + '/' + key + '.json').then(function(r) {
      if (!r.ok) throw new Error('missing chunk ' + key); return r.json();
    }).then(function(j) {
      chunkCache[key] = j.cells || [];
      window.__fetchedChunks.push(key);
      return chunkCache[key];
    }).catch(function() { chunkCache[key] = []; return chunkCache[key]; });
  }

  function speedKmhFor(mode, gradeSep) {
    var sp = (P.speeds || {})[mode];
    if (!sp) return null;
    if (typeof sp.kmh === 'number') return sp.kmh;
    var by = sp.kmh_by_grade_separation || {};
    return (gradeSep && typeof by[gradeSep] === 'number') ? by[gradeSep] : null;
  }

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

  // --- UI: extend the route-draw toolbar (`_route_draw_html_js`) with the
  // Compute button -- per-line color/mode/headway now live in each line's
  // own list row (`_route_draw_html_js`'s `refreshLineList`), not here.
  // Bug fix (user request): Compute (and its cost/status readout) used to
  // live inside the per-line edit view (`#routeConfigSection`, nested in
  // `#routeLineEditView`), so it was only reachable while a single line
  // happened to be open for editing. It now lives in the main line-list
  // view (`#routeLineListView`), directly below "+ Create new line"
  // (`#routeCreateNewBtn`), so it always applies to every drawn line at
  // once regardless of which (if any) line is currently being edited.
  var panel = document.createElement('div');
  panel.className = 'rt-group';
  panel.innerHTML =
    '<div id="caCostReadout" style="margin-bottom:6px;color:#333;"></div>' +
    '<button id="caComputeBtn" type="button" class="rt-primary">Compute</button>' +
    '<div id="caStatus" style="margin-top:4px;color:#555;max-width:220px;"></div>';
  var lineListView = document.getElementById('routeLineListView');
  var createNewBtn = document.getElementById('routeCreateNewBtn');
  if (lineListView) {
    if (createNewBtn && createNewBtn.parentNode === lineListView) {
      createNewBtn.insertAdjacentElement('afterend', panel);
    } else {
      lineListView.appendChild(panel);
    }
  }

  // 2026-09-22, explicit user request ("Instead of scenarios I just want
  // to have 'original' and 'with edits'"): the multi-named-scenario system
  // (save-as/view/switch, all `window.prompt()`-driven) is gone -- there
  // are now exactly two states, the always-present read-only baseline
  // (`RESERVED`, shown as "Original" by the top bar -- see
  // `_inject_maplibre_topbar_into_saved_html`) and one single, always-
  // mutable "With edits" scenario holding whatever `lines` the draw tool
  // currently has. `S`/`RESERVED` are kept (not deleted) because the stats
  // panel (`_stats_panel_js`'s `getStatsData`/`__populateSecondaryScenarioSelect`)
  // and the top bar both already read `window.__editor.state.scenarios`/
  // `.activeScenario` -- keeping that exact shape, just with permanently
  // one entry, means neither of those needs to change at all.
  var RESERVED = ((P.scenarios || {}).reserved_current_name) || 'current';
  var WITH_EDITS = 'With edits';
  var S = { scenarios: [{ name: WITH_EDITS }], activeScenario: null };
  var lastComputeResult = null;

  // 2026-09-22, explicit user request ("When click on 'Draw a new line'
  // switch automatically to with edits"): `_route_draw_html_js` calls this
  // the moment the draw-a-new-line panel opens, no prompt/naming step at
  // all -- there is only ever the one mutable scenario to switch to.
  window.__onDrawLineOpened = function() {
    S.activeScenario = WITH_EDITS;
    if (window.__refreshTopBar) window.__refreshTopBar();
  };

  // Mode dropdown options for the "create new line" form -- built once
  // from `default_edit_params.json`'s real mode roster, same source
  // `_route_draw_html_js`'s create-line `<select>` used to get inline.
  if (window.__setRouteModeOptions) {
    window.__setRouteModeOptions(Object.keys(MODES).map(function(m) {
      return { value: m, label: MODES[m].label || m };
    }));
  }

  // 2026-09-22, explicit user request: grade separation is no longer a
  // user-facing toggle -- each mode has one real default grade-separation
  // tier (tram: street-level-separated, rail: separated, subway:
  // underground, bus: mixed traffic, BRT: own lane -- `default_edit_params.json`'s
  // `default_grade_separation[mode]`), applied automatically. `routeCost`/
  // `speedKmhFor` both already key off `grade_separation` as a plain
  // string, so this is a lookup, not a new formula.
  function gradeSeparationFor(mode) { return (P.default_grade_separation || {})[mode]; }

  // Real $ line-cost model, ported verbatim from the prior single-route
  // `routeCostEstimate` -- summed across every drawn line now, not just one.
  function haversineKm(a, b) {
    var R = 6371.0088, d2r = Math.PI / 180;
    var dLat = (b[1] - a[1]) * d2r, dLng = (b[0] - a[0]) * d2r;
    var s = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(a[1] * d2r) * Math.cos(b[1] * d2r) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
  }
  function lineCostEstimate(line, gradeSep) {
    var cc = (P.costs || {})[line.mode];
    if (!cc) return null;
    var kmRates = cc.cost_per_km_musd || {};
    // 2026-09-26, explicit user request: "rail should have a cost per km
    // 25% elevated, 10% underground and the rest overground" -- a real
    // rail LINE is never purely one grade separation end to end (unlike
    // this editor's other modes, which stay one tier for their whole
    // length), so its per-km rate is a fixed blend of the three real cost
    // tiers rather than the single `default_grade_separation`-derived
    // tier every other mode uses.
    var kmRate = (line.mode === 'rail' && kmRates.elevated != null && kmRates.underground != null && kmRates.normal != null)
      ? (0.25 * kmRates.elevated + 0.10 * kmRates.underground + 0.65 * kmRates.normal)
      : kmRates[gradeSep];
    var stRate = (cc.station_musd || {})[gradeSep];
    if (kmRate == null && stRate == null) return null;
    var lengthKm = 0;
    for (var i = 1; i < line.points.length; i++) lengthKm += haversineKm(line.points[i - 1], line.points[i]);
    var nStops = line.stops.filter(function(s) { return s; }).length;
    var segMusd = kmRate != null ? lengthKm * kmRate : 0;
    var stMusd = stRate != null ? nStops * stRate : 0;
    return { length_km: lengthKm, n_stops: nStops, segments_musd: segMusd, stations_musd: stMusd, total_musd: segMusd + stMusd };
  }
  function refreshCostReadout() {
    var el = document.getElementById('caCostReadout');
    if (!el) return;
    var lines = window.__linesState ? window.__linesState() : [];
    if (!lines.length) { el.textContent = ''; return; }
    var totalMusd = 0, totalKm = 0, totalStops = 0, anyCost = false;
    lines.forEach(function(line) {
      var c = lineCostEstimate(line, gradeSeparationFor(line.mode));
      if (!c) return;
      anyCost = true;
      totalMusd += c.total_musd; totalKm += c.length_km; totalStops += c.n_stops;
    });
    el.innerHTML = anyCost
      ? ('Est. cost (' + lines.length + ' line(s)): <b>' + (window.__money ? __money.amount(totalMusd * 1e6, 'USD') : '$' + totalMusd.toFixed(1) + 'M') + '</b>' +
         ' (' + totalKm.toFixed(1) + 'km, ' + totalStops + ' stop(s))')
      : (lines.length + ' line(s) drawn -- no cost config for the chosen mode(s).');
  }
  setInterval(function() { if (document.getElementById('route-toolbar').classList.contains('rt-open')) refreshCostReadout(); }, 500);

  // Every drawn line, resolved to what `computeAccess()` actually needs:
  // its own stop score (mode+headway+grade-separation -> speed -> score,
  // exactly `__jsStopScore`, never blended with any OTHER line's headway --
  // explicit user request, "never take into account for the new stop
  // scores any headways of any other lines" -- each line's score depends
  // ONLY on its own mode/headway/grade-separation, full stop) and its own
  // flattened list of real stops (points where `stops[i]` is true; a line
  // with none yet -- still being drawn -- contributes nothing).
  function resolvedLines() {
    var lines = window.__linesState ? window.__linesState() : [];
    var out = [];
    lines.forEach(function(line) {
      var gradeSep = gradeSeparationFor(line.mode);
      var speedKmh = speedKmhFor(line.mode, gradeSep);
      if (!speedKmh || !line.headway) return;
      var stopScore = __jsStopScore(line.mode, speedKmh, line.headway, HEADWAY_CV);
      var stops = [];
      for (var i = 0; i < line.points.length; i++) {
        if (line.stops[i]) stops.push({ lat: line.points[i][1], lng: line.points[i][0] });
      }
      if (!stops.length) return;
      out.push({ id: line.id, mode: line.mode, headway_minutes: line.headway, grade_separation: gradeSep,
                  speed_kmh: speedKmh, stop_score: stopScore, stop_score01: stopScore / 100.0, stops: stops });
    });
    return out;
  }

  var lastOverrideIds = [];
  var lastCircleOverrideIds = [];
  var lastCensusOverrideIds = [];
  var lastStreetOverrideIds = [];
  // 2026-09-25, explicit user request ("right now the color get altered
  // when new line created and compute touched but only for the highest
  // zoom level. For lower zoom levels the colors stay as they are") --
  // this port's own docstring already documented that gap ("Coarser hex
  // resolutions and the census/circle levels are NOT live-recolored").
  // `COARSER_RESOLUTIONS` mirrors `code/params.py`'s fixed
  // `map_h3_resolutions = (5, 7, 9, 11)` default (no per-map JS constant
  // exists to read this from; every resolution not present on a given map
  // simply no-ops via `__hasMapLevel` below, same defensive pattern the
  // census/circle checks already use). One override-id list PER
  // resolution/level-prefix pair, so each can be cleared independently on
  // the next Compute.
  var COARSER_RESOLUTIONS = [5, 7, 9].filter(function(r) { return r < PC.res; });
  var lastResOverrideIds = {};
  COARSER_RESOLUTIONS.forEach(function(res) {
    lastResOverrideIds['hexagons:h3_' + res] = [];
    lastResOverrideIds['circles:h3_' + res] = [];
  });
  var CIRCLES_LEVEL = 'circles:h3_' + PC.res;
  var CENSUS_LEVEL = 'census:census_' + __PY_4__;
  var STREETS_LEVEL = 'streets:edges';
  var STREET_AFFECTED_COLOR = '#ff6b00';
  var GC = window.__geoidChunkCfg || {dir: 'geoid_chunks', deg: PC.deg, level: __PY_5__};
  var geoidChunkCache = {}, geoidChunkIndex = null;
  function loadGeoidChunkIndex() {
    if (geoidChunkIndex) return Promise.resolve(geoidChunkIndex);
    return fetch(GC.dir + '/index.json').then(function(r) {
      if (!r.ok) throw new Error('no geoid index'); return r.json();
    }).then(function(j) {
      geoidChunkIndex = {};
      (j.keys || []).forEach(function(k) { geoidChunkIndex[k] = 1; });
      return geoidChunkIndex;
    }).catch(function() { geoidChunkIndex = null; return null; });
  }
  function loadGeoidChunk(key) {
    if (geoidChunkCache[key]) return Promise.resolve(geoidChunkCache[key]);
    return fetch(GC.dir + '/' + key + '.json').then(function(r) {
      if (!r.ok) throw new Error('missing geoid chunk ' + key); return r.json();
    }).then(function(j) {
      geoidChunkCache[key] = (j && j.map) || {};
      return geoidChunkCache[key];
    }).catch(function() {
      geoidChunkCache[key] = {};
      return geoidChunkCache[key];
    });
  }
  function censusFeatureLookup() {
    var out = {};
    if (!window.__hasMapLevel(CENSUS_LEVEL)) return out;
    var feats = window.__mapLevelQueryFeatures(CENSUS_LEVEL, {sourceLayer: 'census_' + __PY_6__});
    feats.forEach(function(f) {
      if (f.id == null) return;
      var p = f.properties || {};
      var pop = p.population || p.acs_population || p.acs5_population || p.dhc_population || 0;
      out[String(f.id)] = {access: p.level_of_service || 0, population: pop};
    });
    return out;
  }

  // 2026-09-22: generalized from a single route's `stations` to the
  // flattened union of every drawn line's own real stops, each carrying
  // its OWN line's stop_score (see `resolvedLines()`) -- a population
  // chunk cell's new access is still the max over every nearby stop
  // (`accessibility_score`'s own "best nearby wins" convention), now
  // correctly comparing across DIFFERENT lines' scores rather than
  // assuming one shared score for the whole buffer.
  function computeAccess() {
    var status = document.getElementById('caStatus');
    var lines = resolvedLines();
    if (!window.__hasMapLevel(HEX_LEVEL)) { status.textContent = 'no ' + HEX_LEVEL + ' layer on this map'; return Promise.resolve(null); }
    if (!lines.length) { status.textContent = 'draw at least one line with stops, mode and headway first'; return Promise.resolve(null); }
    var base = baselineStats();
    if (!base) { status.textContent = 'no baseline stats'; return Promise.resolve(null); }

    var allStops = [];
    lines.forEach(function(line) {
      line.stops.forEach(function(s) { allStops.push({lat: s.lat, lng: s.lng, stopScore: line.stop_score, stopScore01: line.stop_score01, mode: line.mode}); });
    });

    return loadChunkIndex().then(function(idx) {
      if (!idx) { status.textContent = ''; return null; }
      var keys = {};
      allStops.forEach(function(s) {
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
      var geoidChunksReady = loadGeoidChunkIndex().then(function(gIdx) {
        if (!gIdx) return [];
        return Promise.all(keyList.filter(function(k) { return gIdx[k]; }).map(loadGeoidChunk));
      });
      return Promise.all([Promise.all(keyList.map(loadChunk)), geoidChunksReady]).then(function(both) {
        var chunks = both[0];
        var speedMps = (window.__disc && window.__disc.walkingSpeedMps) || 1.4;
        var nBuf = 0, nImp = 0, impact = 0;
        var h3AccessOverrides = {};
        lastOverrideIds.forEach(function(id) { window.__clearAccessOverride(HEX_LEVEL, id); });
        lastOverrideIds = [];
        var haveCircles = window.__hasMapLevel(CIRCLES_LEVEL);
        lastCircleOverrideIds.forEach(function(id) { window.__clearAccessOverride(CIRCLES_LEVEL, id); });
        lastCircleOverrideIds = [];
        chunks.forEach(function(rows) {
          for (var ci = 0; ci < rows.length; ci++) {
            var row = rows[ci];
            var lat = row[1], lng = row[2], pop = row[3], oldA = row[4];
            var best = oldA, inBuf = false;
            for (var si = 0; si < allStops.length; si++) {
              var s = allStops[si];
              var d = haversineM(lat, lng, s.lat, s.lng);
              if (d > ACCESS_R_M) continue;
              inBuf = true;
              var a = s.stopScore * __jsWalkDecay(d / speedMps / 60.0, s.stopScore01, s.mode);
              if (a > best) best = a;
            }
            if (!inBuf) continue;
            nBuf += 1;
            h3AccessOverrides[row[0]] = {access: best, gainBase: oldA, population: pop, lat: lat, lng: lng};
            if (best > oldA) {
              nImp += 1;
              // 2026-09-26, explicit user request: "impact should be a sum
              // of the product of people in an h3 res 11 cell that
              // improves * level of service improvement... always with the
              // level of service score in the 0-1 range" -- `best`/`oldA`
              // are 0-100 (the 2026-09 scoring rescale), so /100 converts
              // the improvement back to the original 0-1-scale points this
              // metric (and its impact-in-k / $-per-k-impact calibration)
              // was always defined in, before multiplying by population.
              impact += (best - oldA) / 100 * pop;
              var color = window.__colorForValue(HEX_LEVEL, best);
              if (color) { window.__setAccessOverride(HEX_LEVEL, row[0], color); lastOverrideIds.push(row[0]); }
              if (haveCircles) {
                var circleColor = window.__colorForValue(CIRCLES_LEVEL, best) || color;
                if (circleColor && window.__setAccessOverride(CIRCLES_LEVEL, row[0], circleColor)) {
                  lastCircleOverrideIds.push(row[0]);
                }
              }
            }
          }
        });
        lastCensusOverrideIds.forEach(function(id) { window.__clearAccessOverride(CENSUS_LEVEL, id); });
        lastCensusOverrideIds = [];
        var geoidAccessOverrides = {};
        var haveCensus = window.__hasMapLevel(CENSUS_LEVEL);
        if (haveCensus) {
          both[1].forEach(function(m) {
            for (var cellId in m) {
              var ov = h3AccessOverrides[cellId];
              if (!ov || ov.access == null || ov.gainBase == null) continue;
              var gid = m[cellId];
              var cpop = (ov.population != null && ov.population >= 0) ? ov.population : 0;
              geoidAccessOverrides[gid] = (geoidAccessOverrides[gid] || 0) + (ov.access - ov.gainBase) * cpop;
            }
          });
          var censusLookup = censusFeatureLookup();
          Object.keys(geoidAccessOverrides).forEach(function(gid) {
            var delta = geoidAccessOverrides[gid];
            var cf = censusLookup[String(gid)];
            if (!cf || !(cf.population > 0) || delta === 0) return;
            // Bug fix: level_of_service is 0-100 (2026-09 rescale), not
            // 0-1 -- this clamp still had the pre-rescale bounds.
            var newScore = Math.max(0, Math.min(100, cf.access + delta / cf.population));
            var color = window.__colorForValue(CENSUS_LEVEL, newScore);
            if (color && window.__setAccessOverride(CENSUS_LEVEL, gid, color)) { lastCensusOverrideIds.push(gid); }
          });
        }

        // Coarser hex/circle resolutions (5/7/9 below the finest PC.res,
        // e.g. 11 -- the ones a lower zoom level actually renders): same
        // population-weighted-delta rollup as the census block just above,
        // using __h3ToParent instead of a geoid chunk lookup. Each parent
        // cell's own baseline access/population comes straight off its own
        // already-rendered map feature (`__mapLevelQueryFeatures`), same as
        // `censusFeatureLookup()` does for census polygons.
        COARSER_RESOLUTIONS.forEach(function(res) {
          ['hexagons', 'circles'].forEach(function(prefix) {
            var level = prefix + ':h3_' + res;
            (lastResOverrideIds[level] || []).forEach(function(id) { window.__clearAccessOverride(level, id); });
            lastResOverrideIds[level] = [];
            if (!window.__hasMapLevel(level)) return;
            var feats = window.__mapLevelQueryFeatures(level, {sourceLayer: 'h3_' + res});
            var lookup = {};
            feats.forEach(function(f) {
              if (f.id == null) return;
              var p = f.properties || {};
              lookup[String(f.id)] = {access: p.level_of_service || 0, population: p.population || 0};
            });
            var parentDelta = {};
            Object.keys(h3AccessOverrides).forEach(function(childId) {
              var ov = h3AccessOverrides[childId];
              var parentId = window.__h3ToParent(childId, res);
              if (!parentId) return;
              var cpop = (ov.population != null && ov.population >= 0) ? ov.population : 0;
              parentDelta[parentId] = (parentDelta[parentId] || 0) + (ov.access - ov.gainBase) * cpop;
            });
            Object.keys(parentDelta).forEach(function(parentId) {
              var delta = parentDelta[parentId];
              var pf = lookup[parentId];
              if (!pf || !(pf.population > 0) || delta === 0) return;
              var newScore = Math.max(0, Math.min(100, pf.access + delta / pf.population));
              var color = window.__colorForValue(level, newScore);
              if (color && window.__setAccessOverride(level, parentId, color)) { lastResOverrideIds[level].push(parentId); }
            });
          });
        });

        lastStreetOverrideIds.forEach(function(id) { window.__clearAccessOverride(STREETS_LEVEL, id); });
        lastStreetOverrideIds = [];
        var haveStreets = window.__hasMapLevel(STREETS_LEVEL);
        if (haveStreets) {
          var streetH3Cells = Object.keys(h3AccessOverrides).map(function(k) { return h3AccessOverrides[k]; });
          var edgeFeats = window.__mapLevelQueryFeatures(STREETS_LEVEL, {sourceLayer: 'edges'});
          edgeFeats.forEach(function(f) {
            if (f.id == null || !f.geometry) return;
            var coords = f.geometry.type === 'LineString' ? [f.geometry.coordinates]
              : f.geometry.type === 'MultiLineString' ? f.geometry.coordinates : [];
            var affected = false, bestNearby = null;
            for (var li = 0; li < coords.length; li++) {
              for (var vi = 0; vi < coords[li].length; vi++) {
                var vlng = coords[li][vi][0], vlat = coords[li][vi][1];
                for (var si2 = 0; si2 < allStops.length; si2++) {
                  if (haversineM(vlat, vlng, allStops[si2].lat, allStops[si2].lng) <= ACCESS_R_M) { affected = true; break; }
                }
                for (var hi2 = 0; hi2 < streetH3Cells.length; hi2++) {
                  var hc2 = streetH3Cells[hi2];
                  if (haversineM(vlat, vlng, hc2.lat, hc2.lng) <= ACCESS_R_M) {
                    if (bestNearby == null || hc2.access > bestNearby) bestNearby = hc2.access;
                  }
                }
              }
            }
            if (!affected) return;
            var streetColor = (bestNearby != null && window.__colorForValue(STREETS_LEVEL, bestNearby)) || STREET_AFFECTED_COLOR;
            if (window.__setAccessOverride(STREETS_LEVEL, f.id, streetColor)) { lastStreetOverrideIds.push(f.id); }
          });
        }
        var nStopsAffected = 0;
        if (window.__stopsFC && window.__stopsFC.features && window.__stopsFC.features.length) {
          var STOP_LOCAL_BUFFER_M = Math.min(ACCESS_R_M, 600);
          var h3Cells = Object.keys(h3AccessOverrides).map(function(k) { return h3AccessOverrides[k]; });
          window.__stopsFC.features.forEach(function(sf) {
            var slng = sf.geometry.coordinates[0], slat = sf.geometry.coordinates[1];
            var nearStation = allStops.some(function(s) { return haversineM(slat, slng, s.lat, s.lng) <= ACCESS_R_M; });
            if (!nearStation) return;
            var bestNear = null;
            for (var hi = 0; hi < h3Cells.length; hi++) {
              var hc = h3Cells[hi];
              if (haversineM(slat, slng, hc.lat, hc.lng) <= STOP_LOCAL_BUFFER_M) {
                if (bestNear == null || hc.access > bestNear) bestNear = hc.access;
              }
            }
            if (bestNear != null) { sf.properties.__new_access = bestNear; nStopsAffected += 1; }
          });
          if (nStopsAffected > 0 && window.__refreshStopsData) window.__refreshStopsData();
        }
        var totalCostMusd = 0;
        (window.__linesState ? window.__linesState() : []).forEach(function(line) {
          var c = lineCostEstimate(line, gradeSeparationFor(line.mode));
          if (c) totalCostMusd += c.total_musd;
        });
        var newAccess = base ? (base.access + impact * 100 / base.population) : null;  // impact is in 0-1 points, access is 0-100
        // 2026-09-25, explicit user request: no diagnostic status text
        // ("N cells in buffer, N improved, ...") after Compute -- the real
        // before/after numbers already surface in the top-center bar
        // (`refreshTopBar`, reading this same result object), so this
        // readout would only duplicate them in a less readable form.
        status.textContent = '';
        var result = {
          ok: true, n_cells_in_buffer: nBuf, n_cells_improved: nImp, impact: impact,
          baseline_access: base ? base.access : null, new_access: newAccess,
          cost_musd: totalCostMusd, n_lines: lines.length,
          h3AccessOverrides: h3AccessOverrides,
          n_circles_overridden: lastCircleOverrideIds.length,
          n_census_overridden: lastCensusOverrideIds.length,
          n_streets_affected: lastStreetOverrideIds.length,
          n_stops_recomputed: nStopsAffected,
        };
        window.__lastComputeAccess = result;
        lastComputeResult = result;
        // 2026-09-25, explicit user request ("only original appears in
        // compare with even though there is a with edits scenario that is
        // different"): nothing previously re-ran the "Compare with"
        // popovers' Scenario dropdowns after a successful Compute, so
        // "With edits" only started showing up once some UNRELATED action
        // happened to re-render the stats panel (switching tabs, etc) --
        // refresh them the moment real computed data for it exists.
        if (window.__populateAllSecondaryScenarioSelects) window.__populateAllSecondaryScenarioSelects();
        if (window.__refreshTopBar) window.__refreshTopBar();
        // 2026-09-25, explicit user request: "I want stop icons of edited
        // lines to be stop emojis once the line is not being edited and
        // compute has been clicked" -- flips every line's `computed` flag
        // (`_route_draw_html_js`'s `render()` then switches a finished,
        // non-editing line's stop markers from plain circles to the emoji
        // icon layer).
        // 2026-09-26, explicit user request ("If the line is rail then use
        // rail emoji and the color of the stop score when editing"): pass
        // each line's own already-computed `stop_score` (from
        // `resolvedLines()` above) through, so the finished-line stop icon
        // can be colored on the exact same blue scale a stop's score badge
        // uses everywhere else on the map, not a flat/uncolored icon.
        if (window.__markLinesComputed) {
          var __scoresByLineId = {};
          lines.forEach(function(l) { __scoresByLineId[l.id] = l.stop_score; });
          window.__markLinesComputed(__scoresByLineId);
        }
        return result;
      });
    });
  }
  document.getElementById('caComputeBtn').addEventListener('click', function() {
    document.getElementById('caStatus').textContent = 'Computing...';
    refreshCostReadout();
    computeAccess();
  });
  refreshCostReadout();
  window.__computeAccess = computeAccess;

  // Same `window.__editor` shape the stats panel/top bar already read
  // (`state.scenarios`/`.activeScenario`, `lastCompute()`,
  // `computeResultForScenario(name)`) -- `saveAsScenario`/`loadScenario`
  // are now trivial (there is nothing to name/switch between any more,
  // just the one "With edits" scenario), kept only so neither caller needs
  // to change.
  window.__editor = {
    state: S,
    lastCompute: function() { return lastComputeResult; },
    computeResultForScenario: function(name) { return (name === WITH_EDITS) ? lastComputeResult : null; },
    saveAsScenario: function() {},
    loadScenario: function(name) { S.activeScenario = name || null; },
    reservedName: RESERVED,
    baselineStats: function() { return baselineStats(); },
  };
})();
