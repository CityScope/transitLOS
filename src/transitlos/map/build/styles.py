"""Layer styles, circle sizes and zoom bands."""
from __future__ import annotations

from typing import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import geopandas as gpd

from typing import Any
import json
from typing import Dict, List, Optional, Tuple

from .js_helpers import (
    RDYLGN_HEX,
    _census_geoid_override_lookup_js,
    _h3_override_lookup_js,
)


_CIRCLE_MAX_RADIUS_BY_RES = {5: 22, 7: 20, 8: 19, 9: 16, 10: 14, 11: 12}   # +~20% (2026-11-07: more contrast between small and large circles)


def _circle_max_radius_for_res(res: Optional[int]) -> float:
    if res is None:
        return 18.0
    if res in _CIRCLE_MAX_RADIUS_BY_RES:
        return _CIRCLE_MAX_RADIUS_BY_RES[res]
    # Any other resolution: nearest defined tier's value.
    nearest = min(_CIRCLE_MAX_RADIUS_BY_RES, key=lambda r: abs(r - res))
    return _CIRCLE_MAX_RADIUS_BY_RES[nearest]

CIRCLE_RADIUS_MIN = 2.5


#: Circle radius = CIRCLE_RADIUS_MIN + (max - CIRCLE_RADIUS_MIN) * (value / domain_max) ** CIRCLE_SIZE_EXPONENT. The share starts at 0 (not at the
#: domain's lower percentile) and the exponent is above 0.5, so a low-population circle stays close to the minimum size at every zoom: when
#: two small circles merge into one coarser cell the merged circle must not jump to a visibly thicker size.
CIRCLE_SIZE_EXPONENT = 1.0   # was 0.7: radius linear in the share of the domain maximum, so low values stay small and high values stand out


def _circle_radius_expr(field: str, domain: tuple, max_radius: float = 18) -> List[Any]:
    """Circle radius of one H3 resolution (see `CIRCLE_SIZE_EXPONENT`); `coalesce` guards a feature without the field."""
    d1 = max(float(domain[1]), 1e-9)
    share = ["max", 0, ["min", 1, ["/", ["coalesce", ["get", field], 0], d1]]]
    return ["+", CIRCLE_RADIUS_MIN, ["*", max_radius - CIRCLE_RADIUS_MIN, ["^", share, CIRCLE_SIZE_EXPONENT]]]


def _circle_legend_by_res(h3_by_resolution: Dict[int, gpd.GeoDataFrame], circle_fields: Iterable[str], domains_by_res: Dict[int, Dict[str, tuple]]) -> dict:
    """`{res: {field: [mean_small, mean_mid, mean_large]}}`: mean value of the cells in each third of the circle-size range (per resolution)."""
    import numpy as _np

    out: dict = {}
    for res, gdf in h3_by_resolution.items():
        rmax = _circle_max_radius_for_res(res)
        per_field = {}
        for f in circle_fields:
            dom = (domains_by_res.get(res) or {}).get(f)
            if dom is None or f not in gdf.columns:
                continue
            v = _np.asarray(gdf[f], dtype=float)
            v = v[_np.isfinite(v) & (v > 0)]
            if not v.size:
                continue
            d1 = dom[1] if dom[1] > 0 else 1e-9
            share = _np.clip(v / d1, 0, 1)
            third = _np.minimum(2, ((share ** CIRCLE_SIZE_EXPONENT) * 3).astype(int))
            means = []
            for k in range(3):
                sel = v[third == k]
                means.append(float(sel.mean()) if sel.size else float(d1 * ((k + 0.5) / 3) ** (1 / CIRCLE_SIZE_EXPONENT)))
            per_field[f] = [round(m, 2) for m in means]
        out[str(res)] = per_field
    return out


def _score_maplibre_paint(
    kind: str,
    score_col: str,
    score_col_domain: Tuple[float, float],
    radius_field_domains: Optional[Dict[str, tuple]] = None,
    default_circle_field: Optional[str] = None,
    no_outline: bool = False,
    circle_max_radius: float = 18,
) -> Dict[str, Any]:
    """MapLibre `paint` dict approximating `_polygon_style_js`/`_circle_style_js`'s
    red-yellow-green score coloring, via `MapLayer.maplibre_paint` (see that
    field's docstring in geohierarchy).

    Static (not zoom/property-control-reactive like the Folium/JS version --
    no live `__h3AccessOverrides` recolor, no opacity-by-field dropdown) --
    an `["interpolate", ["linear"], ["get", score_col], ...]` fill/circle/
    line-color expression evaluated once against the same `RDYLGN_HEX` stops
    and `score_col_domain` every level already shares. Good enough for
    MapLibre's base-layer-parity goal (correct, data-driven coloring) without
    porting the editor's live-recolor machinery to MapLibre.

    `radius_field_domains`/`default_circle_field` (only meaningful when
    `kind == "circle"`): Folium's circle layer already sizes each point by a
    selectable numeric field (`_circle_style_js`, "Circle size by" dropdown,
    percentile-clipped domain, 3-18px range). MapLibre had no equivalent --
    every circle rendered at a flat `circle-radius: 5` regardless of the
    underlying data. When a domain is available for `default_circle_field`,
    this emits the matching `_circle_radius_expr` interpolate expression
    instead of the flat radius, so circle size again correlates with real
    column values (statically, at the field Folium would default the
    dropdown to -- no live field-switch UI on the MapLibre page yet).
    """
    score_min, score_max = score_col_domain
    span = max(score_max - score_min, 1e-9)
    n = len(RDYLGN_HEX)
    stops: List[Any] = []
    for i, hex_color in enumerate(RDYLGN_HEX):
        stops.append(score_min + span * i / (n - 1))
        stops.append(hex_color)
    # Item 8 (this round, verbatim user request): fixes a real reported
    # console error -- "Expected value to be of type number, but found null
    # instead." -- MapLibre `interpolate` throws (not just misrenders) the
    # instant it evaluates against a `null` property, and `["get", score_col]`
    # returns exactly `null` for any feature missing that column (e.g. an h3
    # cell/census polygon with no computed `level_of_service`, common at a study
    # area's edge or for a city where `score_col` is a field like
    # `reliability` that's frequently absent -- see the stops popup's own
    # `reliability`-is-often-null handling for the same underlying gap).
    # `coalesce` picks the domain's own minimum as a safe fallback so the
    # expression always evaluates to a real number.
    color_expr = ["interpolate", ["linear"], ["coalesce", ["get", score_col], score_min], *stops]
    if kind == "circle":
        radius: Any = 5
        if default_circle_field and radius_field_domains and default_circle_field in radius_field_domains:
            radius = _circle_radius_expr(
                default_circle_field, radius_field_domains[default_circle_field], max_radius=circle_max_radius
            )
        return {"circle-color": color_expr, "circle-radius": radius, "circle-opacity": 0.5625}
    if kind == "line":
        return {"line-color": color_expr, "line-opacity": 0.6, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.6, 13, 1.1, 16, 2, 19, 3.5]}
    # Item 6 (verbatim user request): H3 hexagon cells get NO border/outline
    # at all -- `rgba(0,0,0,0)` (fully transparent), not just a lighter
    # color, so no seam is visible between adjacent hexagons. `no_outline`
    # is only passed `True` for the hexagons level (see its `configure_level`
    # call site) -- census polygons keep their outline, which the user did
    # not ask to remove and which still helps distinguish adjacent
    # geographies at that level.
    outline = "rgba(0,0,0,0)" if no_outline else "#333333"
    return {"fill-color": color_expr, "fill-opacity": 0.5625, "fill-outline-color": outline}


def _polygon_style_js(
    score_col_domain: Tuple[float, float],
    opacity_field_domains: Dict[str, tuple],
    res: Optional[int] = None,
    census_id_expr: Optional[str] = None,
) -> str:
    """Style function body for a polygon level (h3 hexagons or census geometries).

    Reads the page-level `window.__opacityField` global (set by the control
    panel) so a single style function serves every resolution/level without
    rebuilding tiles when that control changes -- only `.redraw()` (see
    `_control_panel_js`) is needed. Opacity domains are percentile-clipped
    (see `_percentile_domain`) so the mapping keeps visible contrast
    regardless of the field's actual distribution.

    Also applies the scenario editor's live `window.__h3AccessOverrides`, if
    any -- see `_H3_OVERRIDE_LOOKUP_JS`'s docstring-comment above (item 5).

    `census_id_expr`, if given, is a JS property-access expression (e.g.
    `"properties['_census_blockgroup_GEOID']"`) selecting this level's own
    namespaced GEOID; when present it takes over from the h3-keyed override
    lookup entirely and uses `_census_geoid_override_lookup_js` instead (item
    6) -- the two lookups are mutually exclusive per level, matching how a
    census feature never carries an `h3_cell` property.
    """
    score_min, score_max = score_col_domain
    domains_json = json.dumps({k: list(v) for k, v in opacity_field_domains.items()})
    override_js = (
        _census_geoid_override_lookup_js(census_id_expr)
        if census_id_expr is not None
        else _h3_override_lookup_js(res)
    )
    return (
        "function(properties) {\n"
        + override_js
        + f"  var t = (__sc - {score_min}) / {max(score_max - score_min, 1e-9)};\n"
        "  var fill = rdylgn(t);\n"
        f"  var domains = {domains_json};\n"
        "  var opacity = opacityFromField(properties, domains, 0.75);\n"
        "  return {color: fill, weight: 0, opacity: 0, fill: true, fillColor: fill, fillOpacity: opacity};\n"
        "}"
    )


def _circle_style_js(
    score_col_domain: Tuple[float, float],
    radius_field_domains: Dict[str, tuple],
    opacity_field_domains: Dict[str, tuple],
    res: Optional[int] = None,
) -> str:
    """Style function body for a `"circles"` centroid-point level.

    Radius is driven by whichever field `window.__circleField` selects (any
    numeric column offered in the "Circle size by" dropdown); opacity by the
    same percentile-normalized, field-driven logic as `_polygon_style_js`
    (so the opacity dropdown affects circles too); color by the same RdYlGn
    level_of_service scale as every other layer.
    """
    score_min, score_max = score_col_domain
    radius_domains_json = json.dumps({k: list(v) for k, v in radius_field_domains.items()})
    opacity_domains_json = json.dumps({k: list(v) for k, v in opacity_field_domains.items()})
    default_field = next(iter(radius_field_domains), None)
    return (
        "function(properties) {\n"
        + _h3_override_lookup_js(res)
        + f"  var t = (__sc - {score_min}) / {max(score_max - score_min, 1e-9)};\n"
        "  var fill = rdylgn(t);\n"
        f"  var radiusDomains = {radius_domains_json};\n"
        f"  var field = window.__circleField || {json.dumps(default_field)};\n"
        "  var radius = 6;\n"
        # Same `fieldValue` indirection as the opacity mapping: reading the
        # raw property here is what made every circle render at the minimum
        # radius whenever the selected field was a density (unit drift
        # between the baked tiles and this build's domains).
        "  var value = fieldValue(properties, field);\n"
        "  if (field && radiusDomains[field] && value != null) {\n"
        "    var d = radiusDomains[field];\n"
        "    var norm = Math.max(0, Math.min(1, (value - d[0]) / Math.max(d[1] - d[0], 1e-9)));\n"
        f"    radius = {CIRCLE_RADIUS_MIN} + (16 - {CIRCLE_RADIUS_MIN}) * Math.sqrt(norm);\n"
        "  }\n"
        f"  var opacityDomains = {opacity_domains_json};\n"
        "  var opacity = opacityFromField(properties, opacityDomains, 0.8);\n"
        "  return {radius: radius, color: fill, weight: 0, opacity: 0, fill: true, fillColor: fill, fillOpacity: opacity};\n"
        "}"
    )


def _edges_style_js(score_col_domain: Tuple[float, float], street_min_zoom: int) -> str:
    """Style function body for the street-edges level (colored by level_of_service, no fill).

    Whether streets are shown at all is the native Leaflet overlay checkbox
    (streets are their own `MultiHierarchyMap` overlay layer) -- but that
    single-level layer's tiles must cover the *full* zoom range to satisfy
    `HierarchyMap`'s zoom-partition validation (see `_level_zoom_bands`), so
    "only show streets once zoomed in" is enforced here instead, by reading
    the live map's current zoom via `window.__leafletMapRef` (set in
    `_control_panel_js`). No opacity-by-field effect either -- opacity
    intentionally never affects streets, only hexagons/circles/census
    geometries.
    """
    score_min, score_max = score_col_domain
    return (
        "function(properties) {\n"
        f"  if (window.__leafletMapRef && window.__leafletMapRef.getZoom() < {street_min_zoom}) {{\n"
        "    return {opacity: 0, weight: 0, fill: false};\n"
        "  }\n"
        f"  var t = ((properties.level_of_service || 0) - {score_min}) / {max(score_max - score_min, 1e-9)};\n"
        "  var c = rdylgn(t);\n"
        "  return {color: c, weight: 1, opacity: 0.9, fill: false};\n"
        "}"
    )


def _development_style_js() -> str:
    """Style function body for the development-opportunity overlay: border-only, transparent otherwise.

    `equity_flag`'s `"more_transit"` category is now itself the population-
    weighted dense-and-under-served split (`stats.development_priority_flag`)
    -- there is no longer a separate `development_priority` boolean/layer to
    give precedence over it, just the two `equity_flag` categories.

    Border weight scales down as the map zooms in, reading the live zoom off
    `window.__leafletMapRef` (set in `_control_panel_js`) the same way
    `_edges_style_js` gates street visibility by zoom -- a fixed pixel weight
    that looks right zoomed out swamps the polygon once zoomed in far enough
    that a cell only spans a few dozen screen pixels.

    2026-08-15: the original `6 - (z-12)*0.6` curve (floor 1.5) was still
    visibly thick in real use at high zoom (z=16 -> 3.6px, z=18 -> 2.4px,
    never actually reaching the 1.5 floor at any on-screen zoom). Lowered
    both the base weight and the floor, and steepened the falloff, so the
    border is genuinely thin (<=1px) by z=16 instead of merely "less thick
    than before": z=12 -> 4px, z=14 -> 1.6px, z=16 -> floor 0.8px.
    """
    return (
        "function(properties) {\n"
        "  var z = (window.__leafletMapRef && window.__leafletMapRef.getZoom()) || 12;\n"
        "  var w = Math.max(0.8, Math.min(4, 4 - (z - 12) * 1.2));\n"
        "  if (properties.equity_flag === 'more_transit') {\n"
        "    return {color: '#e91e8c', weight: w, opacity: 1, fill: false};\n"
        "  }\n"
        "  if (properties.equity_flag === 'more_housing') {\n"
        "    return {color: '#1e6fd9', weight: w, opacity: 1, fill: false};\n"
        "  }\n"
        "  return {opacity: 0, weight: 0, fill: false};\n"
        "}"
    )
