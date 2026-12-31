
  var stopsData = __PY_0__;
  window.__transitOnMap = {routes: typeof routesFC === 'undefined' ? null : routesFC, stops: stopsData};   // what the cards of stops and lines read on a page whose data come in chunks
  var sMin = stopsData.score_domain[0], sMax = stopsData.score_domain[1];
  var blueScale = stopsData.blue_scale;
  function blueFor(t) {
    t = Math.max(0, Math.min(1, isFinite(t) ? t : 0));
    var scaled = t * (blueScale.length - 1);
    var i = Math.floor(scaled), frac = scaled - i;
    if (i >= blueScale.length - 1) return blueScale[blueScale.length - 1];
    function hex2rgb(h) { h = h.replace('#', ''); return [parseInt(h.substr(0,2),16), parseInt(h.substr(2,2),16), parseInt(h.substr(4,2),16)]; }
    var a = hex2rgb(blueScale[i]), b = hex2rgb(blueScale[i + 1]);
    var rgb = [0, 1, 2].map(function(k) { return Math.round(a[k] + (b[k] - a[k]) * frac); });
    return 'rgb(' + rgb.join(',') + ')';
  }
  var stopsFC = {
    type: 'FeatureCollection',
    features: stopsData.records.map(function(r, i) {
      return {
        type: 'Feature',
        id: i,
        geometry: {type: 'Point', coordinates: [r.lon, r.lat]},
        properties: r,
      };
    }),
  };
  // Round 18: published so the route-editor's `computeAccess()`
  // (`_maplibre_compute_access_js`) can find every stop's coordinates/
  // properties and, after recomputing an affected stop's `__new_access`
  // property in place, push the mutated FeatureCollection back through the
  // GeoJSON source's `setData` -- the same "just re-set the source data"
  // pattern MapLibre GeoJSON sources use in place of Leaflet's per-marker
  // `setIcon`/text update.
  window.__stopsFC = stopsFC;
  window.__refreshStopsData = function() {
    var src = map.getSource('__stops_overlay');
    if (src) src.setData(stopsFC);
  };
  __PY_1__
  whenReady(function() {
    // Bug fix (user report): a stop-marker click must never also open the
    // hex/circle/census shape popup underneath it. `geohierarchy`'s
    // MapLibre renderer (`transitlos.map.build`'s shape layers) checks
    // `window.__mapClickPriorityLayers` at click time (see its own click
    // handler's comment) before opening its own popup -- publish the stop
    // layers here so it can suppress itself whenever a click also lands on
    // a rendered stop marker/cluster, regardless of which module's JS
    // happened to register its click listener first.
    window.__mapClickPriorityLayers = (window.__mapClickPriorityLayers || []).concat(['__stops_mode_icon', '__stops_cluster']);
    // Item (verbatim user request): "the stop group circle to be colored
    // with the stop score colors by the best stops of the group" --
    // `clusterProperties` asks Supercluster (MapLibre's clustering engine)
    // to compute `max(stop_score)` per cluster as it builds each zoom
    // level's clusters, giving a real per-cluster aggregate property
    // (`max_stop_score`) the paint expression below can read -- the native
    // MapLibre equivalent of the Leaflet path's `iconCreateFunction`
    // picking the best child marker by hand.
    var clusterColorExpr = ['interpolate', ['linear'], ['get', 'max_stop_score']];
    var scaleN = Math.max(blueScale.length - 1, 1);
    blueScale.forEach(function(c, i) { clusterColorExpr.push(i / scaleN, c); });
    // 2026-09-29 (verbatim user request): "there should be a higher
    // tolerance (group earlier when they are a bit further away) to
    // grouping already grouped stops... do this at an earlier threshold
    // than grouping individual stops into groups" -- a single flat
    // `clusterRadius` (screen pixels) applies the SAME merge distance at
    // every zoom, so zoomed-out clusters-of-clusters never got a looser
    // threshold than zoomed-in individual stops. Supercluster (the
    // GeoJSON-source clustering engine MapLibre uses under `cluster:
    // true`) bakes `clusterRadius` into its index at construction time --
    // it can't be changed on a live source -- so this instead rebuilds the
    // source+layers with a different radius whenever the map crosses into
    // a new zoom band, stricter (smaller radius, less eager to merge) when
    // zoomed in, looser (larger radius, merges already-grouped clusters
    // together sooner) when zoomed out. Layer ids are kept identical
    // across rebuilds so every click handler/visibility toggle/mode filter
    // registered below (by layer id, not object reference -- MapLibre's
    // `map.on(type, layerId, cb)` re-resolves the layer by id on each
    // event) keeps working unmodified after a rebuild.
    var __stopClusterBands = [
      {maxZoom: 12, radius: 48},
      {maxZoom: 15, radius: 26},
      {maxZoom: Infinity, radius: 17},
    ];
    function __stopClusterRadiusForZoom(z) {
      for (var i = 0; i < __stopClusterBands.length; i++) {
        if (z < __stopClusterBands[i].maxZoom) return __stopClusterBands[i].radius;
      }
      return __stopClusterBands[__stopClusterBands.length - 1].radius;
    }
    var __stopOverlayLayerIds = ['__stops_cluster', '__stops_cluster_count', '__stops_cluster_score', '__stops_mode_icon', '__stops_hl', '__stops_score_label', '__stops_label'];
    var __currentStopClusterRadius = null;
    function __teardownStopsOverlay() {
      __stopOverlayLayerIds.forEach(function(id) { if (map.getLayer(id)) map.removeLayer(id); });
      if (map.getSource('__stops_overlay')) map.removeSource('__stops_overlay');
    }
    function __buildStopsOverlay(radius) {
    map.addSource('__stops_overlay', {
      type: 'geojson', data: stopsFC,
      cluster: true, clusterRadius: radius, clusterMaxZoom: 16,
      clusterProperties: {'max_stop_score': ['max', ['coalesce', ['get', 'stop_score'], 0]], 'best_mode': ['max', ['match', ['get', 'mode'], 'rail', 3, 'tram', 2, 1]]},   // best mode of the group: 3 rail, 2 tram, 1 bus
    });
    // A group of stops is drawn like a stop: the symbol of the best mode in the group (rail, then tram, then bus), tinted by the best score of the group, the number of stops at its
    // centre and the best score below it. (The mode icons are added below; the layer waits for them.)
    map.addLayer({
      id: '__stops_cluster',
      type: 'symbol',
      source: '__stops_overlay',
      filter: ['has', 'point_count'],
      layout: {
        'icon-image': ['match', ['coalesce', ['get', 'best_mode'], 1], 3, '__mode_icon_rail', 2, '__mode_icon_tram', '__mode_icon_bus'],
        'icon-size': ['interpolate', ['linear'], ['zoom'], 10, 0.27, 13, 0.31, 16, 0.36],
        'icon-allow-overlap': true,
        'icon-ignore-placement': true,
        'symbol-sort-key': ['coalesce', ['get', 'best_mode'], 1],
      },
      paint: {
        'icon-color': ['interpolate', ['linear'], ['coalesce', ['get', 'max_stop_score'], sMin], sMin, blueFor(0), sMax, blueFor(1)],
        'icon-halo-color': '#000000',
        'icon-halo-width': 1.2,
      },
    });
    map.addLayer({
      id: '__stops_cluster_count',
      type: 'symbol',
      source: '__stops_overlay',
      filter: ['has', 'point_count'],
      layout: {'text-font': ['Noto Sans Regular'], 'text-field': ['get', 'point_count_abbreviated'], 'text-size': 7.5, 'text-allow-overlap': true, 'text-ignore-placement': true},
      paint: {'text-color': '#000000', 'text-halo-color': '#ffffff', 'text-halo-width': 1.6, 'text-halo-blur': 0.3},
    });
    map.addLayer({
      id: '__stops_cluster_score',
      type: 'symbol',
      source: '__stops_overlay',
      filter: ['has', 'point_count'],
      layout: {
        'text-font': ['Noto Sans Regular'],
        'text-field': ['to-string', ['round', ['coalesce', ['get', 'max_stop_score'], 0]]],
        'text-size': 8, 'text-offset': [0, 0.95], 'text-anchor': 'top',
        'text-allow-overlap': true, 'text-ignore-placement': true,
      },
      paint: {'text-color': '#000000', 'text-halo-color': '#ffffff', 'text-halo-width': 1.4},
    });
    // Stop icons -- NO circle background/symbol at all (nothing drawn
    // under the icon). Per user request, the mode glyph is now a real Font
    // Awesome Free Solid icon (fa-train / fa-train-tram / fa-bus-simple --
    // SAME glyph choices already used by the Leaflet/Folium path's marker
    // icons, see the `MODE_META`/free-glyph mapping near line 1029) instead
    // of a color emoji. MapLibre's own text-field/glyph pipeline can't
    // render arbitrary webfont icons directly (its SDF glyphs come from a
    // vector-tile font stack, not an installed webfont), so the glyph is
    // rasterized once per mode onto an offscreen <canvas> using the FA
    // webfont (loaded via the CDN `<link>` added in
    // `_inject_maplibre_stops_routes_into_saved_html`), its RGB flattened to
    // solid white while KEEPING its real alpha (the glyph's own
    // silhouette), producing a proper SDF-style icon that
    // `map.addImage(..., {sdf: true})` tints per-feature via `icon-color`
    // -- the visible shape is the FA glyph's silhouette, its color is the
    // access-score tint (SAME `blueFor` scale every other stop-score
    // visualization on this map uses), and there is no background shape.
    var FA_GLYPH = {rail: '\uf238', tram: '\ue5b4', bus: '\uf55e'}; // fa-train / fa-train-tram / fa-bus-simple
    function drawModeIcon(mode) {
      var size = 48;
      var c = document.createElement('canvas');
      c.width = size; c.height = size;
      var ctx = c.getContext('2d');
      ctx.clearRect(0, 0, size, size);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = '900 ' + Math.round(size * 0.72) + 'px "Font Awesome 6 Free"';
      ctx.fillText(FA_GLYPH[mode], size / 2, size / 2 + 1);
      var img = ctx.getImageData(0, 0, size, size);
      var d = img.data;
      for (var i = 0; i < d.length; i += 4) { d[i] = 255; d[i + 1] = 255; d[i + 2] = 255; }
      return img;
    }
    // Rasterizing before the FA webfont has actually loaded silently draws
    // the fallback (sans-serif, blank at these codepoints) -- wait for
    // `document.fonts` to settle first so the icons don't come out empty on
    // a slow network. `document.fonts.load` targets the exact `900 ...`
    // face used above; `document.fonts.ready` alone isn't enough because a
    // face is only "ready" once something has actually requested it.
    function addModeIcons() {
      ['rail', 'tram', 'bus'].forEach(function(m) {
        if (!map.hasImage('__mode_icon_' + m)) map.addImage('__mode_icon_' + m, drawModeIcon(m), {sdf: true});
      });
    }
    if (document.fonts && document.fonts.load) {
      document.fonts.load('900 32px "Font Awesome 6 Free"').then(addModeIcons).catch(addModeIcons);
    } else {
      addModeIcons();
    }
    map.addLayer({
      id: '__stops_mode_icon',
      type: 'symbol',
      source: '__stops_overlay',
      filter: ['!', ['has', 'point_count']],
      layout: {
        'icon-image': ['match', ['get', 'mode'], 'rail', '__mode_icon_rail', 'tram', '__mode_icon_tram', '__mode_icon_bus'],
        // Bumped from 0.42 to 0.55 (user request: "a bit larger"), then
        // trimmed slightly (user request: "a bit smaller") alongside
        // tighter clustering (`clusterRadius`) so more individual stops
        // stay ungrouped without crowding each other.
        // 2026-09-29 (verbatim user request, "make the stop symbols a
        // little bit smaller"): 0.48 -> 0.42.
        'icon-size': ['interpolate', ['linear'], ['zoom'], 10, 0.27, 13, 0.31, 16, 0.36],   // 2026-12-24, user request: smaller again, and by zoom
        'icon-allow-overlap': true,
        'icon-ignore-placement': true,
        'symbol-sort-key': ['match', ['get', 'mode'], 'rail', 3, 'tram', 2, 1],   // rail drawn above tram above bus
      },
      paint: {
        'icon-color': [
          'interpolate', ['linear'], ['coalesce', ['get', 'stop_score'], sMin],
          sMin, blueFor(0), sMax, blueFor(1),
        ],
        'icon-halo-color': '#000000',   // black outline so the stop icons stand out from the background
        'icon-halo-width': 1.2,
      },
    });
    map.addLayer({
      id: '__stops_hl',
      type: 'circle',
      source: '__stops_overlay',
      filter: ['==', ['get', 'parent_station'], '__none__'],
      paint: {'circle-radius': 11, 'circle-color': 'rgba(255,214,0,0.25)', 'circle-stroke-color': '#ffb300', 'circle-stroke-width': 2.5},
    });
    // Round 15 (item 3): small stop-score text under each icon, using
    // MapLibre's built-in `number-format` expression so it always shows
    // exactly 2 decimals like Folium's `fmt2`, without precomputing a
    // string property server-side.
    map.addLayer({
      id: '__stops_score_label',
      type: 'symbol',
      source: '__stops_overlay',
      filter: ['!', ['has', 'point_count']],
      layout: {
        // Round 18: once `computeAccess()` has recomputed this stop's
        // local access from the (now-updated) h3 grid within its own
        // buffer, `__new_access` wins over the static `stop_score` --
        // `coalesce` picks the first non-null, so unaffected stops still
        // just show their original stop_score, unchanged.
        'text-font': ['Noto Sans Regular'],
        'text-field': ['case', ['any', ['has', '__new_access'], ['has', 'stop_score']],
          ['to-string', ['round', ['coalesce', ['get', '__new_access'], ['get', 'stop_score']]]], ''],
        'text-size': 8,
        'text-offset': [0, 0.95],
        'text-anchor': 'top',
        'text-allow-overlap': true,
        'text-ignore-placement': true,
      },
      paint: {'text-color': '#000000', 'text-halo-color': '#ffffff', 'text-halo-width': 1.4},
    });
    // Stop-name labels: high zoom only, so a real city's thousands of stops
    // don't spam the map at low zoom (matches Folium's ANNO_MIN_ZOOM gate).
    map.addLayer({
      id: '__stops_label',
      type: 'symbol',
      source: '__stops_overlay',
      filter: ['!', ['has', 'point_count']],
      minzoom: 16,
      layout: {
        'text-font': ['Noto Sans Regular'],
        'text-field': ['get', 'stop_name'],
        'text-size': 10,
        'text-offset': [0, 2.1],
        'text-anchor': 'top',
        'visibility': 'none',
      },
      paint: {'text-color': '#1a1a1a', 'text-halo-color': '#ffffff', 'text-halo-width': 1.2},
    });
    // Nation-wide map (lazy stops): no stop group / icon / label below the zoom where stops start loading -- at state-level zooms only the
    // state geometry is shown.
    __PY_2__
    } // end __buildStopsOverlay
    __currentStopClusterRadius = __stopClusterRadiusForZoom(map.getZoom());
    __buildStopsOverlay(__currentStopClusterRadius);
    // Rebuild only when the zoom crosses into a different band (not on
    // every zoomend) -- `__reapplyStopsOverlayUI`, defined further below
    // alongside the Stops/route-mode checkboxes, restores whatever
    // visibility/mode-filter state was active before the rebuild reset the
    // freshly-added layers to their defaults.
    map.on('zoomend', function() {
      var r = __stopClusterRadiusForZoom(map.getZoom());
      if (r === __currentStopClusterRadius) return;
      __currentStopClusterRadius = r;
      __teardownStopsOverlay();
      __buildStopsOverlay(r);
      if (window.__reapplyStopsOverlayUI) window.__reapplyStopsOverlayUI();
    });

    // --- Route badge chips (item 1 of the round-15 port) --------------------
    // Ported from Folium's `_stops_layer_block` (`routeStyleFor`/
    // `splitRoutes`/`routeBadgeHtml`/`badgesLabelHtml`/`attachPager`), which
    // the user pointed to as the reference implementation: a small pill per
    // route filled with that route's real GTFS color (text in its GTFS text
    // color), paginated with prev/next arrows at a fixed count per page so a
    // stop served by many routes doesn't spam the map.
    var modeFallbackColor = __PY_3__;
    function normRouteName(s) { return String(s).replace(/[_\s]+/g, ' ').trim().toLowerCase(); }
    function routeStyleFor(name, fallbackMode) {
      var styles = window.__routeStyles || {};
      var hit = styles[normRouteName(name)];
      if (hit) return {color: hit[0], text: hit[1], mode: hit[2]};
      var mode = fallbackMode || 'bus';
      return {color: modeFallbackColor[mode] || modeFallbackColor.bus, text: '#FFFFFF', mode: mode};
    }
    function splitRoutes(routeStr) {
      if (!routeStr) return [];
      return String(routeStr).split(',').map(function(s) { return s.trim(); }).filter(function(s) { return s.length > 0; });
    }
    // `route_info` of a stop record = "label~#color~#text~mode;..." (the colours of the route lines themselves); older data: labels only.
    function parseRouteInfo(str, fallbackNames, fallbackMode) {
      var out = [];
      if (str) {
        String(str).split(';').forEach(function(it) {
          var a = it.split('~'); if (!a[0]) return;
          out.push({label: a[0], color: a[1] || '', text: a[2] || '', mode: a[3] || fallbackMode || 'bus', kept: a[4] !== '0'});
        });
      } else {
        splitRoutes(fallbackNames).forEach(function(n) { out.push({label: n, color: '', text: '', mode: fallbackMode || 'bus'}); });
      }
      return out;
    }
    function routeBadgeHtml(name, fallbackMode, fontPx, color, textColor, kept) {
      var st = routeStyleFor(name, fallbackMode);
      var faded = kept === false;   // a route of the station that its best-scoring subset leaves out: smaller and lighter
      if (color) st = {color: color, text: textColor || st.text, mode: st.mode};
      var display = String(name).replace(/_/g, ' ');
      return '<span style="display:inline-block;background:' + st.color + ';color:' + st.text + ';' +
        'font:700 ' + (faded ? Math.max(7, (fontPx || 10) - 2) : (fontPx || 10)) + 'px sans-serif;line-height:1.35;padding:1px 5px;border-radius:7px;' + (faded ? 'opacity:0.35;' : '') +
        'margin:1px 3px 1px 0;white-space:nowrap;box-shadow:0 0 0 1px rgba(0,0,0,0.18);">' + display + '</span>';
    }
    window.__routeBadgeHtml = routeBadgeHtml;
    function modeVisible(mode) {
      var vis = window.__routeModeVisible;
      return !vis || vis[mode] !== false;
    }
    // Item 7 (this round, verbatim user request): route badges are scoped
    // per `stop_id` (the individual platform), NOT aggregated to the parent
    // station -- `r.route` is `_stops_json_data`'s `route_col`, which prefers
    // the STATION-WIDE `all_routes` field when present (see that function's
    // docstring), so badges built from it were showing the wrong (station,
    // not platform) route set -- and for a station with many routes spread
    // across several platforms, most of those routes don't actually serve
    // THIS stop_id, which is very likely why they looked "broken/missing"
    // for busy stops. `stop_routes` is the real per-stop_id field (falls
    // back to `r.route` only for a record from a build that predates it).
    function visibleRouteInfos(r) {
      return parseRouteInfo(r.route_info, r.stop_routes || r.route || '', r.mode).filter(function(it) { return modeVisible(it.mode); });
    }
    function visibleRouteNames(r) { return visibleRouteInfos(r).map(function(it) { return it.label; }); }
    function prettyName(s) { return s ? String(s).replace(/_/g, ' ') : s; }

    var ROUTES_PER_PAGE = 4, MAX_ANNOTATED = 400;
    var routePage = {};
    var badgeMarkers = {};
    window.__stopRouteBadgesOn = false;

    function badgeEl(r, idx) {
      var names = visibleRouteNames(r);
      if (!names.length) return null;
      var pages = Math.ceil(names.length / ROUTES_PER_PAGE);
      var page = Math.min(routePage[idx] || 0, pages - 1);
      var slice = visibleRouteInfos(r).slice(page * ROUTES_PER_PAGE, (page + 1) * ROUTES_PER_PAGE);
      var inner = slice.map(function(it) { return routeBadgeHtml(it.label, it.mode, 9, it.color, it.text); }).join('');
      var pager = '';
      if (pages > 1) {
        pager = '<span style="display:inline-block;white-space:nowrap;font:600 11.5px sans-serif;color:#333;">' +
          '<span class="stop-route-pg" data-dir="-1" style="cursor:pointer;padding:0 3px;">&#9664;</span>' +
          (page + 1) + '/' + pages +
          '<span class="stop-route-pg" data-dir="1" style="cursor:pointer;padding:0 3px;">&#9654;</span></span>';
      }
      var el = document.createElement('div');
      el.style.cssText = 'white-space:nowrap;background:rgba(255,255,255,0.9);border-radius:4px;padding:1px 3px;pointer-events:auto;';
      el.innerHTML = inner + pager;
      var buttons = el.querySelectorAll('.stop-route-pg');
      for (var i = 0; i < buttons.length; i++) {
        (function(btn) {
          btn.addEventListener('click', function(ev) {
            ev.stopPropagation();
            var names2 = visibleRouteNames(r);
            var pages2 = Math.ceil(names2.length / ROUTES_PER_PAGE);
            var dir = parseInt(btn.getAttribute('data-dir'), 10);
            routePage[idx] = ((routePage[idx] || 0) + dir + pages2) % pages2;
            window.__refreshStopBadges();
          });
        })(buttons[i]);
      }
      return el;
    }

    // Badges must exist ONLY on stops that are ACTUALLY rendered as
    // individual markers right now -- i.e. exactly the features MapLibre's
    // own clustering has resolved to the `__stops_mode_icon` layer (not
    // folded into a `__stops_cluster` bubble). Rather than re-guessing the
    // clustering state with a duplicated zoom threshold (drifts out of sync
    // with the source's real `clusterRadius`/`clusterMaxZoom`, and ignores
    // that clustering can still leave points grouped exactly AT that zoom),
    // ask the map layer itself via `queryRenderedFeatures` -- the same
    // source of truth the icon layer uses to decide what's a dot vs a
    // cluster this frame. Each rendered feature's `id` is the `stopsData`
    // index (set 1:1 when `stopsFC` was built above), so no extra lookup.
    var __lastBadgeIdxKey = null;
    var ROUTE_BADGE_MIN_ZOOM = 17.5;   // route badges only appear 1.5 zoom levels deeper than the stop names (16), so they do not clutter
    window.__updateStopRouteBadges = function() {
      // Route badges, like the stop names, only exist from zoom 16: at lower zooms they would cover the map.
      if (!window.__stopRouteBadgesOn || map.getZoom() < ROUTE_BADGE_MIN_ZOOM) {
        Object.keys(badgeMarkers).forEach(function(k) { badgeMarkers[k].remove(); delete badgeMarkers[k]; });
        __lastBadgeIdxKey = null;
        return;
      }
      var individualFeatures;
      try {
        individualFeatures = map.queryRenderedFeatures({layers: ['__stops_mode_icon']});
      } catch (err) {
        // Layer not added/style not loaded yet -- nothing to badge this frame.
        return;
      }
      // Dedupe across overlapping tiles, cap, then skip the (relatively
      // expensive) marker teardown/rebuild entirely on frames where the set
      // of individually-rendered stops hasn't actually changed (e.g. a pure
      // pan `render` tick, or route-page-button repaints).
      var seen = {}, idxs = [];
      for (var i = 0; i < individualFeatures.length && idxs.length < MAX_ANNOTATED; i++) {
        var idx = individualFeatures[i].id;
        if (idx == null || seen[idx]) continue;
        seen[idx] = true;
        idxs.push(idx);
      }
      idxs.sort(function(a, b) { return a - b; });
      var key = idxs.join(',');
      if (key === __lastBadgeIdxKey) return;
      __lastBadgeIdxKey = key;
      Object.keys(badgeMarkers).forEach(function(k) { badgeMarkers[k].remove(); delete badgeMarkers[k]; });
      idxs.forEach(function(idx) {
        var r = stopsData.records[idx];
        if (!r) return;
        var el = badgeEl(r, idx);
        if (!el) return;
        var m = new maplibregl.Marker({element: el, anchor: 'left', offset: [10, -6]})
          .setLngLat([r.lon, r.lat]).addTo(map);
        badgeMarkers[idx] = m;
      });
    };
    window.__refreshStopBadges = window.__updateStopRouteBadges;
    // `render` fires every frame the map is animating/interacting (zoom,
    // pan, cluster re-resolution), which is what actually changes which
    // features are individual vs clustered -- `zoomend`/`moveend` alone left
    // a visible lag (and, at the moment a stop got swallowed into a
    // cluster, a stale badge lingering) since clustering can change even
    // mid-drag/zoom, not just once motion has fully settled.
    // NOTE: MapLibre's `Evented.on(type, listener)` -- unlike
    // jQuery/Leaflet -- does NOT support a single space-separated multi-
    // event string; `'zoomend moveend render'` silently registered a
    // listener for a nonexistent event that never fired (real bug: badges
    // only ever updated once, on checkbox toggle, and never deactivated on
    // zoom-out since the `render`/`zoomend` re-check never ran). Three
    // separate `.on()` calls instead.
    map.on('zoomend', window.__updateStopRouteBadges);
    map.on('moveend', window.__updateStopRouteBadges);
    map.on('render', window.__updateStopRouteBadges);

    // `maxWidth` explicit: MapLibre's own default (240px, via its
    // `.maplibregl-popup-content` CSS) would otherwise clip the wider
    // 340px inner `<div>` below regardless of that div's own inline style.
    var stopPopup = new maplibregl.Popup({closeButton: true, closeOnClick: true, maxWidth: '360px'});
    function fmt2(v) { return (v == null) ? null : Number(v).toFixed(2); }

    // Round 19 (item 5 of round-15's original popup redesign, previously
    // deferred): real `parent_station` (round-16's data-pipeline fix means
    // it's now genuinely populated -- real GTFS linkage where the agency
    // provides it, else a 150m proximity-grouping fallback, never null) and
    // a real per-stop_id `stop_routes` field (distinct from station-wide
    // `all_routes`) let this build the sections round-15/17/18 deferred:
    // routes at this exact stop_id, "connections" (other routes reachable
    // via the same parent station but not stopping here), and a data panel
    // split into per-platform (mode -- genuinely computed per stop_id, see
    // `stops.py`'s `own_mode_df`) vs. per-station (headway/speed/stop
    // score/reliability -- genuinely computed at the `at="parent_station"`
    // grouping level, so honestly the SAME number for every platform
    // sharing a station, not fabricated per-platform figures).
    function stationSiblings(parentStation) {
      if (!parentStation) return [];
      return stopsData.records.filter(function(r) { return r.parent_station === parentStation; });
    }
    // Item 7 (this round, verbatim user request): "do NOT show a
    // 'reliability: N/A (not measured)' line if reliability was not
    // measured for ANY stop in the dataset -- omit the whole row entirely
    // when it's globally unmeasured, not just show N/A per stop." Computed
    // once from the whole dataset (matches `_stops_json_data`'s docstring:
    // `reliability` is only ever non-null when the pipeline genuinely
    // measured headway coefficient-of-variation -- never true on this
    // codebase's real feeds today, so this is `false` for every build seen
    // so far, and the two reliability rows below are dropped entirely).
    var __reliabilityMeasuredAnywhere = stopsData.records.some(function(r) { return r.reliability != null; });
    function fmtReliability(p) {
      return (p.reliability != null) ? fmt2(p.reliability) : 'N/A (not measured)';
    }
    var __stopClick = null;   // where the open stop popup came from: it is drawn again when the stop data changes (a scoring change)
    function __openStopPopup(e) {
      if (window.__stopCard) return window.__stopCard(e);
      __stopClick = {lngLat: e.lngLat, point: e.point || map.project(e.lngLat)};
      // Bug fix (user report): clicking a stop marker must NEVER also open
      // the hex/circle/census shape popup underneath it. This map embeds
      // MapLibre GL (this `map`) as an overlay inside the outer Leaflet map
      // that owns the hex/circle/census `L.geoJson` layers and their
      // `bindPopup`/`GeoJsonPopup` click handlers (see `_shape_popup_js`).
      // MapLibre's own per-layer `map.on('click', layerId, ...)` firing does
      // NOT stop the underlying browser click event from bubbling up
      // through the DOM to Leaflet's map-container click listener, which
      // does its own independent hit-test against its Canvas/SVG-rendered
      // shape layers and would open a second, wrong popup for whatever
      // shape happens to sit under this stop. `stopPropagation` on the
      // real DOM event (`e.originalEvent`, MapLibre's own `MapMouseEvent`
      // wrapper) is what actually prevents that bubbling; MapLibre's own
      // `e.preventDefault()` only suppresses MapLibre's default handling,
      // not the DOM event Leaflet listens for.
      if (e.originalEvent && e.originalEvent.stopPropagation) { e.originalEvent.stopPropagation(); }
      var p = e.features[0].properties;
      if (map.getLayer('__stops_hl')) map.setFilter('__stops_hl', p.parent_station ? ['==', ['get', 'parent_station'], p.parent_station] : ['==', ['get', 'stop_id'], p.stop_id == null ? '__none__' : p.stop_id]);
      var t = (p.stop_score != null) ? (p.stop_score - sMin) / Math.max(sMax - sMin, 1e-9) : 0;
      var MODES = ['rail', 'tram', 'bus'];
      function badge(r) { return routeBadgeHtml(r.label, r.mode, 10, r.color, r.text, r.kept); }
      function row(label, html, top) {
        return '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;vertical-align:top;white-space:nowrap;' + (top ? 'border-top:1px solid #eee;padding-top:5px;' : '') + '">' +
          label + '</td><td style="padding:2px 0;' + (top ? 'border-top:1px solid #eee;padding-top:5px;' : '') + '">' + html + '</td></tr>';
      }
      // 2026-11-13 popup revision (user requests): one stop name per line; every route once (same name and mode = one badge, whatever
      // its colour or route id); every mode at the stop and at its parent station, the one used for the score highlighted; the score
      // panel always shown (with "not scored" and the reason when the stop has none).
      var MODE_COL = {rail: '#006400', tram: '#b38f00', bus: '#8b0000'};
      function modeChip(m, on) {
        var c = MODE_COL[m] || '#555';
        return '<span style="display:inline-block;margin:0 4px 2px 0;padding:0 6px;border-radius:9px;font-size:12px;line-height:16px;' +
          (on ? 'background:' + c + ';color:#fff;font-weight:700;' : 'background:#fff;color:' + c + ';border:1px solid ' + c + ';') + '"' +
          (on ? ' title="mode used for the stop score"' : '') + '>' + m + (on ? ' ✓' : '') + '</span>';
      }
      function uniqRoutes(list) {
        var seenR = {}, out = [];
        list.forEach(function(r) { var k = r.mode + '|' + String(r.label).trim().toLowerCase(); if (!seenR[k]) { seenR[k] = 1; out.push(r); } });
        return out.sort(function(a, b) { return (a.kept === false) - (b.kept === false) || MODES.indexOf(a.mode) - MODES.indexOf(b.mode); });   // the ones that give the stop its score first, then rail, tram, bus
      }
      function box(hh) { return '<div style="max-height:96px;overflow-y:auto;padding-right:4px;">' + hh + '</div>'; }
      function sec(title) { return '<tr><td colspan="2" style="padding:7px 0 2px;font-weight:700;color:#2b3a4a;font-size:12px;text-transform:uppercase;letter-spacing:.03em;border-top:1px solid #e6e9ee;">' + title + '</td></tr>'; }
      var own = uniqRoutes(parseRouteInfo(p.route_info, p.stop_routes || p.route || '', p.mode).filter(function(r) { return modeVisible(r.mode); }));
      var siblings = stationSiblings(p.parent_station);
      if (!siblings.length) siblings = [p];
      var seenS = {};
      siblings = siblings.filter(function(r) { var k = r.stop_id || (r.lon + ',' + r.lat); if (seenS[k]) return false; seenS[k] = 1; return true; });
      var names = [];
      siblings.forEach(function(r) { var n = prettyName(r.stop_name || ''); if (n && names.indexOf(n) < 0) names.push(n); });
      var byMode = {rail: [], tram: [], bus: []};
      siblings.forEach(function(r) {
        parseRouteInfo(r.route_info, r.stop_routes || r.route || '', r.mode).forEach(function(it) { if (modeVisible(it.mode)) (byMode[it.mode] || (byMode[it.mode] = [])).push(it); });
      });
      var tier = p.station_mode || p.scoring_mode || p.mode;
      var stopModes = (p.modes_here ? String(p.modes_here).split(',') : [p.mode]).filter(Boolean);
      var stModes = [];
      siblings.forEach(function(r) { (r.modes_here ? String(r.modes_here).split(',') : [r.mode]).forEach(function(m) { if (m && stModes.indexOf(m) < 0) stModes.push(m); }); });
      String(p.station_modes || '').split(/[+,]/).map(function(x) { return x.trim(); }).forEach(function(m) { if (m && stModes.indexOf(m) < 0) stModes.push(m); });
      stModes.sort(function(x, y) { return MODES.indexOf(x) - MODES.indexOf(y); });
      var rows = '';
      rows += row('modes here', stopModes.map(function(m) { return modeChip(m, m === tier); }).join(''), false);
      rows += row('routes here', own.length ? box(own.map(badge).join('')) : '<span style="color:#999;">none listed</span>', false);
      if (siblings.length > 1 || p.parent_station_name) {
        rows += sec('station' + (p.parent_station_name ? ': ' + prettyName(p.parent_station_name) : '') + (siblings.length > 1 ? ' <span style="font-weight:400;color:#888;text-transform:none;">(' + siblings.length + ' stops)</span>' : ''));
        rows += row('modes', stModes.map(function(m) { return modeChip(m, m === tier); }).join(''), false);
        rows += row('stops', names.length ? box(names.map(function(n) { return '<div>' + n + '</div>'; }).join('')) : '-', false);
        MODES.filter(function(m) { return byMode[m] && byMode[m].length; }).forEach(function(m) {
          rows += row(m + ' routes', box(uniqRoutes(byMode[m]).map(badge).join('')), false);
        });
      }
      rows += sec('stop score');
      if (p.stop_score != null) {
        rows += row('scored as', modeChip(tier, true) + (p.mrc_score != null ? ' <span style="color:#888;">mode score ' + fmt2(p.mrc_score) + '</span>' : ''), false);
        if (p.headway_minutes != null) rows += row('headway', fmt2(p.headway_minutes) + ' min' + (p.frequency_score != null ? ' <span style="color:#888;">score ' + fmt2(p.frequency_score) + '</span>' : ''), false);
        if (p.avg_speed_kmh != null) rows += row('speed', fmt2(p.avg_speed_kmh) + ' km/h' + (p.speed_score != null ? ' <span style="color:#888;">score ' + fmt2(p.speed_score) + '</span>' : ''), false);
        rows += '<tr><td style="font-weight:700;padding:5px 8px 0 0;">score</td><td style="padding-top:5px;"><span style="display:inline-block;min-width:26px;height:26px;line-height:26px;text-align:center;border-radius:13px;outline:1.5px solid rgba(110,125,145,.7);outline-offset:1px;margin:2px;font-weight:800;color:#fff;background:' + blueFor(t) + ';">' + fmt2(p.stop_score) + '</span></td></tr>';
      } else {
        rows += '<tr><td colspan="2" style="color:#8a6d00;padding:3px 0;">not scored: no departures of this stop on the analysis day (or it lies outside the scored area)</td></tr>';
      }
      var html = '<div style="font:12px/1.35 system-ui,-apple-system,Segoe UI,sans-serif;max-width:340px;color:#1d2733;">' +
        '<div class="h" style="display:flex;align-items:center;gap:6px;margin:0 18px 6px 0;"><span style="width:10px;height:10px;border-radius:50%;flex:none;background:' + (MODE_COL[p.mode] || '#555') + ';"></span>' +
        '<span style="font-weight:700;font-size:13.5px;">' + prettyName(p.stop_name || 'Stop') + '</span></div>' +
        '<table style="border-collapse:collapse;width:100%;">' + rows + '</table></div>';
      stopPopup.setLngLat(e.lngLat).setHTML(html).addTo(map);
      var kit = window.FancyMaps && window.FancyMaps.popup && window.FancyMaps.popup.kit; if (kit) kit.draggable(stopPopup);
    }
    map.on('click', '__stops_mode_icon', __openStopPopup);
    var __refresh0 = window.__refreshStopsData;
    window.__refreshStopsData = function() {
      __refresh0();
      if (!__stopClick || !stopPopup.isOpen()) return;
      var c = __stopClick;
      map.once('idle', function() {
        if (!stopPopup.isOpen()) return;
        var f = map.queryRenderedFeatures(c.point, {layers: ['__stops_mode_icon']})[0];
        if (f) __openStopPopup({features: [f], lngLat: c.lngLat, point: c.point});
      });
    };
    stopPopup.on('close', function() { if (map.getLayer('__stops_hl')) map.setFilter('__stops_hl', ['==', ['get', 'parent_station'], '__none__']); });
    map.on('click', '__stops_cluster', function(e) {
      // Same fix as `__stops_mode_icon` above: a cluster click must not
      // also open the shape layer underneath it.
      if (e.originalEvent && e.originalEvent.stopPropagation) { e.originalEvent.stopPropagation(); }
      var f = map.queryRenderedFeatures(e.point, {layers: ['__stops_cluster']})[0];
      var clusterId = f.properties.cluster_id;
      map.getSource('__stops_overlay').getClusterExpansionZoom(clusterId, function(err, zoom) {
        if (err) return;
        map.easeTo({center: f.geometry.coordinates, zoom: zoom});
      });
    });
    ['__stops_mode_icon', '__stops_cluster'].forEach(function(id) {
      map.on('mouseenter', id, function() { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', id, function() { map.getCanvas().style.cursor = ''; });
    });
    window.__stopsOverlayLoaded = true;
  });
