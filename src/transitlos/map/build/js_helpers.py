"""JavaScript helper snippets shared by the map's panels."""
from __future__ import annotations

import json
from typing import Optional

from .fields import (
    _DERIVED_FIELDS,
    _POPUP_ABS_TO_REL,
    _flo_js,
    _global_twins,
)
from .templates import _template



# 9-stop ColorBrewer RdYlGn (bad=red -> good=green), matching level_of_service's
# semantics directly. Hardcoded (not looked up via branca at build time) so
# the exact same stops are usable both server-side (matplotlib-free) and
# baked into the client-side JS interpolation function below.
RDYLGN_HEX = [
    "#d73027", "#f46d43", "#fdae61", "#fee08b", "#ffffbf",
    "#d9ef8b", "#a6d96a", "#66bd63", "#1a9850",
]

# A handful of well-known, no-API-key-required tile sources for the
# background-map dropdown.
BACKGROUND_MAPS = {
    # MapLibre vector-tile styles (OpenFreeMap), drawn with maplibre-gl-leaflet.
    "positron": {
        "label": "OpenFreeMap Positron (light)",
        "style": "https://tiles.openfreemap.org/styles/positron",
        "attribution": "&copy; OpenFreeMap &copy; OpenStreetMap contributors",
    },
    "bright": {
        "label": "OpenFreeMap Bright",
        "style": "https://tiles.openfreemap.org/styles/bright",
        "attribution": "&copy; OpenFreeMap &copy; OpenStreetMap contributors",
    },
    "dark": {
        "label": "OpenFreeMap Dark",
        "style": "https://tiles.openfreemap.org/styles/dark",
        "attribution": "&copy; OpenFreeMap &copy; OpenStreetMap contributors",
    },
    "osm": {
        "label": "OpenStreetMap",
        "url": "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": "&copy; OpenStreetMap contributors",
    },
    "esri_imagery": {
        "label": "Esri World Imagery (satellite)",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Esri, Maxar, Earthstar Geographics",
    },
    "google_roads": {
        "label": "Google Maps",
        "url": "https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        "attribution": "&copy; Google",
    },
    "google_satellite": {
        "label": "Google Satellite",
        "url": "https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}",
        "attribution": "&copy; Google",
    },
    "google_hybrid": {
        "label": "Google Hybrid",
        "url": "https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}",
        "attribution": "&copy; Google",
    },
}
DEFAULT_BACKGROUND = "positron"


def _color_interp_js() -> str:
    """JS function `rdylgn(t)`: linear-interpolate `t` in `[0,1]` across `RDYLGN_HEX`."""
    stops = json.dumps(RDYLGN_HEX)
    return (
        "function rdylgn(t) {\n"
        f"  var stops = {stops};\n"
        "  t = Math.max(0, Math.min(1, isFinite(t) ? t : 0));\n"
        "  var scaled = t * (stops.length - 1);\n"
        "  var i = Math.floor(scaled);\n"
        "  var frac = scaled - i;\n"
        "  if (i >= stops.length - 1) return stops[stops.length - 1];\n"
        "  function hex2rgb(h) { h = h.replace('#',''); return [parseInt(h.substr(0,2),16), parseInt(h.substr(2,2),16), parseInt(h.substr(4,2),16)]; }\n"
        "  var a = hex2rgb(stops[i]), b = hex2rgb(stops[i+1]);\n"
        "  var rgb = [0,1,2].map(function(k) { return Math.round(a[k] + (b[k]-a[k])*frac); });\n"
        "  return 'rgb(' + rgb.join(',') + ')';\n"
        "}"
    )


def _field_value_js() -> str:
    """JS `fieldValue(properties, field)`: the ONE way any layer reads a field off a feature.

    See `_DERIVED_FIELDS` for why a derivation is preferred over the stored
    column. Emitted as a top-level `function` declaration (a real global,
    same mechanism as `rdylgn`) so every independently-injected script can
    call it.
    """
    table = json.dumps({k: [list(v[0]), list(v[1]), v[2]] for k, v in _DERIVED_FIELDS.items()})
    return (
        f"var __DERIVED_FIELDS = {table};\n"
        "function __firstNumProp(properties, names) {\n"
        "  for (var i = 0; i < names.length; i++) {\n"
        "    var v = properties[names[i]];\n"
        "    if (v != null && !isNaN(v)) return Number(v);\n"
        "  }\n"
        "  return null;\n"
        "}\n"
        "function fieldValue(properties, field) {\n"
        "  if (!properties || !field) return null;\n"
        "  var d = __DERIVED_FIELDS[field];\n"
        "  if (d) {\n"
        "    var num = __firstNumProp(properties, d[0]), den = __firstNumProp(properties, d[1]);\n"
        "    if (num != null && den != null && den > 0) return num / den * d[2];\n"
        "  }\n"
        "  var v = properties[field];\n"
        "  return (v == null || isNaN(v)) ? null : Number(v);\n"
        "}"
    )


def _vectorgrid_click_polyfill_js() -> str:
    """Restore `L.DomEvent.fakeStop`, without which NO vector-tile click ever fires.

    Leaflet.VectorGrid 1.3.0 (the pinned CDN build every layer here renders
    through) ends `L.Canvas.Tile._onClick` with::

        L.DomEvent.fakeStop(e);
        this._fireEvent([clickedLayer], e);

    `fakeStop` was a Leaflet <=1.5 API and no longer exists in the Leaflet
    1.9 build folium ships, so that line throws `TypeError:
    L.DomEvent.fakeStop is not a function` *before* `_fireEvent` runs. The
    hit test itself succeeds -- verified headless on 2026-08-13 by patching
    `_onClick` and logging: `containsHits: 1` on every click, immediately
    followed by the TypeError -- so the symptom is not "clicks miss the
    polygon" but "the click is found and then silently discarded inside a
    DOM event handler". That is why clicking a hexagon/circle/census shape
    did nothing at all, no matter which popup mechanism was configured.

    The modern equivalent is still present as the private `_fakeStop`
    (it just sets `e._stopped`), so aliasing it restores the exact old
    behavior. Emitted before any layer is created, and idempotent.
    """
    return (
        "if (window.L && L.DomEvent && !L.DomEvent.fakeStop) {\n"
        "  L.DomEvent.fakeStop = L.DomEvent._fakeStop || function(e) { e._stopped = true; };\n"
        "}"
    )


def _shape_popup_js() -> str:
    """JS `__shapePopupHtml(properties)`: the click popup for hexagons/circles/census.

    Wired in via geohierarchy's `popup_js` hook (which replaces its default
    field table) on all three shape hierarchies, so one implementation serves
    whichever shape the "Shape" dropdown currently shows. `popup_fields` is
    still passed alongside it -- that list is what decides which properties
    get baked into the vector tiles in the first place; `popup_js` only
    decides how they are DISPLAYED.

    Layout mirrors the stop popup's conventions (bold title, label/value
    table rows, same fonts/colors): level_of_service and population are pulled
    out as a fixed header pair, and every remaining variable goes into a
    height-capped, scrollable table with its own slider, so a geometry
    carrying 40+ census columns cannot grow the popup off-screen.
    """
    # Notes on the template below:
    # Item 11: mirrors `field_unit_suffix` in build.py -- a density
    # field's LABEL gets " (pop/km²)" (its value stays a raw number,
    # unlike a percent field, whose value itself is rescaled).
    # Mirrors `strip_source_prefix`/`_humanize_field_name`/`display_field_name`
    # in build.py (Python side, used for the server-rendered dropdown
    # `<option>` labels) -- this is the client-side equivalent for labels
    # built at render time (popup rows, regression/ANOVA/distribution
    # axis labels), so a field reads the same human, cross-country
    # -comparable name everywhere on the page, not just in dropdowns.
    # Mirrors `_FIELD_LABEL_OVERRIDES` (Python side, see
    # `_humanize_field_name`'s docstring) -- see the identical fix's
    # comment on the second copy of this function, below.
    # Notes on the template below:
    # 2026-09-29 real bug fix (user report: Beersheba's ANOVA plot shows
    # two identical "Population density (pop/km2)" rows/bars -- e.g. a
    # `cbs_population_density` and a `worldpop_population_density`
    # column both strip their source prefix and humanize to the exact
    # same text, with no way to tell them apart). Client-side mirror of
    # `_disambiguated_field_labels` (Python side, `build.py`) -- any
    # field whose plain `__fieldLabel` collides with another field IN
    # THE SAME LIST gets its raw column name appended in parens. Needed
    # here (not just server-side) because several field lists shown
    # together (ANOVA bars, R^2-by-variable bars, the distribution
    # tab's dynamically-rebuilt overlay dropdown, `__setRegressionFields`'s
    # dynamically-rebuilt regression dropdown) are all built/rebuilt
    # entirely in JS, past the point any Python-side disambiguation ran.
    # Mirrors `_population_column` in pipeline.py -- the popup head row
    # special-cases population regardless of which country's source
    # prefixed it, same reasoning as that function's docstring (a
    # stale-hardcoded-column-list would silently show '-' for every
    # non-US city).
    # Real bug (2026-08-28, live Hamburg/Taipei maps): this list mirrored
    # only PART of pipeline.py's `CENSUS_COLUMN_PREFIXES` -- missing
    # 'destatis_' (Germany), 'ba_' (Germany workplaces source, carries no
    # population but harmless to include), 'dhc_' (US decennial),
    # 'acs3_'/'acs1_' (other ACS vintages) and 'estadisticaad_'
    # (Andorra's other source). Any city whose only matching candidate
    # was missing here showed population as '-' in every popup even
    # though the real value was sitting right there in `properties`
    # under its (unrenamed -- 'population' collides with the h3 grid's
    # own WorldPop column, see `_RENAME_EXCLUDED_CANONICAL_NAMES` in
    # pipeline.py) source-prefixed key. Kept as an explicit list (not
    # derived from a shared constant) since this is a separate
    # JS-vs-Python copy with no import path between them -- see
    # `_population_column` in pipeline.py for the canonical Python list
    # this must stay in sync with.\n"
    # Bug fix (user, verbatim spec): "All stats panels of those popups
    # should always include all absolute columns with the relative
    # values in parenthesis ... and always include population and
    # level of service." The header pair already guarantees the second half;
    # this table used to show every absolute AND relative column as its
    # own separate row (e.g. a `acs_workers_transit` row AND an unrelated
    # `acs_transit_share` row elsewhere in the list) instead of pairing
    # them into one "1,234 (12.3%)" row the way the spec asks. Pair them
    # here using `_POPUP_ABS_TO_REL` (absolute/numerator column name ->
    # the one relative field it feeds) -- a comprehensive, all-countries
    # mapping (see that constant's own docstring for why it exists as a
    # standalone constant rather than reusing `_DERIVED_FIELDS`, which
    # only covers ~23 US-only pairs and was the root cause of a live bug
    # report: Andorra's popup showed "Foreign born share (%)"/"Worldpop
    # male share (%)"/etc as disconnected standalone rows instead of
    # paired with their real absolute counts).
    # First pass: for every absolute column paired with a relative one
    # (`__ABS_TO_REL`), if BOTH are present on this feature, mark the
    # relative field "consumed" so the second pass doesn't also show it
    # as its own standalone row -- it appears in parentheses on the
    # absolute row instead.
    # Internal tile bookkeeping keys (geohierarchy prefixes the parent
    # id column with an underscore) are never shown.
    # Item (user, 2026-08-23): the full variables table used to render
    # open by default, which meant every single popup -- even a quick
    # glance at the level of service -- paid for a 40+-row scrollable table.
    # Now it starts collapsed behind a small stats-emoji toggle button
    # next to the header pair; clicking it expands/collapses the table
    # in place. IDs are suffixed with a random token so multiple popups
    # opened across a session (Leaflet keeps old popup DOM around) never
    # collide and toggle each other's tables.
    # Real bug (user, 2026-08-28): the table div below already scrolls
    # natively (`max-height` + `overflow-y:auto`, a real browser
    # scrollbar) -- the custom `<input type=range>` slider that used to
    # sit under it was a second, redundant scroll control driving the
    # exact same `scrollTop`, so every expanded table showed two stacked
    # scroll widgets for one scrollable area. Dropped the slider
    # entirely and kept only the native scrollbar the `overflow-y:auto`
    # div already provides -- one control, not two. `sid` (the scroll
    # div's own id) is no longer needed without a slider to target it.
    # `max-width` widened from the implicit popup default so the table
    # isn't as cramped, without ballooning into a full redesign. Widened
    # again 2026-08-29 (user, live map): 320px was still cramped enough
    # that column values wrapped/truncated in the table; 400px gives the
    # table meaningfully more room. Widened again 2026-08-30 (user,
    # explicit ask on the same popup) to 480px -- still well clear of
    # running off a typical (>=1024px) viewport -- MapLibre's own popup
    # positioning already re-anchors near a map edge (it flips the
    # anchor side rather than letting the popup run off-screen), so no
    # separate clamping logic is needed here. Widened again 2026-09-01
    # (user, live map, alongside dropping the redundant `pop_density`
    # popup row) to 560px, together with raising the MapLibre
    # `maplibregl.Popup`'s own `maxWidth` (see
    # `fancymaps.map.maplibre`'s `interaction_js`, which was
    # separately clamping this same popup at MapLibre's 240px default
    # regardless of this inner CSS -- both had to move together).
    return (
        # Item 8: a share/rate/ratio/pct field is stored as a raw 0..1
        # decimal (see `_DERIVED_FIELDS`) but that is not how a person reads
        # it -- shown as a percentage instead, with a "%" unit, wherever a
        # key name marks it as one. `density` is deliberately excluded: it is
        # a relative field by the same naming convention but is NOT a 0..1
        # share (see `is_relative_field`/`_RELATIVE_SUFFIXES`).
        _template("shape_popup_js_1.js") + _flo_js() + _template("shape_popup_js_2.js", [json.dumps(_global_twins()), json.dumps(_POPUP_ABS_TO_REL)])
    )


def _opacity_helper_js() -> str:
    """JS `opacityFromField(properties, domains, base)`: the ONE opacity-by-field rule.

    Emitted once as a page-level function declaration (same mechanism as
    `rdylgn` -- a top-level `function` in a plain `<script>` is a real
    global) and called by *every* fill-styled layer: h3 hexagons, centroid
    circles and census geometries. Having a single implementation is the
    point: these three previously carried near-duplicate inline copies of
    the formula, which is exactly how they drifted out of sync.

    Shape of the mapping:
      * `norm` = the feature's value, normalized against the field's
        percentile-clipped domain (p15/p85, see `_percentile_domain`) and
        clamped to [0, 1].
      * The contrast slider `window.__opacityContrast` (0..1) controls how
        far apart low and high values are allowed to land:
          - at contrast 0 the layer is uniform (every feature at `base`
            opacity) -- i.e. the control is off, matching prior behavior;
          - at contrast 1 the low end drops to ~0.05 (all but invisible)
            while the high end stays at full 1.0.
      * `norm` is additionally gamma-shaped by `1 / (1 + contrast)` (a value below the middle of a skewed field still shows) before the
        interpolation. A purely linear ramp between those endpoints still
        read as washed-out because most real fields put the bulk of their
        features mid-domain; the gamma pushes everything but the genuinely
        high values toward the transparent end, which is what makes high
        contrast look dramatic rather than merely dim.
    Returns `base` unchanged when no field is selected or the feature has
    no value for it.
    """
    return (
        "function opacityFromField(properties, domains, base) {\n"
        "  var shape = (window.__shapeOpacity != null) ? window.__shapeOpacity : 1;\n"
        "  var field = window.__opacityField;\n"
        # `fieldValue`, not `properties[field]` -- census geometries carry
        # only raw counts, and older tiles can carry a differently-scaled
        # density (see `_DERIVED_FIELDS`).
        "  var value = fieldValue(properties, field);\n"
        "  if (!field || field === 'none' || !domains[field] || value == null) {\n"
        "    return Math.max(0, Math.min(1, base * shape));\n"
        "  }\n"
        "  var d = domains[field];\n"
        "  var norm = (value - d[0]) / Math.max(d[1] - d[0], 1e-9);\n"
        "  norm = Math.max(0, Math.min(1, norm));\n"
        "  var c = (window.__opacityContrast != null) ? window.__opacityContrast : 0.5;\n"
        "  c = Math.max(0, Math.min(1, c));\n"
        "  var minOp = 1 - 0.95 * c, maxOp = 1;\n"
        "  var shaped = Math.log(1 + 9 * norm) / Math.log(10);\n"
        "  var opacity = (minOp + (maxOp - minOp) * shaped) * shape;\n"
        "  return Math.max(0, Math.min(1, opacity));\n"
        "}"
    )


# Item 5 (2026-08-15): after the scenario editor's Compute recomputes
# per-H3-cell level_of_service for the population chunks its buffer touched
# (`window.__h3AccessOverrides`, set by `computeAccess()`), the base map's
# own hexagon/circle fill color should reflect that too, not just the stats
# panel. Both levels are keyed by `h3_cell` at build time (`gh_hex`/`gh_circ`
# in `_build_hierarchy_maps` both use `id_col="h3_cell"`), so a feature's own
# id is comparable against the override map's child-cell ids -- EXACTLY the
# same "roll the touched children's population-weighted gain up to this
# feature's own resolution" identity `getStatsData` already uses for the
# stats panel (see `_stats_panel_js`'s `__h3ToParent`/`__h3Resolution`,
# published onto `window` for reuse here since this style function runs in a
# different injected `<script>`).
#
# Census levels are NOT covered: they're keyed by `GEOID`, a wholly different
# id space with no H3 relationship, so `properties.h3_cell` is simply absent
# on those features and this whole block is a no-op for them -- the census
# layer keeps showing the static baked-in level_of_service. Making census
# recolor too would need a real GEOID<->H3 spatial join, out of scope here;
# best-effort is hexagons + circles only, per spec.
def _h3_override_lookup_js(res: Optional[int] = None) -> str:
    """Build the `_H3_OVERRIDE_LOOKUP_JS` body for one H3 resolution.

    The per-feature id on real vector-tile data is NOT a flat `h3_cell` --
    `HierarchyMap`/`geojson-vt` namespace each level's own id column by the
    level name to keep sibling levels' properties from colliding on the same
    tile, so a resolution-9 hexagon's id key is `_h3_9_h3_cell`, not
    `h3_cell` (a bare `properties.h3_cell` is always `undefined` on real
    tiles, which made this whole override block permanently dead). Since
    `_polygon_style_js`/`_circle_style_js` are invoked once per resolution
    (see the `for res in resolutions:` loops in `_build_hierarchy_maps`),
    `res` here is a plain Python int and the namespaced key can be baked in
    as a literal at build time -- no runtime detection needed.

    `res=None` is for callers with no single resolution to bake in (the
    census levels, which share `_polygon_style_js`'s body across levels
    keyed by `GEOID` and never carry an `h3_cell` at all -- see the module
    comment above this function). That falls back to the old flat
    `properties.h3_cell`, which stays `undefined` there, so the override
    block is a correct no-op for census exactly as before.

    Also fixes: these tiles never carry a raw `population` field, only
    `acs_population`/`dhc_population`/etc, so `properties.population > 0`
    was equally always false. Falls back to `properties.acs_population`
    wherever `population` is used, both in the guard and in the final
    population-weighted blend.
    """
    id_key_js = json.dumps(f"_h3_{res}_h3_cell") if res is not None else None
    id_expr = f"properties[{id_key_js}]" if id_key_js is not None else "properties.h3_cell"
    pop_guard = "(properties.population > 0 || properties.acs_population > 0)"
    pop_value = "(properties.population > 0 ? properties.population : properties.acs_population)"
    return (
        "  var __sc = properties.level_of_service || 0;\n"
        "  var __ov = window.__h3AccessOverrides;\n"
        f"  if (__ov && {id_expr} != null && {pop_guard} &&\n"
        "      window.__h3ToParent && window.__h3Resolution) {\n"
        f"    var __res = window.__h3Resolution({id_expr});\n"
        "    var __deltaPop = 0;\n"
        "    for (var __childId in __ov) {\n"
        "      var __o = __ov[__childId];\n"
        "      if (__o.access == null || __o.gainBase == null) continue;\n"
        "      var __parentId = window.__h3ToParent(__childId, __res);\n"
        f"      if (__parentId !== {id_expr}) continue;\n"
        "      var __pop = (__o.population != null && __o.population >= 0) ? __o.population : 0;\n"
        "      __deltaPop += (__o.access - __o.gainBase) * __pop;\n"
        "    }\n"
        "    if (__deltaPop !== 0) {\n"
        f"      __sc = Math.max(0, Math.min(1, __sc + __deltaPop / {pop_value}));\n"
        "    }\n"
        "  }\n"
    )


def _census_geoid_override_lookup_js(id_expr: str) -> str:
    """Census-polygon counterpart of `_h3_override_lookup_js` (2026-08-16, item 6).

    Census features are keyed by GEOID, with no per-feature H3 id, so the
    hexagon/circle override lookup (which walks `window.__h3AccessOverrides`
    by h3-parent identity) is structurally a no-op here. Instead this reads
    `window.__geoidAccessOverrides` -- a GEOID -> population-weighted delta
    SUM (not a final score), computed client-side in `computeAccess()` from
    only the member h3 cells that were actually touched by the scenario's
    buffer (see `transitlos.map.pop_chunks.build_geoid_chunks_from_h3_and_census`
    for how the GEOID<->h3-cell correspondence reaches the client). Dividing
    that sum by the polygon's own total population and adding it to the
    already-baked `level_of_service` reproduces the exact same population-weighted
    mean the build-time aggregation used, updated only for the cells that
    changed -- untouched member cells implicitly keep contributing their
    original (baked) share, since the delta sum only ever includes terms for
    cells present in `window.__h3AccessOverrides`.
    """
    return (
        "  var __sc = properties.level_of_service || 0;\n"
        "  var __gov = window.__geoidAccessOverrides;\n"
        f"  if (__gov && {id_expr} != null) {{\n"
        f"    var __gd = __gov[{id_expr}];\n"
        "    if (__gd != null) {\n"
        "      var __gpop = (properties.population > 0 ? properties.population : properties.acs_population) || 0;\n"
        "      if (__gpop > 0) __sc = Math.max(0, Math.min(1, __sc + __gd / __gpop));\n"
        "    }\n"
        "  }\n"
    )


def _discretization_params_js(region: str) -> str:
    """Bake this map's `transitlos.scoring.REGIONS[region]` params into JS constants.

    Powers the Discretization tab's formula mirrors (`__jsSpeedScore` etc.)
    -- kept in sync with `transitlos.scoring`'s own Python formulas by
    reading the *actual* dataclass values used to build this map, not a
    second hardcoded copy of the numbers (only the formula *shape* is
    duplicated in JS, per this file's existing pattern -- see the module
    docstring's note on regression running as "flat array loops in JS with
    no per-row [library]").
    """
    from transitlos.scoring.defaults import REGIONS

    p = REGIONS[region]
    consts = {
        "weights": list(p.weights),
        "walkingSpeedMps": p.walking_speed_mps,
        "tPlateauDistanceM": p.t_plateau_distance_m,
        "t0BaseMinutesByMode": dict(p.t0_base_minutes),
        "kQuality": p.k_quality,
        "pShape": p.p_shape,
        "hSaturationMinutes": p.h_saturation_minutes,
        "hElasticityP": p.h_elasticity_p,
        "hElasticityQ": p.h_elasticity_q,
        "vAnchorKmh": p.v_anchor_kmh,
        "vCeilingBonus": p.v_ceiling_bonus,
        "vShapeN": p.v_shape_n,
        "mrMode": dict(p.mr_mode),
    }
    return f"window.__disc = {json.dumps(consts)};\n"


def _stats_panel_helper_js() -> str:
    """Helper globals `_stats_panel_js` needs but doesn't define itself.

    Folium pages get these for free from OTHER Folium-only injected scripts
    (`_shape_popup_js()`'s `__fieldUnitSuffix`/`__isPercentField` for the
    click-popup table, `_color_interp_js()`'s `rdylgn` color ramp used by the
    distribution tab's bin coloring, `_control_panel_js`'s
    `window.__fmtLegendNum` number formatter used by the regression plot's
    axis ticks and popup values) -- a page that embeds `_stats_panel_html`/
    `_stats_panel_js` WITHOUT also including those other scripts (MapLibre's
    own page, via `_inject_maplibre_stats_panel_into_saved_html`; or
    `CS_transitLOS/code/combined_map.py`, which has none of this module's
    other injected scripts at all) needs this block too, or the stats panel
    throws "X is not defined" partway through rendering a tab (found live
    via headless-browser console errors, both when porting to MapLibre and
    again in `combined_map.py`, in each case as `__fieldLabel is not
    defined` since that's the first of these helpers `renderAnova`/
    `renderRegression`/`renderDistribution` actually call). Defined here
    verbatim (`rdylgn` reuses `_color_interp_js()` directly;
    `__fmtLegendNum`/`__fieldUnitSuffix`/`__isPercentField`/`__fieldLabel`
    copied from their Folium-only sources) rather than pulling in the whole
    popup/control-panel JS, to keep this scoped to just what the stats panel
    actually needs. Idempotent to include twice (plain `function`/`var`
    declarations, no side effects) -- a caller that already has these
    (nothing in this module currently does, but a future one might) is safe
    either way.
    """
    return (
        "<script>\n"
        + _color_interp_js() + "\n"
        # Kept in lockstep with `_control_panel_js`'s own `window.__fmtLegendNum`
        # (see that copy's 2026-09-06 comment on the `refAbs` k/M-suffix rule)
        # -- this string-literal copy exists only for pages with no circle-size
        # legend at all (see this function's own docstring), so it never needs
        # a `refAbs` argument, but keeps the same magnitude-scaling behavior.
        + "window.__fmtLegendNum = function(v, refAbs) {\n"
        "  if (v == null || isNaN(v)) return '';\n"
        "  var abs = Math.abs(v);\n"
        "  if (abs === 0) return '0';\n"
        "  var ref = (refAbs != null && isFinite(refAbs)) ? Math.abs(refAbs) : abs;\n"
        "  var noDecimals = ref >= 100;\n"
        "  var scale = 1, suffix = '';\n"
        "  if (abs >= 1e6) { scale = 1e6; suffix = 'M'; }\n"
        "  else if (abs >= 1e3) { scale = 1e3; suffix = 'k'; }\n"
        "  if (scale > 1) {\n"
        "    var scaled = v / scale;\n"
        "    if (noDecimals) {\n"
        "      var rounded = Math.round(scaled);\n"
        "      if (suffix === 'k' && Math.abs(rounded) >= 1000) return Math.round(v / 1e6) + 'M';\n"
        "      return rounded.toLocaleString() + suffix;\n"
        "    }\n"
        "    var scaledAbs = Math.abs(scaled);\n"
        "    var dec = scaledAbs >= 100 ? 0 : (scaledAbs >= 10 ? 1 : 2);\n"
        "    var s2 = scaled.toFixed(dec);\n"
        "    if (dec > 0) s2 = s2.replace(/0+$/, '').replace(/\\.$/, '');\n"
        "    return s2 + suffix;\n"
        "  }\n"
        "  if (noDecimals) return Math.round(v).toLocaleString();\n"
        "  if (abs >= 1) {\n"
        "    var rounded1 = Math.round(v * 10) / 10;\n"
        "    if (Math.abs(rounded1 - Math.round(rounded1)) < 1e-9) return Math.round(rounded1).toLocaleString();\n"
        "    return rounded1.toFixed(1);\n"
        "  }\n"
        "  var decimals = Math.min(2, Math.max(1, 2 - Math.floor(Math.log10(abs))));\n"
        "  var s = v.toFixed(decimals);\n"
        "  s = s.replace(/0+$/, '').replace(/\\.$/, '');\n"
        "  return s === '' || s === '-' ? '0' : s;\n"
        "};\n"
        "function __isPercentField(key) {\n"
        "  var k = String(key || '').toLowerCase();\n"
        "  return /(share|rate|ratio|pct|percent)$/.test(k);\n"
        "}\n"
        "function __fieldUnitSuffix(key) {\n"
        "  var k = String(key || '').toLowerCase();\n"
        "  if (k === 'workplaces_density') return ' (workplaces/km\\u00b2)';\n"
        "  if (k.indexOf('density') >= 0) return ' (pop/km\\u00b2)';\n"
        "  if (__isPercentField(key)) return ' (%)';\n"
        "  if (k.indexOf('kmh') >= 0 || k.indexOf('km_h') >= 0) return ' (km/h)';\n"
        "  if (k.indexOf('minutes') >= 0) return ' (min)';\n"
        "  return '';\n"
        "}\n"
        # Same cross-country display-name mirror as `_shape_popup_js`'s copy
        # (see that function's comment) -- the stats panel's regression/
        # ANOVA/distribution axis labels (`renderRegression`/`renderAnova`/
        # `renderDistribution` in `_stats_panel_js`) read raw `inegi_*`/
        # `acs5_*`/etc. column keys the same way the popup table does.
        "var __SOURCE_PREFIXES = ['acs5_','acs3_','acs1_','dhc_','lodes_wac_','lodes_rac_',\n"
        "  'inegi_','ine_cl_','ine_','cbs_','eustat_','statcan_','moi_','estadisticaad_',\n"
        "  'worldpop_','destatis_','ba_'];\n"
        "function __stripSourcePrefix(key) {\n"
        "  var k = String(key || '');\n"
        "  for (var i = 0; i < __SOURCE_PREFIXES.length; i++) {\n"
        "    if (k.indexOf(__SOURCE_PREFIXES[i]) === 0) return k.slice(__SOURCE_PREFIXES[i].length);\n"
        "  }\n"
        "  return k;\n"
        "}\n"
        "function __humanizeFieldName(name) {\n"
        # Mirrors `_FIELD_LABEL_OVERRIDES` (Python side, see
        # `_humanize_field_name`'s docstring) -- this JS copy builds
        # client-side labels (regression/ANOVA/distribution axis labels,
        # popup rows) and was missing the override table entirely, so a
        # field like `inegi_educationMeanGrade` humanized generically to the
        # confusing "Education mean grade" here even though the
        # Python-rendered dropdowns already showed the clearer override.
        # Keyed on the already-de-prefixed name, same as the Python side.
        "  var __FIELD_LABEL_OVERRIDES = " + _flo_js() + ";\n"
        "  if (Object.prototype.hasOwnProperty.call(__FIELD_LABEL_OVERRIDES, name)) return __FIELD_LABEL_OVERRIDES[name];\n"
        "  var words = (String(name).replace(/_/g, ' ').match(/[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\\d+/g)) || [];\n"
        "  if (!words.length) return name;\n"
        "  var last = words[words.length - 1].toLowerCase();\n"
        "  if (words.length > 1 && last === 'households') {\n"
        "    return 'Households with ' + words.slice(0, -1).map(function(w) { return w.toLowerCase(); }).join(' ');\n"
        "  }\n"
        "  if (words.length > 1 && last === 'population') {\n"
        "    var head = words.slice(0, -1).map(function(w) { return w.toLowerCase(); }).join(' ');\n"
        "    return head.charAt(0).toUpperCase() + head.slice(1) + ' population';\n"
        "  }\n"
        "  if (words.length > 1 && ['mean', 'median', 'avg', 'average'].indexOf(last) >= 0) words = [words[words.length - 1]].concat(words.slice(0, -1));\n"
        "  var joined = words.map(function(w) { return w.toLowerCase(); }).join(' ');\n"
        "  return joined.charAt(0).toUpperCase() + joined.slice(1);\n"
        "}\n"
        f"var __GLOBAL_TWINS = {json.dumps(_global_twins())};\n"
        "function __fieldLabel(key) {\n"
        "  var base = (window.__PY_FIELD_LABELS && window.__PY_FIELD_LABELS[key]) || __humanizeFieldName(__stripSourcePrefix(key)), loc = __GLOBAL_TWINS[key];\n"
        "  if (/^(population_(over|under)estimation_vs_census|worldpop_(over|under)estimation_share)$/.test(key)) return base;\n"
        "  return (base + __fieldUnitSuffix(key)).replace(/\\bJobs\\b/g, 'Workplaces').replace(/\\bjobs\\b/g, 'workplaces');\n"
        "}\n"
        "</script>\n"
    )


def _freshness_script() -> str:
    """Reload the page when the server holds a newer upload than the (possibly cached) copy being viewed.

    A cheap conditional HEAD request compares the server's Last-Modified with `document.lastModified`; if the
    server is newer the page reloads once with a `__fresh` cache-busting parameter (stripped from the address).
    """
    return (
        "<script>(function(){try{var q=location.search;"
        "if(/[?&]__fresh=/.test(q)){var c=q.replace(/([?&])__fresh=[^&]*&?/,'$1').replace(/[?&]$/,'');"
        "history.replaceState(null,'',location.pathname+c+location.hash);return;}"
        "if(!/^https?:/.test(location.protocol))return;"
        "fetch(location.pathname+q,{method:'HEAD',cache:'no-cache'}).then(function(r){"
        "var lm=Date.parse(r.headers.get('Last-Modified')||''),have=Date.parse(document.lastModified);"
        "if(lm&&have&&lm>have+2000)location.replace(location.pathname+q+(q?'&':'?')+'__fresh='+lm+location.hash);"
        "}).catch(function(){});}catch(e){}})();</script>\n"
    )
