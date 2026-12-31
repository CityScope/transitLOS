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
    push('impact/' + (window.__money ? __money.sign : '$') + 'M', ipm == null ? '-' : fmtNum(window.__money ? ipm / __money.convert(1, 'USD') : ipm, 1));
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
    // global multiplier the "Opacity" slider drives; the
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

