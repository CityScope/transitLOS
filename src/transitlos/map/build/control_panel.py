"""The control panel and legend."""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from .fields import (
    field_label,
)
from .js_files import (
    _js_template,
)
from .js_helpers import (
    BACKGROUND_MAPS,
    DEFAULT_BACKGROUND,
    RDYLGN_HEX,
)
from .stop_layer import (
    STOP_ANNOTATION_MIN_ZOOM,
    STOP_BLUE_HEX,
)
from .templates import _template




def _control_panel_html(circle_fields: List[str], opacity_fields: List[str], default_circle_field: Optional[str] = None) -> str:
    """Raw HTML for the ONE consolidated map-controls panel (background/shape/overlays/styling).

    Toggled open/closed by a small circular button, mirroring the
    `statsButton`/`statsPanel` pattern (see `_stats_panel_html`) -- this is
    the single home for every control that used to be split between the
    always-visible `mapControls` box and the native `L.control.layers`
    radio/checkbox widget (which is now hidden; see `_control_panel_js`).
    """
    circle_options = "".join(
        f'<option value="{f}"{" selected" if f == default_circle_field else ""}>{field_label(f)}</option>'
        for f in circle_fields
    )
    opacity_options = "".join(f'<option value="{f}">{field_label(f)}</option>' for f in opacity_fields)
    bg_options = "".join(
        f'<option value="{key}"{" selected" if key == DEFAULT_BACKGROUND else ""}>{spec["label"]}</option>'
        for key, spec in BACKGROUND_MAPS.items()
    )
    return _template("control_panel_html.css.html", [bg_options, circle_options, STOP_ANNOTATION_MIN_ZOOM, opacity_options])


def _legend_html(score_domain: Tuple[float, float], show_development: bool) -> str:
    """Raw HTML for the legend control (color scale, circle size, opacity contrast, development flags)."""
    score_min, score_max = score_domain
    gradient = f"linear-gradient(to right, {', '.join(RDYLGN_HEX)})"
    dev_legend = ""
    if show_development:
        dev_legend = """
<div id="devLegend" style="display:none;margin-top:5px;">
  <div style="font-weight:600;">Potential</div>
  <div><span style="display:inline-block;width:12px;height:12px;border:2px solid #e91e8c;margin-right:5px;"></span>More transit viable</div>
  <div><span style="display:inline-block;width:12px;height:12px;border:2px solid #1e6fd9;margin-right:5px;"></span>More housing viable</div>
</div>"""
    # A clean 6-label set every 20 (0-100) instead of every 10 (11 labels) --
    # fewer, less-crowded labels that still mark the full range unambiguously.
    # 2026-09-25, explicit user request: level_of_service/stop_score are a
    # 0-100 scale (not 0-1 -- see the 2026-09 rescale), so these legend
    # ticks must read 0/20/40/60/80/100, one decimal place, not 0.0-1.0.
    ends = lambda a, b: f'<span style="flex:1;text-align:left;">{a}</span><span style="flex:1;text-align:right;">{b}</span>'   # ticks only at the two ends of the scale
    score_ticks = ends("0", "100")
    stop_gradient = f"linear-gradient(to right, {', '.join(STOP_BLUE_HEX)})"
    stop_score_ticks = ends("0", "100")
    area_row = ""
    if 'official' in _ACTIVE_AREAS:   # four-area maps: the Area also selects the displayed score, the stats-panel area and the mask
        area_row = """  <div id="legendAreaRow" style="display:flex;align-items:center;gap:5px;margin-bottom:4px;">
    <span style="font-weight:600;">Level</span>
    <select id="legendAreaSelect" title="Level: also sets the level of the stats panel and the score at the top" style="flex:1;min-width:0;font:11px sans-serif;padding:1px 2px;">
      <option value="metro" selected>UN</option><option value="official">Official</option>
    </select>
  </div>
"""
    return f"""
<div id="mapLegend" style="background:white;padding:5px 9px;border-radius:6px;
  box-shadow:0 1px 4px rgba(0,0,0,0.3);font:11px sans-serif;width:min(172px,80vw);margin-top:4px;
  box-sizing:border-box;">
{area_row}
  <div style="font-weight:600;">Level of service</div>
  <div style="height:7px;border-radius:2px;background:{gradient};margin:3px 0 2px;"></div>
  <div style="display:flex;font-size:8.5px;">
    {score_ticks}
  </div>
  <div style="font-weight:600;margin-top:5px;">Stop score</div>
  <div style="height:7px;border-radius:2px;background:{stop_gradient};margin:3px 0 2px;"></div>
  <div style="display:flex;font-size:8.5px;">
    {stop_score_ticks}
  </div>
  <div id="circleLegend" style="display:none;margin-top:5px;">
    <div style="font-weight:600;">Circle size: <span id="circleLegendField"></span></div>
    <div style="display:flex;align-items:flex-end;gap:7px;margin-top:3px;padding-left:2px;">
      <div style="display:flex;flex-direction:column;align-items:center;min-width:30px;">
        <div id="circleLegendC1" style="width:6px;height:6px;border-radius:50%;background:#888;"></div>
        <span id="circleLegendMin" style="font-size:8.5px;margin-top:4px;"></span>
      </div>
      <div style="display:flex;flex-direction:column;align-items:center;min-width:30px;">
        <div id="circleLegendC2" style="width:18px;height:18px;border-radius:50%;background:#888;"></div>
        <span id="circleLegendMid" style="font-size:8.5px;margin-top:4px;"></span>
      </div>
      <div style="display:flex;flex-direction:column;align-items:center;min-width:30px;">
        <div id="circleLegendC3" style="width:30px;height:30px;border-radius:50%;background:#888;"></div>
        <span id="circleLegendMax" style="font-size:8.5px;margin-top:4px;"></span>
      </div>
    </div>
  </div>
  <div id="opacityLegend" style="display:none;margin-top:5px;">
    <div style="font-weight:600;">Opacity: <span id="opacityLegendField"></span></div>
    <div style="height:7px;border-radius:2px;margin:3px 0;
      background:linear-gradient(to right, rgba(80,80,80,0.12), rgba(80,80,80,0.92));"></div>
    <div style="display:flex;justify-content:space-between;margin-top:3px;">
      <span id="opacityLegendMin"></span><span id="opacityLegendMax"></span>
    </div>
  </div>
  {dev_legend}
</div>
"""


def _control_panel_js(
    map_var: Optional[str],
    default_circle_field: Optional[str],
    radius_field_domains: Dict[str, tuple],
    opacity_field_domains: Dict[str, tuple],
    base_layer_vars: Optional[Dict[str, str]] = None,
    default_shape: str = "hexagons",
    radius_field_domains_by_res: Optional[Dict[int, Dict[str, tuple]]] = None,
    circle_zoom_bands: Optional[Dict[int, tuple]] = None,
) -> str:
    """JS wiring the consolidated control panel + legend to the map.

    The shape choice (hexagons/circles/census/none) and the streets/
    development overlay checkboxes are driven directly via
    `map.addLayer()`/`removeLayer()` on the underlying `feature_group_XXXX`
    Leaflet `FeatureGroup`s folium created (looked up by `base_layer_vars`,
    see `_extract_base_layer_vars`) -- NOT by clicking the native
    `L.control.layers` radio/checkbox inputs, since that widget has no
    concept of a base-layer "None" (item F) and this panel replaces it
    entirely (it's hidden via CSS below, kept in the DOM only because its
    internal `layeradd`/`layerremove` listener is what still fires the
    `baselayerchange`/`overlayadd`/`overlayremove` events this file's other
    logic (`__reorderLayers`, the circle-field row toggle, the development
    legend toggle) depends on -- those fire for ANY layer registered with
    the control being added/removed, whether via its own UI or plain
    `map.addLayer()`, so hiding rather than removing it keeps everything
    downstream working unchanged.
    """
    map_ref = f'window["{map_var}"]' if map_var else "null"
    radius_domains_json = json.dumps({k: list(v) for k, v in radius_field_domains.items()})
    opacity_domains_json = json.dumps({k: list(v) for k, v in opacity_field_domains.items()})
    # Per-resolution radius domains + the zoom band each resolution is
    # actually shown at (2026-09-04, "circle size legend should update with
    # zoom") -- lets the legend text pick the domain matching whichever
    # resolution the map is currently displaying, instead of always reading
    # off the flat (finest-resolution) `radius_field_domains` above.
    radius_domains_by_res_json = json.dumps(
        {str(res): {k: list(v) for k, v in domains.items()} for res, domains in (radius_field_domains_by_res or {}).items()}
    )
    circle_zoom_bands_json = json.dumps(
        {str(res): list(band) for res, band in (circle_zoom_bands or {}).items()}
    )
    base_layer_vars = base_layer_vars or {}
    shape_layers_json = json.dumps(base_layer_vars)
    default_shape_json = json.dumps(default_shape if default_shape in base_layer_vars else "hexagons")
    return _js_template("control_panel_js.js", [json.dumps(default_circle_field), map_ref, radius_domains_json, opacity_domains_json, radius_domains_by_res_json, circle_zoom_bands_json, shape_layers_json, default_shape_json, json.dumps(base_layer_vars.get('streets')), json.dumps(base_layer_vars.get('development')), json.dumps(BACKGROUND_MAPS), json.dumps(DEFAULT_BACKGROUND)])


_AREA_LABELS_4 = {"metro": "UN metro area", "core": "UN urban core", "official": "Region", "municipality": "Municipality"}
_ACTIVE_AREAS: List[str] = ["metro", "core"]   # set by build_city_map from `stats_by_area`; four analysis areas for the city-science cities


def _dl_scope_html() -> str:
    """Scope selector of the download panel: only for the legacy metro / core maps. Four-area maps download one file set of the whole processing area (each row
    carries `area_un_metro`, `area_official_metro`, `area_municipality` and `area_un_core` flags), so the tile and data folders hold the area once."""
    if len(_ACTIVE_AREAS) > 2:
        return ""
    return ('<label style="display:block;font-weight:600;margin-bottom:4px;">Scope</label>\n'
            '  <select id="dlScopeSelect" style="width:100%;margin-bottom:10px;font:12px sans-serif;padding:3px;">\n'
            f'    {_area_options_html()}\n  </select>')


def _area_options_html(short: bool = False) -> str:
    """<option>s of every Area / Scope selector: UN areas are labelled with a leading "UN"; the first (UN metro area) is the default."""
    four = "official" in _ACTIVE_AREAS
    legacy = {"metro": ("Metro area", "Metro"), "core": ("City core", "Core")}
    order = [k for k in ("metro", "core", "official", "municipality") if k in _ACTIVE_AREAS]
    return "\n".join(f'<option value="{k}"{" selected" if i == 0 else ""}>{_AREA_LABELS_4[k] if four else legacy[k][1 if short else 0]}</option>' for i, k in enumerate(order))


def _main_controls_html(prefix: str) -> str:
    """The main `Area` + `Scenario` dropdowns at the top of the Distribution / Regression / Census tabs."""
    return f"""
    <div style="margin-bottom:6px;display:flex;gap:6px;">
      <div id="{prefix}AreaWrap" style="flex:1;">
        <label>Area</label>
        <select id="{prefix}AreaSelect" style="width:100%;">
          {_area_options_html()}
        </select>
      </div>
      <div id="{prefix}ScenarioWrap" style="flex:1;">
        <label>Scenario</label>
        <select id="{prefix}ScenarioSelect" style="width:100%;">
          <option value="" selected>Base</option>
          <option value="With edits">Custom</option>
        </select>
      </div>
    </div>"""
