
  whenReady(function() {
    function onChg(id, fn) { var el = document.getElementById(id); if (el) el.addEventListener('change', fn); }
    function setVis(layerId, visible) {
      if (map.getLayer(layerId)) map.setLayoutProperty(layerId, 'visibility', visible ? 'visible' : 'none');
    }
    onChg('ovStopsCheckbox', function(e) {
      ['__stops_mode_icon', '__stops_score_label', '__stops_cluster', '__stops_cluster_count', '__stops_cluster_score'].forEach(function(id) { setVis(id, e.target.checked); });
      if (!e.target.checked) window.__stopRouteBadgesOn = false;
      if (window.__updateStopRouteBadges) window.__updateStopRouteBadges();
    });
    onChg('ovStopNamesCheckbox', function(e) { setVis('__stops_label', e.target.checked); });
    // Round 15 (item 1): "route names checkbox should be on every stop" --
    // per-stop paginated route-badge chips, distinct from the "Show routes"
    // route-LINE toggle above and from the always-on `__routes_label`
    // on-line labels (round 14).
    onChg('ovStopRouteBadgesCheckbox', function(e) {
      window.__stopRouteBadgesOn = e.target.checked;
      if (window.__updateStopRouteBadges) window.__updateStopRouteBadges();
    });
    onChg('ovShowRoutesCheckbox', function(e) {
      window.__routesMasterVisible = e.target.checked;
      ['bus', 'tram', 'rail'].forEach(function(m) {
        var v = e.target.checked && window.__routeModeVisible[m] !== false;
        setVis('__routes_line_' + m, v);
        // Issue 2's cased-line casing layer must follow the colored line.
        setVis('__routes_casing_' + m, v);
      });
    });
    // 2026-09-28, explicit user request: "the bus tram rail checkboxes
    // should affect to routes and stops" -- these previously ONLY touched
    // the route-LINE layers (`__routes_line_*`/`__routes_casing_*`), never
    // the stops themselves, so unchecking e.g. "rail" hid rail route lines
    // but every rail stop marker stayed fully visible. `__applyStopModeFilter`
    // applies an `['in', mode, ...checkedModes]`-style filter to every
    // per-stop layer (icon, score label, high-zoom name label) so checking/
    // unchecking a mode now hides/shows that mode's stops too, matching the
    // route lines. Clusters (`__stops_cluster`/`__stops_cluster_count`) are
    // deliberately left unfiltered -- MapLibre computes cluster membership
    // at the SOURCE level before any layer filter runs, so a layer filter
    // can't cleanly un-cluster a hidden mode's stops out of a mixed-mode
    // cluster; this only affects the already-zoomed-in, non-clustered view.
    var __stopModeFilterBases = {}; // layerId -> its base filter, captured once
    function __applyStopModeFilter() {
      var modes = ['bus', 'tram', 'rail'].filter(function(m) { return window.__routeModeVisible[m] !== false; });
      var modeFilter = ['in', ['get', 'mode'], ['literal', modes]];
      ['__stops_mode_icon', '__stops_score_label', '__stops_label'].forEach(function(id) {
        if (!map.getLayer(id)) return;
        // Bug fix: `['in', ['get','mode']].concat(modes)` built the
        // deprecated legacy filter shape (`["in", key, v1, v2, ...]`),
        // which silently no-ops as a modern expression -- `setFilter`
        // "succeeded" but the layer's filter never actually changed
        // (confirmed live: `getFilter` still read the original filter
        // after calling this). Real MapLibre expression syntax needs
        // `["in", needle, ["literal", haystack]]`. Also, each of these
        // layers already carries its OWN base filter (e.g.
        // `__stops_mode_icon`'s `['!', ['has','point_count']]`, excluding
        // supercluster's synthetic cluster points) -- replacing it outright
        // would let cluster points leak through this layer. Combine both
        // with `all`, preserving whatever base filter was set at layer
        // creation (captured once into a plain object, not onto the
        // `getLayer()` result -- that's a fresh snapshot object every call,
        // not a stable place to stash state).
        if (!(id in __stopModeFilterBases)) __stopModeFilterBases[id] = map.getFilter(id) || null;
        var base = __stopModeFilterBases[id];
        map.setFilter(id, base ? ['all', base, modeFilter] : modeFilter);
      });
    }
    window.__applyStopModeFilter = __applyStopModeFilter;
    // Called after `__buildStopsOverlay` tears down and re-adds the stop
    // layers (zoom-band cluster-radius switch, see that function) -- fresh
    // layers reset to their built-in defaults (visible, unfiltered by
    // mode), so whatever the user had toggled via these checkboxes needs
    // re-applying on top, same as it was applied the first time.
    window.__reapplyStopsOverlayUI = function() {
      var stopsBox = document.getElementById('ovStopsCheckbox');
      var stopsOn = !stopsBox || stopsBox.checked;
      ['__stops_mode_icon', '__stops_score_label', '__stops_cluster', '__stops_cluster_count', '__stops_cluster_score'].forEach(function(id) { setVis(id, stopsOn); });
      var namesBox = document.getElementById('ovStopNamesCheckbox');
      setVis('__stops_label', !!(namesBox && namesBox.checked));
      __applyStopModeFilter();
    };
    ['bus', 'tram', 'rail'].forEach(function(m) {
      onChg('ovRoute_' + m + '_Checkbox', function(e) {
        window.__routeModeVisible[m] = e.target.checked;
        var master = document.getElementById('ovShowRoutesCheckbox');
        var v = (!master || master.checked) && e.target.checked;
        setVis('__routes_line_' + m, v);
        setVis('__routes_casing_' + m, v);
        __applyStopModeFilter();
      });
    });
    if (window.__stopsOverlayLoaded) __applyStopModeFilter();
    else { var __wait = setInterval(function() { if (window.__stopsOverlayLoaded) { __applyStopModeFilter(); clearInterval(__wait); } }, 100); }
  });
