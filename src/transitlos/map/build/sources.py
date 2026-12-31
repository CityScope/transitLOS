"""Which source and schema a column comes from."""
from __future__ import annotations

import json
import os
import re
from typing import Dict, Optional, Tuple






# Every country's census source prefixes its columns with a real
# `pycensus.<country>.<source>.schema.SCHEMA(prefix=...)` (see e.g.
# `pycensus.clients.inegi.inegi.schema`) so `inegi_population`/`acs5_population`/
# `cbs_population` never collide inside `pycensus`'s own multi-source
# registry. On the map, a single study only ever joins ONE country's data,
# so that collision risk doesn't exist here -- and per the user's explicit
# ask, stripping the prefix (in display text only, never in the underlying
# column key) surfaces the field's real *global_schema.json* name whenever
# one exists, since this project's whole cross-country renaming effort (see
# `pycensus/docs/AGENT_GUIDE_NEW_CITY_OR_COUNTRY.md`) already made e.g. `inegi_population`/
# `acs5_population`/`cbs_population` share the exact same logical name
# (`population`) -- the prefix was the only thing making them look
# different. A field with no canonical global_schema equivalent (e.g.
# `inegi_populationCatholic`) still gets its prefix stripped and its
# camelCase humanized, just without claiming a cross-country-comparable
# name it doesn't have.
_SOURCE_PREFIXES = (
    "acs5_", "acs3_", "acs1_", "dhc_", "lodes_wac_", "lodes_rac_",
    "inegi_", "ine_cl_", "ine_", "cbs_", "eustat_", "statcan_", "moi_",
    "estadisticaad_", "usrc_", "ushs_",
    # 2026-09-23 fix: these three were missing here even though
    # `_METADATA_SOURCE_INFO` below (a documented superset) already listed
    # them -- meant every `worldpop_`/`destatis_`/`ba_`-prefixed column
    # (e.g. `worldpop_malePopulation`) never stripped down to its canonical
    # global_schema.json name (`malePopulation`), so the Metadata tab's
    # description lookup always missed and silently fell back to the
    # humanized column name instead of the real schema definition.
    "worldpop_", "destatis_", "ba_",
    "cbscommute_", "inegimov_",
)


_SOURCE_NAMES = {
    "acs5_": "ACS 5-year", "acs3_": "ACS 3-year", "acs1_": "ACS 1-year", "dhc_": "Decennial census",
    "lodes_wac_": "LODES workplace", "lodes_rac_": "LODES residence", "inegi_": "INEGI", "ine_cl_": "INE Chile",
    "ine_": "INE", "cbs_": "CBS", "eustat_": "Eustat", "statcan_": "StatCan", "moi_": "MOI",
    "estadisticaad_": "Estadistica AD", "worldpop_": "WorldPop", "destatis_": "Destatis", "ba_": "BA",
    "usrc_": "US Religion Census",
    "cbscommute_": "CBS census 2022 (mode to work)", "inegimov_": "INEGI Censo 2020 (movilidad)",
}


def source_label(col: str) -> str:
    """Display name of the dataset a column comes from ("derived" for pipeline-computed, unprefixed columns).

    Args:
        col: Column name.
    """
    for prefix in _SOURCE_PREFIXES:
        if col.startswith(prefix):
            return _SOURCE_NAMES.get(prefix, prefix)
    return "derived"


def strip_source_prefix(col: str) -> str:
    """`col` with its known census-source prefix removed, or `col` unchanged if none matches.

    Args:
        col: Column name.
    """
    for prefix in _SOURCE_PREFIXES:
        if col.startswith(prefix):
            return col[len(prefix):]
    return col


# --- Metadata tab: which agency/dataset each source prefix comes from and ---
# the highest real resolution level that source publishes at. A superset of
# `_SOURCE_PREFIXES` (adds `destatis_`/`ba_`/`worldpop_`, which that table
# doesn't need since it only drives prefix-STRIPPED display names, not
# source attribution) -- see `code/pipeline.py`'s `CENSUS_COLUMN_PREFIXES`
# for the same prefix roster this mirrors. Levels are each source's real
# documented finest publication unit (ACS5 never publishes below block
# group; DHC/LODES are real decennial/LEHD block-level products; WorldPop is
# a continuous raster, not a discrete geography, so its "level" is its pixel
# size rather than a polygon level).
_METADATA_SOURCE_INFO: Dict[str, Tuple[str, str]] = {
    "acs5_": ("US Census Bureau, ACS 5-year", "block group"),
    "acs3_": ("US Census Bureau, ACS 3-year", "block group"),
    "acs1_": ("US Census Bureau, ACS 1-year", "block group"),
    "dhc_": ("US Census Bureau, Decennial DHC", "block"),
    "lodes_wac_": ("US Census Bureau, LEHD LODES (workplace)", "block"),
    "lodes_rac_": ("US Census Bureau, LEHD LODES (residence)", "block"),
    "inegi_": ("INEGI (Mexico)", "AGEB"),
    "ine_cl_": ("INE (Chile)", "block"),
    "ine_": ("INE (Spain)", "census section"),
    "cbs_": ("CBS (Israel)", "statistical area"),
    "eustat_": ("Eustat (Basque Country)", "census section"),
    "statcan_": ("Statistics Canada", "dissemination block"),
    "moi_": ("Ministry of Interior", "village"),
    "estadisticaad_": ("Departament d'Estadistica (Andorra)", "parish"),
    "usrc_": ("US Religion Census 2020 (ASARB)", "county"),
    "destatis_": ("Destatis (Germany)", "municipality"),
    "ba_": ("Bundesagentur fuer Arbeit (Germany)", "municipality"),
    "worldpop_": ("WorldPop", "100m grid"),
    "cbscommute_": ("CBS (Israel), Census 2022 public-use file: means of transport to work", "sub-quarter / locality"),
    "inegimov_": ("INEGI (Mexico), Censo 2020 cuestionario ampliado: movilidad cotidiana", "municipality"),
}


def _source_prefix_for(col: str) -> str:
    """The matched `_METADATA_SOURCE_INFO` prefix for `col` (e.g. `"estadisticaad_"`), or `""` if none matches.

    Used to key `_per_country_schema_definitions()` lookups -- the same
    matching this file's other source-prefix helpers
    (`_metadata_source_for`/`strip_source_prefix`) already do, just
    returning the raw prefix string instead of the display info tuple.
    """
    for prefix in _METADATA_SOURCE_INFO:
        if col.startswith(prefix):
            return prefix
    if col == "population":
        return "worldpop_"
    return ""


#: `{bare global column name: source prefix it was renamed from}`, filled by the study pipeline when it renames census columns to bare
#: global-schema names (so the Metadata tab still shows the census source instead of "Derived by this study").
BARE_COLUMN_SOURCE_PREFIX: Dict[str, str] = {}
#: JSON file the study pipeline keeps that mapping in (so map-only rebuilds from cached grids still know the sources).
BARE_COLUMN_SOURCE_FILE: Optional[str] = None


#: ISO3 country -> [(pycensus country folder, schema source, column prefix)] in priority order, used to tell which census source a
#: bare-named global-schema column came from.
_COUNTRY_SOURCES = {
    "USA": [("usa", "dhc", "dhc_"), ("usa", "acs5", "acs5_"), ("usa", "lodes_wac", "lodes_wac_"), ("usa", "religion", "usrc_")],
    "MEX": [("mexico", "inegi", "inegi_")],
    "DEU": [("germany", "destatis", "destatis_"), ("germany", "ba_pendler", "ba_pendler_")],
    "ESP": [("euskadi", "eustat_municipal", "eustat_"), ("euskadi", "eustat", "eustat_"), ("spain", "adrh", "ine_"),
            ("spain", "censo2021", "censo2021_"), ("spain", "ine", "ine_")],
    "ISR": [("israel", "cbs", "cbs_"), ("israel", "cbs_commute", "cbscommute_")],
    "CAN": [("canada", "toronto", "statcan_"), ("canada", "statcan", "statcan_")],
    "AND": [("andorra", "estadisticaad", "estadisticaad_")],
    "TWN": [("taiwan", "moi", "moi_")],
    "CHL": [("chile", "ine_manzana", "ine_cl_"), ("chile", "ine", "ine_cl_")],
}
_SCHEMA_FEATURES_CACHE: Dict[Tuple[str, str], set] = {}


def _infer_bare_prefix(col: str, country: Optional[str]) -> str:
    """Prefix of the first source schema of ``country`` that defines feature ``col`` ('' if none)."""
    try:
        from pycensus.naming import client_schema
    except ImportError:
        return ""
    for folder, source, prefix in _COUNTRY_SOURCES.get(country or "", []):
        key = (folder, source)
        if key not in _SCHEMA_FEATURES_CACHE:
            path = str(client_schema(folder, source))
            try:
                with open(path, encoding="utf-8") as f:
                    _SCHEMA_FEATURES_CACHE[key] = {e["feature_name"] for e in json.load(f).get("features", [])}
            except (OSError, ValueError):
                _SCHEMA_FEATURES_CACHE[key] = set()
        if col in _SCHEMA_FEATURES_CACHE[key]:
            return prefix
    return ""


def _load_bare_sources() -> None:
    if BARE_COLUMN_SOURCE_FILE and os.path.isfile(BARE_COLUMN_SOURCE_FILE):
        try:
            with open(BARE_COLUMN_SOURCE_FILE) as f:
                for k, v in json.load(f).items():
                    BARE_COLUMN_SOURCE_PREFIX.setdefault(k, v)
        except (OSError, ValueError):
            pass


def _metadata_source_for(col: str) -> Tuple[str, str]:
    """`(source label, highest real resolution level)` for a real census/WorldPop column, else `("", "")`."""
    if re.match(r"^\d{4}_(president|senate)_", col):
        return ("MIT Election Data and Science Lab (MEDSL)", "county")
    for prefix, info in _METADATA_SOURCE_INFO.items():
        if col.startswith(prefix):
            return info
    if col == "population":
        # Bare `population` is always the WorldPop-derived count on every
        # path this pipeline builds -- never a renamed census column, since
        # `population` is deliberately excluded from the census-source
        # rename (see `code/pipeline.py`'s `_RENAME_EXCLUDED_CANONICAL_NAMES`).
        return _METADATA_SOURCE_INFO["worldpop_"]
    return ("", "")


# Descriptions for pipeline-DERIVED diagnostic columns that never had a
# pyCensus schema home to begin with (unlike a real census source column,
# these aren't published by any statistical agency -- they're computed in
# `code/pipeline.py`'s `_add_worldpop_pop_and_workplaces_density`/
# `_add_worldpop_outside_census_columns`, comparing WorldPop's raster
# estimate against the real census count on the same cell). Written here,
# not in a pyCensus JSON file, since adding them there would misrepresent
# them as real published census fields. Keyed by the post-`strip_source_prefix`
# logical name, same as `_global_schema_definitions`/`_per_country_schema_definitions`.
_PIPELINE_DERIVED_DESCRIPTIONS: Dict[str, str] = {
    "area_m2": "Area of the grid cell in square metres.",
    "pop_density": "Residents per square kilometre of cell area (population / cell area).",
    "pop_workplaces_total": "Residents plus workplaces located in the cell (the cell's total daily activity).",
    "pop_workplaces_density": "Residents plus workplaces per square kilometre of cell area.",
    "workplaces_density": "Workplaces located in the cell per square kilometre of cell area.",
    "residents": "WorldPop's resident population estimate for the cell, the figure compared against the real census count to measure over- and underestimation.",
    "census_residents": "Residents counted by the national census for the area covering the cell, disaggregated to the cell; the reference for WorldPop's over- and underestimation.",
    "foreignBornPopulation": "Residents born abroad: the census share of foreign-born residents applied to the cell's population (derived).",
    "population_density": "WorldPop-derived population per square kilometer (population / cell area).",
    "overestimation": "How much MORE the WorldPop raster estimates for this cell than the real census count covering it (max(0, WorldPop population - census population)); zero where WorldPop is at or below the census figure.",
    "underestimation": "How much LESS the WorldPop raster estimates for this cell than the real census count covering it (max(0, census population - WorldPop population)); zero where WorldPop is at or above the census figure.",
    "overestimation_share": "Overestimation as a share of the WorldPop estimate itself (overestimation / WorldPop population) -- how much of WorldPop's own count for this cell is excess relative to the real census figure.",
    "underestimation_share": "Underestimation as a share of the real census count (underestimation / census population) -- how much of the real census population WorldPop's raster estimate misses for this cell.",
}


_GLOBAL_SCHEMA_DEFINITIONS_CACHE: Optional[Dict[str, str]] = None


def _global_schema_definitions() -> Dict[str, str]:
    """`{feature_name: definition}` from pyCensus's `global_schema.json`, memoized.

    Reused (not re-typed) for the Metadata tab's description column, per the
    project's own anti-fabrication rule (`pyCensus/docs/AGENT_GUIDE_NEW_CITY_OR_COUNTRY.md`):
    a description should come from the one real schema file that already
    documents each canonical field, not a second hand-maintained copy that
    can drift from it. Returns `{}` (never raises) if `pycensus` isn't
    importable from wherever this module is running -- `build.py` is shared
    across studies and some don't depend on it.
    """
    global _GLOBAL_SCHEMA_DEFINITIONS_CACHE
    if _GLOBAL_SCHEMA_DEFINITIONS_CACHE is None:
        try:
            from pycensus.canonical import GLOBAL_SCHEMA_PATH as schema_path
            with open(schema_path, encoding="utf-8") as f:
                entries = json.load(f)
            _GLOBAL_SCHEMA_DEFINITIONS_CACHE = {e["feature_name"]: e.get("definition", "") for e in entries}
        except Exception:
            _GLOBAL_SCHEMA_DEFINITIONS_CACHE = {}
    return _GLOBAL_SCHEMA_DEFINITIONS_CACHE


_PER_COUNTRY_SCHEMA_DEFINITIONS_CACHE: Optional[Dict[Tuple[str, str], str]] = None


_PER_COUNTRY_SCHEMA_ORIGINALS_CACHE: Optional[Dict[Tuple[str, str], str]] = None


def _per_country_schema_originals() -> Dict[Tuple[str, str], str]:
    """`{(source_prefix, feature_name): original_name}` -- the source's own variable name(s) / derivation, from the pyCensus schemas."""
    global _PER_COUNTRY_SCHEMA_ORIGINALS_CACHE
    if _PER_COUNTRY_SCHEMA_ORIGINALS_CACHE is None:
        result: Dict[Tuple[str, str], str] = {}
        try:

            from pycensus.naming import client_schema_files

            for schema_path, _stem in client_schema_files():
                prefix = _stem + "_"
                try:
                    with open(schema_path, encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    continue
                for feat in (data.get("features") if isinstance(data, dict) else data) or []:
                    if feat.get("feature_name") and feat.get("original_name"):
                        result.setdefault((prefix, feat["feature_name"]), feat["original_name"])
        except Exception:
            result = {}
        _PER_COUNTRY_SCHEMA_ORIGINALS_CACHE = result
    return _PER_COUNTRY_SCHEMA_ORIGINALS_CACHE


def _per_country_schema_definitions() -> Dict[Tuple[str, str], str]:
    """`{(source_prefix, feature_name): definition}` from every pyCensus per-country `*_schema.json`, memoized.

    2026-09-23 fix: `_global_schema_definitions()` only reads
    `global_schema.json`, the ~37-field UNIVERSAL/cross-country-comparable
    schema -- but plenty of real census columns are country-specific
    extras with no universal equivalent (e.g. Andorra's
    `estadisticaad_buildingCount`/`activeBusinessCount`, matched to no
    `global_schema.json` entry on purpose, since they aren't
    cross-country-comparable). Those columns already have real, carefully
    written `definition` fields in their OWN country's
    `pycensus/clients/<provider>/schema/<source>_schema.json` (see e.g.
    `andorra/schema/estadisticaad_schema.json`'s `buildingCount` entry) --
    `_column_metadata_rows` was just never looking there, so it silently
    fell back to the humanized column name instead of that real text.
    Keyed by `(source_prefix, feature_name)` rather than `feature_name`
    alone since the same bare name (e.g. `population`) can legitimately
    mean different things/appear in multiple countries' schema files;
    `source_prefix` is the same prefix `_metadata_source_for`/
    `strip_source_prefix` already key off (e.g. `"estadisticaad_"`).
    Returns `{}` (never raises) under the same import-optional contract as
    `_global_schema_definitions`.
    """
    global _PER_COUNTRY_SCHEMA_DEFINITIONS_CACHE
    if _PER_COUNTRY_SCHEMA_DEFINITIONS_CACHE is None:
        result: Dict[Tuple[str, str], str] = {}
        try:

            from pycensus.naming import client_schema_files

            for schema_path, _stem in client_schema_files():
                # Source prefix mirrors this file's own naming convention
                # (`_SOURCE_PREFIXES`/`_METADATA_SOURCE_INFO`): the schema
                # filename's stem up to `_schema.json`, plus the trailing
                # underscore every real column prefix carries.
                stem = _stem
                prefix = f"{stem}_"
                try:
                    with open(schema_path, encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    continue
                features = data.get("features") if isinstance(data, dict) else data
                if not features:
                    continue
                for feat in features:
                    name = feat.get("feature_name")
                    definition = feat.get("definition")
                    if name and definition:
                        result.setdefault((prefix, name), definition)
        except Exception:
            result = {}
        _PER_COUNTRY_SCHEMA_DEFINITIONS_CACHE = result
    return _PER_COUNTRY_SCHEMA_DEFINITIONS_CACHE
