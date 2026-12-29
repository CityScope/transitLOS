"""Lightweight, tile-based folium map builder shared by every city.

Uses `fancymaps.map.hierarchy.HierarchyMap`/`MultiHierarchyMap` as the
tile-based rendering backbone (never raw embedded GeoJSON): one zoom-banded
level per H3 resolution (or, for US/census cities, per census geometry level)
so only one resolution's tiles are ever fetched at a time.

Three kinds of layer:
  - Shape (mutually exclusive, native Leaflet radio via `MultiHierarchyMap`'s
    base-layer groups): `"hexagons"`, `"circles"`, and -- only for cities
    with census data -- `"census"` (itself a multi-level hierarchy from the
    coarsest to the finest available census geometry).
  - Streets (independent checkbox overlay): always rendered above the shape
    layer, togglable on its own regardless of which shape is active.
  - Development opportunity (independent checkbox overlay, US/census cities
    only): h3 hexagon borders only, shown above streets when active.

A small custom control panel (opacity-by-field, circle-size-by-field,
background-map choice, B&W basemap) and a legend are injected as extra
Leaflet controls stacked below the native layer control. All level_of_service
coloring uses a fixed red (bad)-yellow-green (good) scale."""
from __future__ import annotations

from .access_js import (  # noqa: F401
    _maplibre_compute_access_js,
)
from .city_map import (  # noqa: F401
    _trim_malloc,
    build_city_map,
    write_city_popup9,
)
from .control_panel import (  # noqa: F401
    _ACTIVE_AREAS,
    _AREA_LABELS_4,
    _area_options_html,
    _control_panel_html,
    _control_panel_js,
    _dl_scope_html,
    _legend_html,
    _main_controls_html,
)
from .download_panel import (  # noqa: F401
    _inject_maplibre_download_panel_into_saved_html,
    build_download_panel_block,
)
from .editor import (  # noqa: F401
    EDIT_PARAMS_FILENAME,
    GEOMAN_CSS,
    GEOMAN_JS,
    GEOMAN_VERSION,
    _EDIT_PARAMS_FALLBACK,
    _editor_block,
    _editor_html,
    _editor_js,
    _inject_maplibre_editor_into_saved_html,
    load_edit_params,
)
from .fields import (  # noqa: F401
    EXTRA_RELATIVE_FIELDS,
    _DEFAULT_CIRCLE_FIELDS,
    _DERIVED_FIELDS,
    _ELECTION_RE,
    _FIELD_EXCLUDE,
    _FIELD_LABEL_OVERRIDES,
    _LABEL_ACRONYMS,
    _PARTY_ACRONYMS,
    _POPULATION_COLUMN_CANDIDATES,
    _POPUP_ABS_TO_REL,
    _RELATIVE_MARKERS,
    _TRAILING_STAT_WORDS,
    _TWIN_COLUMNS,
    _WORLDPOP_DIFF_FIELDS,
    _disambiguated_field_labels,
    _drop_identical_fields,
    _flo_js,
    _global_twins,
    _humanize_election_field,
    _humanize_field_name,
    _numeric_field_candidates,
    _percentile_domain,
    _preferred_density_field,
    _same_where_both,
    _stats_count_fields,
    _stats_field_candidates,
    _workplaces_wording,
    absolute_fields,
    display_field_name,
    field_label,
    field_unit_suffix,
    is_relative_field,
    register_field_labels,
    register_relative_fields,
    relative_fields,
)
from .inject import (  # noqa: F401
    _inject_controls_into_saved_html,
    _inject_maplibre_legend_into_saved_html,
    _inject_maplibre_topbar_into_saved_html,
)
from .js_files import (  # noqa: F401
    _JS_DIR,
    _js_file,
    _js_template,
)
from .js_helpers import (  # noqa: F401
    BACKGROUND_MAPS,
    DEFAULT_BACKGROUND,
    RDYLGN_HEX,
    _census_geoid_override_lookup_js,
    _color_interp_js,
    _discretization_params_js,
    _field_value_js,
    _freshness_script,
    _h3_override_lookup_js,
    _opacity_helper_js,
    _shape_popup_js,
    _stats_panel_helper_js,
    _vectorgrid_click_polyfill_js,
)
from .lazy_chunks import (  # noqa: F401
    _extract_base_layer_vars,
    _extract_layer_control_var,
    _extract_map_var,
    _inject_maplibre_stops_routes_into_saved_html,
    _write_lazy_routes_chunks,
    _write_lazy_stops_chunks,
)
from .metadata import (  # noqa: F401
    _column_metadata_rows,
    _info_only_meta,
    _metadata_tab_html,
)
from .route_layer import (  # noqa: F401
    ROUTE_MODE_MIN_ZOOM,
    _normalize_route_label,
    _route_styles_dict,
    _routes_geojson_data,
    _routes_json_data,
    _routes_layer_block,
)
from .sources import (  # noqa: F401
    BARE_COLUMN_SOURCE_FILE,
    BARE_COLUMN_SOURCE_PREFIX,
    _COUNTRY_SOURCES,
    _GLOBAL_SCHEMA_DEFINITIONS_CACHE,
    _METADATA_SOURCE_INFO,
    _PER_COUNTRY_SCHEMA_DEFINITIONS_CACHE,
    _PER_COUNTRY_SCHEMA_ORIGINALS_CACHE,
    _PIPELINE_DERIVED_DESCRIPTIONS,
    _SCHEMA_FEATURES_CACHE,
    _SOURCE_NAMES,
    _SOURCE_PREFIXES,
    _global_schema_definitions,
    _infer_bare_prefix,
    _load_bare_sources,
    _metadata_source_for,
    _per_country_schema_definitions,
    _per_country_schema_originals,
    _source_prefix_for,
    source_label,
    strip_source_prefix,
)
from .stats_panel import (  # noqa: F401
    _DEFAULT_CS_PLACE_MANIFEST,
    _compare_with_control_html,
    _inject_maplibre_stats_panel_into_saved_html,
    _stats_json_data,
    _stats_panel_block,
    _stats_panel_html,
    _stats_panel_js,
    write_stats_data_json,
)
from .stop_layer import (  # noqa: F401
    STOP_ANNOTATION_MIN_ZOOM,
    STOP_BLUE_HEX,
    _MODE_RANK,
    _ROUTE_MODE_WEIGHT,
    _merge_colocated_stops,
    _stops_json_data,
    _stops_layer_block,
)
from .stops_routes_js import (  # noqa: F401
    _LAZY_ROUTES_JS,
    _LAZY_STOPS_JS,
    _maplibre_stops_routes_js,
)
from .styles import (  # noqa: F401
    CIRCLE_RADIUS_MIN,
    CIRCLE_SIZE_EXPONENT,
    _CIRCLE_MAX_RADIUS_BY_RES,
    _circle_legend_by_res,
    _circle_max_radius_for_res,
    _circle_radius_expr,
    _circle_style_js,
    _development_style_js,
    _edges_style_js,
    _polygon_style_js,
    _score_maplibre_paint,
)
from .zoom_levels import (  # noqa: F401
    CENSUS_LIVE_RECOLOR_LEVEL,
    LEAN_TILE_MIN_RES,
    STRICT_ZOOM_BANDS,
    _LEVEL_COARSENESS,
    _derived_native_levels,
    _finite_domain,
    _level_coarseness,
    _level_zoom_bands,
)
