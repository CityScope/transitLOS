"""Column names, labels and relative / absolute fields of the map."""
from __future__ import annotations

from typing import AbstractSet

import json
import re
from typing import Dict, List, Optional, Sequence, Tuple
import geopandas as gpd
import numpy as np
import pandas as pd
from pathlib import Path

from .sources import (
    _global_schema_definitions,
    source_label,
    strip_source_prefix,
)
from .zoom_levels import (
    _finite_domain,
)

_ORIG_FILE = str(Path(__file__).resolve().parent.with_suffix(".py"))   # the path of the module this one was split from



# Fields never offered in the circle-size / opacity field dropdowns even
# though they may be numeric (identifiers, the score itself -- which already
# drives color, and the development-opportunity flag -- which isn't numeric).
_FIELD_EXCLUDE = {
    "h3_cell", "edge_id", "geo_id", "geometry", "equity_flag",
    # Real, but excluded from ANOVA/regression/opacity/circle-size
    # specifically: a handful of census sources (CBS/Israel, Eustat/Euskadi)
    # publish their OWN per-locality "population density" field alongside
    # this pipeline's own `pop_density` (population/area_km2, computed
    # uniformly per h3 cell from the same population source used
    # everywhere else on the map). Both are real, but they measure the
    # same concept at different granularities (one real, published,
    # locality-broadcast value vs. one per-cell dasymetric value) and
    # humanize to near-identical labels ("Population density" vs "Pop
    # density") -- real bug report: Beersheba's ANOVA showed both as
    # separate, confusingly-similar rows. `pop_density` is always present
    # and is the one every other part of this pipeline (regression,
    # equity-flag split) already uses, so it's the one kept eligible here.
    "cbs_populationDensity", "eustat_populationDensity",
}

# Every country-prefixed population column this pipeline (or CS_transitLOS's
# `_apply_map_field_policy`) may leave on a level's GeoDataFrame -- mirrors
# `__popupPopulationValue`'s JS candidate list below (which itself mirrors
# `_population_column` in CS_transitLOS's pipeline.py) and pipeline.py's own
# `CENSUS_COLUMN_PREFIXES`. Used by `_popup_fields` to guarantee population
# always reaches the tile's properties even when `_FIELD_EXCLUDE` has grown
# "population" (see that constant's docstring below and
# `_apply_map_field_policy`'s docstring in pipeline.py) -- real bug
# (2026-08-30, live Hamburg map): `_apply_map_field_policy` only promised to
# remove `population` from the four dropdown *selectors*, but `_popup_fields`
# (which decides which columns are even written into the level's vector
# tiles at all, not just which are offered as dropdown choices) reused the
# same `_numeric_field_candidates`/`_FIELD_EXCLUDE`-filtered list, so
# `population` silently never reached the tile at all -- every popup showed
# a real `pop_density` (computed from population before the exclusion) next
# to a null "Population" row, since the raw count itself was never baked
# into the tile to look up.
# 2026-09-23: CS_transitLOS's `pipeline.py` now materializes `census_residents`/
# `worldpop_residents` (see its `_finalize_population_columns`) and derives
# `population` itself fresh from those two (plus workplaces, for Boston/SF) as the
# very last step of grid preparation -- so `population` is always present and
# always real. The old per-country-prefixed names (`cbs_population`,
# `inegi_population`, ...) and `worldpop_population` are dropped by that same
# finalize step on any freshly-built grid; they're kept here only as a
# fallback for map inputs built before this migration landed.
_POPULATION_COLUMN_CANDIDATES = (
    "population", "census_residents", "worldpop_residents",
    "acs5_population", "acs3_population", "acs1_population",
    "dhc_population", "inegi_population", "ine_population", "ine_cl_population",
    "cbs_population", "eustat_population", "statcan_population", "moi_population",
    "estadisticaad_population", "destatis_population", "ba_population",
    "worldpop_population",
)


# --- Client-side field derivation -------------------------------------------
#
# Every fill-styled layer reads a feature's value for the selected field
# straight off its vector-tile properties. That breaks in two real,
# separately-observed ways (both reproduced headless on 2026-08-13):
#
#  1. CENSUS geometries carry only the RAW census counts (`acs_workers`,
#     `acs_households`, ...) -- the pipeline's derived share/rate columns are
#     materialized onto the H3 grid only (`prepare_grid_for_map`), never onto
#     the census levels. So "Opacity by acs_transit_share" found
#     `properties['acs_transit_share'] == null` on every census polygon and
#     fell back to the flat base opacity: the control looked completely dead
#     on that shape while working fine on hexagons/circles.
#  2. UNIT DRIFT between the tiles and the build-time domains: `pop_density`
#     is people/km2 in the current pipeline but people/m2 in tiles baked
#     before that change. A ~1e6 mismatch against the Python-computed
#     percentile domain clamps EVERY feature to the same end of the ramp --
#     which is exactly why "Circle size by" looked like it did nothing (its
#     default field is a density, so every circle sat at the minimum radius).
#
# Deriving the value from the raw inputs the feature *does* carry fixes both
# at once and is unit-stable by construction: the formula here produces the
# same number the pipeline's own column does, so it agrees with the
# build-time domain no matter what an older tile happens to have baked.
# A derivation wins over the stored column whenever its inputs are present
# (that is the point in case 2); when they aren't, the stored value is used
# unchanged, and fields with no derivation are unaffected.
#
# Each entry is `field -> (numerator alternatives, denominator alternatives,
# scale)`; the first present alternative wins.
_DERIVED_FIELDS: Dict[str, tuple] = {
    # people per km2 (area_m2 -> km2 is the 1e6 factor)
    "pop_density": (("population", "acs_population"), ("area_m2",), 1e6),
    "acs_renter_rate": (("acs_households_renter",), ("acs_households",), 1.0),
    "acs_owner_rate": (("acs_households_owner",), ("acs_households",), 1.0),
    "acs_rent_burden_rate": (("acs_rent_burdened",), ("acs_rent_burden_population",), 1.0),
    "acs_poverty_rate": (("acs_poverty_below_1_00",), ("acs_poverty_population",), 1.0),
    "acs_labor_force_rate": (("acs_labor_force",), ("acs_population_16plus",), 1.0),
    "acs_unemployment_rate": (("acs_unemployed",), ("acs_labor_force",), 1.0),
    "acs_worker_rate": (("acs_workers",), ("acs_population",), 1.0),
    "acs_transit_share": (("acs_workers_transit",), ("acs_workers",), 1.0),
    "acs_car_commute_share": (("acs_workers_car",), ("acs_workers",), 1.0),
    "acs_walk_commute_share": (("acs_workers_walk",), ("acs_workers",), 1.0),
    "acs_bike_commute_share": (("acs_workers_bike",), ("acs_workers",), 1.0),
    "acs_car_free_rate": (("acs_vehicles_households_0",), ("acs_households",), 1.0),
    "acs_bachelors_rate": (("acs_education_bachelors_plus",), ("acs_population_25plus",), 1.0),
    "acs_less_than_hs_rate": (("acs_education_less_than_hs",), ("acs_population_25plus",), 1.0),
    "dhc_white_share": (("dhc_population_white",), ("dhc_population",), 1.0),
    "dhc_black_share": (("dhc_population_black",), ("dhc_population",), 1.0),
    "dhc_asian_share": (("dhc_population_asian",), ("dhc_population",), 1.0),
    "dhc_native_share": (("dhc_population_native",), ("dhc_population",), 1.0),
    "dhc_other_race_share": (("dhc_population_other_race",), ("dhc_population",), 1.0),
    "dhc_hispanic_share": (("dhc_population_hispanic",), ("dhc_population",), 1.0),
    "dhc_female_share": (("dhc_population_female",), ("dhc_population",), 1.0),
    "dhc_male_share": (("dhc_population_male",), ("dhc_population",), 1.0),
    "dhc_children_share": (("dhc_population_under_18",), ("dhc_population",), 1.0),
    "dhc_elderly_share": (("dhc_population_over_65",), ("dhc_population",), 1.0),
}


# Bug fix (user, verbatim spec, 2026-08-30): "I want always the absolute
# value and in ( ) the relative value except where it does not make sense".
# `_DERIVED_FIELDS` above only covers US ACS/DHC columns (~23 pairs) -- every
# non-US country's real share columns (Andorra's `foreign_born_share`,
# WorldPop's `worldpop_male_share`, Mexico's `inegi_catholic_share`, Israel's
# `cbs_jewish_share`, ...) and even several US ones (`education_*_share`,
# `car_ownership_rate`, ...) had no absolute-numerator pairing at all, so
# they always rendered as their own disconnected row instead of being paired
# with their real absolute count column -- the exact bug the user reported
# live (Andorra popup: "Population 10.5" / "Foreign born share (%) 57.4%" /
# "Foreign born population 6.1" all as separate unpaired rows). This is the
# `_shape_popup_js` popup's OWN copy (absolute-column -> relative-field-key)
# of `code.pipeline.SHARE_COLUMNS`' numerator/relative-field pairing --
# transitLOS can't import that CS_transitLOS-application module (wrong
# dependency direction: pipeline.py imports FROM this package, not the
# reverse), so this is a parallel constant, same pattern as every other
# CS_transitLOS-derived vocabulary list already duplicated this session
# (`combined_map.py`'s `WEIGHT_COLUMN_CANDIDATES`/`ANOVA_REGRESSION_COLUMNS`)
# -- generated by walking `SHARE_COLUMNS`' every `(numerator, denominator)`
# candidate per relative key and keeping numerator -> key (first-seen wins
# when the same numerator name is a candidate for more than one relative
# key, which does not currently happen but is a safe tie-break if it ever
# does). `RATE_SOURCE_COLUMNS` entries (a rate already published directly by
# the source, e.g. `cbs_academic_degree_rate`) are deliberately NOT included
# here -- there is no absolute-count column to pair them with at all, which
# is exactly the user's own "except where it does not make sense" carve-out;
# those rows correctly stay standalone.
_POPUP_ABS_TO_REL: Dict[str, str] = {
    "acs5_householdsRenter": "acs_renter_rate",
    "acs5_householdsOwner": "acs_owner_rate",
    "acs5_rentBurdened": "acs_rent_burden_rate",
    "acs5_vehiclesHouseholds0": "acs_car_free_rate",
    "acs5_povertyBelow100": "acs_poverty_rate",
    "laborForce": "labor_force_rate",
    "unemployedResidents": "unemployment_rate",
    "employedResidents": "employment_rate",
    "acs5_workers": "acs_worker_rate",
    "carCommuters": "car_commute_share",
    "walkCommuters": "walk_share",
    "bikeCommuters": "bike_share",
    "ba_pendler_einpendler": "commuter_in_share",
    "ba_pendler_sameGemeindeWorkers": "local_worker_share",
    "acs5_educationBachelorsPlus": "acs_bachelors_rate",
    "acs5_educationLessThanHs": "acs_less_than_hs_rate",
    "acs5_educationHighSchool": "acs_high_school_rate",
    "acs5_educationSomeCollege": "acs_some_college_rate",
    "educationPrimaryOrLessPopulation": "education_primary_or_less_share",
    "educationSecondaryPopulation": "education_secondary_share",
    "educationUniversityPopulation": "education_university_share",
    "educationOtherTertiaryPopulation": "education_other_tertiary_share",
    "foreignBornPopulation": "foreign_born_share",
    "eustat_establishments": "eustat_establishments_rate",
    "eustat_birthsPeriod2021_2025": "eustat_birth_rate_2021_2025",
    "eustat_deathsPeriod2021_2025": "eustat_death_rate_2021_2025",
    "statcan_renterHouseholds": "statcan_renter_rate",
    "statcan_ownerHouseholds": "statcan_owner_rate",
    "moi_minorityEthnicityPopulation": "moi_minority_ethnicity_share",
    "dhc_whitePopulation": "dhc_white_share",
    "dhc_blackPopulation": "dhc_black_share",
    "dhc_asianPopulation": "dhc_asian_share",
    "dhc_nativePopulation": "dhc_native_share",
    "dhc_otherRacePopulation": "dhc_other_race_share",
    "dhc_hispanicPopulation": "dhc_hispanic_share",
    "dhc_nonwhitePopulation": "dhc_nonwhite_share",
    "dhc_age18to64Population": "dhc_working_age_share",
    "femalePopulation": "female_share",
    "malePopulation": "male_share",
    "under18Population": "children_share",
    "over65Population": "elderly_share",
    "adultPopulation": "adult_share",
    "minorityEthnicityPopulation": "minority_ethnicity_share",
    "religiousPopulation": "religious_share",
    "inegi_populationCatholic": "inegi_catholic_share",
    "inegi_populationNoReligion": "inegi_no_religion_share",
    "inegi_populationEvangelicalProtestant": "inegi_evangelical_share",
    "inegi_populationOtherReligion": "inegi_other_religion_share",
    "inegi_populationWithHealthcare": "inegi_healthcare_coverage_rate",
    "inegi_populationDisability": "inegi_disability_rate",
    "inegi_dwellingsInternet": "inegi_internet_rate",
    "inegi_dwellingsComputer": "inegi_computer_rate",
    "inegi_dwellingsCellphone": "inegi_cellphone_rate",
    "inegi_occupiedDwellings": "inegi_occupancy_rate",
    "carHouseholds": "car_ownership_rate",
    "ine_cl_urbanPopulation": "ine_cl_urban_share",
    "ine_cl_ruralPopulation": "ine_cl_rural_share",
    "cbs_jewishPopulation": "cbs_jewish_share",
    "cbs_muslimPopulation": "cbs_muslim_share",
    "cbs_christianPopulation": "cbs_christian_share",
    "cbs_druzePopulation": "cbs_druze_share",
    "cbs_otherReligionPopulation": "cbs_other_religion_share",
    "cbs_secularPopulation": "cbs_secular_share",
    "cbs_traditionalReligiosityPopulation": "cbs_traditional_religiosity_share",
    "cbs_religiousObservantPopulation": "cbs_religious_observant_share",
    "cbs_haredimPopulation": "cbs_haredim_share",
    "cbs_otherReligiosityPopulation": "cbs_other_religiosity_share",
    "worldpop_malePopulation": "worldpop_male_share",
    "worldpop_femalePopulation": "worldpop_female_share",
    "worldpop_under18Population": "worldpop_children_share",
    "worldpop_over65Population": "worldpop_elderly_share",
    "worldpop_adultPopulation": "worldpop_adult_share",
    "worldpop_urbanPopulation": "worldpop_urban_share",
    "urbanPopulation": "urban_share",
}


def _numeric_field_candidates(gdf: gpd.GeoDataFrame, extra_exclude: Sequence[str] = ()) -> List[str]:
    """Numeric, non-identifier columns eligible for the circle-size/opacity dropdowns.

    This is the ONE shared source every field-offering surface in this
    module builds from -- circle-size/opacity dropdowns, the click popup
    (`_popup_fields`), and every stats tab (ANOVA/Regression/Distribution,
    via `_stats_field_candidates`) -- so a fix made here (rather than in
    each of those call sites separately) applies everywhere at once.
    """
    exclude = _FIELD_EXCLUDE | set(extra_exclude)
    fields = []
    for col in gdf.columns:
        if col in exclude:
            continue
        if col in _WORLDPOP_DIFF_FIELDS and gdf[col].notna().sum() == 0:   # no real census to compare (constant): not a usable column
            continue
        try:
            if np.issubdtype(gdf[col].dtype, np.number):
                fields.append(col)
        except TypeError:
            continue
    # 2026-09-01 (live user report -- "many maps with Population density
    # (+0.44) and pop density in ANOVA and many other places, this doesn't
    # make any sense... only one population column and one worldpop
    # population column"): `pop_density` is the exact same people-per-km2
    # figure as whichever of `population_density` (census-source) /
    # `worldpop_population_density` (WorldPop) its underlying
    # `_population_column` happened to resolve to (see
    # `code.pipeline._add_derived_density_columns`'s docstring) -- with
    # either or both of those real, source-labeled columns also present,
    # `pop_density` is a third, exactly-duplicate entry rather than new
    # information. Only drop it when there's a real named-by-source column
    # to replace it with (an older/coarser resample, or a country with no
    # census join and somehow no WorldPop join either, still needs
    # `pop_density` as its only density figure). This mirrors the same fix
    # already applied to the click popup specifically
    # (`_column_metadata_rows`'s docstring) -- doing it here instead makes
    # it apply to every dropdown/tab at once, not just the popup.
    if "pop_density" in fields and (
        "population_density" in fields or "worldpop_population_density" in fields
    ):
        fields = [f for f in fields if f != "pop_density"]
    # 2026-09-02 (explicit user request, flagged from the same "too many
    # duplicate columns" family as the fix above): `workplaces_and_population_density`
    # is a literal alias of `pop_workplaces_density` -- see
    # `code.pipeline._add_derived_density_columns`'s own comment ("a
    # same-named alias of the pre-existing `pop_workplaces_density`... this
    # reuses that computation rather than re-deriving it") -- the two are
    # never present without each other (whichever grid has one has the
    # other, copied verbatim), so showing both is a pure duplicate, never
    # two different real measurements the way e.g. census vs. WorldPop
    # population density are. Keep the more descriptive/newer name.
    if "pop_workplaces_density" in fields and "workplaces_and_population_density" in fields:
        fields = [f for f in fields if f != "pop_workplaces_density"]
    return fields


def _preferred_density_field(fields: Sequence[str]) -> Optional[str]:
    """The best available population-density field in `fields`, for default circle-size/etc.

    Priority (verbatim user request: "workplaces and population density instead
    of population density or worldpop density... if not workplaces then
    population density instead of worldpop density"):
      1. the combined population+workplaces density (`pop_workplaces_density`, aliased
         `workplaces_and_population_density` -- see `_numeric_field_candidates`'s
         dedup, which keeps only one of the two names per city).
      2. real census-source `population_density`, then the legacy generic
         `pop_density`.
      3. `worldpop_population_density` -- last resort only, never preferred
         over a real census/workplaces-based density.
    `None` if none of these are offered at all.
    """
    for cand in (
        "pop_workplaces_density", "workplaces_and_population_density",
        "population_density", "pop_density",
        "worldpop_population_density",
    ):
        if cand in fields:
            return cand
    return None


# --- Relative-vs-absolute column classification -----------------------------
#
# Every numeric column produced by the pipeline is either an ABSOLUTE
# extensive quantity (a raw count that scales with the size of the geometry
# it was aggregated over: `population`, `acs_households`, `acs_workers_transit`)
# or a RELATIVE intensive one (a share, rate, density, median or mean, which
# is comparable across geometries of different size: `acs_transit_share`,
# `acs_poverty_rate`, `pop_density`, `acs_income_median_household`).
#
# That distinction decides which dropdown a column may appear in:
#   * RELATIVE only -> "Opacity by", "Circle size by", regression, ANOVA.
#     Mapping or correlating a raw count is meaningless here, because a
#     hexagon's count is mostly a function of how much land it covers.
#   * ABSOLUTE only -> the distribution tab's overlay bar, which SUMS the
#     column within each access-score bin; summing rates/medians is
#     nonsense, summing people/workplaces/households is exactly the intent.
#
# The rule is a NAMING CONVENTION match, deliberately not a hardcoded column
# list: the census/workplaces pipeline gains columns over time (e.g. a new
# `workplaces_density` or `pop_workplaces_density`) and they must classify correctly
# without this module being told about them. Anything not matching a
# relative marker is treated as absolute, which is the safe default because
# the pipeline's raw-count columns are the ones with no such suffix.
_RELATIVE_MARKERS = (
    "share", "rate", "ratio", "density", "pct", "percent",
    "median", "mean", "avg", "average", "index", "score",
    "_m2_", "_monthly", "_resolution", "urbanization", "level_of_service",   # prices per m2, labels and scores are never added up
    "per_capita", "per_km", "per_ha", "per_1000", "_per_",
    "municipality_population", "metro_population", "functional_area_population",   # the population of the area a cell lies in: the same value for every cell of it
)


# Columns a caller declares intensive although their names carry no marker (e.g. `rent_m2_p25_vc_2024`, `realPriceSaleM2_2025`).
EXTRA_RELATIVE_FIELDS: set = set()


def register_relative_fields(names: Sequence[str]) -> None:
    """Declare columns as relative (intensive) values: offered for colour/opacity/regression, never as a count (circle size, distribution).

    Args:
        names: Column names.
    """
    EXTRA_RELATIVE_FIELDS.update(str(n) for n in names)


def is_relative_field(col: str) -> bool:
    """True if `col`'s name marks it as a share/rate/density/median-style intensive value.

    Args:
        col: Column name.
    """
    if str(col) in EXTRA_RELATIVE_FIELDS:
        return True
    name = str(col).lower()
    return any(marker in name for marker in _RELATIVE_MARKERS)


def relative_fields(fields: Sequence[str]) -> List[str]:
    """`fields` filtered to relative (share/rate/density/...) columns, order preserved.

    Args:
        fields: Column names.
    """
    return [f for f in fields if is_relative_field(f)]


# Item 11: units on every field name shown to a person -- dropdown options,
# legends, popups -- not just the popup table (which already special-cases
# share/rate/pct/ratio fields, see `__isPercentField` in `_shape_popup_js`).
# Naming-convention match, same spirit as `_RELATIVE_MARKERS`: a suffix on
# the column name decides the unit, so newly-added pipeline columns pick up
# the right one automatically.
def field_unit_suffix(col: str) -> str:
    """`" (pop/km²)"`, `" (%)"`, `" (min)"`, `" (km/h)"`, or `""` -- appended to a field's display label.

    Args:
        col: Column name.
    """
    name = str(col).lower()
    if "_per_km2_buffer_" in name or name.endswith("_per_km2") or re.match(r"^(worldpop_|gba_)?pop_density_\d+k?m$", name):
        return " (per km²)"
    if name == "workplaces_density":
        return " (workplaces/km²)"
    if "density" in name:
        return " (pop/km²)"
    if any(marker in name for marker in ("share", "rate", "pct", "percent", "ratio")):
        return " (%)"
    if "kmh" in name or "km_h" in name:
        return " (km/h)"
    if "minutes" in name:
        return " (min)"
    return ""


# Acronyms / abbreviations that the generic humanizer would flatten ("Hud fmr 2 br county rent mean fy 2026").
_LABEL_ACRONYMS = {
    "hud": "HUD", "fmr": "FMR", "safmr": "SAFMR", "fhfa": "FHFA", "fy": "FY", "cagr": "CAGR", "br": "bedroom", "emal": "EMAL",
    "serpavi": "SERPAVI", "usrc": "US Religion Census", "lds": "LDS", "vc": "flats", "vu": "houses", "p25": "25th percentile",
    "p75": "75th percentile", "zip": "ZIP", "acs": "ACS", "eur": "EUR", "sqm": "m2",
}

_PARTY_ACRONYMS = {"psoe", "cdu", "afd", "fdp", "csu", "bsw", "pnv", "bnn", "ncp", "kmt", "dpp", "tpp"}

_ELECTION_RE = re.compile(r"^elec_(national|state|municipal)(?:_(\d{4})([a-z]*))?_(total_votes|turnout_rate|left_share|right_share|other_share|party_(.+)_share)$")


def _humanize_election_field(name: str) -> Optional[str]:
    """`elec_national_2024_left_share` -> "National election 2024: left bloc vote" (None for any other name)."""
    m = _ELECTION_RE.match(name)
    if not m:
        return None
    scope, year, suffix, metric, party = m.groups()
    kind = {"leg": "legislative", "council": "council"}.get(suffix or "", suffix or "")
    head = f"{scope.capitalize()} election" + (f" {year}" if year else "") + (f" ({kind})" if kind else "")
    if party:
        what = " ".join(w.upper() if len(w) <= 3 or w in _PARTY_ACRONYMS else w.capitalize() for w in party.split("_")) + " vote"
    else:
        what = {"total_votes": "valid votes", "turnout_rate": "turnout", "left_share": "left bloc vote", "right_share": "right bloc vote",
                "other_share": "other vote"}[metric]
    return f"{head}: {what}"


_TRAILING_STAT_WORDS = ("mean", "median", "avg", "average")


def _humanize_field_name(name: str) -> str:
    """CamelCase/snake_case field name -> a readable phrase, with a couple of targeted rewrites.

    Generic camelCase/snake_case-to-words for the common case, plus two
    naming-convention-based rewrites (same spirit as `_RELATIVE_MARKERS`/
    `field_unit_suffix`) for the two patterns this project's schemas
    actually use for compound concepts:
      - `...Households` (e.g. `motorcycleHouseholds`, `carHouseholds`) ->
        "Households with ..." (e.g. "Households with motorcycle").
      - `...Population` (e.g. `malePopulation`, `minorityEthnicityPopulation`)
        -> "... population" (e.g. "Male population").
    Anything else just gets space-separated and capitalized, e.g.
    `medianHouseholdIncome` -> "Median household income",
    `inegi_unemployment_rate` (already snake_case, from `SHARE_COLUMNS`) ->
    "Unemployment rate".
    """
    election = _humanize_election_field(name)
    if election:
        return election
    name = re.sub(r"(?i)(?<![a-z])m2(?![a-z0-9])", "sqm", name.replace("_m2", "_sqm"))
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", name.replace("_", " "))
    words = [w for w in words if w]
    if not words:
        return name
    if any(w.lower() in _LABEL_ACRONYMS for w in words):
        phrase = " ".join(_LABEL_ACRONYMS.get(w.lower(), w.lower()) for w in words)
        return phrase[0].upper() + phrase[1:]
    if len(words) > 1 and words[-1].lower() == "households":
        return "Households with " + " ".join(w.lower() for w in words[:-1])
    if len(words) > 1 and words[-1].lower() == "population":
        return " ".join(w.lower() for w in words[:-1]).capitalize() + " population"
    if len(words) > 1 and words[-1].lower() in _TRAILING_STAT_WORDS:   # "household size mean" -> "mean household size"
        words = [words[-1]] + words[:-1]
    return " ".join(w.lower() for w in words).capitalize()


# Targeted overrides for specific fields whose generic camelCase-to-words
# humanization reads awkwardly or ambiguously (e.g. "Education mean grade"
# for INEGI's `educationMeanGrade`, which is really "grado promedio de
# escolaridad" -- average completed YEARS of schooling, not a literal
# school "grade"). Keyed on the DE-PREFIXED logical name (checked before
# the generic humanizer), so it applies regardless of which country's
# source prefix the raw column carries.
#: Display names whose humanized form reads badly (column or logical name -> label): src/transitlos/i18n/field_labels_en.json, plus what studies register.
_FIELD_LABEL_OVERRIDES = json.loads((__import__("pathlib").Path(_ORIG_FILE).resolve().parents[1] / "i18n" / "field_labels_en.json").read_text(encoding="utf-8"))["labels"]


def _flo_js() -> str:
    """`_FIELD_LABEL_OVERRIDES` as a JavaScript object literal (the pages' own label functions read it)."""
    return json.dumps(_FIELD_LABEL_OVERRIDES, ensure_ascii=False)


def register_field_labels(labels: Dict[str, str]) -> None:
    """Study-specific display names (logical column name, i.e. without its source prefix -> label), e.g. English names for columns whose raw names are
    in Spanish. Used by every label function of the pages built afterwards in this process.

    Args:
        labels: ``{logical column: label}``.
    """
    _FIELD_LABEL_OVERRIDES.update({str(k): str(v) for k, v in labels.items()})


#: Columns of the map being built; `_global_twins` only pairs a global column with a local column that really exists there (the
#: equivalents table covers every country, so without this a Spanish map would show a US ACS name as the local name).
_TWIN_COLUMNS: Optional[set] = None


def _global_twins() -> Dict[str, str]:
    """`{global column: local column}` for the global-schema columns that repeat a differently named local census column."""
    try:
        from pycensus.global_names import equivalents

        pairs = [(l, g) for l, g in equivalents().items() if _TWIN_COLUMNS is None or (l in _TWIN_COLUMNS and g in _TWIN_COLUMNS)]
        return {g: l for l, g in pairs}
    except Exception:  # noqa: BLE001
        return {}


def _drop_identical_fields(fields: Sequence[str], df: pd.DataFrame) -> List[str]:
    """`fields` without the columns whose values repeat an earlier one exactly (2026-11-13 user report: "National election: right bloc vote"
    repeating "National election 2025: right bloc vote", and a runoff candidate's vote equal to their bloc's). Dated / local columns win over
    the period-free global twins (`pycensus.latest_columns` / `global_equivalents` names), which are compared last."""
    import hashlib

    twins = set(_global_twins())
    period_free = {c for c in fields if re.match(r"^elec_(national|state|municipal)_(left|right|other)_share$|^elec_(national|state|municipal)_(turnout_rate|total_votes)$", c)
                   or c in ("rent_per_m2_mean", "price_per_m2_mean", "rent_per_home_mean", "price_per_home_mean", "home_size_m2_mean")}
    keep_first = set(_WORLDPOP_DIFF_FIELDS)   # re-added to every selector by the callers: they must win their duplicate pair, or both show
    order = ([c for c in fields if c in keep_first] + [c for c in fields if c not in twins and c not in period_free and c not in keep_first]
             + [c for c in fields if (c in twins or c in period_free) and c not in keep_first])
    seen, drop = {}, set()
    tw = _global_twins()
    for g in fields:   # a global-name copy (pycensus add_global_equivalents) of a listed local column: the same values by construction, even
        if g in tw and tw[g] in fields and tw[g] != g:   # where the frame compared here lacks the copy
            drop.add(g)
    for c in order:
        if c in drop:
            continue
        if c not in df.columns:
            continue
        try:
            v = pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float)
        except Exception:  # noqa: BLE001
            continue
        if not np.isfinite(v).any():
            continue
        if np.nanmin(v) == np.nanmax(v):   # the same value on every cell (e.g. an all-zero count of a source without that data): no information
            drop.add(c)
            continue
        key = hashlib.sha1(np.round(np.nan_to_num(v, nan=-9.87e300), 9).tobytes()).hexdigest()
        if key in seen:
            drop.add(c)
        else:
            seen[key] = c
    drop |= _same_where_both(order, df, drop, period_free)
    return [c for c in fields if c not in drop]


def _same_where_both(order: Sequence[str], df: pd.DataFrame, already: set, period_free: AbstractSet[str] = frozenset()) -> set:
    """Columns that repeat another one wherever both have a value but cover different cells (2026-11-14 user report: "WorldPop
    underestimation (share)" next to the global twin "Worldpop underestimation share", "Labor force rate" next to "Labor force participation
    rate"): of each such pair the one with fewer values goes; with equal coverage the global-schema name stays (the name every map shares, so the
    cross-city ranking keeps it), except the period-free election names, which give way to the dated ones. Candidate pairs from a 4,000-row
    sample, confirmed on every row (relative tolerance 1e-5, at least 50 shared non-zero values over 90 % of the smaller column's cells)."""
    try:
        glob_names = set(_global_schema_definitions().keys())
    except Exception:  # noqa: BLE001
        glob_names = set()
    cols = [c for c in order if c in df.columns and c not in already]
    if len(cols) < 2:
        return set()
    try:
        M = np.column_stack([pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float) for c in cols])
    except Exception:  # noqa: BLE001
        return set()
    n = M.shape[0]
    rng = np.random.default_rng(0)
    S = M[rng.choice(n, size=min(n, 4000), replace=False)] if n > 4000 else M
    fin_s = np.isfinite(S)
    cover = np.isfinite(M).sum(axis=0)
    drop = set()
    for i in range(len(cols)):
        if cols[i] in drop or cover[i] == 0:
            continue
        both = fin_s[:, i:i + 1] & fin_s[:, i + 1:]
        if not both.any():
            continue
        x = S[:, i:i + 1]
        close = np.isclose(S[:, i + 1:], x, rtol=1e-5, atol=1e-9) | ~both
        cand = np.nonzero(close.all(axis=0) & ((both & (x != 0)).sum(axis=0) >= 5))[0] + i + 1
        for j in cand:
            if cols[j] in drop:
                continue
            bb = np.isfinite(M[:, i]) & np.isfinite(M[:, j])
            nz = bb & (M[:, i] != 0)
            # a real twin: the same non-zero values (not two mostly-zero counts) over nearly all of the smaller column's cells
            if nz.sum() < 50 or bb.sum() < 0.9 * min(cover[i], cover[j]) or not np.allclose(M[bb, i], M[bb, j], rtol=1e-5, atol=1e-9):
                continue
            rank = lambda k: (cover[k], cols[k] in _WORLDPOP_DIFF_FIELDS, cols[k] in glob_names and cols[k] not in period_free, -k)  # noqa: E731
            drop.add(cols[j] if rank(j) < rank(i) else cols[i])
            if cols[i] in drop:
                break
    return drop


_BUFFER_RE = re.compile(r"^(?P<base>.+)_per_km2_buffer_(?P<n>\d+)(?P<u>m|km)$")
_OLD_BUFFER_RE = re.compile(r"^(?P<p>worldpop_|gba_)?pop_density_(?P<n>\d+)(?P<u>m|km)$")
_BUFFER_BASES = {"population": "Population", "worldpop_population": "WorldPop population", "gba_population": "GBA population estimate"}


def display_field_name(col: str) -> str:
    """`col`'s cross-country-comparable display name: source prefix stripped, then humanized.

    2026-09-28, explicit user request: "the worldpop columns should always
    have worldpop in the column name even in dropdown boxes in all maps" --
    every OTHER source's prefix is deliberately stripped for cross-country
    comparability (see `_SOURCE_PREFIXES`'s docstring -- e.g. `cbs_population`/
    `inegi_population` both just read "Population"), but WorldPop columns
    specifically must keep a visible "WorldPop" marker in their display
    label everywhere a column name is shown (dropdowns, legends, metadata
    "Column" name), since a map can have BOTH a real census count and a
    WorldPop-derived one for the same logical field (e.g. `population` vs
    `worldpop_residents`) and losing the source label there would make them
    indistinguishable in the UI.

    Args:
        col: Column name.

    Returns:
        The display name.
    """
    old = _OLD_BUFFER_RE.match(str(col))   # the older names of the three default populations: population_per_km2_buffer_3km, worldpop_population_per_km2_buffer_3km, gba_population_per_km2_buffer_3km
    if old:
        return f"{_BUFFER_BASES[(old.group('p') or '') + 'population']} within {old.group('n')} {old.group('u')}"
    m = _BUFFER_RE.match(str(col))   # <column>_per_km2_buffer_<radius>: "Population within 3 km", "WorldPop population within 500 m"
    if m:
        base = _BUFFER_BASES.get(m.group("base")) or display_field_name(m.group("base"))
        return f"{base} within {m.group('n')} {m.group('u')}"
    if col in _FIELD_LABEL_OVERRIDES:   # e.g. worldpop_overestimation_share, whose own prefix must not be stripped
        return _FIELD_LABEL_OVERRIDES[col]
    is_worldpop = col.startswith("worldpop_")
    logical = strip_source_prefix(col)
    if logical in _FIELD_LABEL_OVERRIDES:
        name = _FIELD_LABEL_OVERRIDES[logical]
    else:
        name = _humanize_field_name(logical)
    # A global-schema column that repeats a differently named local census column keeps its global name only (no bracketed local name).
    return f"WorldPop {name}" if is_worldpop and not name.lower().startswith("worldpop") else name


def _workplaces_wording(label: str) -> str:
    """"workplaces" is shown as "workplaces" everywhere a label is displayed (the number counts workplaces)."""
    return re.sub(r"\bjobs\b", "workplaces", re.sub(r"\bJobs\b", "Workplaces", label))


def field_label(col: str) -> str:
    """A field's dropdown/legend display label, with its unit suffix (see `field_unit_suffix`).

    Args:
        col: Column name.

    Returns:
        The label with its unit.
    """
    if col in _FIELD_LABEL_OVERRIDES:
        return display_field_name(col)
    return _workplaces_wording(f"{display_field_name(col)}{field_unit_suffix(col)}")


def _disambiguated_field_labels(fields: Sequence[str]) -> Dict[str, str]:
    """`{col: label}` for a dropdown option list, same collision fix `_column_metadata_rows` uses.

    Two differently-sourced columns (e.g. `population` and `census_residents`)
    can share an identical `field_label` even though they hold different
    values -- without this, a dropdown built from `field_label` alone shows
    two indistinguishable options both literally reading "Population". Any
    name shared by more than one column in `fields` gets its column name
    appended in parens to tell them apart.
    """
    labels = {f: field_label(f) for f in fields}
    counts: Dict[str, int] = {}
    for label in labels.values():
        counts[label] = counts.get(label, 0) + 1
    out = {f: (f"{label} \u00b7 {source_label(f)}" if counts[label] > 1 else label) for f, label in labels.items()}
    again: Dict[str, int] = {}
    for label in out.values():
        again[label] = again.get(label, 0) + 1
    twins = _global_twins()
    return {f: (f"{label} ({'global name' if f in twins else f.replace('_', ' ')})" if again[label] > 1 else label) for f, label in out.items()}


def absolute_fields(fields: Sequence[str]) -> List[str]:
    """`fields` filtered to absolute raw-count columns -- the exact complement of `relative_fields`.

    Args:
        fields: Column names.
    """
    return [f for f in fields if not is_relative_field(f)]


def _percentile_domain(series: pd.Series, lo: float = 5, hi: float = 95) -> Tuple[float, float]:
    """`(p5, p95)` of `series` (falls back to true min/max if that range is degenerate).

    Used for the opacity-by-field mapping instead of true min/max: a field
    with a long tail (income, population) would otherwise map almost every
    cell into a narrow sliver of the 0-1 opacity range near one end,
    leaving no visible contrast. Clipping to the 5th/95th percentile before
    normalizing spreads the bulk of the data across the full opacity range;
    values outside it simply clamp to fully faint/opaque.

    Zero/missing values are excluded before computing percentiles -- for
    most of these fields (income, counts, ...) `0`/null means "no data",
    not "the true value is zero", and leaving them in skews the percentile
    bounds toward the low end.
    """
    values = series.to_numpy(dtype=float)
    values = values[np.isfinite(values) & (values != 0)]
    if values.size == 0:
        return (0.0, 1.0)
    p_lo, p_hi = float(np.percentile(values, lo)), float(np.percentile(values, hi))
    if p_hi - p_lo < 1e-12:
        return _finite_domain(series)
    return (p_lo, p_hi)


#: Default "Circle size by", first available: population plus workplaces, then population, then the WorldPop population (all counts, never a density).
_DEFAULT_CIRCLE_FIELDS = ("pop_workplaces_total", "populationAndWorkplaces", "population", "worldpop_residents")


def _stats_field_candidates(gdf: gpd.GeoDataFrame) -> List[str]:
    """Numeric, non-identifier, non-score columns available for regression/ANOVA."""
    return _numeric_field_candidates(gdf, extra_exclude=["level_of_service"])


_WORLDPOP_DIFF_FIELDS = ("population_overestimation_vs_census", "population_underestimation_vs_census",
                        "worldpop_overestimation_share", "worldpop_underestimation_share")


def _stats_count_fields(fields: List[str]) -> List[str]:
    """Subset of `fields` usable as the distribution tab's overlay bar (absolute counts)."""
    return absolute_fields(fields)
