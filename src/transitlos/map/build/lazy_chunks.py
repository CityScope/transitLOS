"""Lazy stops and routes chunks and their injection into the saved html."""
from __future__ import annotations

from typing import Any

import json
import os
import re
from typing import Dict, Optional, Tuple
import geopandas as gpd
import numpy as np
import pandas as pd
from ..buildstamp import write_stamped

from .route_layer import (
    ROUTE_MODE_MIN_ZOOM,
    _routes_geojson_data,
)
from .stop_layer import (
    _stops_json_data,
)
from .stops_routes_js import (
    _maplibre_stops_routes_js,
)




def _extract_layer_control_var(html: str) -> Optional[str]:
    """Find the JS variable name folium assigned the `L.control.layers(...)` instance.

    Declared `let layer_control_XXXX = L.control.layers(...)` at the top
    level of a plain `<script>` tag -- **unlike `_extract_map_var`'s `var
    map_XXXXXXXX`, a top-level `let` does NOT become a `window` property**
    (real bug, found 2026-08-12 via headless-browser reproduction: every
    stop-layer-checkbox registration silently no-op'd because
    `window["layer_control_XXXX"]` was `undefined`, so the `if (controlRef
    && controlRef.addOverlay)` guard downstream always failed). A top-level
    `let`/`const` *is* still reachable by bare identifier from a later
    top-level `<script>` tag in the same document (classic scripts share one
    global lexical environment, `let`/`const` bindings included) -- just not
    via `window[...]` string lookup. `_inject_controls_into_saved_html`
    exploits this: a tiny script emitted right after folium's own,
    referencing the name *as a literal identifier* (not a string), copies it
    onto an explicit `window.__layerControlRef` that every later script can
    then reach by ordinary property lookup.
    """
    m = re.search(r"(?:let|var)\s+(layer_control_[0-9a-fA-F]+)\s*=\s*L\.control\.layers\(", html)
    return m.group(1) if m else None


def _extract_base_layer_vars(html: str) -> Dict[str, str]:
    """Map display name -> JS var name for each `base_layers` entry folium's `L.control.layers` was given.

    e.g. ``{"hexagons": "feature_group_7a75...", "circles": "feature_group_6515...", ...}``.
    Unlike `layer_control_XXXX` itself, these `feature_group_XXXX` vars are
    declared `var` at the top level (see the `L.featureGroup(...)` assignment
    folium emits), so they're reachable as `window["feature_group_XXXX"]`
    from any later script -- no bridging needed (contrast
    `_extract_layer_control_var`'s docstring, which is the `let`-scoped
    exception).
    """
    result: Dict[str, str] = {}
    for block_name in ("base_layers", "overlays"):
        m = re.search(block_name + r"\s*:\s*\{(.*?)\}", html, re.S)
        if not m:
            continue
        result.update(re.findall(r'"([^"]+)"\s*:\s*(feature_group_[0-9a-fA-F]+)', m.group(1)))
    return result


def _extract_map_var(html: str) -> Optional[str]:
    """Find the JS variable name folium assigned the Leaflet `L.map(...)` instance.

    It's declared `var map_XXXXXXXX = L.map(...)` at the top level of a
    plain (non-module) `<script>` tag, which makes it a `window` property --
    so once we know its name, `window["<name>"]` reaches the live map
    instance from our own injected `<script>` blocks (added after folium's,
    both deferred to `window`'s `load` event so ordering doesn't matter).
    """
    m = re.search(r"var\s+(map_[0-9a-fA-F]+)\s*=\s*L\.map\(", html)
    return m.group(1) if m else None


def _write_lazy_stops_chunks(path: str, chunks: Dict[str, gpd.GeoDataFrame], score_domain: Tuple[float, float], min_zoom: int = 9,
                             max_loaded: int = 10) -> Tuple[Any, dict]:
    """One `stops_chunks/<name>.json` per chunk (same record shape as the embedded stops); returns (stub_gdf, cfg)."""
    out = os.path.join(os.path.dirname(os.path.abspath(path)), "stops_chunks")
    os.makedirs(out, exist_ok=True)
    cfg_chunks, stub = [], None
    # a stop listed in several chunks (a station near a regional border, a long-distance stop seen by every region its trains cross) is
    # scored only in the chunk of the region that scored it: every copy gets the scored values, so no copy shows "no score"
    score_cols = ["scoring_mode", "headway_minutes", "avg_speed_kmh", "mrc_score", "speed_score", "frequency_score", "stop_score", "min_speed_cutoff_kmh"]
    best: Dict[str, Dict] = {}
    for gdf in chunks.values():
        if gdf is None or gdf.empty or "stop_id" not in gdf.columns or "stop_score" not in gdf.columns:
            continue
        sc = pd.to_numeric(gdf["stop_score"], errors="coerce")
        sub = gdf[sc.notna()]
        for sid, v, rec in zip(sub["stop_id"].astype(str), sc[sc.notna()], sub[[c for c in score_cols if c in gdf.columns]].to_dict("records")):
            if sid not in best or v > best[sid]["stop_score"]:
                best[sid] = rec
    if best:
        filled = {}
        for name, gdf in chunks.items():
            if gdf is None or gdf.empty or "stop_id" not in gdf.columns:
                filled[name] = gdf
                continue
            gdf = gdf.copy()
            have = pd.to_numeric(gdf["stop_score"], errors="coerce").notna() if "stop_score" in gdf.columns else pd.Series(False, index=gdf.index)
            ids = gdf["stop_id"].astype(str)
            miss = np.flatnonzero((~have & ids.isin(best)).to_numpy())
            for c in score_cols:
                if c not in gdf.columns:
                    gdf[c] = None
                gdf[c] = gdf[c].astype(object)
            for i in miss:
                for c, v in best[ids.iloc[i]].items():
                    gdf.iat[i, gdf.columns.get_loc(c)] = v
            filled[name] = gdf
        chunks = filled
    for name, gdf in chunks.items():
        if gdf is None or gdf.empty:
            continue
        with open(os.path.join(out, f"{name}.json"), "w", encoding="utf-8") as f:
            f.write(_stops_json_data(gdf, score_domain))
        w, so, e, n = (gdf.to_crs(4326) if gdf.crs is not None else gdf).total_bounds
        cfg_chunks.append({"name": name, "bbox": [float(w), float(so), float(e), float(n)], "n": int(len(gdf))})
        if stub is None:
            stub = gdf.head(1)
    return stub, {"dir": "stops_chunks", "min_zoom": min_zoom, "max_loaded": max_loaded, "chunks": cfg_chunks}


def _write_lazy_routes_chunks(path: str, chunks: Dict[str, gpd.GeoDataFrame], min_zoom: int = min(ROUTE_MODE_MIN_ZOOM.values()) - 1, max_loaded: int = 6) -> Tuple[Any, Optional[dict]]:
    """One `routes_chunks/<name>.json` (GeoJSON features + styles) per chunk; returns (stub_gdf, cfg) like the stops chunks."""
    out = os.path.join(os.path.dirname(os.path.abspath(path)), "routes_chunks")
    os.makedirs(out, exist_ok=True)
    cfg_chunks, stub = [], None
    for name, gdf in chunks.items():
        if gdf is None or gdf.empty:
            continue
        with open(os.path.join(out, f"{name}.json"), "w", encoding="utf-8") as f:
            f.write(_routes_geojson_data(gdf))
        w, so, e, n = (gdf.to_crs(4326) if gdf.crs is not None else gdf).total_bounds
        cfg_chunks.append({"name": name, "bbox": [float(w), float(so), float(e), float(n)], "n": int(len(gdf))})
        if stub is None:
            stub = gdf.head(1)
    if stub is None:
        return stub, None
    from .route_tiles import write_route_tiles

    tiles = write_route_tiles(os.path.dirname(out))
    with open(os.path.join(os.path.dirname(out), "route_styles.json"), "w", encoding="utf-8") as f:
        json.dump(tiles.pop("styles"), f, separators=(",", ":"))
    return stub, {"dir": "routes_chunks", "min_zoom": min_zoom, "max_loaded": max_loaded, "chunks": cfg_chunks, "tiles": tiles}


def _inject_maplibre_stops_routes_into_saved_html(path: str, stops_gdf: Optional[gpd.GeoDataFrame], routes_gdf: Optional[gpd.GeoDataFrame], score_domain: Tuple[float, float],
                                                  stops_chunks: Optional[Dict[str, gpd.GeoDataFrame]] = None,
                                                  routes_chunks: Optional[Dict[str, gpd.GeoDataFrame]] = None) -> str:
    """Splice `_maplibre_stops_routes_js`'s stops/routes/labels/popups overlay into a MapLibre `map.html`.

    Same "share the page's own `<script>` scope" pattern as
    `_inject_maplibre_editor_into_saved_html` -- appended just before the
    trailing `</script>\\n</body>` marker so `map` (a `const` declared in
    that same script tag) is already in scope.
    """
    lazy_cfg = None
    lazy_routes_cfg = None
    if stops_chunks:
        stops_gdf, lazy_cfg = _write_lazy_stops_chunks(path, stops_chunks, score_domain)
    if routes_chunks:
        routes_gdf, lazy_routes_cfg = _write_lazy_routes_chunks(path, routes_chunks)
    if (stops_gdf is None or stops_gdf.empty) and (routes_gdf is None or routes_gdf.empty):
        return path
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    # MapLibre never gets the Font Awesome CDN `<link>` that
    # `_inject_controls_into_saved_html` adds for the Folium branch (that
    # function is Folium-only, see its call site). The stop-icon rasterizer
    # below (`drawModeIcon`) needs the FA webfont loaded to render bus/tram/
    # rail glyphs onto its offscreen canvas, so add it here instead, in
    # `<head>`, so the browser starts fetching it as early as possible.
    fa_link = '<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">\n'
    if "font-awesome" not in html and "</head>" in html:
        html = html.replace("</head>", fa_link + "</head>", 1)
    has_stops = stops_gdf is not None and not stops_gdf.empty
    has_routes = routes_gdf is not None and not routes_gdf.empty
    # Real on-page checkboxes for the stops/routes overlay -- see the
    # docstring on the checkbox-wiring block appended in
    # `_maplibre_stops_routes_js` for why this exists (functionality was
    # already implemented but had no clickable UI). Placed in the same
    # top-left "Route editor" panel's visual neighborhood via its own small
    # box, inserted right before the route-toolbar div.
    rows = []
    if has_stops:
        rows.append('<label><input type="checkbox" id="ovStopsCheckbox" checked> Stops</label><br>')
    if has_routes:
        rows.append('<label><input type="checkbox" id="ovShowRoutesCheckbox" checked> Show routes</label><br>')
        rows.append(
            '<label><input type="checkbox" id="ovRoute_bus_Checkbox" checked> bus</label> '
            '<label><input type="checkbox" id="ovRoute_tram_Checkbox" checked> tram</label> '
            '<label><input type="checkbox" id="ovRoute_rail_Checkbox" checked> rail</label><br>'
        )
    if has_stops:
        rows.append('<label><input type="checkbox" id="ovStopNamesCheckbox"> stop names</label><br>')
        rows.append('<label><input type="checkbox" id="ovStopRouteBadgesCheckbox"> route badges (per stop)</label><br>')
    # Round-14: route short names on route lines now always render (no
    # checkbox) -- see `_maplibre_stops_routes_js`'s `__routes_label` layer.
    # Round-14: user feedback -- "overlays should be part of the
    # layercontrol" -- fold these checkboxes into the consolidated
    # `#layer-switcher-body` box (geohierarchy's `render.py`) instead of a
    # separate floating "Overlays" box, so there's one legend+layer-control
    # panel instead of two. Inserted right after the box's own "Layers"
    # heading, before the named/overlay group radios/checkboxes it already
    # has, with an <hr> separator.
    overlay_controls_html = (
        '<div id="overlay-controls">\n<strong>Stops &amp; routes</strong><br>\n'
        + "\n".join(rows) + "\n</div>\n<hr>\n"
    )
    div_marker = '<strong>Layers</strong><br>'
    if div_marker in html:
        html = html.replace(div_marker, div_marker + "\n" + overlay_controls_html, 1)
    else:
        # Fallback for older/other templates without the consolidated box.
        alt_marker = '<div id="route-toolbar"'
        if alt_marker in html:
            html = html.replace(alt_marker, overlay_controls_html + alt_marker, 1)
    js = _maplibre_stops_routes_js(stops_gdf, routes_gdf, score_domain, lazy_cfg, lazy_routes_cfg)
    marker = "</script>\n</body>"
    if marker not in html:
        raise ValueError(f"{path}: expected trailing '{marker}' from save_multi_maplibre, not found")
    html = html.replace(marker, js + "\n" + marker, 1)
    write_stamped(path, html)
    return path
