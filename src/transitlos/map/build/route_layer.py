"""The routes layer of the map."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    from shapely.geometry.base import BaseGeometry

import json
import re
from typing import Dict, List, Optional
import geopandas as gpd
import numpy as np
import shapely
from ..routes import MODE_FALLBACK_COLOR

from .stop_layer import (
    _ROUTE_MODE_WEIGHT,
)



# Zoom at or above which each mode's transit lines become visible. Rail is
# the coarsest, city-shaping network so it appears first; bus is by far the
# densest and would turn the map into spaghetti at anything but close zoom.
ROUTE_MODE_MIN_ZOOM = {"rail": 10, "tram": 11, "bus": 12}   # 2026-11-13: one zoom level earlier (user request)


def _normalize_route_label(label: str) -> str:
    """Key routes are looked up by, tolerant of separator/case differences.

    A stop's `all_routes` string is built upstream (`transitlos.transit.stops`) from
    the same GTFS `route_short_name`/`route_long_name` fields this module
    reads for the line overlay -- but it can arrive with spaces replaced by
    underscores (`"Orange_Line"` vs `"Orange Line"`) depending on the feed
    handler's own normalization. Collapsing both to lowercase
    single-space form is what lets a popup badge find its route's real GTFS
    color instead of silently falling back to the mode default.
    """
    return re.sub(r"[_\s]+", " ", str(label)).strip().lower()


def _route_styles_dict(routes_gdf: gpd.GeoDataFrame) -> Dict[str, List[str]]:
    """Route-badge style lookup shared by both renderers: name (normalized) -> [color, text_color, mode].

    Extracted from `_routes_json_data` (round 15) so the MapLibre-native
    `_routes_geojson_data` can publish the exact same `window.__routeStyles`
    Folium's route-badge chips already use, instead of duplicating the
    color/normalization logic.
    """
    styles: Dict[str, List[str]] = {}
    for _, row in routes_gdf.iterrows():
        mode = str(row.get("mode") or "bus")
        color = str(row.get("color") or MODE_FALLBACK_COLOR.get(mode, "#8b0000"))
        text_color = str(row.get("text_color") or "#FFFFFF")
        for key in (row.get("route_label"), row.get("route_short_name"), row.get("route_long_name"), row.get("route_id")):
            if key is None or (isinstance(key, float) and np.isnan(key)) or str(key).strip() == "":
                continue
            styles.setdefault(_normalize_route_label(key), [color, text_color, mode])
    return styles


def _routes_json_data(routes_gdf: gpd.GeoDataFrame) -> str:
    """Column-oriented JSON for the transit-lines overlay + the route-badge style lookup.

    Geometry is emitted as `[[lat, lon], ...]` arrays (Leaflet's own
    `L.polyline` order, not GeoJSON's lon/lat) rounded to 5 decimals (~1 m):
    these lines are a display overlay embedded inline in the HTML, so full
    float precision would multiply the page size for sub-meter detail no
    zoom level can show.
    """
    gdf = routes_gdf.to_crs(4326) if routes_gdf.crs is not None else routes_gdf

    def _parts(geom: Optional[BaseGeometry]) -> List[List[List[float]]]:
        if geom is None or geom.is_empty:
            return []
        geoms = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        out = []
        for line in geoms:
            coords = [[round(y, 5), round(x, 5)] for x, y in line.coords]
            if len(coords) >= 2:
                out.append(coords)
        return out

    routes = []
    styles: Dict[str, List[str]] = {}
    for _, row in gdf.iterrows():
        parts = _parts(row.geometry)
        mode = str(row.get("mode") or "bus")
        color = str(row.get("color") or MODE_FALLBACK_COLOR.get(mode, "#8b0000"))
        text_color = str(row.get("text_color") or "#FFFFFF")
        label = str(row.get("route_label") or row.get("route_id") or "")
        if parts:
            routes.append({"l": label, "m": mode, "c": color, "t": text_color, "g": parts})
        # The badge-style lookup is keyed by every name a stop's `all_routes`
        # string could plausibly use for this route (short name, long name,
        # raw id), so badge coloring doesn't depend on which one the stops
        # pipeline happened to pick.
        for key in (row.get("route_label"), row.get("route_short_name"), row.get("route_long_name"), row.get("route_id")):
            if key is None or (isinstance(key, float) and np.isnan(key)) or str(key).strip() == "":
                continue
            styles.setdefault(_normalize_route_label(key), [color, text_color, mode])
    return json.dumps({"routes": routes, "styles": styles, "min_zoom": ROUTE_MODE_MIN_ZOOM})


def _routes_layer_block(routes_gdf: gpd.GeoDataFrame, map_var: Optional[str]) -> str:
    """Assemble the transit-lines overlay: one Leaflet `L.polyline` set per mode, zoom-gated.

    A client-side GeoJSON-style overlay rather than a vector-tile layer, on
    purpose: there is one feature per `route_id` (hundreds, not the hundreds
    of thousands of features the h3/census/street layers carry), and the
    per-mode zoom gating + checkbox toggling is trivial with three
    `L.layerGroup`s but would need a tile rebuild to change with the
    tile-based path.

    Visibility follows the same swap-layers-in-on-`zoomend` pattern the
    zoom-banded vector-tile levels use: each mode's group is added to /
    removed from the map whenever the zoom crosses its
    `ROUTE_MODE_MIN_ZOOM` threshold or its checkbox changes.
    """
    map_ref = f'window["{map_var}"]' if map_var else "null"
    data_json = _routes_json_data(routes_gdf)
    weights_json = json.dumps(_ROUTE_MODE_WEIGHT)
    js = f"""
window.__routesData = {data_json};
window.__routeStyles = window.__routesData.styles;
(function() {{
  var mapRef = {map_ref};
  if (!mapRef || !window.L) return;
  var minZoom = window.__routesData.min_zoom;
  var weights = {weights_json};

  // One pane PER MODE, below markers (markerPane is 600) but above the
  // vector-tile canvases in the default tilePane (200) -- so lines never
  // hide a stop marker and are never hidden by a hexagon/census fill.
  //
  // Separate panes (rather than one shared pane) are what enforce the
  // requested stacking: rail on top of tram on top of bus. Layer *add*
  // order cannot do this here, because groups are attached/detached
  // dynamically on `zoomend` (see `__updateRouteLayers`), so whichever mode
  // happened to cross its zoom threshold last would otherwise end up on
  // top. Pane z-index is order-independent and therefore stable.
  var paneZ = {{bus: 448, tram: 449, rail: 450}};
  var panes = {{}};
  Object.keys(paneZ).forEach(function(m) {{
    var name = 'routeLinesPane_' + m;
    if (!mapRef.getPane(name)) {{
      mapRef.createPane(name);
      mapRef.getPane(name).style.zIndex = paneZ[m];
    }}
    panes[m] = name;
  }});

  var groups = {{}};
  Object.keys(minZoom).forEach(function(m) {{ groups[m] = L.layerGroup(); }});
  window.__routeModeVisible = {{bus: true, tram: true, rail: true}};
  // Master on/off for the whole transit-lines overlay (all modes at once),
  // independent of the per-mode bus/tram/rail checkboxes -- wired to the
  // consolidated panel's "Show routes" checkbox in `_control_panel_js`.
  // Defaults to visible so unchecked-by-default behavior never changes for
  // pages that don't wire the checkbox at all.
  if (window.__routesMasterVisible === undefined) window.__routesMasterVisible = true;

  window.__routesData.routes.forEach(function(r) {{
    var group = groups[r.m] || groups.bus;
    var weight = weights[r.m] || 2;
    r.g.forEach(function(part) {{
      var line = L.polyline(part, {{
        color: r.c, weight: weight, opacity: 0.85, pane: panes[r.m] || panes.bus,
        // No fill and a modest click tolerance: these sit under the stop
        // markers and must not swallow clicks meant for them.
        interactive: true, bubblingMouseEvents: false,
      }});
      line.bindTooltip(r.l, {{sticky: true, direction: 'top'}});
      group.addLayer(line);
    }});
  }});
  window.__routeLayerGroups = groups;

  // Assigned onto `window` (not a closure-local function): the consolidated
  // settings panel's bus/tram/rail checkboxes live in a completely separate
  // injected `<script>`'s own `load` closure, which can only reach helpers
  // published on `window` (see `__fmtLegendNum`'s comment for the bug this
  // convention exists to prevent).
  window.__updateRouteLayers = function() {{
    var z = mapRef.getZoom();
    Object.keys(groups).forEach(function(m) {{
      var visible = window.__routesMasterVisible !== false && !!window.__routeModeVisible[m] && z >= minZoom[m];
      var attached = mapRef.hasLayer(groups[m]);
      if (visible && !attached) groups[m].addTo(mapRef);
      else if (!visible && attached) mapRef.removeLayer(groups[m]);
    }});
  }};
  mapRef.on('zoomend', window.__updateRouteLayers);
  window.__updateRouteLayers();
}})();
"""
    return "<script>\nwindow.addEventListener('load', function() {\n" + js + "\n});\n</script>\n"


def _routes_geojson_data(routes_gdf: gpd.GeoDataFrame) -> str:
    """GeoJSON FeatureCollection version of `_routes_json_data`, for MapLibre's GeoJSON source.

    Same rounding/fallback-color/mode conventions as `_routes_json_data`
    (which emits Leaflet's `[lat, lon]` polyline order instead) -- this
    emits standard GeoJSON `[lon, lat]` coordinate order.
    """
    gdf = routes_gdf.to_crs(4326) if routes_gdf.crs is not None else routes_gdf
    features = []
    min_zoom = dict(ROUTE_MODE_MIN_ZOOM)
    for _, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        mode = str(row.get("mode") or "bus")
        color = str(row.get("color") or MODE_FALLBACK_COLOR.get(mode, "#8b0000"))
        label = str(row.get("route_label") or row.get("route_id") or "")
        geometry = json.loads(shapely.to_geojson(geom))
        features.append({
            "type": "Feature",
            "geometry": geometry,
            "properties": {"route_label": label, "mode": mode, "color": color},
        })
    styles = _route_styles_dict(gdf)
    return json.dumps({
        "type": "FeatureCollection", "features": features, "min_zoom": min_zoom, "styles": styles,
    })
