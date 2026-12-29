"""Pieces injected into the saved map html."""
from __future__ import annotations

from typing import Any

from typing import Sequence

import json
from typing import Dict, List, Optional, Tuple
import geopandas as gpd
from ..buildstamp import write_stamped

from .control_panel import (
    _control_panel_html,
    _control_panel_js,
    _legend_html,
)
from .editor import (
    _editor_block,
)
from .fields import (
    _DEFAULT_CIRCLE_FIELDS,
    _POPUP_ABS_TO_REL,
    _preferred_density_field,
)
from .js_helpers import (
    _color_interp_js,
    _field_value_js,
    _opacity_helper_js,
    _shape_popup_js,
    _vectorgrid_click_polyfill_js,
)
from .lazy_chunks import (
    _extract_base_layer_vars,
    _extract_layer_control_var,
    _extract_map_var,
)
from .route_layer import (
    _routes_layer_block,
)
from .stats_panel import (
    _stats_panel_block,
)
from .stop_layer import (
    _stops_layer_block,
)
from .styles import (
    _CIRCLE_MAX_RADIUS_BY_RES,
)
from .templates import _template




def _inject_maplibre_topbar_into_saved_html(path: str, enable_place_comparison: bool = False, address_bbox: Optional[Sequence[float]] = None, address_country: str = "") -> str:
    """Splice a top-center place/scenario/results bar into a MapLibre `map.html` (item C, round 13).

    User feedback (verbatim): "top center I want selector for place (if
    multiple places), scenario, and the results (level of service, costs if
    edits, impact etc)." Built as one cohesive pill/bar, reusing plumbing
    that already exists rather than re-deriving it:
      - place selector: only rendered `if enable_place_comparison` (same
        flag `_stats_panel_js` already gates its own place-rank tab and
        "Compare with place" selects on) -- given the `.comparePlaceSelect`
        class so the stats panel's own `__populatePlaceSelects()` (see
        `_stats_panel_js`) fills it from `CS_PLACE_MANIFEST` for free, no
        separate roster/JS needed. Correctly absent for boston_city, which
        was built with `enable_place_comparison=False`.
      - scenario selector: drives `window.__editor.state.scenarios` /
        `window.__editor.loadScenario(name)` (`_maplibre_compute_access_js`,
        exposed on `window.__editor` above) -- the SAME model the
        left-panel "Route editor"'s own scenario-list panel drives, so
        switching either one keeps the other in sync (both just mutate
        `S.activeScenario` via the same `loadScenario`).
      - results summary: reads `window.__editor.lastCompute()` for the
        active scenario's `new_access`/`impact`/`cost_musd` (null until
        that scenario has actually been Computed at least once -- shown as
        "-"), and `window.__editor.baselineStats()` for the
        reserved/baseline network's plain level of service (no cost/impact --
        it has no edits to attribute them to).

    Polls every 800ms (`setInterval`) rather than hooking every mutation
    site (`loadScenario`/`saveAsScenario`/the compute button) individually --
    cheap given how small the DOM diff is, and robust to the several
    different places `S.activeScenario`/`lastCompute` can change from
    (this bar's own select, the left panel's scenario-list panel, "+ Create
    new route", "Save as scenario", "Compute").
    """
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    if "window.__editor" not in html and "'__editor'" not in html:
        # No stats_by_area / no editor wired in for this build -- nothing
        # for the bar to show (mirrors the other injectors' silent no-ops
        # when their prerequisite data is absent).
        pass
    place_select_html = (
        '<select id="topBarPlaceSelect" class="comparePlaceSelect" '
        'style="border:none;background:transparent;font:600 12px sans-serif;color:#1a1a1a;padding:2px 4px;">'
        "</select>"
        '<span style="width:1px;background:#ddd;align-self:stretch;margin:0 6px;"></span>'
        if enable_place_comparison else ""
    )
    bar_html = _template("inject_maplibre_topbar_into_saved_html_1.html", [place_select_html])
    marker = "<div id=\"map\"></div>"
    if marker not in html:
        raise ValueError(f"{path}: expected '{marker}' from save_multi_maplibre, not found")
    html = html.replace(marker, marker + bar_html, 1)

    js = _template("inject_maplibre_topbar_into_saved_html_2.js")
    marker2 = "</script>\n</body>"
    if marker2 not in html:
        raise ValueError(f"{path}: expected trailing '{marker2}' from save_multi_maplibre, not found")
    from ..scope_panel import address_js
    from ..cell_popup import H3_JS_CDN, cell_popup_script, CITY_PROVIDER_JS
    js = (js + "\n</script>\n<script src=\"" + H3_JS_CDN + "\"></script>\n<script>\n" + cell_popup_script(_POPUP_ABS_TO_REL) + "\n" + CITY_PROVIDER_JS +
          "\n" + address_js(15, "topBarAddressForm", "topBarAddressInput", "topBarAddressMsg", address_country, address_bbox) + "\n")
    html = html.replace(marker2, js + "\n" + marker2, 1)
    write_stamped(path, html)
    return path


def _inject_maplibre_legend_into_saved_html(path: str, score_domain: Tuple[float, float], show_development: bool,
                                            legend_by_res: Optional[dict] = None) -> str:
    """Splice `_legend_html`'s access-score/stop-score/circle/opacity legend into a MapLibre `map.html`.

    Round-8-followup fix for a real reported gap: the MapLibre page had NO
    legend at all (Folium's `_legend_html` was only ever wired into the
    Folium/`_inject_controls_into_saved_html` branch). `_legend_html` is
    plain, renderer-agnostic HTML (a handful of absolutely-unpositioned
    divs, no Leaflet control dependency) -- Folium promotes it into an
    `L.control`; here it's simpler to just pin it top-right with inline
    absolute positioning, matching `#layer-switcher`'s own placement
    pattern in `save_multi_maplibre`. Circle-size/opacity/development
    sub-legends start `display:none` (same as Folium's default) and are now
    toggled/populated live by `fancymaps.map.maplibre`'s own
    `style_controls_js`/`switcher_js` (`__updateCircleLegend`/
    `__updateOpacityLegend`/the `__overlay_group` "development" case) --
    MapLibre gained real "Circle size by"/"Opacity by" controls in an
    earlier round, and this legend wiring was the one piece of that port
    left undone until now.
    """
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    legend_div = _legend_html(score_domain, show_development)
    if legend_by_res:   # per-resolution circle-legend values + the per-resolution maximum radius (same scale as the circles themselves)
        legend_div += (f"<script>window.__legendByRes = {json.dumps(legend_by_res)}; "
                       f"window.__circleMaxByRes = {json.dumps({str(k): v for k, v in _CIRCLE_MAX_RADIUS_BY_RES.items()})};</script>")
    placeholder = "<!--LEGEND_PLACEHOLDER-->"
    if placeholder in html:
        # Round-13: merged into the single #layer-switcher box (`save_multi_maplibre`
        # now reserves a `#legend-slot` there) instead of a second floating panel --
        # the legend is always visible, the "Layers" button below it expands/collapses
        # the rest of the layer controls.
        html = html.replace(placeholder, legend_div, 1)
    else:
        # Fallback for HTML saved before round 13's marker existed.
        wrapped = (
            '<div id="mapLegendWrap" style="position:absolute; top:10px; right:180px; z-index:5;">\n'
            + legend_div
            + "\n</div>\n"
        )
        marker = "</body>"
        if marker not in html:
            raise ValueError(f"{path}: expected trailing '{marker}', not found")
        html = html.replace(marker, wrapped + marker, 1)
    # Bug fix (user report: "popup box ... not implemented" on MapLibre
    # hexagon/circle/census click): `save_multi_maplibre`'s per-shape
    # `popupFns` (see `_shape_popup_field_js`-generated `window.__shapePopupHtml
    # ? window.__shapePopupHtml(properties) : ''` fallback around build.py:2570)
    # calls `window.__shapePopupHtml`, but `_shape_popup_js()` -- the function
    # that actually DEFINES `__shapePopupHtml` on `window` -- was only ever
    # spliced into the legacy Folium/Leaflet branch via
    # `_inject_controls_into_saved_html` (build.py:9388). The MapLibre branch
    # never called it, so every hexagon/circle/census click hit the `: ''`
    # fallback and opened an empty popup bubble. Runs LAST here (this
    # injector already runs last in the MapLibre chain, see its call site's
    # comment) so it can use the same `</script>\n</body>` splice point every
    # earlier MapLibre injector also depends on, without disturbing them.
    popup_marker = "</script>\n</body>"
    if popup_marker in html:
        html = html.replace(
            popup_marker, f"{_shape_popup_js()}\n</script>\n</body>", 1
        )
    else:
        # Fallback: no `</script>\n</body>` splice point found (unexpected
        # page shape) -- inject a standalone `<script>` block right before
        # `</body>` instead of silently dropping the popup implementation.
        marker = "</body>"
        if marker not in html:
            raise ValueError(f"{path}: expected trailing '{marker}', not found")
        html = html.replace(
            marker, f"<script>\n{_shape_popup_js()}\n</script>\n" + marker, 1
        )
    write_stamped(path, html)
    return path


def _panel_blocks(census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], country: Optional[str], enable_place_comparison: bool, h3_by_resolution: Dict[int,
        gpd.GeoDataFrame], html: str, injected: str, is_us: bool, layer_control_var: Optional[str], map_var: Optional[str], region: str, routes_gdf:
        Optional[gpd.GeoDataFrame], score_domain: Tuple[float, float], share_source_map: Optional[Dict[str, Tuple[str, str]]], stats_by_area: Optional[Dict[str,
        gpd.GeoDataFrame]], stops_gdf: Optional[gpd.GeoDataFrame]) -> Tuple[str, Any]:
    """The statistics, stops, routes and editor blocks of the page."""
    if stats_by_area:
        injected += _stats_panel_block(
            stats_by_area, is_us, region, enable_place_comparison, share_source_map=share_source_map,
            h3_by_resolution=h3_by_resolution, census_by_level=census_by_level, country=country,
        )

    if stops_gdf is not None and not stops_gdf.empty:
        layer_control_var = _extract_layer_control_var(html)
        if layer_control_var:
            # Bridge the `let`-scoped folium variable onto `window` by bare
            # identifier reference (see `_extract_layer_control_var`'s
            # docstring). Deferred to the `load` event, NOT run as a bare
            # top-level script -- folium emits some of its own script
            # content (including this `let layer_control_XXXX = ...` line)
            # *after* the literal `</body>` tag this gets inserted before
            # (browsers still parse/run it, HTML parsing recovers past a
            # premature `</body>`, but that means DOCUMENT ORDER puts our
            # script first if run eagerly -- a real bug found 2026-08-12:
            # referencing the identifier before its `let` had executed threw
            # a ReferenceError, silently caught, leaving
            # `window.__layerControlRef` null forever). `window`'s `load`
            # event only fires after every synchronous script on the page --
            # including folium's trailing ones -- has already run, so the
            # `let` binding is guaranteed to exist by then.
            injected += (
                "<script>\nwindow.addEventListener('load', function() {\n"
                f"try {{ window.__layerControlRef = {layer_control_var}; }} "
                f"catch (e) {{ window.__layerControlRef = null; }}\n"
                "});\n</script>\n"
            )
        injected += _stops_layer_block(stops_gdf, score_domain, map_var, layer_control_var)

    if routes_gdf is not None and not routes_gdf.empty:
        injected += _routes_layer_block(routes_gdf, map_var)

    # Scenario/route editor ("edit mode"). Last, so its `load` handler runs
    # after the control panel's and the routes/stops blocks' -- it reads
    # `#streetsCheckbox`, `window.__shapeOpacity`, `window.__routesData` and
    # `window.__stopsData`, all published by those.
    injected += _editor_block(map_var)
    return injected, layer_control_var


def _inject_controls_into_saved_html(
    path: str,
    circle_fields: List[str],
    opacity_fields: List[str],
    show_development: bool,
    score_domain: Tuple[float, float],
    radius_field_domains: Dict[str, tuple],
    opacity_field_domains: Dict[str, tuple],
    stats_by_area: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    is_us: bool = False,
    stops_gdf: Optional[gpd.GeoDataFrame] = None,
    routes_gdf: Optional[gpd.GeoDataFrame] = None,
    region: str = "global",
    default_shape: str = "hexagons",
    enable_place_comparison: bool = True,
    share_source_map: Optional[Dict[str, Tuple[str, str]]] = None,
    radius_field_domains_by_res: Optional[Dict[int, Dict[str, tuple]]] = None,
    circle_zoom_bands: Optional[Dict[int, tuple]] = None,
    h3_by_resolution: Optional[Dict[int, gpd.GeoDataFrame]] = None,
    census_by_level: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    country: Optional[str] = None,
) -> None:
    """Post-process an already-`.save()`d map HTML file to add controls + legend + stats panel.

    `mapControls` and `mapLegend` are added as real Leaflet controls
    (`L.control({{position: 'topright'}})`) rather than absolutely
    positioned page-level `<div>`s -- Leaflet stacks every control sharing
    a corner vertically on its own, so this is what makes them land below
    the native layer control (which is also `topright`) without any manual
    pixel math.
    """
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()

    map_var = _extract_map_var(html)
    # "Circle size by" defaults to pop_density when it's an available field
    # (the single most broadly-useful default for this dropdown), falling
    # back to the first available field otherwise.
    default_circle_field = next((f for f in _DEFAULT_CIRCLE_FIELDS if f in circle_fields), None) or _preferred_density_field(circle_fields) or (circle_fields[0] if circle_fields else None)   # a COUNT by default (relative columns joined the list on 2026-11-10)

    base_layer_vars = _extract_base_layer_vars(html)
    # Hoisted here (previously only extracted inside the `stops_gdf` branch
    # below) so the legend/layer-control click-cycle toggle -- which needs
    # to show/hide the native Leaflet layer control regardless of whether
    # this map has a stops layer -- always has it available.
    layer_control_var = _extract_layer_control_var(html)

    controls_and_legend_js = ""
    if map_var:
        controls_and_legend_js = _template("inject_controls_into_saved_html_1.js", [map_var])

    # Legend/layer-control click-cycle toggle icon (2026-09-29, explicit user
    # request). A single small icon button cycles through four states on
    # repeated clicks:
    #   0: icon only -- legend AND the native Leaflet layer control both hidden
    #   1: legend visible, layer control still hidden
    #   2: legend visible, layer control ALSO visible
    #   3: layer control hidden again, legend still visible
    #   (next click) -> back to 0: legend hidden too
    # i.e. open legend -> open layer control -> close layer control -> close
    # legend -> repeat. `mapLegend`'s own Leaflet control container and the
    # native layer control's container (`window.__layerControlRef.getContainer()`)
    # are toggled directly via `style.display`, rather than re-adding/removing
    # them from the map, so Leaflet's own corner-stacking layout is undisturbed
    # (removing/re-adding a control changes stacking order relative to
    # whatever else shares that corner).
    #
    # Default starting state is 1 (legend open, layer control closed) --
    # matching this project's prior "legend always visible" default as
    # closely as possible while still enabling the new toggle. A URL whose
    # path ends in `/nolegend` (trailing slash optional, case-insensitive --
    # e.g. `.../boston/nolegend`) instead starts at state 0 (icon only,
    # nothing open) -- the same served `index.html` file handles both URLs;
    # no separate server-side route or duplicate file is needed, only this
    # client-side path check, which sidesteps the still-open web-server
    # index-directive issue entirely.
    legend_toggle_js = ""
    if map_var:
        layer_control_js_ref = (
            f'window.__layerControlRef || (typeof {layer_control_var} !== "undefined" ? {layer_control_var} : null)'
            if layer_control_var else "window.__layerControlRef || null"
        )
        legend_toggle_js = _template("inject_controls_into_saved_html_2.js", [layer_control_js_ref, layer_control_js_ref])

    # `mapControls` + its `mapSettingsButton` toggle are their own
    # absolutely-positioned bottom-right elements (mirroring
    # `statsButton`/`statsPanel`'s bottom-left pattern) -- unlike
    # `mapLegend`, which stays a real Leaflet `L.control` docked top-right --
    # so only the legend needs the "hidden until promoted" wrapper trick.
    injected = (
        _control_panel_html(circle_fields, opacity_fields, default_circle_field)
        + f'<div style="display:none;">{_legend_html(score_domain, show_development)}</div>\n'
        + f"<script>\n{_vectorgrid_click_polyfill_js()}\n{_color_interp_js()}\n{_field_value_js()}\n"
        + f"{_opacity_helper_js()}\n{_shape_popup_js()}\n</script>\n"
        + "<script>\nwindow.addEventListener('load', function() {\n"
        + "document.getElementById('mapLegend').parentElement.style.display = '';\n"
        + controls_and_legend_js
        + legend_toggle_js
        + _control_panel_js(
            map_var, default_circle_field, radius_field_domains, opacity_field_domains, base_layer_vars,
            default_shape=default_shape,
            radius_field_domains_by_res=radius_field_domains_by_res,
            circle_zoom_bands=circle_zoom_bands,
        )
        + "\n});\n</script>\n"
    )

    injected, layer_control_var = _panel_blocks(census_by_level, country, enable_place_comparison, h3_by_resolution, html, injected, is_us, layer_control_var, map_var, region, routes_gdf, score_domain, share_source_map, stats_by_area, stops_gdf)

    if "</body>" in html:
        html = html.replace("</body>", injected + "</body>")
    else:
        html += injected

    write_stamped(path, html)
