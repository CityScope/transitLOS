
window.__stopsData = __PY_0__;
(function() {
  var mapRef = __PY_1__;
  var controlRef = __PY_2__;
  if (!mapRef || !window.L || !window.L.markerClusterGroup) return;

  var blueScale = window.__stopsData.blue_scale;
  var sMin = window.__stopsData.score_domain[0], sMax = window.__stopsData.score_domain[1];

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

  // A plain colored-circle + Font Awesome vehicle icon instead of a
  // full-color vehicle emoji -- renders identically everywhere (no emoji
  // font dependency), and trivially recolorable with plain CSS `color`
  // (unlike emoji, which needed the old SVG mask-image workaround to tint
  // at all).
  //
  // ONLY Font Awesome *Free* classes may be used here: the page loads the
  // free CDN build (see the `<link>` in `_inject_controls_into_saved_html`),
  // in which a Pro-only class silently renders NOTHING (its `::before`
  // `content` computes to `none`, leaving an empty circle). `fa-train-simple`
  // / `fa-tram-simple` were exactly that bug. Verified-free replacements:
  //   rail -> `fa-train`      (locomotive front; reads as heavy rail)
  //   tram -> `fa-train-tram` (streetcar with overhead pole; visually
  //                            distinct from `fa-train` at badge size)
  //   bus  -> `fa-bus-simple` (free despite the `-simple` suffix)
  // Note `fa-tram` is an ALIAS of `fa-cable-car` in FA6 and draws a gondola,
  // not a streetcar -- do not use it for the tram mode.
  function svgFor(mode, px) {
    var cls = mode === 'rail' ? 'fa-train' : (mode === 'tram' ? 'fa-train-tram' : 'fa-bus-simple');
    return '<i class="fa-solid ' + cls + '" style="font-size:' + Math.round(px * 0.62) + 'px;color:#fff;"></i>';
  }

  function modeBadgeHtml(mode, tint, sizePx) {
    var iconPx = Math.round(sizePx * 0.66);
    return '<div style="width:' + sizePx + 'px;height:' + sizePx + 'px;border-radius:50%;' +
      'background:' + tint + ';' +
      'display:flex;align-items:center;justify-content:center;' +
      'box-shadow:0 0 0 1.5px rgba(255,255,255,0.9);line-height:1;">' + svgFor(mode, iconPx) + '</div>';
  }

  // Small inline badge for use next to text (e.g. in the popup's "mode" row),
  // sized/positioned to sit on the text baseline rather than as a standalone marker.
  function modeBadgeInline(mode, tint) {
    return '<span style="display:inline-flex;vertical-align:middle;margin-right:4px;">' +
      modeBadgeHtml(mode, tint, 15) + '</span>';
  }

  // The same "white circle behind the number" treatment already used for the
  // cluster count badge, applied to any numeric score label shown directly on
  // a marker (as opposed to inside the click popup) so it stays legible
  // against any basemap color.
  function scoreBadgeHtml(text, color) {
    // Text is always black (#000) regardless of the passed-in `color` -- the
    // white pill background is meant to guarantee legibility against any
    // basemap, and tinted (light-colored) text defeated that on light tints.
    return '<div style="font-size:11.5px;line-height:11px;font-weight:700;color:#000;' +
      'background:rgba(255,255,255,0.9);border-radius:7px;padding:0 4px;display:inline-block;' +
      'margin-top:1px;">' + text + '</div>';
  }

  // --- Route badges -------------------------------------------------------
  // A stop's `all_routes` is a comma-separated list of route names; each one
  // renders as a small pill filled with that route's real GTFS `route_color`
  // (text in its `route_text_color`), falling back to the mode's default
  // color / white text when the feed gives no color or the transit-lines
  // overlay wasn't built at all. Lookup is via `window.__routeStyles`
  // (published by `_routes_layer_block`), keyed by normalized name -- see
  // `_normalize_route_label` for why normalization is needed.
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
  function routeBadgeHtml(name, fallbackMode, fontPx) {
    var st = routeStyleFor(name, fallbackMode);
    var display = String(name).replace(/_/g, ' ');
    return '<span style="display:inline-block;background:' + st.color + ';color:' + st.text + ';' +
      'font:700 ' + (fontPx || 10) + 'px sans-serif;line-height:1.35;padding:1px 5px;border-radius:7px;' +
      'margin:1px 3px 1px 0;white-space:nowrap;box-shadow:0 0 0 1px rgba(0,0,0,0.18);">' + display + '</span>';
  }
  window.__routeBadgeHtml = routeBadgeHtml;
  window.__splitRoutes = splitRoutes;
  // Item 6/7: shared with the scenario editor (`_editor_js`) so a route's
  // station markers -- both the actively-edited route and every other
  // user-drawn route -- render the SAME mode-specific rail/tram/bus icon
  // real GTFS stops use, everywhere on the page, instead of a generic dot.
  window.__modeBadgeHtml = modeBadgeHtml;
  // Item 4: same publication, for the same reason -- the scenario editor's
  // user-drawn station markers should tint by stop_score exactly like real
  // GTFS stops do (`blueFor(t)` where `t` is normalized against this map's
  // own score_domain), not a flat/route color. `scoreBadgeHtml` too, so a
  // freshly-drawn station can show its own "score: X.XX" pill once Computed,
  // matching a real stop's marker in every visual respect.
  window.__blueFor = blueFor;
  window.__scoreBadgeHtml = scoreBadgeHtml;
  window.__stopScoreDomain = [sMin, sMax];

  // --- Mode visibility (the bus/tram/rail checkboxes) ---------------------
  // Those checkboxes gate the route LINES layer via `window.__routeModeVisible`
  // (published by `_routes_layer_block`); the same flag has to gate everything
  // stop-side too, or unchecking "bus" leaves every bus stop, its popup's bus
  // route badges and its on-map route annotations fully visible. Resolution is
  // PER ROUTE, not per stop: a stop's own `mode` is only that of its single
  // busiest route, so a mixed rail+bus stop must keep showing its rail badge
  // while dropping the bus one -- which means going through
  // `routeStyleFor(...).mode` (the real GTFS mode of each named route, from
  // the transit-lines data) for every entry in `all_routes`, falling back to
  // the stop's own mode for a route the lines layer doesn't know about.
  function modeVisible(mode) {
    var vis = window.__routeModeVisible;
    return !vis || vis[mode] !== false;
  }
  function visibleRouteNames(r) {
    return splitRoutes(r.route).filter(function(n) {
      return modeVisible(routeStyleFor(n, r.mode).mode);
    });
  }
  // A stop with no route list at all can only be judged by its own mode.
  function stopIsVisible(r) {
    var names = splitRoutes(r.route);
    if (!names.length) return modeVisible(r.mode);
    return visibleRouteNames(r).length > 0;
  }

  // Stop names arrive with spaces replaced by underscores from the GTFS
  // handler's own normalization ("Beacon_St_opp_Walnut_St"); restore them
  // for anything shown to a reader.
  function prettyName(s) { return s ? String(s).replace(/_/g, ' ') : s; }

  function fmt2(v) { return (v == null) ? null : v.toFixed(2); }
  // 2026-09-25, explicit user request: stop_score/level_of_service are a
  // 0-100 scale, shown with only one decimal (mode_score/frequency_score/
  // speed_score/reliability stay 0-1/two-decimal internal sub-scores,
  // unaffected -- only the composed stop_score itself changed scale).
  function fmt1(v) { return (v == null) ? null : v.toFixed(1); }
  // Sub-scores (mode_score/frequency_score/speed_score) are already on a
  // [0,1] scale, same as stop_score -- reuse the same blue scale to color the
  // "score: X.XX" text itself, so a glance at the color communicates quality
  // consistently with the rest of the map's visual language (marker tint,
  // stop-score legend), not just the number.
  function scoreSpan(s) {
    if (s == null) return '';
    return ' <span style="color:' + blueFor(s) + ';font-weight:600;">score: ' + fmt2(s) + '</span>';
  }

  // Cluster icons deliberately show the BEST-scoring member's mode symbol
  // and tint (via iconCreateFunction below), not a plain count circle --
  // at the user's explicit request, so zooming out still communicates "the
  // best thing reachable near here" rather than hiding it behind an
  // undifferentiated cluster blob.
  var cluster = L.markerClusterGroup({
    maxClusterRadius: 20, disableClusteringAtZoom: 17,
    iconCreateFunction: function(clusterObj) {
      var members = clusterObj.getAllChildMarkers();
      var best = null;
      members.forEach(function(m) {
        var meta = m.__stopMeta;
        if (!meta) return;
        if (!best || (meta.stop_score != null && (best.stop_score == null || meta.stop_score > best.stop_score))) {
          best = meta;
        }
      });
      var mode = best ? best.mode : 'bus';
      var tint = best ? best.tint : blueFor(0);
      var count = clusterObj.getChildCount();
      var html = '<div style="text-align:center;">' +
        modeBadgeHtml(mode, tint, 20) +
        scoreBadgeHtml(count, '#333') +
        '</div>';
      return L.divIcon({html: html, className: 'stop-cluster-icon', iconSize: [32, 36]});
    },
  });
  var stopMarkers = [];
  window.__stopsData.records.forEach(function(r) {
    var t = (r.stop_score != null) ? (r.stop_score - sMin) / Math.max(sMax - sMin, 1e-9) : 0;
    var tint = blueFor(t);
    var html = '<div style="text-align:center;">' +
      modeBadgeHtml(r.mode, tint, 19) +
      (r.stop_score != null ? scoreBadgeHtml(fmt1(r.stop_score), tint) : '') +
      '</div>';
    var icon = L.divIcon({html: html, className: 'stop-marker-icon', iconSize: [22, 29]});
    var marker = L.marker([r.lat, r.lon], {icon: icon});
    // Read by iconCreateFunction above to pick each cluster's best member.
    marker.__stopMeta = {mode: r.mode, stop_score: r.stop_score, tint: tint};

    // Table-style popup: label | value [score: X.XX], mirroring the
    // "place-chmnl (rail) / route ... / mode rail score: 1.00 / ..." layout
    // requested, with the small mode badge shown next to the mode value too.
    //
    // Built lazily (a function passed to `bindPopup`, which Leaflet calls on
    // open) rather than eagerly per stop: the route badges need
    // `window.__routeStyles` from the separately-injected transit-lines
    // script, and deferring to open time removes any dependence on which of
    // the two `load` listeners happens to run first -- besides not building
    // thousands of popup HTML strings the user will never open.
    function popupHtml() {
    var rows = '';
    var routeNames = visibleRouteNames(r);
    var routeCell = routeNames.length
      ? routeNames.map(function(n) { return routeBadgeHtml(n, r.mode, 10); }).join('')
      : '-';
    rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;vertical-align:top;">route</td>' +
      '<td style="padding:2px 0;">' + routeCell + '</td></tr>';
    rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;">mode</td><td style="padding:2px 0;">' +
      modeBadgeInline(r.mode, tint) + r.mode + scoreSpan(r.mrc_score) + '</td></tr>';
    if (r.headway_minutes != null) {
      rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;">headway</td><td style="padding:2px 0;">' + fmt2(r.headway_minutes) + ' min' + scoreSpan(r.frequency_score) + '</td></tr>';
    }
    if (r.avg_speed_kmh != null) {
      rows += '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;">speed</td><td style="padding:2px 0;">' + fmt2(r.avg_speed_kmh) + ' km/h' + scoreSpan(r.speed_score) + '</td></tr>';
    }
    rows += '<tr><td style="font-weight:700;padding:4px 8px 0 0;border-top:1px solid #eee;white-space:nowrap;">stop score</td>' +
      '<td style="padding:4px 0 0;border-top:1px solid #eee;font-weight:700;white-space:nowrap;color:' + (r.stop_score != null ? blueFor(t) : '#333') + ';">' +
      (r.stop_score != null ? fmt1(r.stop_score) : '-') + '</td></tr>';
    // `minWidth`/`maxWidth` bindPopup options (not just CSS on the inner
    // div) -- Leaflet's popup wrapper otherwise sizes to its own default
    // max-width (300px) first and can still wrap a row's content before the
    // inner div's `min-width` has any effect, which is what put "stop
    // score"'s label+value pair on two lines.
    return '<div style="font:12px sans-serif;">' +
      '<div style="font-weight:700;margin-bottom:4px;white-space:nowrap;">' + prettyName(r.stop_name || 'Stop') + ' (' + r.mode + ')</div>' +
      '<table style="border-collapse:collapse;width:100%;">' + rows + '</table></div>';
    }
    // A FUNCTION, not a prebuilt string: Leaflet re-invokes it on every
    // open, so the badge list automatically reflects whatever modes are
    // checked at the moment the user clicks -- no popup refresh wiring.
    marker.bindPopup(popupHtml, {minWidth: 210, maxWidth: 260});
    stopMarkers.push({marker: marker, record: r});
    cluster.addLayer(marker);
  });

  // Live per-mode stop visibility: a stop whose every serving route belongs
  // to an unchecked mode is removed from the cluster group outright (rather
  // than left on the map with an empty popup), and comes back the moment any
  // of its modes is re-checked.
  window.__updateStopVisibility = function() {
    stopMarkers.forEach(function(entry) {
      var want = stopIsVisible(entry.record);
      var has = cluster.hasLayer(entry.marker);
      if (want && !has) cluster.addLayer(entry.marker);
      else if (!want && has) cluster.removeLayer(entry.marker);
    });
    if (window.__updateStopAnnotations) window.__updateStopAnnotations();
  };

  cluster.addTo(mapRef);
  // Exposed so the consolidated control panel's "stops" checkbox (item H)
  // can add/remove this marker-cluster group directly, the same way it
  // drives the streets/development FeatureGroups -- this layer isn't a
  // folium-generated `feature_group_XXXX` var (it's built dynamically here
  // in JS), so it needs its own explicit global instead of going through
  // `_extract_base_layer_vars`.
  window.__stopsClusterLayer = cluster;
  if (controlRef && controlRef.addOverlay) controlRef.addOverlay(cluster, 'stops');

  // --- On-map stop annotations: "stop names" + "routes" checkboxes --------
  // Both off by default, both gated to zoom >= STOP_ANNOTATION_MIN_ZOOM, and
  // both rendered only for the stops currently *in view*: a real city has
  // thousands of stops, and materializing a DOM label for every one of them
  // would cost far more than it's worth for labels that are only legible at
  // close zoom anyway. Rebuilt on every `moveend`/`zoomend` from the same
  // `window.__stopsData.records` the markers come from.
  var ANNO_MIN_ZOOM = __PY_4__;
  var ROUTES_PER_PAGE = 4;
  var MAX_ANNOTATED = 400;
  window.__stopAnnoOpts = {names: false, routes: false};
  var namesLayer = L.layerGroup();
  var badgesLayer = L.layerGroup();
  // Per-stop paging position for the "routes" annotation, keyed by record
  // index, so a stop served by many routes shows a compact page of badges
  // plus small prev/next arrows instead of an unbounded wrapping blob.
  var routePage = {};

  function nameLabelHtml(r) {
    return '<div style="position:absolute;left:15px;top:-7px;white-space:nowrap;' +
      'font:600 12px sans-serif;color:#1a1a1a;background:rgba(255,255,255,0.85);' +
      'padding:0 3px;border-radius:3px;pointer-events:none;">' + prettyName(r.stop_name || '') + '</div>';
  }

  function badgesLabelHtml(r, idx) {
    // Same per-route mode filter the popup uses, so the on-map badges and
    // the popup can never disagree about which routes are showing.
    var names = visibleRouteNames(r);
    if (!names.length) return null;
    var pages = Math.ceil(names.length / ROUTES_PER_PAGE);
    var page = Math.min(routePage[idx] || 0, pages - 1);
    var slice = names.slice(page * ROUTES_PER_PAGE, (page + 1) * ROUTES_PER_PAGE);
    var inner = slice.map(function(n) { return routeBadgeHtml(n, r.mode, 9); }).join('');
    var pager = '';
    if (pages > 1) {
      pager = '<span style="display:inline-block;white-space:nowrap;font:600 11.5px sans-serif;color:#333;">' +
        '<span class="stop-route-pg" data-dir="-1" style="cursor:pointer;padding:0 3px;">&#9664;</span>' +
        (page + 1) + '/' + pages +
        '<span class="stop-route-pg" data-dir="1" style="cursor:pointer;padding:0 3px;">&#9654;</span></span>';
    }
    return '<div style="position:absolute;left:15px;top:6px;white-space:nowrap;' +
      'background:rgba(255,255,255,0.85);border-radius:4px;padding:1px 3px;">' + inner + pager + '</div>';
  }

  function attachPager(marker, r, idx) {
    var el = marker.getElement();
    if (!el) return;
    var buttons = el.querySelectorAll('.stop-route-pg');
    for (var i = 0; i < buttons.length; i++) {
      (function(btn) {
        L.DomEvent.on(btn, 'click', function(ev) {
          L.DomEvent.stop(ev);
          var names = visibleRouteNames(r);
          var pages = Math.ceil(names.length / ROUTES_PER_PAGE);
          var dir = parseInt(btn.getAttribute('data-dir'), 10);
          routePage[idx] = ((routePage[idx] || 0) + dir + pages) % pages;
          marker.setIcon(L.divIcon({
            html: badgesLabelHtml(r, idx), className: 'stop-routes-anno', iconSize: [0, 0],
          }));
          // `setIcon` replaces the marker's DOM element outright, taking the
          // listeners above with it -- so they have to be re-bound to the
          // freshly created element, or the pager works exactly once.
          attachPager(marker, r, idx);
        });
      })(buttons[i]);
    }
  }

  window.__updateStopAnnotations = function() {
    var opts = window.__stopAnnoOpts;
    var z = mapRef.getZoom();
    var showNames = !!opts.names && z >= ANNO_MIN_ZOOM;
    var showRoutes = !!opts.routes && z >= ANNO_MIN_ZOOM;
    namesLayer.clearLayers();
    badgesLayer.clearLayers();
    if (!showNames && mapRef.hasLayer(namesLayer)) mapRef.removeLayer(namesLayer);
    if (!showRoutes && mapRef.hasLayer(badgesLayer)) mapRef.removeLayer(badgesLayer);
    if (!showNames && !showRoutes) return;
    if (showNames && !mapRef.hasLayer(namesLayer)) namesLayer.addTo(mapRef);
    if (showRoutes && !mapRef.hasLayer(badgesLayer)) badgesLayer.addTo(mapRef);
    var bounds = mapRef.getBounds();
    var drawn = 0;
    window.__stopsData.records.forEach(function(r, idx) {
      if (drawn >= MAX_ANNOTATED) return;
      if (!bounds.contains([r.lat, r.lon])) return;
      drawn++;
      if (showNames && r.stop_name) {
        namesLayer.addLayer(L.marker([r.lat, r.lon], {
          icon: L.divIcon({html: nameLabelHtml(r), className: 'stop-name-anno', iconSize: [0, 0]}),
          interactive: false, keyboard: false,
        }));
      }
      if (showRoutes) {
        var html = badgesLabelHtml(r, idx);
        if (!html) return;
        var m = L.marker([r.lat, r.lon], {
          icon: L.divIcon({html: html, className: 'stop-routes-anno', iconSize: [0, 0]}),
          keyboard: false,
        });
        m.on('add', function() { attachPager(m, r, idx); });
        badgesLayer.addLayer(m);
      }
    });
  };
  mapRef.on('zoomend moveend', window.__updateStopAnnotations);
})();
