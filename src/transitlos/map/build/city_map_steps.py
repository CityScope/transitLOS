"""Steps of ``build_city_map``."""
from __future__ import annotations

from typing import Any, Optional, Callable, List, Dict, Tuple
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import geopandas as gpd
import contextlib
import json
import os
from ..pop_chunks import POP_CHUNK_DEG, POP_CHUNK_DIRNAME
from .download_panel import (
    _inject_maplibre_download_panel_into_saved_html,
)
from .editor import (
    _inject_maplibre_editor_into_saved_html,
    load_edit_params,
)
from .fields import (
    _stats_count_fields,
    _stats_field_candidates,
    field_label,
)
from .inject import (
    _inject_controls_into_saved_html,
    _inject_maplibre_legend_into_saved_html,
    _inject_maplibre_topbar_into_saved_html,
)
from .lazy_chunks import (
    _inject_maplibre_stops_routes_into_saved_html,
)
from .stats_panel import (
    _inject_maplibre_stats_panel_into_saved_html,
)
from .styles import (
    _circle_legend_by_res,
    _development_style_js,
    _polygon_style_js,
    _score_maplibre_paint,
)
from .zoom_levels import (
    CENSUS_LIVE_RECOLOR_LEVEL,
    STRICT_ZOOM_BANDS,
    _level_zoom_bands,
)
from .city_map_io import _trim_malloc
from typing import Sequence
from . import census_attrs as _lean
from ..route_editor import route_editor


def _configure_census_levels(_apply_zoom_bands: Callable, _id_col: Callable, _level_key: Callable, _popup_fields: Callable, _use_external_writers: Callable, _with_id:
        Callable, census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], census_level_names: List[str], census_level_names_real: List[str], census_map: Any,
        census_zoom_bands: Dict[str, tuple], force_census_tiles: bool, opacity_field_domains: Dict[str, tuple], out_dir: str, poly_style: str, score_col: str,
        score_domain: Tuple[float, float], shape_popup_js: str, skip_tile_build: bool) -> None:
    """Style, zoom bands and tiles of every census level."""
    for name in census_level_names:
        key = _level_key(name)
        gdf = census_by_level[key]
        # Item 6 (2026-08-16): only `CENSUS_LIVE_RECOLOR_LEVEL` ships the
        # GEOID<->h3-cell chunks (`transitlos.map.pop_chunks`) a live
        # style needs -- other levels (tract/county) keep the old no-op
        # `poly_style`, documented followup in that function's docstring.
        if key == CENSUS_LIVE_RECOLOR_LEVEL:
            id_col_this = _id_col(_with_id(gdf.to_crs(4326)))
            id_key_js = json.dumps(f"_census_{key}_{id_col_this}")
            level_style = _polygon_style_js(
                score_domain, opacity_field_domains,
                census_id_expr=f"properties[{id_key_js}]",
            )
        else:
            level_style = poly_style
        fields = _popup_fields(gdf)
        if True:   # every census level has lean tiles; the other columns are read when a polygon is clicked
            # the finest level of a big census: the tiles keep the most informative columns, the others are read when a polygon is clicked (census_attrs)
            try:
                from ..col_select import template_columns
                tmpl = list(dict.fromkeys(template_columns(list(gdf.columns), True)[0] + template_columns(list(gdf.columns), False)[0]))   # the simplified census, of the US template and of the others
            except Exception:
                tmpl = []
            from .fields import _POPULATION_COLUMN_CANDIDATES as _pc
            idc = _id_col(_with_id(gdf))
            dens = next((c for c in ("pop_density", "population_per_km2_buffer_1km", "population_per_km2", "population_density") if c in gdf.columns), None)
            keep = _lean.lean_fields(gdf, fields, [score_col, "equity_flag", *tmpl, *_pc], score_col, next((c for c in _pc if c in gdf.columns), None), dens)
            if name not in _lean.BLOCK_TIER and ((not skip_tile_build) or force_census_tiles or not (os.path.isfile(os.path.join(out_dir, "results", "census_attrs", "index.json")))):   # blocks: no files (too many), their popup shows the next coarser level
                _lean.write_attr_buckets(_with_id(gdf), idc, [f for f in fields if f not in keep], out_dir, name)
            fields = keep
        census_map.configure_level(
            name, style_js=level_style, popup_fields=fields,
            popup_js=shape_popup_js,
            maplibre_paint=_score_maplibre_paint("polygon", score_col, score_domain),
        )
    _apply_zoom_bands(census_map, census_level_names_real, census_zoom_bands)
    # 2026-09-01: widens the second-finest level's zoom band down to
    # render under the finest level at EVERY zoom -- wanted for a real
    # coverage hole (Mexico: block data exists but blockgroup polygons
    # don't, so blockgroup fills the gap). 2026-09-07 bug fix (live
    # Hamburg report): when the finest level is `census_grid` (a real,
    # wall-to-wall 100m Zensus raster -- see `_germany_grid_census_loader`),
    # any area it doesn't cover is genuinely no-data, not a polygon
    # coverage gap -- applying the same fallback there made municipality
    # (Gemeinde) polygons visibly show through underneath the grid at
    # its own high-zoom band, which is the opposite of what a raster's
    # "no data" should look like.
    if STRICT_ZOOM_BANDS is False and len(census_level_names_real) >= 2 and census_level_names_real[-1] != "census_grid":
        census_map.set_fallback_level(census_level_names_real[-2])
    if (not skip_tile_build) or force_census_tiles:  # the latter: rebuild only the census levels that have no external writer
        with contextlib.chdir(out_dir):
            _use_external_writers(census_map, "census")
            census_map.build(free_level_data=True)
            _trim_malloc()


def _census_levels_step(_apply_zoom_bands: Callable, _id_col: Callable, _level_frame: Callable, _popup_fields: Callable, _use_external_writers: Callable, _with_id: Callable, census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], force_census_tiles: bool, has_census: bool, named_maps: Dict[str, Any], opacity_field_domains: Dict[str, tuple], out_dir: str, poly_style: Any, renderer: str, score_col: str, score_domain: Tuple[float, float], shape_popup_js: Any, skip_tile_build: bool, tiles_dir_rel: str, use_pmtiles: bool) -> None:
    """Census levels step (a step of ``build_city_map``)."""
    from geohierarchy import Max
    from geohierarchy.core import GeoHierarchy
    from fancymaps.map.hierarchy import HierarchyMap
    if has_census:
        census_levels_sorted = list(census_by_level)  # caller-provided coarse -> fine order

        # No synthetic gap-fill (removed 2026-08-30 per explicit user
        # request: "the intended behaviour is just census geometries and no
        # weird rasterization for the census option" -- the coarsest
        # level's geometry used to be replaced with `coarsest -
        # union(finer)`, a SYNTHETIC residual shape covering the whole AOI,
        # always rendered). That stays gone: nothing here fabricates new
        # geometry.
        #
        # 2026-09-01 (live user report, Guadalajara): "sometimes there is
        # block data but blockgroups do not appear. Make sure as much as
        # possible of the AOI is covered with block or blockgroup data" --
        # Mexico's INEGI (like the US ACS) only publishes block/ageb
        # boundaries for urban localities (see
        # `pycensus.clients.inegi.inegi.loader`'s module docstring), so a
        # real coverage hole in the FINEST level is common and, at the
        # finest level's own zoom band, used to just show the basemap even
        # where the next-coarser level's REAL polygon does cover that spot.
        # Restoring `set_fallback_level` (not the geometry substitution
        # removed above) fixes this without synthesizing anything: it just
        # widens the second-finest real level's own zoom range down to 0
        # so it renders as a backdrop underneath every other level at every
        # zoom, including the finest level's band -- MapLibre's painter's
        # -algorithm z-order means it is only ever VISIBLE where a finer
        # level has no feature to draw on top of it, i.e. exactly a real
        # coverage gap. `census_level_names_real[-2]` (one step coarser
        # than finest) is the generic "block/blockgroup"-equivalent level
        # for any country -- ageb for Mexico, blockgroup for the US, etc.
        # Only set when there are at least 2 levels (n==1 has no coarser
        # level to fall back to).

        census_level_names_real = [f"census_{name}" for name in census_levels_sorted]
        census_level_names = census_level_names_real
        census_zoom_bands = _level_zoom_bands(census_level_names_real)
        # Germany's "grid" level is the real Zensus 2022 100m raster, rendered
        # as its own native 100m x 100m rectangles (no H3 resampling --
        # 2026-08-30, see `_germany_grid_census_loader` in pipeline.py) --
        # dense enough to read well before the zoom
        # `_level_zoom_bands`'s linear weighting reserves for it as the single
        # finest census level (its min_zoom otherwise lands in the low-to-mid
        # 20s). Pull its band a few zoom levels earlier, taking the difference
        # from the next-coarsest level's band so the [0, 25] partition this
        # `HierarchyMap` requires stays gapless (see `_level_zoom_bands`'s
        # docstring). No-op for every other country (no "census_grid" level).
        if "census_grid" in census_zoom_bands and len(census_level_names_real) > 1:
            grid_lo, grid_hi = census_zoom_bands["census_grid"]
            earlier_lo = max(grid_lo - 4, 0)
            prev_level = census_level_names_real[census_level_names_real.index("census_grid") - 1]
            prev_lo, prev_hi = census_zoom_bands[prev_level]
            if earlier_lo > prev_lo:  # keep at least one zoom level for prev_level
                census_zoom_bands[prev_level] = (prev_lo, earlier_lo - 1)
                census_zoom_bands["census_grid"] = (earlier_lo, grid_hi)

        # Finest census level (blocks / secciones censales) shows one zoom level earlier.
        if len(census_level_names_real) > 1 and "census_tract" not in census_level_names_real:   # US zoom bands stay as they were
            fin = census_level_names_real[-1]
            prv = census_level_names_real[-2]
            f_lo, f_hi = census_zoom_bands[fin]
            p_lo, p_hi = census_zoom_bands[prv]
            if f_lo - 1 > p_lo:
                census_zoom_bands[fin] = (f_lo - 1, f_hi)
                census_zoom_bands[prv] = (p_lo, p_hi - 1)

        def _level_key(census_level_name: str) -> str:
            return census_level_name[len("census_"):]

        gh_census = GeoHierarchy(crs=4326)
        for name in census_level_names:
            gdf = _with_id(census_by_level[_level_key(name)].to_crs(4326))
            # `force_census_tiles` really builds these levels' tiles even on the page-only path, so they need their attribute columns.
            gh_census.add_level(
                name, gdf if force_census_tiles else _level_frame(gdf, _id_col(gdf)), id_col=_id_col(gdf), agg=Max()
            )
        census_map = HierarchyMap(
            gh_census, levels=census_level_names, tiles_dir=str(os.path.join(tiles_dir_rel, "census")), use_pmtiles=use_pmtiles,
            extract_xyz=(renderer == "folium"),
        )
        _configure_census_levels(_apply_zoom_bands, _id_col, _level_key, _popup_fields, _use_external_writers, _with_id, census_by_level, census_level_names, census_level_names_real, census_map, census_zoom_bands, force_census_tiles, opacity_field_domains, out_dir, poly_style, score_col, score_domain, shape_popup_js, skip_tile_build)

        named_maps["census"] = census_map


def _development_map(_use_external_writers: Callable, dev_gdf: gpd.GeoDataFrame, dev_level: str, out_dir: str, overlay_maps: Dict[str, Any], overlay_show: Dict[str,
        bool], renderer: str, resolve_dev_tiles: bool, score_col: str, tiles_dir_rel: str, use_pmtiles: bool) -> None:
    """The development overlay and its tiles."""
    from geohierarchy import Max
    from geohierarchy.core import GeoHierarchy
    from fancymaps.map.hierarchy import HierarchyMap
    gh_dev = GeoHierarchy(crs=4326)
    gh_dev.add_level(dev_level, dev_gdf, id_col="h3_cell", agg=Max())
    dev_map = HierarchyMap(
        gh_dev, levels=[dev_level], tiles_dir=str(os.path.join(tiles_dir_rel, "development")), use_pmtiles=use_pmtiles,
        extract_xyz=(renderer == "folium"),
    )
    dev_style = _development_style_js()
    # `native_zoom_range=(0, 12)`, not the default (native max capped
    # only at `MAX_NATIVE_TILE_ZOOM`=18): this overlay is a stable,
    # always-visible border -- content doesn't meaningfully change
    # between zoom 12 and 18 the way a genuinely detailed layer would --
    # so tiling it independently at every native zoom up to 18 was pure
    # waste (measured: 1,170,681 tile files for one 3,661-feature
    # census-blockgroup level). Leaflet.VectorGrid reuses zoom-12's
    # tiles (scaled) for every deeper display zoom, cutting native
    # zoom passes from 19 to 13 and -- more importantly -- removing
    # exactly the deepest zooms, which dominate total tile count (tile
    # count roughly quadruples per zoom level for full-AOI coverage).
    # The native MIN stays 0, unchanged: raising it would do the
    # opposite of what's wanted here -- a display zoom below the native
    # range forces Leaflet to fetch `4^(native_min - display_z)` tiles
    # to cover one screen, the exact blowup this session already
    # evaluated and rejected for the wide-band shape layers (see this
    # function's zoom-banding docstring). Narrowing only the max is the
    # safe direction: zooming in past native max reuses/upscales one
    # tile, it never multiplies fetches.
    dev_popup_fields = ["equity_flag", score_col]
    # 2026-09-22, explicit user request ("transparent fill colored
    # thick border"): MapLibre's `fill-outline-color` has no width
    # property -- it always renders at a fixed ~1px regardless of any
    # setting -- so a real THICK border needs a genuine `line` layer,
    # not a `fill` layer's outline. `"development_overlay"` (registered
    # in `fancymaps.layers.registry`, `kind="line"`) was already
    # defined for exactly this ("stroke-only border overlay flagging a
    # categorical condition... transparent otherwise") but never
    # actually wired up anywhere -- passing it here (plus a real
    # `maplibre_paint`) replaces the flat `#3388ff` fill-layer fallback
    # `_sources_and_layers` used for any unstyled polygon level with a
    # genuinely transparent-fill, thick-colored-border MapLibre line
    # layer, mirroring `_development_style_js`'s own Folium formula
    # exactly (`Math.max(0.8, Math.min(4, 4 - (z-12)*1.2))` ==
    # `["interpolate", ["linear"], ["zoom"], 12, 4, 15.333, 0.8]` --
    # MapLibre's `interpolate` clamps outside its stop range the same
    # way `Math.max`/`Math.min` do, so this is the exact same curve).
    dev_map.configure_level(
        dev_level, style_js=dev_style, popup_fields=dev_popup_fields,
        native_zoom_range=(0, 12),
        layer_type="development_overlay",
        maplibre_paint={
            "line-color": [
                "match", ["get", "equity_flag"],
                "more_transit", "#e91e8c",
                "more_housing", "#1e6fd9",
                "rgba(0,0,0,0)",
            ],
            "line-width": ["interpolate", ["linear"], ["zoom"], 12, 4, 15.333, 0.8],
            "line-opacity": 1,
        },
    )
    dev_map.set_resolution(dev_level, min_zoom=0, max_zoom=25)
    overlay_maps["development"] = dev_map
    overlay_show["development"] = False
    # With `development_gdf` supplied, always (re)build -- it's real
    # census-derived geometry, cheap relative to the multi-resolution
    # hex/circle/census/streets build, and needs to reflect whatever data
    # the caller just computed even on a `skip_tile_build=True` fast
    # rebuild. Without it (H3 fallback), only build when the main
    # multi-resolution build is also running -- this path used to force
    # a rebuild unconditionally to dodge the stale-`equity_flag` bug
    # above, but that bug was in the *properties baked into the tile*,
    # which `development_gdf`'s single-pass build (or a real
    # `skip_tile_build=False` run) both already produce correctly.
    if resolve_dev_tiles:
        with contextlib.chdir(out_dir):
            _use_external_writers(dev_map, "development")
            dev_map.build()


def _development_step(_use_external_writers: Callable, development_gdf: Optional[gpd.GeoDataFrame], force_development_tiles: bool, h3_by_resolution: Dict[int, gpd.GeoDataFrame], has_development_gdf: bool, out_dir: str, overlay_maps: Dict[str, Any], overlay_show: Dict[str, bool], renderer: str, resolutions: Sequence[int], score_col: str, show_development: bool, skip_tile_build: bool, tiles_dir_rel: str, use_pmtiles: bool) -> None:
    """Development step (a step of ``build_city_map``)."""
    if show_development:
        if has_development_gdf:
            dev_gdf = development_gdf.to_crs(4326).reset_index(drop=True).copy()
            id_col = next((c for c in ("GEOID", "geo_id", "geoid") if c in dev_gdf.columns), None)
            dev_gdf["h3_cell"] = dev_gdf[id_col].astype(str) if id_col else dev_gdf.index.astype(str)
            dev_level = "geo"
            resolve_dev_tiles = True
        else:
            # `equity_flag` is only ever computed on the *native* h3_resolution
            # grid upstream (it's a categorical column, not something
            # `_resample_h3` propagates onto the coarser resampled resolutions
            # built for the other map zoom bands) -- so naively picking
            # whichever resolution is numerically closest to 9 can (and did)
            # land on a resampled resolution with no `equity_flag` column at
            # all, silently rendering nothing (every feature's
            # `properties.equity_flag` is `undefined`, matching neither branch
            # in `_development_style_js`, so every hex is fully transparent).
            # Restrict the candidate set to resolutions that actually carry
            # the column, then -- per "h3 resolution 9 or less" -- prefer the
            # finest candidate that is <= 9, falling back to the coarsest
            # available candidate above 9 only if nothing <= 9 has the data.
            # 2026-09-22, explicit user request: always h3 resolution 7 (the
            # same resolution `equity_flag`'s regression is fit on) when
            # available; only fall back to another resolution that actually
            # carries the column if 7 isn't present on this map.
            dev_candidates = [r for r in resolutions if "equity_flag" in h3_by_resolution[r].columns]
            if not dev_candidates:
                dev_candidates = resolutions
            dev_res = 8 if 8 in dev_candidates else min(dev_candidates, key=lambda r: abs(r - 8))   # development view is always H3 res 8
            dev_gdf = h3_by_resolution[dev_res]
            dev_level = f"h3_{dev_res}"
            resolve_dev_tiles = (not skip_tile_build) or force_development_tiles

        _development_map(_use_external_writers, dev_gdf, dev_level, out_dir, overlay_maps, overlay_show, renderer, resolve_dev_tiles, score_col, tiles_dir_rel, use_pmtiles)


def _study_bbox(h3_by_resolution: Dict[int, gpd.GeoDataFrame], margin_deg: float = 0.3) -> Optional[List[float]]:
    """``[west, south, east, north]`` of the study area (its coarsest H3 level) with a margin of ``margin_deg`` degrees (about 30 km): where the address search looks first."""
    try:
        g = h3_by_resolution[min(h3_by_resolution)].to_crs(4326)
        w, s, e, n = (float(x) for x in g.total_bounds)
        return [round(w - margin_deg, 4), round(s - margin_deg, 4), round(e + margin_deg, 4), round(n + margin_deg, 4)]
    except Exception:  # noqa: BLE001 -- no area known: the address search falls back to the country
        return None


def _country_code(country: Optional[str]) -> str:
    """Two-letter lower-case code of the study's country (ISO alpha-2 or alpha-3 in), '' when unknown."""
    if not country:
        return ""
    from ...costs.params import country_code

    c = country_code(str(country))
    return c.lower() if len(c) == 2 else ""


def _inject_page_panels(census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], circle_fields: Optional[List[str]], country: Optional[str], downloads_manifest: Any,
        enable_place_comparison: bool, h3_by_resolution: Dict[int, gpd.GeoDataFrame], is_us: bool, out_html_abs: str, radius_field_domains_by_res: Dict[int, Dict[str,
        tuple]], region: str, score_domain: Tuple[float, float], share_source_map: Optional[Dict[str, Tuple[str, str]]], show_development: bool, stats_by_area:
        Optional[Dict[str, gpd.GeoDataFrame]], stats_scope_cfg: Optional[dict]) -> None:
    """Stats panel, legend and downloads of a saved page."""
    if stats_by_area:
        # computeAccess() port (item 2 of the session's port) --
        # needs the baseline-access data + scoring params/pop-chunk
        # config the Folium editor also reads. See
        # `_maplibre_compute_access_js`'s docstring for what this
        # scoped port does and doesn't cover.
        _editor_finest = next(iter(stats_by_area.values()))
        _editor_fields = _stats_field_candidates(_editor_finest)
        _editor_count_fields = circle_fields if circle_fields else _stats_count_fields(_editor_fields)
        stats_data_json = ''   # unused: the stats panel's script defines window.__statsData
        _inject_maplibre_editor_into_saved_html(
            os.path.basename(out_html_abs),
            params=load_edit_params(),
            pop_chunk_cfg={"dir": POP_CHUNK_DIRNAME, "deg": POP_CHUNK_DEG, "res": 11},
            stats_data_json=stats_data_json,
            region=region,
        )
        # Stats panel port (deferred item from this session's
        # MapLibre migration). `_stats_panel_block` is renderer-
        # agnostic -- its HTML is plain absolutely-positioned divs
        # (no Leaflet control), and its JS reads only
        # `window.__statsData`/`window.__editParams` (both already
        # set above by `_inject_maplibre_editor_into_saved_html` /
        # `_maplibre_compute_access_js`) plus the optional
        # `window.__editor` object, which MapLibre's scoped-down
        # editor deliberately doesn't provide -- every "Compare with
        # scenario" lookup wrapped in try/catch there falls back to
        # baseline data, so the panel degrades gracefully to
        # "None"/"Current network (baseline)" only, matching
        # MapLibre's single-current-route scope (see
        # `_maplibre_compute_access_js`'s docstring).
        _inject_maplibre_stats_panel_into_saved_html(
            os.path.basename(out_html_abs),
            stats_by_area=stats_by_area,
            is_us=is_us,
            region=region,
            enable_place_comparison=enable_place_comparison,
            share_source_map=share_source_map,
            h3_by_resolution=h3_by_resolution,
            census_by_level=census_by_level,
            country=country,
        )
        if stats_scope_cfg:
            from ..scope_panel import inject_scope_into_saved_html

            inject_scope_into_saved_html(os.path.basename(out_html_abs), {"country": country, **stats_scope_cfg})
        # Item C (user feedback, round 13): top-center place/
        # scenario/results bar. Needs `window.__editor` (set by
        # `_inject_maplibre_editor_into_saved_html` just above) and
        # `window.__enablePlaceComparison`/`.comparePlaceSelect`
        # wiring (set by the stats-panel injection just above), so
        # it must run after both and before the legend injection's
        # bare `</body>` splice closes off the `</script>\n</body>`
        # marker every one of these needs.
        _inject_maplibre_topbar_into_saved_html(
            os.path.basename(out_html_abs),
            enable_place_comparison=enable_place_comparison,
            address_bbox=_study_bbox(h3_by_resolution), address_country=_country_code(country),
        )
    # Real reported gap (user testing feedback): MapLibre had no
    # legend at all -- see `_inject_maplibre_legend_into_saved_html`'s
    # docstring. Run LAST: it inserts before the bare `</body>`
    # marker, which every earlier injection above still needs to
    # find as `</script>\n</body>` (script-scope splicing) -- doing
    # this first would break those.
    _inject_maplibre_legend_into_saved_html(
        os.path.basename(out_html_abs),
        score_domain=score_domain,
        show_development=show_development,
        legend_by_res=_circle_legend_by_res(h3_by_resolution, circle_fields or [], radius_field_domains_by_res),
    )
    if downloads_manifest:
        # "Download data" panel (user-requested): offers real
        # checkboxes/pickers for what this specific city actually
        # has on disk (baked in as JSON by the caller, same pattern
        # as `_stats_json_data`), and downloads the corresponding
        # `results/{metro,core}/downloads/...` parquet file(s) via
        # synthesized `<a download>` clicks. Independent of every
        # other injector above (own markers, own JS namespace), so
        # order relative to them doesn't matter -- placed last only
        # to mirror the legend's own "runs last" convention.
        _inject_maplibre_download_panel_into_saved_html(
            os.path.basename(out_html_abs),
            downloads_manifest=downloads_manifest,
        )


def _write_outputs_step(_warn_ctx: Any, census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], circle_fields: Optional[List[str]], country: Optional[str], default_circle_field: Optional[str], default_shape: str, downloads_manifest: Any, enable_place_comparison: bool, h3_by_resolution: Dict[int, gpd.GeoDataFrame], is_us: bool, multi: Any, opacity_field_domains: Dict[str, tuple], opacity_fields: Optional[List[str]], out_dir: str, out_html_abs: str, radius_field_domains: Dict[str, tuple], radius_field_domains_by_res: Dict[int, Dict[str, tuple]], region: str, renderer: str, resolutions: Sequence[int], routes_chunks: Optional[Dict[str, gpd.GeoDataFrame]], routes_gdf: Optional[gpd.GeoDataFrame], score_domain: Tuple[float, float], share_source_map: Optional[Dict[str, Tuple[str, str]]], show_development: bool, special_level_labels: Sequence[str], special_level_names: Sequence[str], stats_by_area: Optional[Dict[str, gpd.GeoDataFrame]], stats_scope_cfg: Optional[dict], stops_chunks: Optional[Dict[str, gpd.GeoDataFrame]], stops_gdf: Optional[gpd.GeoDataFrame], zoom_bands: Dict[str, tuple]) -> None:
    """Write outputs step (a step of ``build_city_map``)."""
    with contextlib.chdir(out_dir):
        # Real 2026-08-26 Boston OOM fix: each of hexagons/circles/census/
        # streets is now already built (`.build(free_level_data=True)`,
        # see `HierarchyMap.build`'s docstring in geohierarchy) right after
        # its own `GeoHierarchy` is configured above, one shape at a time,
        # instead of a single `multi.build()` call here after EVERY shape's
        # full attribute data was already constructed and held resident
        # simultaneously (the actual peak-memory driver -- Boston's res-11
        # grid alone is ~0.9GB per copy, and this function builds four such
        # groups). `multi` only needs each child's already-written tiles +
        # bounds/id_cols from here on, both still intact after
        # `free_level_data=True` trimmed the rest.
        _warn_ctx.__exit__(None, None, None)
        if renderer == "maplibre":
            # MapLibre reads the same .pmtiles written above directly (no
            # XYZ/pbf extraction, no separate tile-build step) -- base-layer
            # parity only: correct per-level coloring, click popups, hover,
            # and the same named/overlay group radio+checkbox switcher as
            # Folium's LayerControl. The scenario editor (route drawing,
            # grade-separation paint, live __h3AccessOverrides recolor) and
            # the Distribution/Regression/ANOVA stats panel remain
            # Folium-only -- pass renderer="folium" to get those.
            # Item 3/4 (round 11): "Circle size by"/"Opacity by"/"Contrast"
            # live controls, ported from Folium's `_control_panel_html`. Same
            # `circle_fields`/`opacity_fields`/`radius_field_domains`/
            # `opacity_field_domains`/`default_circle_field` this function
            # already computes for the Folium branch's `_control_panel_html`
            # call below and for `_score_maplibre_paint`'s static default
            # (round 5) -- now also threaded to the live MapLibre dropdown.
            multi.save_maplibre(
                os.path.basename(out_html_abs),
                radius_field_domains=radius_field_domains,
                opacity_field_domains=opacity_field_domains,
                circle_fields=circle_fields,
                opacity_fields=opacity_fields,
                default_circle_field=default_circle_field,
                # `render.py` (geohierarchy) is renderer-agnostic and knows
                # nothing about census-source naming conventions, so it never
                # derives a display label itself -- `field_label` (this
                # module's cross-country humanizer) is computed here and
                # handed over as a plain lookup table.
                field_labels={f: field_label(f) for f in set(circle_fields) | set(opacity_fields)},
                # 2026-09-05 real bug fix ("circle legend does not change
                # with zoom"): `save_multi_maplibre`'s own live "Circle
                # size by" JS used to apply ONE flat domain to every
                # resolution's circle layer on page load, silently
                # overwriting the per-resolution static paint computed
                # above (`_score_maplibre_paint` calls inside the circles
                # loop) -- see `save_multi_maplibre`'s docstring for the
                # full story. These let it pick the right domain per
                # layer/zoom instead.
                radius_field_domains_by_res=radius_field_domains_by_res,
                circle_zoom_bands={res: zoom_bands[f"h3_{res}"] for res in resolutions},
                special_group_levels=special_level_names or None,
                special_group_level_labels=special_level_labels,
                # Zoomed far out, show the states even if another special level is picked.
                special_group_fallback_level="state" if "state" in special_level_names else None,
                extensions=[route_editor],
            )
            # Item 5 (user feedback, 2026-08-19): stops/routes/labels/popups
            # were entirely absent from the MapLibre page -- `stops_gdf`/
            # `routes_gdf` were accepted by this function but only ever
            # wired into the Folium (`else`) branch below via
            # `_inject_controls_into_saved_html`. See
            # `_maplibre_stops_routes_js`'s docstring for what this
            # MapLibre-native (not ported-from-Leaflet) equivalent covers.
            _inject_maplibre_stops_routes_into_saved_html(
                os.path.basename(out_html_abs),
                stops_gdf=stops_gdf,
                routes_gdf=routes_gdf,
                score_domain=score_domain,
                stops_chunks=stops_chunks,
                routes_chunks=routes_chunks,
            )
            _inject_page_panels(census_by_level, circle_fields, country, downloads_manifest, enable_place_comparison, h3_by_resolution, is_us, out_html_abs, radius_field_domains_by_res, region, score_domain, share_source_map, show_development, stats_by_area, stats_scope_cfg)
            # Circle view: each resolution's zoom band from its on-screen cell spacing and the zooms its tiles hold (see circle_bands.py).
            from ..circle_bands import apply_to_page as _circle_bands_apply

            _circle_bands_apply(out_html_abs)
        else:
            multi.save(os.path.basename(out_html_abs))
            _inject_controls_into_saved_html(
                os.path.basename(out_html_abs),
                circle_fields=circle_fields,
                opacity_fields=opacity_fields,
                show_development=show_development,
                score_domain=score_domain,
                radius_field_domains=radius_field_domains,
                opacity_field_domains=opacity_field_domains,
                stats_by_area=stats_by_area,
                is_us=is_us,
                stops_gdf=stops_gdf,
                routes_gdf=routes_gdf,
                region=region,
                default_shape=default_shape,
                enable_place_comparison=enable_place_comparison,
                share_source_map=share_source_map,
                radius_field_domains_by_res=radius_field_domains_by_res,
                circle_zoom_bands={res: zoom_bands[f"h3_{res}"] for res in resolutions},
                h3_by_resolution=h3_by_resolution,
                census_by_level=census_by_level,
                country=country,
            )
