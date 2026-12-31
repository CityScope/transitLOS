  // --- grade-separation panel + live cost readout -------------------------
  function fmtMusd(v) {
    if (window.__money) return __money.amount(v * 1e6, 'USD');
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
        '<span style="color:#d55e00;"> &mdash; ' + c.n_costed + ' of ' + c.n_segments +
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
