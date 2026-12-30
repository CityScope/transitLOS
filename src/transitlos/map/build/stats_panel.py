"""The statistics panel."""
from __future__ import annotations

import json
from ..pop_range import POP_RANGE_JS as _POP_RANGE_JS
import os
from typing import Dict, List, Optional, Sequence, Tuple
import geopandas as gpd
import numpy as np
from ..buildstamp import write_stamped
from ..col_info import col_info_script as _col_info_script  # noqa: E402
from ..col_select import column_select_script as _column_select_script  # noqa: E402
from ..col_select import world_tier_script as _world_tier_script  # noqa: E402
from ..presentation import presentation_script as _presentation_script  # noqa: E402

from .control_panel import (
    _area_options_html,
    _main_controls_html,
)
from .fields import (
    EXTRA_RELATIVE_FIELDS,
    _RELATIVE_MARKERS,
    _WORLDPOP_DIFF_FIELDS,
    _disambiguated_field_labels,
    _drop_identical_fields,
    _global_twins,
    _stats_count_fields,
    _stats_field_candidates,
    display_field_name,
    field_label,
    relative_fields,
)
from .js_files import (
    _js_file,
    _js_template,
)
from .js_helpers import (
    _discretization_params_js,
    _freshness_script,
    _stats_panel_helper_js,
)
from .metadata import (
    _column_metadata_rows,
    _info_only_meta,
    _metadata_tab_html,
)
from .stats_payload import density_field, correlation_payload, equity_curve
from .sources import (
    _global_schema_definitions,
    strip_source_prefix,
)
from .templates import _template




def write_stats_data_json(out_html_abs: str, stats_by_area: Dict[str, gpd.GeoDataFrame]) -> str:
    """Write `results/stats_data.json` next to `results/*.parquet`: the same payload baked into `map.html`.

    `map.html` already inlines this exact payload via `_stats_json_data`
    (baked into `window.__statsData` so the in-page stats panel needs no
    network round-trip). This sibling file re-derives the identical
    column-oriented `{"metro": {...}, "core": {...}}` JSON and writes it to
    `<city_dir>/results/stats_data.json` so *other* pages -- the combined
    multi-city map, or another city's stats panel doing a cross-city
    comparison -- can `fetch()` just this small JSON instead of loading the
    whole (tile-heavy) `map.html`.

    Uses the same field selection as the inlined payload
    (`_stats_field_candidates`/`_stats_count_fields` over the finest area's
    columns) so the two stay in sync.

    Args:
        out_html_abs: Absolute path of the city's ``map.html``.
        stats_by_area: ``{area: GeoDataFrame}`` of the stats panel.

    Returns:
        Path of the written JSON.
    """
    finest = next(iter(stats_by_area.values()))
    fields = _stats_field_candidates(finest)
    count_fields = _stats_count_fields(fields)
    payload_json = _stats_json_data(stats_by_area, list(dict.fromkeys(fields + count_fields)))
    # `out_html_abs` is `<city_dir>/map.html`; the parquet outputs already
    # live in the sibling `<city_dir>/results/` directory.
    out_dir = os.path.dirname(out_html_abs)
    results_dir = os.path.join(out_dir, "results")
    os.makedirs(results_dir, exist_ok=True)
    out_path = os.path.join(results_dir, "stats_data.json")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(payload_json)
    return out_path


def _stats_json_data(stats_by_area: Dict[str, gpd.GeoDataFrame], fields: List[str]) -> str:
    """Column-oriented JSON: `{"metro": {"level_of_service": [...], "population": [...], ...}, "core": {...}}`.

    Column-oriented (not one object per row) keeps the embedded payload
    small and lets every stats-tab computation (weighted mean/median,
    binning, regression) run as flat array loops in JS with no per-row
    object overhead.
    """
    payload: Dict[str, Dict[str, list]] = {}
    for area, gdf in stats_by_area.items():
        extra = [c for c in (density_field(gdf), "population") if c is not None]   # the density tab needs them even when no dropdown lists them
        cols = list(dict.fromkeys(["level_of_service"] + [f for f in fields if f in gdf.columns] + [c for c in extra if c in gdf.columns]))
        area_data: Dict[str, list] = {}
        for col in cols:
            values = gdf[col].to_numpy(dtype=float)
            area_data[col] = [None if not np.isfinite(v) else round(float(v), 6) for v in values]
        # `h3_cell` is a join key, not a regression/ANOVA variable -- it never
        # appears in `regression_fields`/`count_fields` (dropdowns), but is
        # included whenever present so the client can overlay recomputed
        # per-cell level_of_service values (from the scenario editor's Compute)
        # onto the right rows. See `getStatsData` in `_stats_panel_js`.
        if "h3_cell" in gdf.columns:
            area_data["h3_cell"] = gdf["h3_cell"].astype(str).tolist()
        curve = equity_curve(gdf)
        if curve is not None:
            area_data["equity_curve"] = curve      # the curves the "more housing" / "more transit" flags are measured from
        cor = correlation_payload(gdf, fields)
        if cor is not None:
            area_data["correlation"] = cor             # census variables ranked by what they add to density
        payload[area] = area_data
    return json.dumps(payload)


def _compare_with_control_html(
    prefix: str,
    secondary_scenario_options: str,
    include_column: bool,
    overlay_options: str,
    has_multi_area: bool,
    enable_place_comparison: bool,
    place_options: str = "",
) -> str:
    """"Compare with" control of a stats tab: an enable checkbox (off by default) + a popover with its sub-selectors.

    Sub-selectors (all default, in JS, to the SAME values as the tab's main Area / Scenario selectors, the main
    "Distribute by" column and the place the map is showing; the user may change any of them):
      - Column (`{prefix}OverlaySelect`): Distribution only, any count column;
      - Scenario (`{prefix}SecondaryScenarioSelect`): Original / With edits;
      - Area (`{prefix}CompareAreaSelect`): Metro area / City core;
      - Place (`{prefix}ComparePlaceSelect`): only when the map has a place roster.
    The comparison is drawn only while `{prefix}CompareEnable` is checked.
    """
    rows = []
    if include_column:
        rows.append(f"""
        <div style="margin-bottom:6px;">
          <label>Column</label>
          <select id="{prefix}OverlaySelect" style="width:100%;">
            {overlay_options}
          </select>
        </div>""")
    rows.append(f"""
        <div style="margin-bottom:6px;">
          <label>Scenario</label>
          <select id="{prefix}SecondaryScenarioSelect" style="width:100%;">
            {secondary_scenario_options}
          </select>
        </div>""")
    rows.append(f"""
        <div style="margin-bottom:6px;">
          <label>Area</label>
          <select id="{prefix}CompareAreaSelect" style="width:100%;">
            {_area_options_html()}
          </select>
        </div>""")
    if enable_place_comparison and place_options:
        rows.append(f"""
        <div style="margin-bottom:6px;">
          <label>Place</label>
          <select id="{prefix}ComparePlaceSelect" class="comparePlaceSelect" style="width:100%;">
            <option value="" selected>This place</option>
            {place_options}
          </select>
        </div>""")
    return f"""
    <div class="compareWithWrap" style="position:relative;margin-bottom:6px;display:flex;align-items:center;gap:6px;">
      <input type="checkbox" id="{prefix}CompareEnable" autocomplete="off" title="Activate the comparison" style="margin:0;">
      <button type="button" class="compareWithBtn" data-target="{prefix}ComparePopover"
        style="flex:1;text-align:left;padding:5px 8px;border:1px solid #d5d9de;border-radius:5px;
        background:#f5f6f8;cursor:pointer;font:12px sans-serif;color:#333;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
        <span class="cmpWith">Compare with</span><span class="cmpSel" style="color:#556;font-weight:600;"></span><span style="float:right;color:#888;">&#9662;</span>
      </button>
      <div id="{prefix}ComparePopover" class="compareWithPopover" style="display:none;position:absolute;
        top:100%;left:0;right:0;z-index:1001;background:white;border:1px solid #d5d9de;border-radius:5px;
        box-shadow:0 2px 8px rgba(0,0,0,0.2);padding:8px;margin-top:2px;">
        {"".join(rows)}
      </div>
    </div>"""


def _stats_panel_html(
    regression_fields: List[str],
    count_fields: List[str],
    enable_place_comparison: bool = True,
    has_multi_area: bool = True,
    metadata_rows: Optional[List[Dict[str, str]]] = None,
    place_manifest: Optional[List[Dict[str, str]]] = None,
) -> str:
    """Raw HTML for the bottom-left stats button + panel skeleton (tabs filled in by JS).

    `place_manifest` (2026-09-02, re-added per explicit user request: "on
    global map compare with should allow to select city core/metro,
    scenario and place so that cities can be compared between them in
    regression anova distribution etc" -- a per-tab "Place" row in the
    "Compare with" popover existed before and was deliberately removed
    2026-08-19 in favor of the Place-rank tab alone; this reinstates it,
    the user's later request taking precedence) builds the `<option>` list
    for each tab's new place `<select>` -- same `[{"key": ..., "label":
    ...}]` shape `_stats_panel_js`'s own `place_manifest` param already
    takes for the Place-rank tab, so a caller (`code.combined_map`) passes
    the exact same value to both. `None`/empty means no place options to
    offer, so the row is omitted entirely (a per-city `map.html` doesn't
    currently pass one -- see that call site's own comment).
    """
    _reg_labels = _disambiguated_field_labels(regression_fields)
    _count_labels = _disambiguated_field_labels(count_fields)
    # 2026-09-25, explicit user request ("I am missing the dotted std lines
    # on the regression graph"): those lines only draw when the x-axis
    # field on screen IS the equity-flag's own density field (`__equityDensityField`
    # in `_stats_panel_js`'s `renderRegression()`, matching `pop_workplaces_density`
    # if present else `pop_density`, matching `code.stats.equity_flag_thresholds`
    # exactly) -- with no `selected` here, the browser just defaulted to
    # whichever field happened to be FIRST in `regression_fields`, which is
    # essentially never the density column, so the lines never showed unless
    # the user manually picked it. Default-select it instead.
    _equity_density_field = "pop_workplaces_density" if "pop_workplaces_density" in regression_fields else (
        "pop_density" if "pop_density" in regression_fields else None
    )
    reg_options = "".join(
        f'<option value="{f}"{" selected" if f == _equity_density_field else ""}>{_reg_labels[f]}</option>'
        for f in regression_fields
    )
    overlay_options = "".join(f'<option value="{f}">{_count_labels[f]}</option>' for f in count_fields)
    # Place-rank tab's own weight-column options: same field list as
    # `overlay_options`, but with `population` pre-selected (user's explicit
    # ask -- ranking should default to population-weighted, not the plain
    # unweighted median) and "Unweighted" only falling back to `selected`
    # when `population` isn't even offered. Kept separate from
    # `overlay_options` itself, which stays un-preselected -- it's also
    # reused by the Distribution tab's "Compare with" popover, where nothing
    # should be pre-selected by design (see that popover's own comment).
    _population_in_counts = "population" in count_fields
    # "None + field" variants for the item-2/item-3 optional second-column
    # dropdowns: distribution's main-bucket column (defaults to population,
    # so behavior is unchanged unless the user picks something else) and the
    # regression/ANOVA "compare with" dropdowns (default "none" == today's
    # fixed level_of_service behavior).
    # Item 3 (verbatim user request): "on distribution by default activate
    # population and workplaces and if not population and workplaces activate
    # population" -- prefer the combined population+workplaces count column
    # (`pop_workplaces_total`, only present for cities with a workplaces source joined),
    # falling back to plain `population` (always present) when it isn't.
    _dist_default_field = "pop_workplaces_total" if "pop_workplaces_total" in count_fields else "population"
    main_options = "".join(
        f'<option value="{f}"{" selected" if f == _dist_default_field else ""}>{field_label(f)}</option>'
        for f in count_fields
    )
    # Shared static markup for every "Compare with" popover's "Scenario"
    # select (distribution/regression/ANOVA each own one, item 3's fix -- no
    # more single shared dropdown sitting above every tab).
    # 2026-09-25 fix (verbatim user request: "compare with should have an
    # empty option if user doesn't want to compare with anything") -- the
    # 2026-09-23 change above had repurposed the toggle-off value `'none'`
    # to DISPLAY as "Original", conflating "no secondary series at all" with
    # "compare against the real Original-network scenario" (a meaningful,
    # distinct choice from either "nothing" or "With edits"). Three real
    # options now: `'none'` (no comparison, default-selected, matching the
    # older "nothing pre-selected by design" convention), `''` (Original --
    # `getStatsData`'s reserved/baseline scenario value, same as the
    # top-center bar's own convention), and `'With edits'`.
    # `__populateSecondaryScenarioSelect` mirrors this same base-option list
    # client-side once real scenarios exist, preserving whichever value was
    # already selected.
    secondary_scenario_options = (
        '<option value="" selected>Base</option>'
        '<option value="With edits">Custom</option>'
    )
    # Re-added "Compare with place" row's own `<option>`s -- see this
    # function's docstring. "None" first/selected, matching every other
    # "Compare with" sub-dimension's own "nothing selected by default" rule.
    place_options = "".join(
        f'<option value="{p["key"]}">{p["label"]}</option>' for p in (place_manifest or [])
    )
    # Item 1 fix (user feedback, 2026-08-19): city-rank cross-city comparison
    # only makes sense for maps built as part of the CS_transitLOS multi-city
    # roster -- standalone study maps (e.g. TransitLOSStudies/boston_city)
    # aren't in `CS_PLACE_MANIFEST` and previously still showed the tab as the
    # default/active one, firing a batch of always-404 cross-city fetches
    # on open. `enable_place_comparison=False` drops the tab (and its button)
    # entirely instead of rendering a tab that can never populate. The first
    # tab is the Ranking (added by `ranking_tab`); without it the default
    # active tab is Correlation.
    other_tab_btns = (
        f'<button class="statsTabBtn active" data-tab="correlation">Correlation</button>\n'
        '    <button class="statsTabBtn" data-tab="potential">Potential</button>\n'
        '    <button class="statsTabBtn" data-tab="distribution">Distribution</button>\n'
        '    <button class="statsTabBtn" data-tab="discretization">Scoring</button>'
    )
    # Metadata tab: offered whenever the caller passes ANY `metadata_rows`
    # value other than `None` -- `is not None` (not truthy) so an explicit
    # `[]` still renders the tab's shell (header + empty `<tbody
    # id="metadataTabBody">`). 2026-09-02: `combined_map.py` (the
    # combined map) now uses exactly that --
    # it has no per-h3-cell GeoDataFrame of its own at PYTHON build time
    # (a real per-city map does), so it passes `[]` for the static shell
    # and populates `#metadataTabBody` live in JS from `window.__statsData`
    # instead (see its own `__renderMetadataTab`/`window.__renderMetadataTab`
    # hook, and `__renderActiveTab`'s optional call to it below).
    metadata_tab_btn = (
        '<button class="statsTabBtn" data-tab="metadata">Metadata</button>'
        if metadata_rows is not None else ""
    )
    default_tab = "correlation"
    from transitlos.scenarios.goals import state_script   # the goals and transit share goals of the density classes, one state for every area of the page

    return state_script() + _template("stats_panel_html.css.html", [other_tab_btns, metadata_tab_btn, 'none' if default_tab != 'distribution' else 'block', _main_controls_html("dist"), field_label('level_of_service'), main_options, _compare_with_control_html("dist", secondary_scenario_options, True, overlay_options, has_multi_area, enable_place_comparison, place_options), _main_controls_html("pot"), reg_options, 'none' if default_tab != 'correlation' else 'block', _main_controls_html("cor"), _compare_with_control_html("cor", secondary_scenario_options, False, "", has_multi_area, enable_place_comparison, place_options), field_label('level_of_service'), _metadata_tab_html(metadata_rows) if metadata_rows is not None else ""])


# Fallback CS_transitLOS place roster for the Place-rank tab, used only when
# a caller doesn't pass its own `place_manifest` -- i.e. every EXISTING
# per-city `build_city_map` call site (`CS_transitLOS/code/pipeline.py`),
# none of which know the full CS_transitLOS roster themselves. Kept here
# (rather than importing `CS_transitLOS/code/combined_map.py`'s
# `CITY_MANIFEST`, an outside project this package has no dependency on) as
# a hand-maintained mirror -- see the historical comment this replaced,
# still true of this fallback: kept in sync by hand, no cross-file import.
# `combined_map.py` itself, which DOES know its own real, live roster (from
# `_available_cities()`), passes `place_manifest` explicitly and never
# touches this fallback at all.
_DEFAULT_CS_PLACE_MANIFEST: List[Dict[str, str]] = [
    {"key": "andorra", "label": "Andorra"},
    {"key": "beerseba", "label": "Beer Sheva"},
    {"key": "gipuzkoa", "label": "Gipuzkoa"},
    {"key": "guadalajara", "label": "Guadalajara"},
    {"key": "hamburg", "label": "Hamburg"},
    {"key": "shanghai", "label": "Shanghai"},
    {"key": "taipei", "label": "Taipei"},
    {"key": "toronto", "label": "Toronto"},
    {"key": "boston", "label": "Boston"},
    {"key": "san_francisco", "label": "San Francisco"},
    {"key": "concepcion", "label": "Concepción"},
]


def _stats_panel_js(
    regression_fields: List[str],
    is_us: bool,
    region: str = "global",
    enable_place_comparison: bool = True,
    has_multi_area: bool = True,
    place_rank_fetch_prefix: str = "../",
    place_manifest: Optional[List[Dict[str, str]]] = None,
) -> str:
    """JS implementing the four stats tabs entirely client-side from `window.__statsData`.

    `place_rank_fetch_prefix` mirrors `_stats_panel_html`'s
    params of the same name -- see that function's docstring. The fetch
    prefix defaults to `"../"` (a per-city `map.html`'s own path back up to
    its `CS_transitLOS/` siblings); `combined_map.py` -- itself living AT
    `CS_transitLOS/`, one level up from where a per-city map.html sits --
    passes `""` so the exact same `fetch('<prefix>' + key + '/results/...')`
    call resolves correctly from its own document location too.
    """
    place_manifest_json = json.dumps(
        place_manifest if place_manifest is not None else _DEFAULT_CS_PLACE_MANIFEST
    )
    # Item 3 (verbatim user request): "on regression population and workplaces
    # density and if not population density" -- prefer the combined
    # population+workplaces density column (`pop_workplaces_density`, aliased
    # `workplaces_and_population_density` -- see `_numeric_field_candidates`'s
    # dedup, which keeps only one of the two names per city), falling back
    # to plain `pop_density`, then whatever regression offers first.
    if "pop_workplaces_density" in regression_fields:
        default_field = "pop_workplaces_density"
    elif "workplaces_and_population_density" in regression_fields:
        default_field = "workplaces_and_population_density"
    elif "population_density" in regression_fields:
        default_field = "population_density"
    elif "pop_density" in regression_fields:
        default_field = "pop_density"
    elif "worldpop_population_density" in regression_fields:
        default_field = "worldpop_population_density"
    else:
        default_field = ""   # no population / workplaces / WorldPop column: the client picks the best-R2 column
    default_tab = "correlation"
    enable_place_comparison_json = json.dumps(enable_place_comparison)
    has_multi_area_json = json.dumps(has_multi_area)
    return _discretization_params_js(region) + _js_template("stats_panel_js.js", [enable_place_comparison_json, has_multi_area_json, json.dumps(default_tab), json.dumps(place_rank_fetch_prefix), json.dumps(regression_fields), json.dumps(field_label('avg_speed_kmh')), json.dumps(field_label('headway_minutes')), json.dumps(field_label('walk_time_minutes')), json.dumps(field_label('headway_minutes')), json.dumps(field_label('avg_speed_kmh')), json.dumps(field_label('walk_time_minutes')), place_manifest_json, json.dumps(place_rank_fetch_prefix), json.dumps(place_rank_fetch_prefix), json.dumps(place_rank_fetch_prefix), _POP_RANGE_JS, json.dumps(list(_RELATIVE_MARKERS)), json.dumps(sorted(EXTRA_RELATIVE_FIELDS)), json.dumps(default_field), json.dumps(default_field)]).replace("//__NEW_TABS__", _js_file("stats_potential.js") + _js_file("stats_correlation.js"))


def _stats_panel_block(
    stats_by_area: Dict[str, gpd.GeoDataFrame],
    is_us: bool,
    region: str = "global",
    enable_place_comparison: bool = True,
    share_source_map: Optional[Dict[str, Tuple[str, str]]] = None,
    count_fields: Optional[List[str]] = None,
    share_fields: Optional[List[str]] = None,
    h3_by_resolution: Optional[Dict[int, gpd.GeoDataFrame]] = None,
    census_by_level: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    country: Optional[str] = None,
) -> str:
    """Assemble the stats-panel data script + HTML + wiring JS for injection into the saved map.

    `count_fields`/`share_fields`, when given, are the SAME canonical lists
    `build_city_map` already computed for the circle-size/opacity-by
    dropdowns (`circle_fields`/`opacity_fields`) -- passing them through
    here (rather than letting this function re-derive its own from
    `stats_by_area`'s own grid) is what keeps `distMainSelect`/`regFieldSelect`
    showing the EXACT same options as `circleFieldSelect`/`opacitySelect`,
    per explicit user request (2026-09-07). `None` (the default, used by
    `build_place_rank_panel_block`'s caller, which has no per-city grid of
    its own) falls back to deriving them independently from `stats_by_area`,
    same as before.
    """
    finest = next(iter(stats_by_area.values()))
    all_fields = _stats_field_candidates(finest)
    # Regression and ANOVA correlate a variable against level_of_service, which
    # only makes sense for intensive (relative) variables -- see
    # `is_relative_field`. The distribution tab's overlay bar sums its
    # variable per score bin, so it takes the exact complement.
    regression_fields = list(share_fields) if share_fields is not None else relative_fields(all_fields)
    # The WorldPop-vs-census differences are counts, but regressing them is wanted too.
    regression_fields += [f for f in _WORLDPOP_DIFF_FIELDS if f in all_fields and f not in regression_fields]
    if not regression_fields:
        regression_fields = ["pop_density"] if "pop_density" in finest.columns else []
    # Item 1 fix: this used to be `[] ` for non-US cities, which left the
    # distribution tab's main-column dropdown (`distMainSelect`) with ZERO
    # <option>s there -- its .value then read as "" and `data[""]` was
    # undefined, so the whole tab silently rendered empty. Non-US cities
    # have no census join at all, but they DO have a WorldPop-sourced
    # `population`/`pop_density` pair from the pipeline (see
    # `code/pipeline.py`), and `absolute_fields` naturally narrows to just
    # that (pop_density is relative, so it's excluded here) when no ACS
    # columns are present -- so this no longer needs to be US-gated.
    count_fields = list(count_fields) if count_fields is not None else _stats_count_fields(all_fields)
    count_fields += [f for f in _WORLDPOP_DIFF_FIELDS if f in all_fields and f not in count_fields]
    # 2026-11-15: the data keeps every column and every global-name copy (the cross-city ranking reads them by their shared names);
    # only the dropdowns list each set of identical values once
    _tw = _global_twins()
    try:
        _glob = set(_global_schema_definitions().keys())
    except Exception:  # noqa: BLE001
        _glob = set()
    _data_fields = list(dict.fromkeys(regression_fields + count_fields + [g for g, l in _tw.items() if g in all_fields and l in all_fields]
                                      + [f for f in all_fields if f in _glob]))
    regression_fields = _drop_identical_fields(regression_fields, finest)
    count_fields = _drop_identical_fields(count_fields, finest)
    if "population" in all_fields and "population" not in count_fields:   # the plain name is never the copy that goes: the panel opens with it
        count_fields = ["population"] + count_fields
    data_json = _stats_json_data(stats_by_area, _data_fields)
    # Item 1 (user feedback, 2026-08-19): the "Compare with" popover's area
    # (city core / metro) sub-dimension is only offered when this map
    # genuinely differentiates between them -- i.e. `stats_by_area` was built
    # with more than one key (boston_city passes `{"metro": ..., "core": ...}`,
    # so it gets the dimension; a single-area map wouldn't).
    has_multi_area = len(stats_by_area) > 1
    metadata_rows = _column_metadata_rows(
        finest, share_source_map=share_source_map,
        h3_by_resolution=h3_by_resolution, census_by_level=census_by_level, country=country,
    )

    return (
        f"<script>\nwindow.__statsData = {data_json};\n</script>\n"
        + _stats_panel_html(regression_fields, count_fields, enable_place_comparison, has_multi_area, metadata_rows=metadata_rows)
        + "<script>\nwindow.addEventListener('load', function() {\n"
        + _stats_panel_js(regression_fields, is_us, region, enable_place_comparison, has_multi_area)
        + "\n});\n</script>\n"
        + _col_info_script(metadata_rows, _info_only_meta(list(dict.fromkeys(regression_fields + count_fields)), metadata_rows),
                           {c: display_field_name(c) for c in dict.fromkeys(list(regression_fields) + list(count_fields) + [r.get("column") for r in metadata_rows or [] if r.get("column")])},
                           _disambiguated_field_labels(list(dict.fromkeys(regression_fields + count_fields))))
        + _freshness_script()
        + _presentation_script()
        + _column_select_script(
            finest, list(dict.fromkeys(regression_fields + count_fields)), is_us,
            global_logical=set(_global_schema_definitions().keys()), strip=strip_source_prefix,
            base_tier="world" if enable_place_comparison else "country",
        )
    )


def _inject_maplibre_stats_panel_into_saved_html(
    path: str,
    stats_by_area: Dict[str, gpd.GeoDataFrame],
    is_us: bool,
    region: str = "global",
    enable_place_comparison: bool = True,
    share_source_map: Optional[Dict[str, Tuple[str, str]]] = None,
    h3_by_resolution: Optional[Dict[int, gpd.GeoDataFrame]] = None,
    census_by_level: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    country: Optional[str] = None,
) -> str:
    """Splice the Distribution/Regression/ANOVA/R2/City-rank stats panel into a MapLibre `map.html`.

    Reuses `_stats_panel_block` verbatim (same helper Folium's
    `_inject_controls_into_saved_html` uses) -- its markup is plain
    absolutely-positioned `<div>`s with no Leaflet dependency, and its JS
    reads only `window.__statsData`/`window.__editParams`/the optional
    `window.__editor` (see the call site's comment for how the "Compare
    with scenario" degrades gracefully without it). Appended before the
    same trailing `</script>\\n</body>` marker
    `_inject_maplibre_editor_into_saved_html` uses, so it runs after that
    script (order doesn't actually matter here since the two don't share
    state at load time, but keeping them adjacent mirrors Folium's ordering).
    """
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    block = _stats_panel_helper_js() + _stats_panel_block(
        stats_by_area, is_us, region, enable_place_comparison, share_source_map=share_source_map,
        h3_by_resolution=h3_by_resolution, census_by_level=census_by_level, country=country,
    )
    if enable_place_comparison:   # the maps of a set of places (the city science maps): the Ranking tab of all of them, the table next to the city folders
        from ..place_ranking import place_ranking_script

        block += place_ranking_script("../ranking")
    marker = "</body>"
    if marker not in html:
        raise ValueError(f"{path}: expected trailing '{marker}' from save_multi_maplibre, not found")
    html = html.replace(marker, block + marker, 1)
    write_stamped(path, html)
    return path
