"""Simplified column list + relevance ordering + election-party rules for the stats panel / dropdowns of a MapLibre page.

Build time (`column_select_script`): from the finest grid (`level_of_service` + `population` weights) compute, per candidate column,
  * `r2`    weighted R^2 against level_of_service (best of raw / log, like the Regression tab) -> dropdown order of regression / opacity-by,
  * `anova` |difference in mean level_of_service between the high and low half| (like the Census tab) -> order of the other selectors,
  * `simple` the simplified column set: every derived / global-schema column, plus the single most relevant (highest R^2) column of each
    local topic (elections, housing price, rent, race ...; two for race); election parties: only the 4 most voted parties per election
    when they hold > 5% of the votes.
Run time (`COLUMN_SELECT_JS`): `window.__colVisible(col)` (simplified unless the "Extended census" checkbox is on, plus the scope rule: at
nation scope no state / municipal election parties and, outside the US, only the left / right proxies), used by the Census and Regression
tabs and by the custom dropdowns (which are also ordered by relevance). `COLUMN_TYPE_JS` adds the type selector (Count, Share, Density ...). Pass `simplified_columns` to override the heuristic.
"""
from __future__ import annotations

from typing import Any, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import geopandas as gpd

import json
import re
from typing import Dict, Iterable, List, Optional

import numpy as np
from pygeofeatures.landuse.worldwide.osm import SHARE_COLUMNS as LANDUSE_SHARES

_TOPICS = [  # (topic, regex, how many to keep)
    ("election", r"elec|vote|party|left_|right_|democrat|republican", 2),
    ("rent", r"rent", 1),
    ("housing price", r"price|sale|sold|buy|home_?value|house_?value|median_?value", 1),
    ("race", r"race|white|black|ethnic|hispanic|latino|asian|foreign|immigr", 2),
    ("income", r"income|wage|salary", 1),
    ("education", r"educat|degree|school", 1),
    ("age", r"age_|_age|elderly|young|children", 1),
]
_PARTY = re.compile(r"^(?P<prefix>.*elec_(?:national|state|municipal)_\d{4})_party_(?P<party>.+?)_(?P<kind>votes|share)$")
_ALWAYS = {"population", "urbanization_smod", "level_of_service", "pop_density", "population_per_km2_buffer_500m", "population_per_km2_buffer_1km", "population_per_km2_buffer_2km", "population_per_km2_buffer_3km", "population_per_km2_buffer_4km", "population_per_km2_buffer_5km", "worldpop_population_per_km2_buffer_500m", "worldpop_population_per_km2_buffer_1km", "worldpop_population_per_km2_buffer_2km", "worldpop_population_per_km2_buffer_3km", "worldpop_population_per_km2_buffer_4km", "worldpop_population_per_km2_buffer_5km", "gba_population_per_km2_buffer_500m", "gba_population_per_km2_buffer_1km", "gba_population_per_km2_buffer_2km", "gba_population_per_km2_buffer_3km", "gba_population_per_km2_buffer_4km", "gba_population_per_km2_buffer_5km", "pop_workplaces_density", "workplaces_share", "population_per_km2_buffer_500m", "population_per_km2_buffer_1km", "population_per_km2_buffer_2km", "population_per_km2_buffer_3km", "population_per_km2_buffer_4km", "population_per_km2_buffer_5km", "worldpop_population_per_km2_buffer_500m", "worldpop_population_per_km2_buffer_1km", "worldpop_population_per_km2_buffer_2km", "worldpop_population_per_km2_buffer_3km", "worldpop_population_per_km2_buffer_4km", "worldpop_population_per_km2_buffer_5km", "gba_population_per_km2_buffer_500m", "gba_population_per_km2_buffer_1km", "gba_population_per_km2_buffer_2km", "gba_population_per_km2_buffer_3km", "gba_population_per_km2_buffer_4km", "gba_population_per_km2_buffer_5km"}


def _wcorr2(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    m = np.isfinite(x) & np.isfinite(y) & np.isfinite(w) & (w > 0)
    if m.sum() < 8:
        return 0.0
    x, y, w = x[m], y[m], w[m]
    sw = w.sum()
    mx, my = (w * x).sum() / sw, (w * y).sum() / sw
    cov = (w * (x - mx) * (y - my)).sum() / sw
    vx, vy = (w * (x - mx) ** 2).sum() / sw, (w * (y - my) ** 2).sum() / sw
    return float(cov * cov / (vx * vy)) if vx > 0 and vy > 0 else 0.0


def _anova_diff(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    m = np.isfinite(x) & np.isfinite(y) & np.isfinite(w) & (w > 0)
    if m.sum() < 8:
        return 0.0
    x, y, w = x[m], y[m], w[m]
    med = float(np.median(x))
    lo, hi = x < med, x >= med
    if not lo.any() or not hi.any():
        lo, hi = x <= med, x > med
        if not lo.any() or not hi.any():
            return 0.0
    return float(abs((w[hi] * y[hi]).sum() / w[hi].sum() - (w[lo] * y[lo]).sum() / w[lo].sum()))


def _num(v: Any) -> float:
    """`v` as a sortable number (NaN / None sort last)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return -1.0
    return v if v == v else -1.0


def column_stats(gdf: gpd.GeoDataFrame, fields: Iterable[str], score_col: str = "level_of_service") -> Dict[str, Dict[str, float]]:
    """`{field: {r2, anova}}` for every numeric field present on `gdf`.

    Args:
        gdf: Finest map level.
        fields: Columns to rate.
        score_col: Score column.
    """
    y = np.asarray(gdf[score_col], dtype=float) if score_col in gdf.columns else None
    w = np.asarray(gdf["population"], dtype=float) if "population" in gdf.columns else np.ones(len(gdf))
    out: Dict[str, Dict[str, float]] = {}
    if y is None:
        return out
    pop = np.asarray(gdf["population"], dtype=float) if "population" in gdf.columns else None
    from .build import is_relative_field as _is_relative
    for f in fields:
        if f not in gdf.columns:
            continue
        try:
            x = np.asarray(gdf[f], dtype=float)
        except (TypeError, ValueError):
            continue
        with np.errstate(all="ignore"):
            r2 = _wcorr2(x, y, w)
            pos = np.where(x > 0, x, np.nan)
            r2 = max(r2, _wcorr2(np.log(pos), y, w))
            # Census-tab relevance (|difference of mean level_of_service between the high and the low half|). A COUNT column is ranked by its SHARE equivalent (count per
            # resident): the Census tab compares relative columns, and a raw count mostly measures how big the cell is.
            xa = x
            if pop is not None and not _is_relative(f):
                xa = np.where(pop > 0, x / np.where(pop > 0, pop, np.nan), np.nan)
            out[f] = {"r2": r2, "anova": _anova_diff(xa, y, w)}
    return out


def top_parties(gdf: gpd.GeoDataFrame, max_parties: int = 4, min_share: float = 0.05) -> set:
    """Party columns to keep: per election (prefix) the `max_parties` most voted parties whose vote share is above `min_share`.

    Args:
        gdf: Finest map level.
        max_parties: Parties kept per election.
        min_share: Smallest vote share kept.
    """
    w = np.asarray(gdf["population"], dtype=float) if "population" in gdf.columns else None
    groups: Dict[str, Dict[str, Dict[str, float]]] = {}
    for c in gdf.columns:
        m = _PARTY.match(str(c))
        if not m:
            continue
        v = np.asarray(gdf[c], dtype=float)
        if m.group("kind") == "votes":
            tot = float(np.nansum(v))
        else:   # share column: weight by population
            tot = float(np.nansum(v * w)) if w is not None else float(np.nansum(v))
        groups.setdefault(m.group("prefix"), {}).setdefault(m.group("party"), {})[m.group("kind")] = tot
    keep = set()
    for prefix, parties in groups.items():
        score = {p: (d.get("votes", d.get("share", 0.0))) for p, d in parties.items()}
        total = sum(score.values()) or 1.0
        ranked = sorted(score, key=score.get, reverse=True)
        chosen = [p for p in ranked[:max_parties] if score[p] / total > min_share]
        for p in chosen:
            keep.update(f"{prefix}_party_{p}_{k}" for k in ("votes", "share"))
    all_party_cols = {c for c in gdf.columns if _PARTY.match(str(c))}
    return keep, all_party_cols


_LEVELS = ("national", "state", "municipal")
TIERS = ("world", "country", "local")   # where a column's name is understood: every country (global schema), the map's country, only a region / place
_LOCAL = re.compile(r"(^|_)elec_(state|municipal)_|_(senate|governor)_")


def world_names() -> frozenset:
    """Feature names of the global schema (the columns every country shares)."""
    try:
        from pycensus.canonical import global_feature_names
        return frozenset(global_feature_names())
    except Exception:  # noqa: BLE001 -- a map built without pycensus has no worldwide names
        return frozenset()


def column_tier(col: str, world: frozenset) -> str:
    """Tier of a column: ``world`` (global-schema name, or a derived one such as the density of people and workplaces), ``local`` (state / municipal
    elections and their parties) or ``country`` (the rest: the national sources of the map's country).

    Args:
        col: Column name.
        world: Global-schema feature names (``world_names()``).
    """
    if col in world or re.match(r"^(pop|workplaces|pop_workplaces|population|worldpop)(_|$)", col) or re.match(r"^elec_(national|state|municipal)_(left|right|other)_share$", col):
        return "world" if not _LOCAL.search(col) or col in world else "local"
    return "local" if _LOCAL.search(col) else "country"


def _elec(level: str, kind: str, us: bool) -> List[str]:
    """Candidates for one election concept: the global name, the US party names, then the year-labelled columns of the city maps
    (`re:` = regular expression; the latest year wins)."""
    g = {"left": "left_share", "right": "right_share", "other": "other_share", "turnout": "turnout_rate"}[kind]
    out = []
    if us and kind in ("left", "right", "turnout"):
        k = {"left": "democrat_share", "right": "republican_share", "turnout": "turnout"}[kind]
        out += [f"elec_{level}_{k}"] + ([f"2024_president_{k}"] if level == "national" else []) + ([f"2024_senate_{k}"] if level == "state" else [])
    out += [f"elec_{level}_{g}", f"elec_{level}_turnout"] if kind == "turnout" else [f"elec_{level}_{g}"]
    out += [f"re:^elec_{level}_(\\d{{4}})_{g}$", f"re:^elec_{level}_(\\d{{4}})[a-z]+_{g}$"]
    return out


#: sources whose prefix a column may carry
SOURCES = ("ine", "eustat", "worldpop", "ba", "sii", "statcan", "lodes", "acs5", "ushs", "destatis", "cbs", "inegi", "dgbas")


def _tw(name: str, *extra: str) -> List[str]:
    """A column name with its source-prefixed twins of the usual sources (``ine_``, ``eustat_``, ``worldpop_``)."""
    return [name, f"ine_{name}", f"eustat_{name}", f"worldpop_{name}", *extra]


def template(us: bool) -> List[tuple]:
    """The fixed simplified template, by topic: `(concept, [candidate columns, canonical name first], ...)`; the first candidate present wins. Every topic has its counts
    and its shares (a selector takes the kind it needs); where a topic names its groups by data (ethnocultural groups, the density buffer) the groups are picked in
    `column_select_script`.

    Args:
        us: US map (US column names).
    """
    T = [
        # 1 population
        ("Population", ["population"]),
        ("Workplaces", ["workplaces", "workplaces_total", "lodes_wac_workplaces", "statcan_workplaces", "sii_cl_workplaces", "ba_workplaces"]),
        ("Population + workplaces", ["pop_workplaces_total", "populationAndWorkplaces"]),
        ("Male population", _tw("malePopulation")), ("Female population", _tw("femalePopulation")),
        ("Gender: male share", ["male_share", "worldpop_male_share"]), ("Gender: female share", ["female_share", "worldpop_female_share"]),
        ("Population under 18", _tw("under18Population")), ("Population 65 and over", _tw("over65Population")),
        ("Age: under 18 share", ["under18_share", "under18Population_share", "worldpop_children_share", "ine_under18Population_share"]),
        ("Age: over 65 share", ["over65_share", "over65Population_share", "worldpop_elderly_share", "ine_over65Population_share"]),
        ("Pregnancies", _tw("pregnancies")),
        ("Urban population", ["urbanPopulation", "worldpop_urbanPopulation"]), ("Urban population share", ["urban_population_share"]),
        ("Disabled population", _tw("disabledPopulation")), ("Disabled population share", ["disabled_share"]),
        ("Median age", ["medianAge", "ageMedian", "median_age", "ine_medianAge", "cbs_ageMedian"]),
        ("Population per km2", ["population_per_km2", "population_density", "pop_density", "worldpop_population_density"]),
        ("Population per km2 within 500 m", ["population_per_km2_buffer_500m", "worldpop_population_per_km2_buffer_500m", "gba_population_per_km2_buffer_500m"]),
        ("Population per km2 within 1 km", ["population_per_km2_buffer_1km", "worldpop_population_per_km2_buffer_1km", "gba_population_per_km2_buffer_1km"]),
        ("Population per km2 within 2 km", ["population_per_km2_buffer_2km", "worldpop_population_per_km2_buffer_2km", "gba_population_per_km2_buffer_2km"]),
        ("Population per km2 within 3 km", ["population_per_km2_buffer_3km", "worldpop_population_per_km2_buffer_3km", "gba_population_per_km2_buffer_3km"]),
        ("Population per km2 within 4 km", ["population_per_km2_buffer_4km", "worldpop_population_per_km2_buffer_4km", "gba_population_per_km2_buffer_4km"]),
        ("Street length within 1 km (per km²)", ["streetLength_per_km2_radius_1km", "street_length_m_per_km2_buffer_1km"]), ("Street length within 3 km (per km²)", ["streetLength_per_km2_radius_3km", "street_length_m_per_km2_buffer_3km"]),
        ("N nodes within 1 km (per km²)", ["nNodes_per_km2_radius_1km", "street_intersections_per_km2_buffer_1km"]), ("N nodes within 3 km (per km²)", ["nNodes_per_km2_radius_3km", "street_intersections_per_km2_buffer_3km"]),
        ("Population per km2 within 5 km", ["population_per_km2_buffer_5km", "worldpop_population_per_km2_buffer_5km", "gba_population_per_km2_buffer_5km"]),
        ("Households", _tw("households")),
        ("Household size (persons)", ["householdSizeMean", "mean_household_size", "householdSizeMedian", "people_per_household"]),
        # 2 transport
        ("Cars per capita", ["cars_per_capita"]),
        # the shares of a page (transitlos.web.mode_columns): transit against motorized trips, walking on its own, of all trips
        ("Transit share", ["transit_share"]), ("Walk share", ["walk_share"]), ("Walking and cycling share", ["active_share"]), ("Bike share", ["bike_share"]),
        # the three broad groups (always together; shares of their sum) and the detailed modes
        ("Transit commute share", ["transit_commute_share", "public_transport_commute_share", "commute_transit_share", "share_transit"]),
        ("Motorized commute share", ["motorized_commute_share", "share_motorized"]),
        ("Active commute share", ["active_commute_share", "share_active"]),
        ("Car commute share", ["car_commute_share"]), ("Walking commute share", ["walk_commute_share", "share_walk"]), ("Cycling commute share", ["bike_commute_share"]),
        ("Public transport commuters", ["publicTransportCommuters"]), ("Motorized commuters", ["motorizedCommuters"]), ("Car commuters", ["carCommuters"]),
        ("Walking commuters", ["walkCommuters"]), ("Cycling commuters", ["bikeCommuters"]),
        # median over all modes (never a mean, never one mode); the full tables may also have bins (``..._bin_<lo>_<hi>`` shares) and per-mode values (``tripTimeMedian_<mode>``)
        ("Median trip time", ["commuteTimeResidentsMedian", "commuteTimeMedian", "tripTimeMedian", "commuteTimeWorkersMedian"]),
        ("Median trip speed", ["commuteSpeedResidentsMedian", "commuteSpeedMedian", "tripSpeedMedian", "commuteSpeedWorkersMedian"]),
        ("Median trip distance", ["commuteDistanceResidentsMedian", "commuteDistanceMedian", "tripDistanceMedian", "commuteDistanceWorkersMedian"]),
        # 3 education
        ("Primary education or less", _tw("educationPrimaryOrLessPopulation")), ("Secondary education", _tw("educationSecondaryPopulation")),
        ("University education", _tw("educationUniversityPopulation")), ("Other tertiary education", _tw("educationOtherTertiaryPopulation")),
        ("Education: basic or less share", ["education_basic_or_less_share", "educationPrimaryOrLess_share", "educationPrimaryOrLessPopulation_share", "less_than_high_school_share"]),
        ("Education: secondary share", ["education_secondary_share", "educationSecondary_share", "educationSecondaryPopulation_share"]),
        ("Education: university share", ["university_share", "educationUniversity_share", "educationUniversityPopulation_share", "bachelors_or_higher_share"]),
        ("Education: other tertiary share", ["education_other_tertiary_share", "educationOtherTertiary_share", "educationOtherTertiaryPopulation_share"]),
        # 4 employment
        ("Unemployed residents", _tw("unemployedResidents")),
        ("Unemployment rate", ["unemployment_rate", "unemploymentRate"]),
        # 5 income
        ("Median income per person", ["incomePerCapitaMedian", "income_per_capita_median", "median_household_income", "medianHouseholdIncome"]),
        ("Mean income per person", ["incomePerCapitaMean", "income_per_capita_mean", "meanHouseholdIncome", "ine_meanHouseholdIncome", "ine_incomeGrossHouseholdMean", "eustat_incomeFamilyMean"]),
        ("Population in poverty", _tw("povertyBelow100") + _tw("povertyPopulation")), ("Poverty rate", ["poverty_share"]),
        ("At-risk-of-poverty rate", ["atRiskOfPovertyRate"]),
        ("GDP per capita", ["gdpPerCapitaPps", "gdp_per_capita"]),
        ("Gini index", ["income_gini_index", "giniIndex", "ine_giniIndex"]),
        # 6 migration
        ("Foreign-born population", _tw("foreignBornPopulation")),
        ("Foreign-born share", ["foreign_born_share", "foreignBornPopulation_share", "foreignBorn_share", "ine_foreignBornPopulation_share", "eustat_foreignBornPopulation_share"]),
        # 7 ethnoculture (the main groups are picked by data in column_select_script)
        ("Minority ethnoculture population", ["ethnoculturalMinority"]), ("Minority ethnoculture share", ["ethnoculturalMinority_share"]),
    ]
    # 8 elections
    for lv in _LEVELS:
        for kind, label in (("left", "Democrat share" if us else "left share"), ("right", "Republican share" if us else "right share"), ("other", "other share"), ("turnout", "turnout rate")):
            T.append((f"Election {lv}: {label}", _elec(lv, kind, us)))
    T += [
        # 9 housing
        ("Median dwelling size", ["home_size_m2_median", "listing_median_area_m2", "home_size_m2_mean", "homeSizeM2Mean", "eustat_dwellingAvgUsefulArea", "roomsMedian", "roomsMean"]),   # m2, or rooms where no m2 are published
        ("Rent per m2", ["rent_per_m2_mean", "listing_rent_per_m2", "rentPerM2Mean", "serpavi_rent_m2_latest"]),
        ("Rent per home", ["rent_per_home_mean", "rentMedianGross", "rent_median", "tenantMedianMonthlyShelterCostsForRentedDwellings"]),
        ("Price per m2", ["price_per_m2_mean", "listing_price_per_m2", r"re:^\w+_valor_tasado_total_eur_m2_(\d{4})$"]),
        ("Price per home", ["price_per_home_mean", "homeValueMedian", "ownerMedianValueOfDwellings"]),
        ("Built before 1945", ["dwellings_built_before_1945_share"]), ("Built 1945-1970", ["dwellings_built_1945_1970_share"]),
        ("Built 1970-2000", ["dwellings_built_1970_2000_share"]), ("Built after 2000", ["dwellings_built_after_2000_share"]),
        ("Owner households", ["ownerHouseholds"]), ("Renter households", ["renterHouseholds"]),
        ("Owner households share", ["owner_households_share", "owner_share"]), ("Renter households share", ["renter_households_share", "renter_share"]),
        ("Median year built", ["yearBuiltMedian", "year_built_median", "gba_yearBuiltMedian"]),
        ("Median building height", ["buildingHeightMedian", "building_height_median", "gba_buildingHeightMedian"]),
        ("Dwellings per building", ["dwellingsPerBuilding", "dwellings_per_building"]),
        # 10 WorldPop (and the built-area estimate)
        ("WorldPop population", ["worldpop_population", "worldpopPopulationEstimate"]),
        ("WorldPop overestimation", ["population_overestimation_vs_census", "worldpop_population_overestimation_vs_census"]), ("WorldPop underestimation", ["population_underestimation_vs_census", "worldpop_population_underestimation_vs_census"]),
        ("WorldPop overestimation (share)", ["worldpop_overestimation_share"]), ("WorldPop underestimation (share)", ["worldpop_underestimation_share"]),
        ("Built-area population estimate", ["gba_builtSurfacePopulation", "builtAreaPopulationEstimate"]),
        ("Population overestimation from built area", ["gba_population_overestimation_vs_census", "builtAreaOverestimation"]), ("Population underestimation from built area", ["gba_population_underestimation_vs_census", "builtAreaUnderestimation"]),
        ("Population overestimation share from built area", ["gba_overestimation_share", "builtAreaOverestimationShare"]), ("Population underestimation share from built area", ["gba_underestimation_share", "builtAreaUnderestimationShare"]),
        # 11 geography (the area the cell is in, if any)
        ("UN metro area population", ["metro_population"]), ("Functional area population", ["functional_area_population"]),
        # 12 land use
        ("Land use", ["landuse"]), *[(c, [c]) for c in LANDUSE_SHARES],
    ]
    return T


_RELIGION = re.compile(r"(catholic|christian|muslim|jewish|protestant|evangel|hindu|buddhist|baptist|latter_day|lds|orthodox|sikh|no_religion|nonreligious|druze|secular|haredi|nondenominational|mainline|pentecostal|presbyterian|methodist|lutheran|episcopal|anglican)", re.I)
_ETHNIC = re.compile(r"(^|_)(white|black|hispanic|latino|asian|native|indigenous|pacific|arab|jew|jewish|haredi|ultra_orthodox|secular|roma|mestizo|afro|other_race|two_or_more)(_|$)", re.I)
_TOTALS = re.compile(r"^(.*_)?(religious|adherents|congregations|minority_religion|ethnoculturalMinority|ethnoculturalMajority)_share$", re.I)   # sums of groups, not groups


def main_groups(finest: Optional[gpd.GeoDataFrame], fields: List[str], top: Optional[int] = None, min_share: float = 0.05) -> List[str]:
    """The ethnocultural groups of the place: every share column of an ethnic, racial, religious or cultural group whose population-weighted mean is at least 5 % (largest
    first), religions among them: in the US black, Hispanic, white, Catholic, Southern Baptist ...; in Israel secular Jews, orthodox Jews, Arabs ...

    Args:
        finest: Finest map level.
        fields: Available columns.
        top: Most groups kept (``None`` = every group above ``min_share``).
        min_share: Smallest mean share kept (0.05 = 5 % of the population).
    """
    cand = [f for f in fields if (_RELIGION.search(f) or _ETHNIC.search(f)) and re.search(r"(share|pct)$", f) and "congregation" not in f and "minority" not in f.lower() and "foreign" not in f and not _TOTALS.match(f)]
    shares_of = {re.sub(r"(_share|_pct)$", "", f).lower() for f in cand}
    counts = [f for f in fields if (_RELIGION.search(f) or _ETHNIC.search(f)) and re.search(r"Population$", f) and "foreign" not in f and "minority" not in f.lower()
              and re.sub(r"Population$", "", f).lower() not in shares_of]   # a group with a count and no share column (Muslim residents): its count stands for it
    if finest is None or not (cand or counts):
        return []
    try:
        w = np.asarray(finest["population"], dtype=float) if "population" in finest else None
    except Exception:  # noqa: BLE001
        w = None
    scores = []
    for c in cand:
        try:
            v = np.asarray(finest[c], dtype=float)
        except Exception:  # noqa: BLE001
            continue
        m = np.isfinite(v) & (np.isfinite(w) & (w > 0) if w is not None else True)
        if not np.any(m):
            continue
        mean = float(np.average(v[m], weights=w[m] if w is not None else None))
        scale = 100.0 if np.nanmax(v[m]) > 1.5 else 1.0
        scores.append((mean / scale, c))
    for c in counts:
        try:
            v = np.asarray(finest[c], dtype=float)
        except Exception:  # noqa: BLE001
            continue
        if w is None:
            continue
        m = np.isfinite(v) & np.isfinite(w) & (w > 0)
        if m.any() and float(w[m].sum()) > 0:
            scores.append((float(v[m].sum() / w[m].sum()), c))
    return [c for sh, c in sorted(scores, reverse=True)[:top] if sh >= min_share]


_BUFFER = re.compile(r"population_per_km2_buffer_(\d+)(m|km)$")


def best_buffer(columns: List[str], stats: Dict[str, Dict[str, float]]) -> Optional[str]:
    """Of the density buffers present, the one with the highest influence on the level of service (weighted R2): the one the simplified list keeps."""
    buf = [c for c in columns if _BUFFER.search(c)]
    return max(buf, key=lambda c: _num(stats.get(c, {}).get("r2"))) if buf else None


#: street-network columns (pycensus.transport.centrality): the simplified list keeps the most influential density column and the most influential centrality column
STREET_DENSITY = ("streetLength_per_km2_radius_1km", "streetLength_per_km2_radius_3km", "nNodes_per_km2_radius_1km", "nNodes_per_km2_radius_3km")
STREET_CENTRALITY = ("streetBetweenness1km", "streetBetweenness3km", "streetBetweenness10km", "streetHarmonicCloseness1km", "streetHarmonicCloseness3km")


def best_of(columns: List[str], names: Iterable[str], stats: Dict[str, Dict[str, float]]) -> Optional[str]:
    """Of the columns in ``names`` that are present, the one with the highest influence on the level of service (weighted R2)."""
    have = [c for c in names if c in columns]
    return max(have, key=lambda c: _num(stats.get(c, {}).get("r2"))) if have else None


def template_columns(fields: List[str], us: bool) -> tuple:
    """Resolve the template against the available fields -> (columns in template order, {concept: column or None}).

    Args:
        fields: Available columns.
        us: US map.
    """
    have = set(fields)
    resolved: Dict[str, Optional[str]] = {}
    for concept, cands in template(us):
        resolved[concept] = None
        for c in cands:
            if c.startswith("re:"):   # e.g. elec_national_2024_left_share: the latest year
                rx = re.compile(c[3:])
                hits = sorted((f for f in fields if rx.match(f)), key=lambda f: rx.match(f).group(1), reverse=True)
                if hits:
                    resolved[concept] = hits[0]
                    break
            elif c in have:
                resolved[concept] = c
                break
        if resolved[concept] is None:   # a source-prefixed twin of a canonical name (ine_xxx / eustat_xxx / worldpop_xxx)
            resolved[concept] = next((f for c in cands if not c.startswith("re:") for f in fields if f.endswith("_" + c) and f.split("_")[0] in SOURCES), None)
    cols = [c for c in resolved.values() if c]
    return list(dict.fromkeys(cols)), resolved


COLUMN_SELECT_JS = r"""
(function() {
  var S = window.__colSelect || {};
  window.__extendedCensus = false;
  function isPartyCol(c) { return /elec_(national|state|municipal)_\d{4}_party_/.test(c); }
  function scopeNation() { try { return window.__scopeLevel ? window.__scopeLevel() === 'nation' : false; } catch (e) { return false; } }
  var isUS = !!S.us;
  // Minor parties are judged on the active scope: the nation's most voted parties when the scope is the nation (or zoomed out), the
  // state's / county's / place's own when the scope is that area. Same rule as pycensus `minor_party_columns` (top 4 above 5%).
  var PARTY_RE = /^(.*elec_(?:national|state|municipal)_\d{4}[A-Za-z]*)_party_(.+?)_(votes|share)$/, majorCache = new WeakMap();
  function majorParties(d) {
    if (majorCache.has(d)) return majorCache.get(d);
    var groups = {}, w = d.population, F = (d.__facts && d.__facts.sum) || {};   // the totals of the columns that are files of their own (studytools.lazy_stats)
    Object.keys(d).forEach(function(c) {
      var m = PARTY_RE.exec(c); if (!m || (F[c] == null && !Array.isArray(d[c]))) return;
      var a = F[c] == null ? d[c] : [], t = F[c] || 0;
      for (var i = 0; i < a.length; i++) { var v = a[i]; if (v == null || isNaN(v)) continue; t += (m[3] === 'votes') ? v : v * (w && w[i] != null ? w[i] : 1); }
      var g = groups[m[1]] = groups[m[1]] || {}; (g[m[2]] = g[m[2]] || {})[m[3]] = t;
    });
    var keep = {};
    Object.keys(groups).forEach(function(pre) {
      var sc = {}, tot = 0;
      Object.keys(groups[pre]).forEach(function(p) { var o = groups[pre][p]; sc[p] = o.votes != null ? o.votes : (o.share || 0); tot += sc[p]; });
      tot = tot || 1;
      Object.keys(sc).sort(function(a, b) { return sc[b] - sc[a]; }).slice(0, 4).forEach(function(p) { if (sc[p] / tot > 0.05) keep[pre + '|' + p] = true; });
    });
    majorCache.set(d, keep);
    return keep;
  }
  function majorInScope(c) {
    var m = PARTY_RE.exec(c);
    if (!m || !window.__scopeData) return true;
    try { var d = window.__scopeData(); if (!d || !d.population) return true; return !!majorParties(d)[m[1] + '|' + m[2]]; } catch (e) { return true; }
  }
  // Column tiers: world (global-schema names), country (the national sources), local (state / municipal). The selectors that compare places
  // (opacity by, circle size by, ranking weight) only list columns up to the map's base tier (the whole country on a country map, the shared
  // worldwide names on a map of several countries); the statistics follow the scope on screen: nation -> up to the base tier, a state, county or
  // place -> every tier.
  var TIER = {world: 0, country: 1, local: 2}, COMPARE = /^(circleFieldSelect|opacitySelect|placeRankWeightSelect|placeRankByVarSelect|placeRankPerSelect|rankColumnSelect)$/;
  window.__colTier = function() {
    if (!window.__scopeLevel) return 'local';   // a map of one place: its own (local) names; only a nation-wide map narrows the names with the scope
    var lv = window.__scopeLevel();
    return (lv === 'nation' || lv === 'none') ? (S.base || 'country') : 'local';
  };
  var WORLD = null, LOCAL_RE = /(^|_)elec_(state|municipal)_|_(senate|governor)_/, DERIVED_RE = /^(pop|workplaces|pop_workplaces|population|worldpop)(_|$)|^elec_(national|state|municipal)_(left|right|other)_share$/;
  function tierOf(c) {   // a column the page was not built with (another place's): by its name, as column_tier does in Python
    var t = (S.tiers || {})[c]; if (t != null) return t;
    if (!WORLD) { WORLD = {}; (S.world || []).forEach(function(n) { WORLD[n] = 1; }); }
    if (WORLD[c] || DERIVED_RE.test(c)) return LOCAL_RE.test(c) && !WORLD[c] ? 'local' : 'world';
    return LOCAL_RE.test(c) ? 'local' : 'country';
  }
  function tierOk(c, usage) {
    var t = tierOf(c); if (t == null) return true;
    var max = usage && COMPARE.test(usage) ? (S.base || 'country') : window.__colTier();
    return TIER[t] <= TIER[max];
  }
  window.__colTierOf = tierOf;
  window.__colTierOk = function(c, usage) { return tierOk(c, usage); };   // the tier rule alone (the place ranking lists only the columns every place shares by name)
  window.__colVisible = function(c, usage) {
    if (c === 'level_of_service' || c === 'population') return true;
    if (usage && /^dist(Main|Overlay|By)Select$/.test(usage) && window.__comparePlace && window.__comparePlace('dist')) return window.__compareHas('dist', c);   // comparing two places: the columns both have under a shared name, in the simplified census or not
    if (!tierOk(c, usage)) return false;
    if (!majorInScope(c)) return false;
    // country-wide scope, also in the extended census: no party of a regional / municipal election (a regional party such as EH Bildu shows only
    // where that election is held, i.e. when the scope is its region or smaller)
    if (scopeNation() && isPartyCol(c) && /(^|_)elec_(state|municipal)_/.test(c)) return false;
    if (!window.__extendedCensus && S.simple && S.simple.indexOf(c) < 0) return false;
    if (scopeNation() && !window.__extendedCensus) {
      // country-wide scope: no state / municipal parties; left / right proxies instead of national parties (except in the US)
      if (/(^|_)elec_(state|municipal)_|_(senate|governor)_/.test(c)) return false;
      if (!isUS && isPartyCol(c)) return false;
    }
    return true;
  };
  var rank = function(sel) {
    if (sel === 'regFieldSelect' || sel === 'placeRankWeightSelect') return window.__r2Order || S.r2 || [];   // live R2 order of the active scope once the R2 bars were drawn
    return S.anova || [];   // opacity-by, circle-size-by and the other selectors: Census-tab relevance (absolute value; a count by its share equivalent)
  };
  window.__colOrderFor = function(selId, values) {   // values (array) ordered by relevance; unknown ones keep their place at the end
    if (/^(regFieldSelect|placeRankWeightSelect)$/.test(selId) && window.__refreshR2Order) window.__refreshR2Order();
    var r = rank(selId), pos = {}; r.forEach(function(c, i) { pos[c] = i; });
    if (selId === 'regFieldSelect') {   // the regression always starts with population and workplaces, else population, else WorldPop population
      var pref = ['pop_workplaces_density', 'workplaces_and_population_density', 'pop_workplaces_total', 'population_density', 'pop_density', 'population', 'worldpop_population_density', 'worldpop_residents'];
      for (var pi = 0; pi < pref.length; pi++) if (values.indexOf(pref[pi]) >= 0) { pos[pref[pi]] = -1; break; }
    }
    return values.map(function(v, i) { return [v, i]; }).sort(function(a, b) {
      var pa = pos[a[0]] == null ? 1e6 + a[1] : pos[a[0]], pb = pos[b[0]] == null ? 1e6 + b[1] : pos[b[0]];
      return pa - pb;
    }).map(function(x) { return x[0]; });
  };
  function addToggle() {
    return;   // the checkbox lives in the controls on the right of the map (addLegendToggle), not in the stats panel
    var host = document.getElementById('statsPanel');
    if (!host || document.getElementById('extCensusCheck')) return;
    var tabs = host.querySelector('.statsTabBtn'); tabs = tabs && tabs.parentNode;
    if (!tabs || !S.simple) return;
    var lab = document.createElement('label');
    lab.id = 'extCensusRow'; lab.style.cssText = 'display:block;margin:4px 0 2px;font:11px sans-serif;color:#555;cursor:pointer;';
    lab.innerHTML = '<input type="checkbox" id="extCensusCheck" style="vertical-align:middle;"> Extended census (all columns)';
    tabs.parentNode.insertBefore(lab, tabs.nextSibling);
    document.getElementById('extCensusCheck').addEventListener('change', function(e) {
      window.__extendedCensus = e.target.checked;
      document.querySelectorAll('.extCensusSync').forEach(function(x) { x.checked = e.target.checked; });
      if (window.__renderActiveTab) window.__renderActiveTab();
    });
  }
  function addLegendToggle() {
    var row = document.getElementById('opacitySelect'); row = row && row.closest('div');
    if (!row || document.getElementById('extCensusLegendCheck') || !S.simple) return;
    var lab = document.createElement('label');
    lab.style.cssText = 'display:block;font:11px sans-serif;color:#555;margin:2px 0;cursor:pointer;';
    lab.innerHTML = '<input type="checkbox" id="extCensusLegendCheck" class="extCensusSync" style="vertical-align:middle;"> Extended census';
    row.parentNode.insertBefore(lab, row.nextSibling);
    lab.querySelector('input').addEventListener('change', function(e) {
      window.__extendedCensus = e.target.checked;
      var c = document.getElementById('extCensusCheck'); if (c) c.checked = e.target.checked;
      if (window.__renderActiveTab) window.__renderActiveTab();
    });
  }
  var n = 0, t = setInterval(function() { addToggle(); addLegendToggle(); if (++n > 40 || (document.getElementById('extCensusCheck') && document.getElementById('extCensusLegendCheck'))) clearInterval(t); }, 500);
  window.__setExtendedCensus = function(on) { window.__extendedCensus = !!on; };
})();
"""


COLUMN_TYPE_JS = r"""
(function(root) {
  // A first selector (Count, Share, Density ...) beside every list of census columns: it filters the list to one type.
  var IDS = /^(colorBySelect|opacitySelect|circleFieldSelect|overlaySelect|distMainSelect|distOverlaySelect|distBySelect|corTargetSelect|regFieldSelect|placeRankWeightSelect|placeRankByVarSelect|placeRankPerSelect|rankColumnSelect)$/;
  var VISIBLE = /^(circleFieldSelect|opacitySelect|distMainSelect|distOverlaySelect|regFieldSelect|placeRankWeightSelect)$/;   // lists the page also cuts by __colVisible
  var TYPES = [['area', 'Area'], ['count', 'Count'], ['share', 'Share'], ['density', 'Density'], ['capita', 'Per capita'], ['average', 'Average'], ['category', 'Category'], ['score', 'Score']];
  var T = root.ColTypes = {};
  T.column = function(value) { var m = /^c:([^|]+)/.exec(value); return m ? m[1] : value; };
  T.type = function(value, kinds) {
    if (!value || value === 'none') return null;
    if (/^[oxl]:/.test(value)) return 'area';
    var c = T.column(value), k = (kinds || {})[c];
    if (/^(level_of_service(_literature)?|diff_los)$/.test(c)) return 'score';
    if (/_density$|_per_(km2|sqkm)/i.test(c)) return 'density';
    if (/per_capita|PerCapita|_per_(person|1000)/.test(c) && !/income/i.test(c)) return 'capita';
    if (/_(share|rate|pct)(_|$)|^diff_share$/.test(c) || k === 'share') return 'share';
    if (k === 'categorical' || k === 'text' || c === 'landuse') return 'category';
    if (k === 'ratio' || k === 'numeric' || /(^|_)(mean|median|avg)(_|$)|Mean|Median|gini|income|_per_|[Hh]eight|[Yy]ear|ratio|index|cagr|size/.test(c)) return 'average';
    return 'count';
  };
  /* the variable a column measures, whatever its type: malePopulation = male_share, population = population_density */
  T.key = function(value) {
    return T.column(value).replace(/_per_(km2|sqkm)/, '').replace(/_(density|share|rate|pct|per_capita|total|mean|median)$/, '')
      .replace(/(Population|Adherents|PerCapita|Mean|Median)$/, '').replace(/_/g, '').toLowerCase();
  };
  /** The value of `type` for the variable of `value`, or null. */
  T.twin = function(values, value, type, kinds) {
    var same = values.filter(function(v) { return T.type(v, kinds) === type && T.key(v) === T.key(value); });
    var src = T.column(value).split('_')[0];
    return same.filter(function(v) { return T.column(v).split('_')[0] === src; })[0] || same[0] || null;
  };
  if (!root.document) return;
  var kinds = function() { return (root.COLUMN_CFG || {}).kinds || {}; };
  var allowed = function(sel, v) { return !VISIBLE.test(sel.id) || !root.__colVisible || v === sel.value || root.__colVisible(v, sel.id); };
  var values = function(sel) { return Array.prototype.map.call(sel.options, function(o) { return o.value; }).filter(function(v) { return T.type(v, kinds()) && allowed(sel, v); }); };
  /* type and list in one row; put back together when another script moves the list */
  function place(sel) {
    var box = sel.__typeSelect, row = sel.__typeRow, at = sel.closest('.__csel-wrap') || sel;
    if (at.parentNode === row) return;
    at.parentNode.insertBefore(row, at);
    row.appendChild(box.closest('.__csel-wrap') || box); row.appendChild(at);
  }
  function sync(sel) {
    var box = sel.__typeSelect, K = kinds();
    var list = values(sel), present = TYPES.filter(function(t) { return list.some(function(v) { return T.type(v, K) === t[0]; }); });
    if (present.length < 2) { if (box) (box.closest('.__csel-wrap') || box).style.display = 'none'; return; }
    if (!box) {
      box = document.createElement('select'); box.className = 'colType'; box.style.cssText = 'width:100%'; box.title = 'Type';
      sel.__typeSelect = box;
      sel.__typeRow = document.createElement('div'); sel.__typeRow.className = 'colTypeRow';
      box.addEventListener('change', function(e) {
        e.stopPropagation();
        sel.__type = box.value;
        var list = values(sel), first = (root.__colOrderFor ? root.__colOrderFor(sel.id, list) : list).filter(function(v) { return T.type(v, kinds()) === box.value; })[0];
        var last = sel.__last || (sel.__last = {}), was = T.type(sel.value, kinds()), t = box.value;
        if (was) last[was] = sel.value;
        var people = T.twin(list, 'population', t, kinds()) || (t === 'count' && list.indexOf('pop_workplaces_total') >= 0 ? 'pop_workplaces_total' : null);
        // the same variable, else the one this type had before, else people, else the first
        var to = sel.value === 'none' ? null : T.twin(list, sel.value, t, kinds()) || (list.indexOf(last[t]) >= 0 ? last[t] : null) || people || first;
        sel.__seen = to || sel.value;
        if (to && to !== sel.value) { sel.value = to; sel.dispatchEvent(new Event('change', {bubbles: true})); }
        sync(sel);
      });
    }
    place(sel); (box.closest('.__csel-wrap') || box).style.display = '';
    if (sel.__seen !== sel.value) { sel.__seen = sel.value; if (sel.value !== 'none') sel.__type = null; }
    if (sel.value !== 'none') sel.__was = sel.value;
    var now = sel.__type || T.type(sel.value, K) || T.type(sel.__was, K) || T.type(sel.getAttribute('data-first'), K) || present[0][0];
    var html = present.map(function(t) { return '<option value="' + t[0] + '">' + t[1] + '</option>'; }).join('');
    if (box.__html !== html) { box.__html = html; box.innerHTML = html; }
    if (box.value !== now || box.__shown !== now) { box.value = now; box.__shown = box.value; }
    Array.prototype.forEach.call(sel.options, function(o) { var t = T.type(o.value, K), hide = !!t && t !== now; if (o.hidden !== hide) o.hidden = hide; });
  }
  var st = document.createElement('style');
  st.textContent = '.colTypeRow{display:flex;gap:4px;align-items:center;width:100%}select.colType{flex:0 0 92px;width:92px !important}' +
    '.colTypeRow>.__csel-wrap:first-child{flex:0 0 92px;width:92px !important}.colTypeRow>:last-child{flex:1 1 auto;min-width:0;width:auto !important}' +
    '.ptlos-mobile select.colType,.ptlos-mobile .colTypeRow>.__csel-wrap:first-child{flex-basis:112px;width:112px !important}';
  document.head.appendChild(st);
  var all = function() {
    // score_colorby.js places "Color by" from the lists' neighbours: not before it has
    if (root.SCORE_CFG && !document.getElementById('colorBySelect') && root.performance.now() < 60000) return;
    document.querySelectorAll('select').forEach(function(s) { if (IDS.test(s.id)) sync(s); });
  };
  var timer = null, later = function() { if (!timer) timer = setTimeout(function() { timer = null; all(); }, 150); };
  document.addEventListener('change', later, true);
  document.addEventListener('click', function(e) { var w = e.target.closest && e.target.closest('.__csel-wrap, label'); if (w) all(); }, true);   // before the list is built
  new MutationObserver(function(muts) {
    if (muts.some(function(m) { var t = m.target; return t.tagName === 'SELECT' ? !t.classList.contains('colType') : Array.prototype.some.call(m.addedNodes, function(n) { return n.nodeName === 'SELECT' || (n.querySelector && n.querySelector('select')); }); })) later();
  }).observe(document.documentElement, {childList: true, subtree: true});
  setInterval(all, 2000);   // values set by scripts raise no event
  later();
})(typeof window !== 'undefined' ? window : globalThis);
"""


def column_select_script(finest: gpd.GeoDataFrame, fields: List[str], is_us: bool, global_logical: Optional[Dict[str, str]] = None, strip: Optional[Callable[[str], str]] = None,
                         simplified: Optional[List[str]] = None, score_col: str = "level_of_service", base_tier: str = "country") -> str:
    """`simplified` overrides the fixed template; relevance (R^2 / ANOVA) only orders the dropdowns.

    Args:
        finest: Finest map level.
        fields: Available columns.
        is_us: US map.
        global_logical: Global logical name per column.
        strip: Function removing source prefixes.
        simplified: Columns of the simplified list (overrides the template).
        score_col: Score column.
        base_tier: Widest tier of the map: ``country`` (one country: its national columns) or ``world`` (places of several countries: only the
            columns every country shares). Selectors that compare places (opacity by, circle size, ranking) never go below it.

    Returns:
        ``<script>`` block of the column selector.
    """
    stats = column_stats(finest, fields, score_col)
    concepts = {}
    if simplified is not None:
        simple = list(simplified)
    else:
        simple, concepts = template_columns(list(fields), is_us)
        keep_buf = set()   # the census density radius that goes with the level of service most, and of the estimates (GBA, WorldPop) only the single best radius
        fam_c = [c for c in fields if _BUFFER.search(c) and not c.startswith(("gba_", "worldpop_"))]
        fam_e = [c for c in fields if _BUFFER.search(c) and c.startswith(("gba_", "worldpop_"))]
        for fam in (fam_c, fam_e):
            b = best_buffer(fam, stats)
            if b:
                keep_buf.add(b)
        simple = [c for c in simple if not _BUFFER.search(c)] + sorted(keep_buf)
        concepts = {k: (v if not v or not _BUFFER.search(v) or v in keep_buf else None) for k, v in concepts.items()}
        groups = main_groups(finest, fields)
        simple = list(dict.fromkeys(simple + groups))
        concepts.update({f"Ethnoculture: {c}": c for c in groups})
        for topic, rx in (("Income / wages", r"income|wage|salary"), ("Education", r"educat|academic|degree"), ("Employment", r"employ|labou?r_force")):   # the most influential column of an economic / education topic the template did not find
            if any(re.search(rx, c, re.I) and not c.startswith("elec") for c in simple):
                continue
            cand = [c for c in fields if re.search(rx, c, re.I) and c in stats and not c.startswith(("elec", "worldpop_", "gba_"))]
            b = max(cand, key=lambda c: _num(stats[c].get("r2"))) if cand else None
            if b:
                simple.append(b)
                concepts[topic] = b
        drop = set(STREET_DENSITY) | set(STREET_CENTRALITY)   # one radius per street family (the template lists both): the one that goes with the level of service most
        simple = [c for c in simple if c not in drop]
        concepts = {k: (v if v not in drop else None) for k, v in concepts.items()}
        for concept, names in (("Street length", STREET_DENSITY[:2]), ("Street nodes", STREET_DENSITY[2:]), ("Street centrality", STREET_CENTRALITY)):
            best = best_of(list(fields), names, stats)
            if best:
                simple.append(best)
                concepts[concept] = best
    r2 = sorted(stats, key=lambda c: -_num(stats[c]["r2"]))
    anova = sorted(stats, key=lambda c: -_num(stats[c]["anova"]))
    world = world_names()
    tiers = {c: column_tier(c, world) for c in set(fields) | set(simple)}
    payload = {"simple": simple, "r2": r2, "anova": anova, "us": bool(is_us), "concepts": concepts, "tiers": tiers, "base": base_tier, "world": sorted(world)}
    return "<script>\nwindow.__colSelect = " + json.dumps(payload) + ";\n</script>\n<script>" + COLUMN_SELECT_JS + "</script>\n<script>" + COLUMN_TYPE_JS + "</script>\n"


def world_tier_script() -> str:
    """``<script>`` defining ``window.__colTierOk(column, usage)`` for a page without the full column selector (the combined map of several countries): a column passes
    when its name is in the global schema (or a derived worldwide one), so that the places can be compared by name."""
    names = json.dumps(sorted(world_names()))
    return ("<script>(function(){var W={};" + names + ".forEach(function(n){W[n]=1;});"
            "var D=/^(pop|workplaces|pop_workplaces|population|worldpop)(_|$)|^elec_(national|state|municipal)_(left|right|other)_share$/,L=/(^|_)elec_(state|municipal)_|_(senate|governor)_/;"
            "window.__colTierOk=function(c){return !!(W[c]||(D.test(c)&&!L.test(c)));};})();</script>\n")
