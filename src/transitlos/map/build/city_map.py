"""``build_city_map``: the whole map of a city."""
from __future__ import annotations

from typing import Callable


from typing import Any
import contextlib
import warnings
import os
from typing import Dict, Hashable, List, Optional, Tuple
import geopandas as gpd
import pandas as pd

from .fields import (
    _DEFAULT_CIRCLE_FIELDS,
    _POPULATION_COLUMN_CANDIDATES,
    _WORLDPOP_DIFF_FIELDS,
    _drop_identical_fields,
    _numeric_field_candidates,
    _percentile_domain,
    _preferred_density_field,
    absolute_fields,
    relative_fields,
)
from .stats_panel import (
    write_stats_data_json,
)
from .styles import (
    _circle_max_radius_for_res,
    _circle_style_js,
    _edges_style_js,
    _polygon_style_js,
    _score_maplibre_paint,
)
from .zoom_levels import (
    LEAN_TILE_MIN_RES,
    STRICT_ZOOM_BANDS,
    _finite_domain,
    _level_zoom_bands,
)
from .control_panel import _ACTIVE_AREAS  # noqa: E402  (the list build_city_map fills in place)
from .city_map_io import _trim_malloc, write_city_popup9
from .city_map_steps import (_census_levels_step, _development_step, _write_outputs_step)






def _street_overlay(_use_external_writers: Callable, development_gdf: Optional[gpd.GeoDataFrame], force_development_tiles: bool, h3_by_resolution: Dict[int,
        gpd.GeoDataFrame], has_development_gdf: bool, include_streets: bool, out_dir: str, renderer: str, resolutions: List[int], score_col: str, show_development: bool,
        skip_tile_build: bool, streets_map: Any, tiles_dir_rel: str, use_pmtiles: bool) -> Tuple[Dict[str, Any], Dict[str, bool]]:
    """The streets and development overlays."""
    overlay_maps = {"streets": streets_map} if include_streets else {}
    overlay_show = {"streets": True} if include_streets else {}

    # --- "development" overlay: independent checkbox, always covers the full [0, 25] zoom range ---
    # Fixed at a single level/resolution -- not multi-resolution like the base
    # shape layers -- since this overlay's purpose is a stable, always-legible
    # signal at a consistent granularity, not a zoom-adaptive level of detail.
    #
    # Two sources, in priority order:
    #  1. `development_gdf` (e.g. census block groups), when the caller has
    #     one -- the real geometry the equity classification was computed
    #     on, and the ONLY tiles ever written for this overlay in that case.
    #  2. An H3-hexagon fallback built from `h3_by_resolution`, for studies
    #     with no better geometry available (non-US, or census fetch failed).
    #
    # Earlier (2026-08-12 to 2026-08-14) this overlay was ALWAYS built from
    # H3 first -- even for census studies -- specifically because
    # `skip_tile_build=True` reused stale on-disk tiles from a prior run that
    # predated `equity_flag` being added to `popup_fields` (see git history
    # for that bug's forensics). A separate script then redrew it a second
    # time from census polygons after `build_city_map` returned. In practice
    # that meant every fast rebuild wrote H3 tiles for the whole metro
    # (millions of tiny files, tens of minutes) purely to immediately
    # overwrite them -- and if that second step was ever interrupted or
    # raced against a second concurrent build, the H3 tiles it meant to
    # discard were what survived (this happened twice in one session).
    # Accepting `development_gdf` directly here removes the wasted first
    # pass and the race entirely: a census study's dev tiles are written
    # once, correctly, in this same function call.
    _development_step(_use_external_writers, development_gdf, force_development_tiles, h3_by_resolution, has_development_gdf, out_dir, overlay_maps, overlay_show, renderer, resolutions, score_col, show_development, skip_tile_build, tiles_dir_rel, use_pmtiles)
    return overlay_maps, overlay_show


def _extra_levels(_id_col: Callable, _level_frame: Callable, _popup_fields: Callable, _use_external_writers: Callable, _with_id: Callable, edges_style: str, edges_wgs84:
        gpd.GeoDataFrame, include_streets: bool, named_maps: Dict[str, Any], out_dir: str, poly_style: str, renderer: str, score_col: str, score_domain: Tuple[float,
        float], shape_popup_js: str, skip_tile_build: bool, special_levels: Optional[Dict[str, gpd.GeoDataFrame]], street_min_zoom: int, tiles_dir_rel: str, use_pmtiles:
        bool) -> Tuple[List[str], Any]:
    """The special levels of a study and the streets map."""
    from geohierarchy import Max
    from geohierarchy.core import GeoHierarchy
    from fancymaps.map.hierarchy import HierarchyMap
    # --- "special" shape (2026-09-29, explicit user request): place/
    # congressional-district/state-legislative-district/school-district
    # (and any other level a caller passes) -- PEER levels, not a
    # coarse-to-fine zoom-banded hierarchy the way `census_by_level` is.
    # The default census dropdown auto-switches purely by zoom; these
    # levels must instead require an explicit, manual pick (a separate
    # dropdown, shown only while "special" is the active shape -- see
    # `fancymaps.map.maplibre.save_multi_maplibre`'s own
    # `special_group_levels` docstring for the mechanism). Every level
    # here gets the SAME full [0, 25] zoom range (never zoom-banded
    # against each other) precisely so none of them can ever be hidden
    # by zoom alone -- visibility is 100% the manual dropdown's job.
    special_level_names: List[str] = []
    streets_map = None
    if special_levels:
        special_level_names = list(special_levels)
        gh_special = GeoHierarchy(crs=4326)
        for name in special_level_names:
            gdf = _with_id(special_levels[name].to_crs(4326))
            gh_special.add_level(name, _level_frame(gdf, _id_col(gdf)), id_col=_id_col(gdf), agg=Max())
        special_map = HierarchyMap(
            gh_special, levels=special_level_names,
            tiles_dir=str(os.path.join(tiles_dir_rel, "special")), use_pmtiles=use_pmtiles,
            extract_xyz=(renderer == "folium"),
            resolutions={name: (0, 25) for name in special_level_names},
            allow_overlapping_zoom_ranges=True,
        )
        for name in special_level_names:
            gdf = special_levels[name]
            special_map.configure_level(
                name, style_js=poly_style, popup_fields=_popup_fields(gdf),
                # Few, very large polygons shown over the full zoom range:
                # tiling them natively down to z18 explodes (millions of tile
                # features); MapLibre overzooms this last native zoom instead.
                native_zoom_range=(0, 10),
                popup_js=shape_popup_js,
                maplibre_paint=_score_maplibre_paint("polygon", score_col, score_domain),
            )
        if not skip_tile_build:
            with contextlib.chdir(out_dir):
                special_map.build(free_level_data=True)
                _trim_malloc()

        named_maps["special"] = special_map

    # --- "streets" overlay: independent checkbox, always above the active shape layer ---
    # A single-level HierarchyMap must still cover the *full* [0, 25] zoom
    # range on its own (see `_level_zoom_bands`'s docstring). Streets are
    # invisible below `street_min_zoom` anyway (`edges_style_js` hides them
    # client-side), so tiling the *entire* metro's edge network (hundreds of
    # thousands of features) at every zoom down to 0 was pure waste -- it was
    # the dominant cost of the whole map build. A second, genuinely empty
    # level covers the low-zoom band instead (an empty GeoDataFrame tiles to
    # nothing almost instantly), and the real edge geometry is only ever
    # tiled for the zoom band it's actually shown at.
    if include_streets:
        gh_streets = GeoHierarchy(crs=4326)
        # A genuinely 0-row GeoDataFrame trips a geopandas edge case where
        # `.area`/`.length` on an empty GeoSeries come back with a `geometry`
        # dtype instead of float (breaking `GeoHierarchy.add_level`'s polars
        # conversion) -- a single real row sidesteps that while still being
        # negligible to tile (at most one tile touched per low zoom).
        edges_empty = edges_wgs84.iloc[:1].copy()
        gh_streets.add_level("edges_hidden", edges_empty, id_col="edge_id", agg=Max())
        gh_streets.add_level("edges", _level_frame(edges_wgs84, "edge_id"), id_col="edge_id", agg=Max())
        streets_map = HierarchyMap(
            gh_streets, levels=["edges_hidden", "edges"], tiles_dir=str(os.path.join(tiles_dir_rel, "streets")), use_pmtiles=use_pmtiles,
            extract_xyz=(renderer == "folium"),
        )
        # `layer_type="street_overlay"` (registry kind="line") -- without it,
        # MapLibre defaults every level to the "polygon"/fill kind, which
        # silently renders nothing for LineString edge geometry (a "fill" GL
        # layer only draws Polygon/MultiPolygon features).
        streets_map.configure_level(
            "edges_hidden", style_js=edges_style, popup_fields=[score_col],
            layer_type="street_overlay",
            maplibre_paint=_score_maplibre_paint("line", score_col, score_domain),
        )
        streets_map.configure_level(
            "edges", style_js=edges_style, popup_fields=[score_col],
            layer_type="street_overlay",
            maplibre_paint=_score_maplibre_paint("line", score_col, score_domain),
        )
        streets_map.set_resolution("edges_hidden", min_zoom=0, max_zoom=street_min_zoom - 1)
        streets_map.set_resolution("edges", min_zoom=street_min_zoom, max_zoom=25)
        if not skip_tile_build:
            with contextlib.chdir(out_dir):
                _use_external_writers(streets_map, "streets")
                streets_map.build(free_level_data=True)
                _trim_malloc()
    return special_level_names, streets_map


def _hexagon_circle_levels(_apply_zoom_bands: Callable, _level_frame: Callable, _popup_fields: Callable, _use_external_writers: Callable, default_circle_field:
        Optional[str], h3_by_resolution: Dict[int, gpd.GeoDataFrame], opacity_field_domains: Dict[str, tuple], out_dir: str, radius_field_domains: Dict[str, tuple],
        radius_field_domains_by_res: Dict[int, Dict[str, tuple]], renderer: str, resolutions: List[int], resolutions_levels: List[str], score_col: str, score_domain:
        Tuple[float, float], shape_popup_js: str, skip_tile_build: bool, tiles_dir_rel: str, use_pmtiles: bool, zoom_bands: Dict[str, tuple], empty: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
    """The hexagon and circle maps; ``empty``: the hexagons without people (:mod:`transitlos.map.empty_cells`)."""
    from .. import empty_cells
    from geohierarchy import Max
    from geohierarchy.core import GeoHierarchy
    from fancymaps.map.hierarchy import HierarchyMap
    # --- "hexagons" shape: h3 polygons colored/opacity'd by poly_style ---
    gh_hex = GeoHierarchy(crs=4326)
    for res in resolutions:
        gh_hex.add_level(f"h3_{res}", _level_frame(h3_by_resolution[res], "h3_cell"), id_col="h3_cell", agg=Max())
    hex_map = HierarchyMap(gh_hex, levels=resolutions_levels, tiles_dir=str(os.path.join(tiles_dir_rel, "hexagons")), use_pmtiles=use_pmtiles, extract_xyz=(renderer == "folium"))
    for res in resolutions if not skip_tile_build else ():
        if (more := empty_cells.extra_rows(h3_by_resolution[res], empty, res)) is not None:
            hex_map.extra_rows[f"h3_{res}"] = more
    for res in resolutions:
        hex_map.configure_level(
            f"h3_{res}",
            style_js=_polygon_style_js(score_domain, opacity_field_domains, res=res),
            popup_fields=_popup_fields(h3_by_resolution[res], res),
            popup_js=shape_popup_js,
            maplibre_paint=_score_maplibre_paint("polygon", score_col, score_domain, no_outline=True),
        )
    _apply_zoom_bands(hex_map, resolutions_levels, zoom_bands)
    if not skip_tile_build:
        # Build + free hexagons' tiles NOW, before "circles" duplicates the
        # same per-resolution attribute data (just with centroid geometry
        # instead of polygons) into a second `GeoHierarchy`. Real 2026-08-26
        # Boston OOM fix: this function used to construct EVERY shape's full
        # `GeoHierarchy` (hexagons, circles, census, streets -- each a full
        # Polars copy of every attribute column, per level) before tiling
        # ANY of them (the old single `multi.build()` call at the bottom),
        # so peak memory was the SUM of every shape's full data, not the max
        # of any one -- and Boston's res-11 grid alone is ~0.9GB per copy,
        # doubled immediately by "circles" duplicating it. Tiling and
        # freeing (`free_level_data=True`, see `HierarchyMap.build`'s
        # docstring) each shape as soon as it's configured, before the next
        # shape's construction even starts, keeps at most one shape's data
        # resident at a time instead of all of them.
        with contextlib.chdir(out_dir):
            _use_external_writers(hex_map, "hexagons")
            hex_map.build(free_level_data=True)
            _trim_malloc()

    # --- "circles" shape: same resolutions, centroid points sized by a selectable field ---
    # Circles are drawn from the hexagon tiles (an icon at each cell's centre), so they have no tile set of their own.
    gh_circ = GeoHierarchy(crs=4326)
    for res in resolutions:
        gh_circ.add_level(f"h3_{res}", _level_frame(h3_by_resolution[res], "h3_cell"), id_col="h3_cell", agg=Max())
    circ_map = HierarchyMap(
        gh_circ, levels=resolutions_levels, tiles_dir=str(os.path.join(tiles_dir_rel, "hexagons")), use_pmtiles=use_pmtiles,
        extract_xyz=(renderer == "folium"),
    )
    circ_map.symbol_source_group = "hexagons"
    # Res 7 stays drawn (overzoomed, no extra tiling) underneath the finer
    # levels, so where res 9/11 don't exist (low-density / no-transit areas)
    # high zoom still shows res 7 instead of a gap.
    # 2026-10 (explicit user request): strict zoom bands -- only the H3 resolution of the current zoom band is drawn. The old
    # res-7 "backdrop" (a layer widened to zoom 24 under the finer ones) showed coarse hexagons at the same time as fine ones.
    if STRICT_ZOOM_BANDS is False and 7 in resolutions and any(r > 7 for r in resolutions):
        circ_map.set_fallback_level("h3_7")
        hex_map.set_fallback_level("h3_7")
    for res in resolutions:
        _res_radius_domains = radius_field_domains_by_res.get(res) or radius_field_domains
        circ_map.configure_level(
            f"h3_{res}",
            style_js=_circle_style_js(score_domain, _res_radius_domains, opacity_field_domains, res=res),
            popup_fields=_popup_fields(h3_by_resolution[res], res),
            popup_js=shape_popup_js,
            # Circles render at a fixed pixel radius (up to 18px) client-side, unlike a
            # polygon's geometry -- the default 2% tile buffer can be far fewer pixels
            # than that at high zoom, clipping circles right at tile edges. A much
            # bigger buffer keeps a copy of near-edge points in neighboring tiles too.
            buffer_frac=0.15,
            # Point geometry -- must be "circle" kind, or MapLibre's default
            # "polygon"/fill kind silently renders nothing (fill layers only
            # draw Polygon/MultiPolygon features).
            layer_type="circle",
            feature_filter=["has", "population"] if "population" in h3_by_resolution[res] else None,   # an empty hexagon has no circle
            maplibre_paint=_score_maplibre_paint(
                "circle", score_col, score_domain,
                radius_field_domains=_res_radius_domains,
                default_circle_field=default_circle_field,
                circle_max_radius=_circle_max_radius_for_res(res),
            ),
        )
    _apply_zoom_bands(circ_map, resolutions_levels, zoom_bands)
    named_maps = {"hexagons": hex_map, "circles": circ_map}
    return named_maps


#: always in the tiles: what the circles are sized by
_DENSITIES = ("pop_workplaces_density", "workplaces_and_population_density", "population_density", "pop_density")


def _choose_fields(circle_fields: Optional[List[str]], finest: gpd.GeoDataFrame, h3_by_resolution: Dict[int, gpd.GeoDataFrame], opacity_fields: Optional[List[str]],
        resolutions: List[int], score_col: str) -> Tuple[Optional[List[str]], Optional[str], Dict[str, tuple], Optional[List[str]], Dict[str, tuple], Dict[int, Dict[str, tuple]]]:
    """The columns that colour and size the map, with their domains."""
    # ONE canonical (count_fields, share_fields) split, computed once from
    # `finest` and reused verbatim by every count-type selector
    # (circle-size, distribution main/overlay) and every share-type selector
    # (opacity-by, regression, ANOVA) via `_stats_field_candidates`/
    # `_stats_count_fields` below, which are now thin wrappers around this
    # same split rather than independent re-derivations. Real bug fixed
    # 2026-09-07 (live report, Beersheba): `circleFieldSelect` vs.
    # `distMainSelect`, and `opacitySelect` vs. `regFieldSelect`, each built
    # their own field list from scratch -- close but not identical, since
    # e.g. CS_transitLOS's `_apply_map_field_policy` used to patch
    # `_stats_count_fields` alone to sneak `population` back in for the
    # distribution tab without doing the same for `circle_fields`, and
    # `opacity_fields` applied an extra census-polygon-presence filter (see
    # its own comment below) that `regression_fields` never did. Building
    # this ONE pair up front removes the possibility of the two drifting.
    _all_candidates = _numeric_field_candidates(finest, extra_exclude=[score_col])
    _all_candidates = _drop_identical_fields(_all_candidates, finest)
    _canonical_count_fields = absolute_fields(_all_candidates)
    _canonical_share_fields = relative_fields(_all_candidates)
    # The WorldPop-vs-census differences (city science maps) are selectable in EVERY column selector: circle size, opacity,
    # regression / census / distribution, place-rank weight.
    _wp_diff = [c for c in _WORLDPOP_DIFF_FIELDS if c in finest.columns and finest[c].notna().any()]
    _canonical_count_fields = list(_canonical_count_fields) + [c for c in _wp_diff if c not in _canonical_count_fields]
    _canonical_share_fields = list(_canonical_share_fields) + [c for c in _wp_diff if c not in _canonical_share_fields]
    if circle_fields is None:
        # 2026-09-05, explicit user request: "circle size by only allow
        # count columns" -- a circle's AREA already encodes magnitude
        # (bigger circle = more of X), so sizing it by a count (population,
        # jobs, households, ...) is the natural fit; a relative/density
        # field is better expressed by opacity/color instead (see
        # `opacity_fields` below), which is what this swaps to. See
        # `is_relative_field`/`absolute_fields` for the naming-convention
        # rule this filters on.
        # 2026-11-10, explicit user request: share / rate columns are selectable for the circle size too (counts first, then the relative columns).
        circle_fields = list(_canonical_count_fields) + [c for c in _canonical_share_fields if c not in _canonical_count_fields]
        if "population" in finest.columns and "population" not in circle_fields:
            circle_fields.insert(0, "population")
    if opacity_fields is None:
        # 2026-09-05, explicit user request: "opacity by only allow
        # relative or density columns" -- the complement of `circle_fields`
        # above, computed independently (not derived FROM circle_fields
        # anymore, since that now holds counts instead of relative fields).
        # 2026-11-13, explicit user request: "opacity by should show count columns and not share columns" (each H3 resolution
        # normalises by its own value range, geohierarchy's __shapeOpacityExpr)
        # 2026-12-10, explicit user request (reverses 2026-11-13): "opacity by" lists every RELATIVE column -- shares, rates, means, anything per person / per km2 / per m2, not
        # the counts (a count measures how big a cell is, a relative column what is in it); the dropdown is ordered by influence and has a text filter (col_select, custom_select_js)
        opacity_fields = list(_canonical_share_fields)
        # 2026-08-25 -> 2026-09-07: this dropdown used to be further
        # restricted to fields present on EVERY census level's own
        # GeoDataFrame (not just the h3 grid), because `opacitySelect` is
        # ONE GLOBAL dropdown shared by every shape (hexagons, circles, AND
        # census polygons -- see `__shapeLayerIdTypes` in
        # `fancymaps.map.maplibre`) and a field absent from a
        # census polygon's own tiled properties makes `['get', field]`
        # return `null` there, so `coalesce` (see `__shapeOpacityExpr`'s own
        # null-safety comment) falls back to the domain minimum for every
        # census feature -- a uniform, value-independent opacity on that
        # shape only, even though the SAME field genuinely varies on
        # hexagons/circles.
        #
        # Per explicit user request ("in all share column selectors such as
        # regression, opacity by show exactly the same column list"),
        # `opacity_fields` is now the same canonical `share_fields` list
        # `regression_fields` uses -- no census-presence filtering. The
        # tradeoff above still applies (a handful of h3-only share/density
        # fields degrade to a flat minimum opacity specifically while the
        # census shape is active), but it degrades gracefully (documented
        # coalesce fallback, not an error) and is preferred over the
        # dropdowns silently disagreeing with each other.

    # Percentile-clipped (not true min/max) for the same reason as
    # `opacity_field_domains` below: a few extreme outliers otherwise stretch
    # the domain so far that every "typical" value maps into a narrow sliver
    # of the 3-18px radius range, killing visible size contrast between them.
    radius_field_domains = {f: _percentile_domain(finest[f], 5, 99.5) for f in circle_fields if f in finest.columns}   # p99.5: at p95 every dense cell sat at the largest size and cities merged into one carpet
    # Per-resolution domains (2026-09-04, user report: "the circle size
    # legend should update with zoom"). `radius_field_domains` above is
    # computed ONCE from `finest` and reused identically at every zoom level
    # -- a coarse resolution's per-cell values (e.g. population summed over
    # a huge res-5 hexagon) are on a completely different scale than the
    # finest resolution's, so every coarse-zoom circle rendered near the
    # domain's max (always maxed-out-looking) regardless of its real
    # relative size at that zoom. Each resolution gets its own
    # percentile-clipped domain from its OWN data here, used both for the
    # actual per-resolution circle-radius paint (Folium's per-level
    # `_circle_style_js` closure and MapLibre's per-level static
    # `_score_maplibre_paint`, both already configured per resolution in the
    # loop below) and for the live legend text (`_control_panel_js`'s
    # `__updateCircleLegend`, which picks the domain matching the map's
    # current zoom via `circle_zoom_bands`).
    radius_field_domains_by_res: Dict[int, Dict[str, tuple]] = {
        res: {f: _percentile_domain(h3_by_resolution[res][f], 5, 99.5) for f in circle_fields if f in h3_by_resolution[res].columns}
        for res in resolutions
    }
    opacity_field_domains = {f: _percentile_domain(finest[f], 15, 85) for f in opacity_fields if f in finest.columns}
    # Same default-field choice `_inject_controls_into_saved_html` uses for
    # Folium's "Circle size by" dropdown -- computed here too so MapLibre's
    # static circle-radius paint (`_score_maplibre_paint`) can size circles
    # by the same field instead of a flat radius.
    default_circle_field = next((f for f in _DEFAULT_CIRCLE_FIELDS if f in circle_fields), None) or _preferred_density_field(circle_fields) or (circle_fields[0] if circle_fields else None)   # a COUNT by default (relative columns joined the list on 2026-11-10)
    return circle_fields, default_circle_field, opacity_field_domains, opacity_fields, radius_field_domains, radius_field_domains_by_res


def _prepare_build(census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], h3_by_resolution: Dict[int, gpd.GeoDataFrame], include_development: bool, out_html: str,
        stats_by_area: Optional[Dict[str, gpd.GeoDataFrame]], tiles_dir: str) -> Tuple[gpd.GeoDataFrame, bool, bool, str, str, List[int], Tuple[float, float], bool, str]:
    """Folders, resolutions and what the inputs offer."""
    out_html_abs = os.path.abspath(out_html)
    out_dir = os.path.dirname(out_html_abs) or "."
    os.makedirs(out_dir, exist_ok=True)
    tiles_dir_abs = os.path.abspath(tiles_dir)
    os.makedirs(tiles_dir_abs, exist_ok=True)
    tiles_dir_rel = os.path.relpath(tiles_dir_abs, start=out_dir)

    resolutions = sorted(h3_by_resolution)
    global _TWIN_COLUMNS
    _TWIN_COLUMNS = {c for gdf in h3_by_resolution.values() for c in gdf.columns} | {c for gdf in (census_by_level or {}).values() for c in gdf.columns}
    finest = h3_by_resolution[resolutions[-1]]
    score_domain = (0.0, 100.0)   # level of service and stop score are 0-100 scales: the colours and both legends run over the whole range
    has_census = bool(census_by_level)
    # 2026-09-22, explicit user request: the development ("more housing" /
    # "more transit") overlay must always be drawn from h3 resolution-7
    # cells -- the same resolution `equity_flag` is computed at
    # (`params.stats_h3_resolution`) -- never from census polygons, even
    # when a `development_gdf` (census-derived) is available. The old
    # census-geometry-preferred path is intentionally unused below.
    has_development_gdf = False
    show_development = include_development and any("equity_flag" in gdf.columns for gdf in h3_by_resolution.values())
    return finest, has_census, has_development_gdf, out_dir, out_html_abs, resolutions, score_domain, show_development, tiles_dir_rel


def _level_helpers(external_tile_writers: Optional[Dict[tuple, Any]], score_col: str, skip_tile_build: bool) -> Tuple[Callable, Callable, Callable, Callable, Callable, Callable]:
    """Popup fields, id, zoom band, level frame and tile writer helpers of one build."""
    def _lean_fields_for(gdf: gpd.GeoDataFrame, fields: list[str]) -> list[str]:
        from . import census_attrs as _ca
        try:
            from ..col_select import template_columns
            tmpl = list(dict.fromkeys(template_columns(list(gdf.columns), True)[0] + template_columns(list(gdf.columns), False)[0]))
        except Exception:
            tmpl = []
        pc = [c for c in _POPULATION_COLUMN_CANDIDATES if c in gdf.columns]
        dens = next((c for c in ("pop_density", "population_per_km2_buffer_1km", "population_per_km2", "population_density") if c in gdf.columns), None)
        return _ca.lean_fields(gdf, fields, [score_col, "equity_flag", "h3_cell", *tmpl, *pc, *_DENSITIES], score_col, pc[0] if pc else None, dens)

    def _popup_fields(gdf: gpd.GeoDataFrame, res: Optional[int] = None) -> list[str]:
        # Every numeric column (all census variables + the access value) --
        # not just circle_fields -- so clicking any hexagon/circle/census
        # shape shows the full picture, per the "click to see all census
        # variables and the access value" requirement.
        fields = [score_col]
        for extra in _numeric_field_candidates(gdf):
            if extra not in fields:
                fields.append(extra)
        # Force population back into the tile's own property set regardless
        # of `_FIELD_EXCLUDE` -- see `_POPULATION_COLUMN_CANDIDATES`'s
        # docstring. The popup's fixed header row always needs a real
        # population figure to sit next to `pop_density`; without this, a
        # study that excludes `population` from the four dropdown selectors
        # (CS_transitLOS's `_apply_map_field_policy`) also silently drops it
        # from every tile, leaving `pop_density` real but `population` null
        # in every popup.
        for cand in _POPULATION_COLUMN_CANDIDATES:
            if cand in gdf.columns and cand not in fields:
                fields.append(cand)
        # `pop_density`'s duplicate-of-a-real-source-column removal (2026-09-01
        # user report) now happens once, centrally, in
        # `_numeric_field_candidates` itself -- inherited here for free since
        # `fields` above is seeded from it, rather than re-applied per call site.
        if res is not None:
            # Every H3 level carries a lean property set in its tiles: what the page needs to draw and filter (score, population, the
            # simplified census, the equity flag) and 10 more columns most correlated with the level of service and 10 with the density. A click reads the full row from the
            # statistics data (or the res-9 popup files).
            fields = _lean_fields_for(gdf, fields)
        return fields + ["landuse"] if "landuse" in gdf.columns else fields   # the one text column the tiles carry

    def _id_col(gdf: gpd.GeoDataFrame) -> str:
        for cand in ("geo_id", "GEOID", "geoid"):
            if cand in gdf.columns:
                return cand
        return "geo_id"

    def _with_id(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        if any(c in gdf.columns for c in ("geo_id", "GEOID", "geoid")):
            return gdf
        gdf = gdf.reset_index(drop=True).copy()
        gdf["geo_id"] = gdf.index
        return gdf

    def _apply_zoom_bands(hmap: Any, levels: List[str], bands: Dict[Hashable, tuple]) -> None:
        # Explicit bands for every level (not auto-assignment): `HierarchyMap`'s
        # zoom-banding requires all levels to jointly *partition* [0, 25] with zero
        # gaps/overlaps, and its auto-assignment doesn't correctly account for
        # multiple independently-built HierarchyMaps sharing the same zoom range.
        for level, (lo, hi) in bands.items():
            if level in levels:
                hmap.set_resolution(level, min_zoom=lo, max_zoom=hi)

    def _level_frame(gdf: gpd.GeoDataFrame, id_col: str) -> gpd.GeoDataFrame:
        """The frame a level is handed to ``add_level`` (only id and geometry on the page-only path)."""
        if not skip_tile_build:
            return gdf
        if gdf.geometry.name not in gdf.columns:
            return gdf
        keep = [c for c in (id_col, gdf.geometry.name) if c in gdf.columns]
        # `.copy()` because `add_level` mutates the frame it is given (it
        # appends its own id/area/length/bounds/centroid columns); handing it
        # a bare slice of the caller's grid would write through to it.
        return gdf[keep].copy()

    def _use_external_writers(hmap: Any, kind: str) -> None:
        for (k, lvl), fn in (external_tile_writers or {}).items():
            if k == kind and lvl in hmap.levels:
                hmap.external_tile_writers[lvl] = fn

    return _popup_fields, _id_col, _with_id, _apply_zoom_bands, _level_frame, _use_external_writers


def build_city_map(
    h3_by_resolution: Dict[int, gpd.GeoDataFrame],
    edges_gdf: gpd.GeoDataFrame,
    tiles_dir: str,
    out_html: str,
    score_col: str = "level_of_service",
    street_min_zoom: int = 14,
    census_by_level: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    circle_fields: Optional[List[str]] = None,
    opacity_fields: Optional[List[str]] = None,
    stats_by_area: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    is_us: bool = False,
    stops_chunks: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    routes_chunks: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    stops_gdf: Optional[gpd.GeoDataFrame] = None,
    routes_gdf: Optional[gpd.GeoDataFrame] = None,
    region: str = "global",
    skip_tile_build: bool = False,
    external_tile_writers: Optional[Dict[tuple, Any]] = None,
    force_development_tiles: bool = False,
    force_census_tiles: bool = False,
    stats_scope_cfg: Optional[dict] = None,
    development_gdf: Optional[gpd.GeoDataFrame] = None,
    use_pmtiles: bool = True,
    renderer: str = "maplibre",
    enable_place_comparison: bool = False,
    downloads_manifest: Optional[dict] = None,
    share_source_map: Optional[Dict[str, Tuple[str, str]]] = None,
    country: Optional[str] = None,
    special_levels: Optional[Dict[str, gpd.GeoDataFrame]] = None,
    special_level_labels: Optional[Dict[str, str]] = None,
    include_streets: bool = True,
    include_development: bool = True,
    empty_cells: Optional[pd.DataFrame] = None,
) -> str:
    """Build and save one city's transit-LOS map (`include_streets` / `include_development` = False: no street / development layer).

    Args:
        h3_by_resolution: Mapping of H3 resolution -> GeoDataFrame (h3
            polygon geometry + `score_col`, optionally `equity_flag` and any
            number of other numeric columns). One `HierarchyMap` level
            (`"h3_{res}"`) is created per entry, zoom-banded so only one
            resolution renders at a time. Every column present is shown in
            the click popup (all census variables + the access value).
        edges_gdf: Street-edges GeoDataFrame with `score_col`, its own
            independently togglable overlay layer, rendered only at
            `street_min_zoom` and above and always above the active shape
            layer.
        tiles_dir: Directory vector tiles are written to.
        out_html: Output map HTML path.
        score_col: Column name colored (red-yellow-green) on every level.
        street_min_zoom: Minimum zoom streets become visible at.
        census_by_level: Optional mapping of census level name -> GeoDataFrame
            with the same geometry/score/field conventions as
            `h3_by_resolution`, in coarse-to-fine order (e.g. `county`,
            `tract`, `blockgroup`, `block` -- there is no true national
            boundary in the available Census geometry schema, so `county`
            stands in as the coarsest/"country"-scale level). Only passed
            for cities with census data; when given, a third `"census"`
            shape option (itself multi-resolution, zoom-banded exactly like
            the h3 levels) is exposed. GeoDataFrames should carry a unique
            per-row identifier; if none of `("geo_id", "GEOID", "geoid")` is
            present the DataFrame index is used.
        circle_fields: Numeric columns selectable in the "Circle size by"
            dropdown. Defaults to every numeric, non-identifier column found
            on the finest H3 resolution's GeoDataFrame.
        opacity_fields: Numeric columns selectable in the "Opacity by"
            dropdown (affects hexagons/circles/census, never streets).
            Defaults to the same list as `circle_fields`.
        stats_by_area: Optional `{"metro": gdf, "core": gdf}` (the
            `stats_h3_resolution` grid, already split) powering the
            bottom-left stats panel (distribution / regression / ANOVA
            tabs). Omit to skip the stats panel entirely.
        is_us: Whether `stats_by_area`/`h3_by_resolution` grids carry US
            Census `acs_*` columns.
        development_gdf: Optional polygon GeoDataFrame (e.g. census block
            groups) with an `equity_flag` column to draw the development-
            opportunity overlay on directly, instead of the H3-hexagon
            fallback built from `h3_by_resolution`. Any per-row identifier
            column named `GEOID`/`geo_id`/`geoid` is used as the tile
            feature key; the DataFrame index is used otherwise. Building
            straight from this (when the caller has it) instead of building
            H3 tiles and overwriting them afterward avoids writing millions
            of tiles that get immediately discarded -- see this function's
            own development-overlay section for why that two-phase dance
            existed and why it's no longer needed.
        stops_gdf: Optional stop-level GeoDataFrame (point geometry) with a
            `mode_category` column (`"bus"`/`"tram"`/`"rail"`) and a
            `stop_score` column, plus any other columns to show in each
            stop's click popup. Rendered as clustered, emoji markers
            (clustering at low zoom, individual stops once zoomed in),
            colored by `stop_score` on a blue scale -- a genuinely different
            rendering path from every other layer (real Leaflet markers via
            Leaflet.markercluster, not vector tiles), since clustering and
            arbitrary marker content aren't something vector-tile canvas
            styling can do. Omit to skip the stops layer entirely.
        routes_gdf: Optional route-level GeoDataFrame -- one Line/
            MultiLineString feature per route -- as produced by
            `transitlos.map.routes.build_route_lines`, with `route_label`,
            `mode` (`"bus"`/`"tram"`/`"rail"`), `color` and `text_color`
            columns. Rendered as a client-side polyline overlay (not vector
            tiles: it's hundreds of features, and its per-mode zoom gating
            and checkbox toggling would otherwise need a tile rebuild to
            change), one togglable `L.layerGroup` per mode, each visible
            only at/above `ROUTE_MODE_MIN_ZOOM[mode]`. Also supplies the
            per-route color/text-color lookup that stop popups and the
            on-map "routes" annotation use for their route badges; without
            it those badges fall back to `MODE_FALLBACK_COLOR`. Omit to skip
            the transit-lines overlay entirely.
        region: `transitlos.scoring.REGIONS` key whose parameters power the
            stats panel's "Discretization" tab (speed_score/frequency_score/
            reliability_score/walk_decay curve shapes) -- should match
            whatever region was actually used to compute this city's
            `stop_score`/`level_of_service` columns, so the tab reflects the
            parameters genuinely behind the map's own data, not a mismatched
            default. Only affects that one tab; every other layer/score is
            unaffected by this value.
        external_tile_writers: Optional `{(map_kind, level_name): writer}` for levels whose tiles are written
            externally, e.g. one state at a time for continent-scale levels (`map_kind` is one of
            "hexagons", "circles", "census", "special", "streets"); see `HierarchyMap.external_tile_writers`.
            Those levels' frames only supply schema/domains; their geometry is never tiled in-process.
        skip_tile_build: If True, skip regenerating vector tiles entirely
            and reuse whatever already exists on disk under `tiles_dir`
            (added 2026-08-12, for fast HTML/JS/CSS-only iteration). Tile
            generation is by far the most expensive part of this function
            (tens of minutes on a real city); nothing about a stop popup's
            HTML, a legend's CSS, an opacity slider, or the stats panel's JS
            depends on the tile *contents* (geometry/properties baked into
            the `.pbf` files) at all -- only on this function's own
            Python-generated wrapper HTML/JS, which this always regenerates
            regardless of this flag. Only set this when you know the
            underlying data (`h3_by_resolution`/`edges_gdf`/`census_by_level`
            /styling *fields*) hasn't changed since tiles were last built --
            if it has, the map will render stale or missing data using the
            new wrapper's styling logic.
        empty_cells: Hexagons without people to draw (:mod:`transitlos.map.empty_cells`).
        enable_place_comparison: Whether the stats panel's "Place rank" tab
            (cross-city, population-weighted median level_of_service, ranked
            across the `CS_transitLOS` multi-city roster -- see
            `CS_PLACE_MANIFEST` in `_stats_panel_js`) is shown at all.
            Defaults to False: it only makes sense for a map that is
            genuinely one of that roster's cities, where the sibling
            `../<city>/results/summary.json` fetches it performs actually
            resolve. A standalone study map outside `CS_transitLOS/` (e.g.
            `TransitLOSStudies/boston_city`) isn't in the manifest, so
            leaving this on there just fires a batch of always-404 fetches
            on open with no way for the tab to ever populate -- pass True
            only from a caller that knows this map lives at
            `CS_transitLOS/<city>/map.html`. When False, the tab (and its
            button) don't render at all; "Distribution" becomes the default
            active tab instead. Applies to both renderers.
        use_pmtiles: If True (default), generate and use PMTiles (.pmtiles)
            format for vector tiles. PMTiles are single-file archives that are
            faster to generate and easier to host. If False, use legacy XYZ
            PBF directory structure for backward compatibility.
        renderer: "maplibre" (default) or "folium". MapLibre reads the
            .pmtiles written by the tile build directly -- no XYZ/pbf
            extraction step -- and gives fast base-layer parity (per-level
            coloring, popups, hover, layer switcher) but NOT the scenario
            editor or stats panel. Pass "folium" to get the full
            Leaflet-based editor (route drawing, grade-separation paint,
            live recolor, Distribution/Regression/ANOVA tabs) -- Folium's
            editor still requires XYZ PBF tiles internally (extracted from
            the same .pmtiles by `HierarchyMap.build()`), so it remains the
            slower path; a fully PMTiles-native Folium editor (via
            protomaps-leaflet) is not yet implemented.

    Returns:
        Absolute path to the saved HTML file.

    Note:
        `HierarchyMap` embeds `tiles_dir` verbatim into the browser-side
        Leaflet tile URL, so an absolute filesystem path would produce a
        `map.html` that only loads correctly if a web server happened to be
        rooted at `/`. `tiles_dir` is converted to a path *relative to
        `out_html`'s directory*, and tile-writing is done with the working
        directory temporarily switched to that same directory so on-disk
        tiles land exactly where the relative URL expects them.
    """
    # in place: the list is shared with the control panel module
    _ACTIVE_AREAS[:] = [a for a in ("metro", "core", "official", "municipality") if stats_by_area and a in stats_by_area] or ["metro", "core"]
    from fancymaps.map.hierarchy import MultiHierarchyMap

    finest, has_census, has_development_gdf, out_dir, out_html_abs, resolutions, score_domain, show_development, tiles_dir_rel = _prepare_build(census_by_level, h3_by_resolution, include_development, out_html, stats_by_area, tiles_dir)

    circle_fields, default_circle_field, opacity_field_domains, opacity_fields, radius_field_domains, radius_field_domains_by_res = _choose_fields(circle_fields, finest, h3_by_resolution, opacity_fields, resolutions, score_col)

    edges_wgs84 = edges_gdf.to_crs(4326) if edges_gdf.crs is not None else edges_gdf.copy()
    if "edge_id" not in edges_wgs84.columns:
        edges_wgs84 = edges_wgs84.reset_index(drop=True)
        edges_wgs84["edge_id"] = edges_wgs84.index

    _popup_fields, _id_col, _with_id, _apply_zoom_bands, _level_frame, _use_external_writers = _level_helpers(external_tile_writers, score_col, skip_tile_build)

    # Delegates to the page-level `__shapePopupHtml` (see `_shape_popup_js`)
    # rather than inlining the popup markup into every level's tile config:
    # the popup is pure presentation, so keeping it in the injected script
    # means it can be changed without touching (or rebuilding) tiles.
    shape_popup_js = (
        "function(properties) { return window.__shapePopupHtml ? "
        "window.__shapePopupHtml(properties) : ''; }"
    )
    # Census levels have no single H3 resolution to bake into the override
    # lookup (they're keyed by GEOID, not h3_cell) -- res=None here, which
    # makes `_h3_override_lookup_js` fall back to a bare `properties.h3_cell`
    # that's correctly always absent/no-op on census features. The h3/circle
    # hexagon levels below build their own per-resolution style string so the
    # override lookup's namespaced id key (`_h3_<res>_h3_cell`) matches the
    # actual property key on that level's tiles.
    poly_style = _polygon_style_js(score_domain, opacity_field_domains)
    edges_style = _edges_style_js(score_domain, street_min_zoom)

    resolutions_levels = [f"h3_{res}" for res in resolutions]
    # Each shape/overlay is now an independently built HierarchyMap (streets
    # and development are their own layers, not baked into every shape), so
    # each one partitions the *full* [0, 25] zoom range on its own.
    zoom_bands = _level_zoom_bands(resolutions_levels)
    # Nationwide maps (H3 res 3-5 present): a whole country is seen at zoom 3-5, where res 3 (~70 km cells) is far too coarse for the circle
    # and hexagon views -- res 4 from zoom 4, res 5 from zoom 5 (until res 7 takes over at 8); the circle layers then get their own bands
    # from the on-screen cell spacing (circle_bands.py).
    if {"h3_3", "h3_4", "h3_5"} <= set(zoom_bands) and zoom_bands["h3_5"][1] < 8:
        nxt = min((b for k, b in zoom_bands.items() if k not in ("h3_3", "h3_4", "h3_5")), key=lambda b: b[0], default=(8, 8))[0]
        zoom_bands.update({"h3_3": (0, 3), "h3_4": (4, 4), "h3_5": (5, nxt - 1)})

    # Coarser map zoom-band resolutions (h3_5/6/8/9/10) are deliberately built
    # from a resample that only keeps population/level_of_service (see
    # `_resample_h3(..., sum_cols=[])` in `code.pipeline`) -- Census columns
    # native only to the finest resolution can't "reach" those coarser levels,
    # which is expected (the map never reads Census fields off a coarse hex),
    # not a missing-config bug, so geohierarchy's warning about it is muted
    # for this whole hierarchy-construction + tile-build section.
    _warn_ctx = warnings.catch_warnings()
    _warn_ctx.__enter__()
    warnings.filterwarnings("ignore", category=UserWarning, module="geohierarchy.*")

    named_maps = _hexagon_circle_levels(_apply_zoom_bands, _level_frame, _popup_fields, _use_external_writers, default_circle_field, h3_by_resolution, opacity_field_domains, out_dir, radius_field_domains, radius_field_domains_by_res, renderer, resolutions, resolutions_levels, score_col, score_domain, shape_popup_js, skip_tile_build, tiles_dir_rel, use_pmtiles, zoom_bands, empty_cells)

    # --- "census" shape (only for cities with census data): coarsest-to-finest census geometry ---
    _census_levels_step(_apply_zoom_bands, _id_col, _level_frame, _popup_fields, _use_external_writers, _with_id, census_by_level, force_census_tiles, has_census, named_maps, opacity_field_domains, out_dir, poly_style, renderer, score_col, score_domain, shape_popup_js, skip_tile_build, tiles_dir_rel, use_pmtiles)

    special_level_names, streets_map = _extra_levels(_id_col, _level_frame, _popup_fields, _use_external_writers, _with_id, edges_style, edges_wgs84, include_streets, named_maps, out_dir, poly_style, renderer, score_col, score_domain, shape_popup_js, skip_tile_build, special_levels, street_min_zoom, tiles_dir_rel, use_pmtiles)

    overlay_maps, overlay_show = _street_overlay(_use_external_writers, development_gdf, force_development_tiles, h3_by_resolution, has_development_gdf, include_streets, out_dir, renderer, resolutions, score_col, show_development, skip_tile_build, streets_map, tiles_dir_rel, use_pmtiles)

    # 2026-09-05, explicit user request: "on all maps by default on startup
    # activate the circles view" -- "circles" (centroid points sized/colored
    # by a selectable field) is always built regardless of census
    # availability, so it's always a safe default (unlike the old
    # census-when-available/hexagons-otherwise choice below, kept only as
    # dead documentation of the prior behavior).
    default_shape = "circles"
    # Nationwide map (user, 2026-10): it opens on the census geometry, whose coarsest level is the STATE (counties, tracts, ... take
    # over as the user zooms in), so a zoomed-out view never loads more than 51 polygons; circles / hexagons only load their own cells
    # when the user switches to them.
    if stats_scope_cfg and "census" in named_maps:
        default_shape = "census"
    multi = MultiHierarchyMap(
        named_maps, default=default_shape, tiles_dir=None,
        overlay_hierarchy_maps=overlay_maps, overlay_show=overlay_show,
    )

    # The size / opacity drop-downs offer the columns the hexagon tiles carry (the lean set), so a choice never reads a missing property.
    _tile_cols = set.intersection(*[set(_popup_fields(h3_by_resolution[r], r)) for r in resolutions]) if resolutions else set()
    circle_fields = [f for f in circle_fields if f in _tile_cols or f == default_circle_field]
    opacity_fields = [f for f in opacity_fields if f in _tile_cols]
    _write_outputs_step(_warn_ctx, census_by_level, circle_fields, country, default_circle_field, default_shape, downloads_manifest, enable_place_comparison, h3_by_resolution, is_us, multi, opacity_field_domains, opacity_fields, out_dir, out_html_abs, radius_field_domains, radius_field_domains_by_res, region, renderer, resolutions, routes_chunks, routes_gdf, score_domain, share_source_map, show_development, special_level_labels, special_level_names, stats_by_area, stats_scope_cfg, stops_chunks, stops_gdf, zoom_bands)

    if stats_by_area:
        write_stats_data_json(out_html_abs, stats_by_area)
        if not stats_scope_cfg and 9 in (h3_by_resolution or {}):
            try:
                write_city_popup9(out_html_abs, h3_by_resolution[9], stats_by_area)
            except Exception as exc:  # noqa: BLE001   (the popup then reads the res-8 stats data)
                print(f"[map] res-9 popup files skipped: {exc!r}", flush=True)

    return out_html_abs


