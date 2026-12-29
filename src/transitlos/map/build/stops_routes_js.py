"""In-browser stops and routes (lazy chunks, injection into the saved html)."""
from __future__ import annotations

import json
from typing import Optional, Tuple
import geopandas as gpd
from ..routes import MODE_FALLBACK_COLOR
from .js_files import _js_file, _js_template

from .route_layer import (
    _routes_geojson_data,
)
from .stop_layer import (
    _ROUTE_MODE_WEIGHT,
    _stops_json_data,
)




_LAZY_ROUTES_JS = """
  // Nationwide maps: the lines are drawn from vector tiles; the whole shape of a line (one GeoJSON file per region) is read when a card asks for it.
  (function() {
    var LR = __LAZY_ROUTES_CFG__, loaded = {}, order = [], had = '';
    routesFC.features.length = 0;   // drop the one-route stub the template was built from
    function rebuild() { routesFC.features = [].concat.apply([], order.map(function(n) { return loaded[n].features; })); }
    window.__routeLines = function() {
      var b = map.getBounds(), want = LR.chunks.filter(function(c) { return !(c.bbox[0] > b.getEast() || c.bbox[2] < b.getWest() || c.bbox[1] > b.getNorth() || c.bbox[3] < b.getSouth()); }).map(function(c) { return c.name; });
      return Promise.all(want.map(function(n) {
        loaded[n] = loaded[n] || fetch(LR.dir + '/' + n + '.json').then(function(r) { return r.json(); }).then(function(j) { loaded[n] = j; order.push(n); }).catch(function(e) { delete loaded[n]; console.warn('routes chunk failed', n, e); });
        return loaded[n];
      })).then(function() {
        while (order.length > LR.max_loaded) { var drop = order.find(function(n) { return want.indexOf(n) < 0; }); if (!drop) break; order.splice(order.indexOf(drop), 1); delete loaded[drop]; }
        if (had !== order.join()) { had = order.join(); rebuild(); }
      });
    };
    map.once('idle', function() { fetch('route_styles.json').then(function(r) { return r.json(); }).then(function(s) { window.__routeStyles = s; }).catch(function() {}); });
  })();
"""

_LAZY_STOPS_JS = """
  // Nationwide maps: the stops are NOT embedded (hundreds of thousands of points freeze the browser). They live in
  // one JSON file per chunk (state); the chunks intersecting the view are fetched once zoomed in, and the oldest
  // chunks outside the view are dropped beyond `max_loaded` so memory stays bounded.
  (function() {
    var LZ = __LAZY_CFG__;
    var loaded = {}, order = [], inflight = {};
    function rebuild() {
      stopsData.records.length = 0; stopsFC.features.length = 0;
      var byId = {};   // a stop in two loaded chunks (border stations): shown once, the scored copy
      order.forEach(function(name) {
        loaded[name].forEach(function(r) {
          if (r.stop_id != null) {
            var k = byId[r.stop_id];
            if (k !== undefined) { if (r.stop_score != null && stopsData.records[k].stop_score == null) { stopsData.records[k] = r; stopsFC.features[k].properties = r; } return; }
            byId[r.stop_id] = stopsData.records.length;
          }
          var i = stopsData.records.length; stopsData.records.push(r);
          stopsFC.features.push({type: 'Feature', id: i, geometry: {type: 'Point', coordinates: [r.lon, r.lat]}, properties: r});
        });
      });
      window.__refreshStopsData();
    }
    function inView(c, b) { return !(c.bbox[0] > b.getEast() || c.bbox[2] < b.getWest() || c.bbox[1] > b.getNorth() || c.bbox[3] < b.getSouth()); }
    function update() {
      if (map.getZoom() < LZ.min_zoom) return;
      var b = map.getBounds(), want = LZ.chunks.filter(function(c) { return inView(c, b); }).map(function(c) { return c.name; });
      var missing = want.filter(function(n) { return !loaded[n] && !inflight[n]; });
      if (!missing.length) return;
      Promise.all(missing.map(function(n) {
        inflight[n] = true;
        return fetch(LZ.dir + '/' + n + '.json').then(function(r) { return r.json(); }).then(function(j) {
          loaded[n] = j.records; order.push(n);
        }).catch(function(e) { console.warn('stops chunk failed', n, e); }).then(function() { delete inflight[n]; });
      })).then(function() {
        while (order.length > LZ.max_loaded) {
          var drop = order.find(function(n) { return want.indexOf(n) < 0; });
          if (!drop) break;
          order.splice(order.indexOf(drop), 1); delete loaded[drop];
        }
        rebuild();
      });
    }
    stopsData.records.length = 0; stopsFC.features.length = 0;  // drop the one-record stub the template was built from
    map.on('moveend', update);
    if (map.loaded()) update(); else map.once('load', update);
  })();
"""


def _maplibre_stops_routes_js(
    stops_gdf: Optional[gpd.GeoDataFrame],
    routes_gdf: Optional[gpd.GeoDataFrame],
    score_domain: Tuple[float, float],
    lazy_stops_cfg: Optional[dict] = None,
    lazy_routes_cfg: Optional[dict] = None,
) -> str:
    """MapLibre-native stops + routes + labels + popups overlay (item 5 of the round-4 port).

    Folium's version (`_stops_layer_block`/`_routes_layer_block`) is built on
    real Leaflet markers (`L.marker`/`L.divIcon`) inside a
    `Leaflet.markercluster` group plus `L.polyline`/`L.layerGroup` -- none of
    which exist on the MapLibre page. This is a from-scratch MapLibre-native
    equivalent using GeoJSON sources + MapLibre's own built-in clustering
    (`cluster: true` on a GeoJSON source, simpler here than Leaflet's plugin
    approach), covering the same four pieces of content the user flagged as
    missing:
      - stops (as a clustered circle layer, colored by `stop_score` on the
        same blue scale Folium uses, with a count layer for clusters)
      - routes (as one line layer per mode: bus/tram/rail, zoom-gated by
        `ROUTE_MODE_MIN_ZOOM`, matching Folium's per-mode weight/z-order)
      - labels (stop-name symbol layer, visible only at high zoom so a real
        city's thousands of stops don't spam the map)
      - popups (click handlers on both stops and routes showing the same
        core fields Folium's popup table does: name/mode/route/headway/
        speed/stop_score for stops, route label for routes)

    Deliberately simplified vs. Folium's version -- not a byte-for-byte
    port: no custom mode-emoji cluster icon that shows the cluster's BEST
    member (MapLibre cluster count layers show a plain number), no paged
    on-map "routes" annotation badges, no `all_routes`-driven per-route
    mode-visibility checkbox wiring. Those are cosmetic/interaction
    refinements on top of a now-present base layer, not missing content.
    """
    stops_json = _stops_json_data(stops_gdf, score_domain) if stops_gdf is not None and not stops_gdf.empty else None
    lazy_js = _LAZY_STOPS_JS.replace("__LAZY_CFG__", json.dumps(lazy_stops_cfg)) if lazy_stops_cfg else ""
    stops_min_zoom_js = (
        "__stopOverlayLayerIds.forEach(function(id) { if (map.getLayer(id)) map.setLayerZoomRange(id, Math.max(%d, id === '__stops_label' ? 16 : 0), 24); });"
        % int(lazy_stops_cfg.get("min_zoom", 8))
    ).replace("{", "{{").replace("}", "}}") if lazy_stops_cfg else ""
    routes_json = _routes_geojson_data(routes_gdf) if routes_gdf is not None and not routes_gdf.empty else None
    if routes_json is not None and lazy_routes_cfg and lazy_routes_cfg.get("tiles"):
        routes_json = routes_json.replace("{", '{"tiles": %s, ' % json.dumps(lazy_routes_cfg["tiles"]), 1)
    lazy_routes_js = _LAZY_ROUTES_JS.replace("__LAZY_ROUTES_CFG__", json.dumps(lazy_routes_cfg)) if lazy_routes_cfg else ""
    weights_json = json.dumps(_ROUTE_MODE_WEIGHT)
    mode_fallback_json = json.dumps(MODE_FALLBACK_COLOR)

    parts = ["(function() {"]
    parts.append("  if (!map) return;")
    # Stops-only maps (no routes overlay) still read this in the stop mode filter / route badges.
    parts.append("  window.__routeModeVisible = window.__routeModeVisible || {bus: true, tram: true, rail: true};")
    parts.append("  function whenReady(fn) { if (map.isStyleLoaded()) fn(); else map.once('load', fn); }")

    if routes_json is not None:
        parts.append(_js_template("maplibre_stops_routes_part1.js", [routes_json, weights_json, mode_fallback_json, lazy_routes_js]))

    if stops_json is not None:
        parts.append(_js_template("maplibre_stops_routes_part2.js", [stops_json, lazy_js, stops_min_zoom_js, mode_fallback_json]))

    # Real reported gap (user testing feedback, round-8-followup): the
    # stops/routes/labels overlay above was fully implemented and rendering
    # but had NO on-page toggle -- Folium's `_control_panel_html` gives the
    # user "Stops"/"Show routes"+bus/tram/rail/"stop names"/"Route labels"
    # checkboxes (see that function), MapLibre had none, even though
    # `window.__routeModeVisible`/`window.__updateRouteLayers` already
    # existed as callable-but-unexposed JS. Wire real checkboxes (injected
    # as HTML by `_inject_maplibre_stops_routes_into_saved_html`) to the
    # already-working plumbing instead of adding a button that only calls
    # a console function.
    parts.append(_js_file("maplibre_stops_routes_part0.js"))

    parts.append("})();")
    return "\n".join(parts)
