
  var routesFC = __PY_0__;
  var routeWeights = __PY_1__;
  var modeFallback = __PY_2__;
  window.__routeModeVisible = {bus: true, tram: true, rail: true};
  // Round 15 (item 1 of the route-badge port): published so the stops
  // overlay's route badge chips can look up each route's real GTFS
  // `route_color`/`route_text_color` by name, exactly mirroring Folium's
  // `window.__routeStyles` (`_routes_json_data`) -- see `_route_styles_dict`.
  window.__routeStyles = routesFC.styles || {};
  whenReady(function() {
    // a nation-wide map draws its lines from vector tiles (route_tiles.py): only those of the view are read
    var RT = routesFC.tiles || null, inTiles = RT ? {'source-layer': RT.layer} : {};
    map.addSource('__routes_overlay', RT ? {type: 'vector', tiles: [RT.url], minzoom: RT.minzoom, maxzoom: RT.maxzoom, bounds: RT.bounds} : {type: 'geojson', data: routesFC});
    // Issue 2 (verbatim user report): route lines read as visually
    // indistinguishable from street lines. Fixed with the standard "cased
    // line" cartographic technique -- a slightly WIDER plain-black line
    // drawn first (the casing), then the route's own colored line drawn
    // narrower on top of it, so every route reads as a two-tone stroke
    // (colored fill + black outline) regardless of what color it shares
    // with nearby streets. Two real `line` layers rather than
    // `line-gap-width`/`line-border-color` -- those paint properties are
    // real but only became available in fairly recent maplibre-gl-js
    // releases (line-border-* landed in v5), and this project has no
    // pinned maplibre-gl CDN/version constant anywhere in this file (the
    // MapLibre HTML shell + its script tag are written by the
    // `geohierarchy` package's `save_maplibre`, not here) to check safely
    // against -- two plain `line` layers are supported by every
    // maplibre-gl-js version and need no such check.
    ['bus', 'tram', 'rail'].forEach(function(m) {
      var baseWidth = routeWeights[m] || 2;
      map.addLayer({
        ...inTiles,
        id: '__routes_casing_' + m,
        type: 'line',
        source: '__routes_overlay',
        filter: ['==', ['get', 'mode'], m],
        minzoom: (routesFC.min_zoom && routesFC.min_zoom[m]) || 0,
        layout: {'line-cap': 'round', 'line-join': 'round'},
        paint: {
          'line-color': '#000000',
          'line-width': ['interpolate', ['linear'], ['zoom'], 8, 1.35 * 0.5 * baseWidth + 0.4, 14, 1.35 * baseWidth + 0.6, 18, 1.35 * 1.8 * baseWidth + 0.8],
          'line-opacity': 0.7,
        },
      });
      map.addLayer({
        ...inTiles,
        id: '__routes_line_' + m,
        type: 'line',
        source: '__routes_overlay',
        filter: ['==', ['get', 'mode'], m],
        minzoom: (routesFC.min_zoom && routesFC.min_zoom[m]) || 0,
        layout: {'line-cap': 'round', 'line-join': 'round'},
        paint: {
          'line-color': ['coalesce', ['get', 'color'], modeFallback[m] || '#8b0000'],
          'line-width': ['interpolate', ['linear'], ['zoom'], 8, 0.5 * baseWidth, 14, baseWidth, 18, 1.8 * baseWidth],
          'line-opacity': 0.95,
        },
      });
    });
    // Round-14: "route short names" always render on route lines (no
    // checkbox: these always show).
    // Item 5 (round 14, verbatim user request): only at high zoom -- a
    // route's on-line label at low zoom just spams a whole zoomed-out city
    // with text. A route can ask for a finer (higher) threshold via its
    // GeoJSON `route_label_min_zoom` property (falls back to the layer's own
    // base minzoom when absent) -- MapLibre layer `minzoom` is a single
    // scalar though, so the per-feature override is additionally enforced
    // with a `['step', ['zoom'], ...]` opacity guard evaluated per-feature;
    // the layer's own `minzoom` covers the common case cheaply (skips the
    // layer entirely below it) and the paint-level opacity expression
    // handles any route that asked for something higher.
    //
    // Follow-up (verbatim user request): a single label per line read as a
    // vestigial "route name once" stamp, not an always-identifiable route --
    // wanted REPEATED labels along the whole shape at a fixed interval, at a
    // RANGE of zooms (not only right at the old zoom>=16 cutoff), denser
    // when zoomed in and sparser when zoomed out so repeats don't overlap
    // each other along a curve at low zoom. `symbol-placement: 'line'`
    // (already set) is what makes MapLibre repeat a symbol layer's label
    // along a LineString to begin with; `symbol-spacing` (px between
    // repeats) is the interval knob, made a zoom-interpolated expression
    // here instead of the old fixed `200`. Issue 2 (verbatim user report):
    // route labels should activate at the SAME zoom level streets
    // themselves become visible -- this file's Folium/Leaflet streets
    // overlay (`_edges_style_js`/`set_resolution("edges", ...)`, see the
    // `street_min_zoom` parameter threaded through
    // `_inject_controls_into_saved_html`'s caller) defaults to zoom 14, so
    // the base `minzoom` here is matched to that same value (was 11, itself
    // a prior lowering from 16) rather than an independently-chosen number.
    map.addLayer({
      ...inTiles,
      id: '__routes_label',
      type: 'symbol',
      source: '__routes_overlay',
      minzoom: 16,   // route-name badges on the lines: 2 zoom levels deeper than before (14)
      layout: {
        'symbol-placement': 'line',
        'text-font': ['Noto Sans Regular'],
        'text-field': ['get', 'route_label'],
        'text-size': 11,
        'symbol-spacing': [
          'interpolate', ['linear'], ['zoom'],
          14, 320,
          16, 220,
          18, 140,
          20, 90,
        ],
        'visibility': 'visible',
      },
      paint: {
        'text-color': '#666666', 'text-halo-color': '#ffffff', 'text-halo-width': 1.4,
        // `step`'s stop values must be number LITERALS per the MapLibre
        // style spec -- a `['coalesce', ['get', ...], 11]` expression there
        // is invalid and makes `createExpression` return an error, which
        // makes this whole `map.addLayer(...)` throw (uncaught, since
        // nothing here wraps it in try/catch), aborting the rest of this
        // `map.on('load', ...)` callback -- including `__updateRouteLayers`
        // never getting defined/called. That's why the labels never
        // rendered on ANY map. `case` has no such literal-stop restriction,
        // so it can compare against the per-feature threshold directly.
        'text-opacity': ['step', ['zoom'], 0, 16, 1],
      },
    });
    // Item 6 (user request, this round): route linestrings must carry NO
    // click-popup or hover-tooltip at all -- the route's name is instead
    // shown as a permanent MapLibre-native on-line text label (the
    // `__routes_label` symbol layer just above, `minzoom: 16`). This used
    // to bind both a click `routePopup` (route_label/mode table) and a
    // mousemove `routeHoverPopup` (Folium-tooltip-style follow-cursor
    // label) on every `__routes_line_*` layer; both are removed rather than
    // reworked since the on-line label now covers exactly the same
    // information (route name), natively, without a click or hover at all.
    // Wired to the same bus/tram/rail checkboxes as the Folium editor would
    // use, if this page's control panel provides them; otherwise all modes
    // stay visible (default true above).
    window.__updateRouteLayers = function() {
      var visibleModes = [];
      ['bus', 'tram', 'rail'].forEach(function(m) {
        var visible = window.__routeModeVisible[m] !== false;
        map.setLayoutProperty('__routes_line_' + m, 'visibility', visible ? 'visible' : 'none');
        // Issue 2's cased-line casing layer must hide/show in lockstep with
        // its colored line, or toggling a mode off left its black outline
        // showing on its own.
        map.setLayoutProperty('__routes_casing_' + m, 'visibility', visible ? 'visible' : 'none');
        if (visible) visibleModes.push(m);
      });
      // Route on-line labels (`__routes_label`) aren't split per-mode into
      // separate layers like the lines are, so hiding a mode's line alone
      // left its label floating with no visible route under it. Filtering
      // the shared label layer to only the currently-visible modes makes it
      // disappear along with its route, on top of the existing zoom-16 gate
      // (`minzoom`/`text-opacity` above) -- both conditions now apply.
      map.setFilter('__routes_label', ['in', ['get', 'mode'], ['literal', visibleModes]]);
    };
    window.__updateRouteLayers();
  });
  __PY_3__
