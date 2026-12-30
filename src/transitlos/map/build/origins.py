"""True source and native resolution of the columns computed by a study: rules as data, no city or country code."""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .sources import _METADATA_SOURCE_INFO, BARE_COLUMN_SOURCE_PREFIX, _infer_bare_prefix
from .zoom_levels import _level_coarseness

Origin = Tuple[str, str]   # (source, native level)

_STUDY = "Derived by this study"
_GBA = ("GlobalBuildingAtlas (official cadastre where available)", "building")
_OSM = ("OpenStreetMap land use", "OSM polygon")
_H3 = "H3 cell"

#: Products that are not census columns: (pattern, origin).
_PRODUCTS: Tuple[Tuple[str, Origin], ...] = (
    (r"gba_(building|builtFloorArea|builtSurface|builtArea).*|builtArea\w*Estimate", _GBA),
    (r"urbanization_smod", ("GHSL Degree of Urbanisation (SMOD)", "1 km grid")),
    (r"(commercial|farmland|forest|industrial|park|protected|public|residential|sea|unbuildable|water)_share", _OSM),
    (r"area_m2", ("H3 grid", _H3)),
    (r"area_(un|official)_(metro|core)|area_municipality", ("Area boundaries (UN, official)", _H3)),
    (r"level_of_service(_literature)?", (_STUDY + " from GTFS and OpenStreetMap streets", _H3)),
)

_WORKPLACES = ("lodes_wac_workplaces", "statcan_workplaces", "ba_workplaces", "sii_cl_workplaces", "ba_pendler_pendlerWorkplaces",
               "workplaces_total")
_POPULATION_AND_WORKPLACES = ("workplaces", "population")

#: `<name>` -> columns it is computed from; the first one must be present.
_DERIVED: Dict[str, Tuple[str, ...]] = {
    **{f"{n}_share": (f"{b}Population", "population") for n, b in (("under18", "under18"), ("over65", "over65"), ("foreign_born", "foreignBorn"), ("male", "male"),
        ("female", "female"), ("disabled", "disabled"), ("urban_population", "urban"), ("religious", "religious"), ("minority_religion", "minorityReligion"),
        ("poverty", "poverty"))},
    "ethnoculturalMinority_share": ("ethnoculturalMinority", "population"),
    "university_share": ("educationUniversityPopulation",), "education_basic_or_less_share": ("educationPrimaryOrLessPopulation",),
    "education_secondary_share": ("educationSecondaryPopulation",), "education_other_tertiary_share": ("educationOtherTertiaryPopulation",),
    "renter_households_share": ("renterHouseholds", "households"), "owner_households_share": ("ownerHouseholds", "households"),
    "zero_vehicle_households_share": ("carHouseholds", "households"), "cars_per_household_ratio": ("cars", "households"), "cars_per_capita": ("cars", "population"),
    "unemployment_rate": ("unemployedResidents", "laborForce"), "labor_force_participation_rate": ("laborForce", "adultPopulation"),
    "people_per_household": ("households", "population"),
    **{n: _WORKPLACES for n in ("workplaces", "workplaces_density", "workplaces_total")},
    **{n: _POPULATION_AND_WORKPLACES for n in ("pop_workplaces_total", "pop_workplaces_density", "populationAndWorkplaces", "workplaces_share", "workplaces_and_population_density",
                                               "pop_workplaces_total", "pop_workplaces_density")},
    "acs_worker_rate": ("acs5_workers", "acs5_population"), "white_share": ("dhc_whitePopulation",), "black_share": ("dhc_blackPopulation",),
    "pop_density": ("population",), "population_density": ("population",),
    "municipality_population": ("population",), "metro_population": ("population",), "functional_area_population": ("population",),
    "population_overestimation_vs_census": ("census_residents", "worldpop_residents"),
    "population_underestimation_vs_census": ("census_residents", "worldpop_residents"),
    **{f"gba_{n}": ("gba_builtSurfacePopulation", "census_residents") for n in (
        "population_overestimation_vs_census", "population_underestimation_vs_census", "overestimation_share", "underestimation_share",
        "builtAreaOverestimation", "builtAreaUnderestimation", "builtAreaOverestimationShare", "builtAreaUnderestimationShare")},
}
#: Names that repeat or rescale one column, under another source name; the first alternative present wins.
_ALIASES: Dict[str, Tuple[str, ...]] = {
    "median_household_income": ("medianHouseholdIncome",), "mean_household_size": ("acs5_householdSizeMean",), "income_gini_index": ("acs5_incomeGini",),
    "giniIndex": ("acs5_incomeGini",), "incomePerCapitaMean": ("acs5_incomeMeanCapita",),
    "ownerHouseholds": ("acs5_householdsOwner", "destatis_homeownerRate"), "renterHouseholds": ("acs5_householdsRenter", "destatis_homeownerRate"),
    "singlePersonHouseholds": ("acs5_livingAloneHouseholds", "destatis_households1Person", "statcan_hhSize1Person", "eustat_households1Person"), "births": ("acs5_womenWithBirthPast12Months",),
    "femaleEmployedResidents": ("acs5_employedFemalePopulation16plus",), "disabledPopulation": ("acs5_disabilityPopulation", "inegi_populationDisability"),
    "dwellings": ("acs5_housingUnits", "dhc_housingUnits"), "ethnoculturalMajority": ("dhc_whitePopulation",),
    "lowIncomeHouseholds": ("acs5_incomeHouseholdsUnder10k",), "religiousPopulation": ("destatis_populationOtherOrNoReligion",),
    "motorizedCommuters": ("carCommuters", "motorcycleCommuters"),
    "christianPopulation": ("destatis_populationRomanCatholic", "inegi_populationCatholic", "statcan_religionNoReligionAndSecularPerspectives"),
    "muslimPopulation": ("statcan_religionNoReligionAndSecularPerspectives",), "noReligionPopulation": ("inegi_populationNoReligion", "statcan_religionNoReligionAndSecularPerspectives"), "employedResidents": ("ba_pendler_residentWorkers",),
    "workingAgePopulation": ("acs5_population16plus", "eustat_population16plus", "inegi_population15plus", "moi_population15plus", "statcan_age15To64Years"),
    "educationUniversePopulation": ("acs5_population25plus", "inegi_population15plus", "moi_population15plus", "eustat_population10plus", "ine_cl_population0to5"),
    "casen_poverty_rate": ("casen_cl_povertyRate",), "casen_poverty_rate_multidimensional": ("casen_cl_povertyRateMultidimensional",),
    "minorityEthnicityPopulation": ("moi_ethnoculturalMinority", "ethnoculturalMinority"), "minority_ethnicity_share": ("minorityEthnicityPopulation", "moi_ethnoculturalMinority", "ethnoculturalMinority"),
    "majorityEthnicityPopulation": ("minorityEthnicityPopulation",),
}
_BUFFER = re.compile(r"(worldpop_|gba_)?population_per_km2_buffer_\w+")
_BUFFER_BASE = {None: "population", "worldpop_": "worldpop_residents", "gba_": "gba_builtSurfacePopulation"}
_COMMUTE_MODES = ("publicTransportCommuters", "carCommuters", "walkCommuters", "bikeCommuters", "motorcycleCommuters", "motorizedCommuters")
_SHARE_OF_MODES = re.compile(r"(transit|car|walk|bike|active|motorized)(_commute)?_share")


def _global_locals(columns: Sequence[str]) -> Dict[str, str]:
    """`{global name: local column}` from the pyCensus schemas, the columns present only."""
    try:
        from pycensus.global_names import equivalents, latest_equivalents
    except ImportError:
        return {}
    out = dict(latest_equivalents(columns))
    for local, name in equivalents().items():
        if local in columns:
            out.setdefault(name, local)
    return out


def _year_band_columns(columns: Sequence[str]) -> List[str]:
    """Construction-period band columns the `dwellings_built_*` shares come from."""
    try:
        from pycensus.year_built import pick_source
    except ImportError:
        return []
    source = pick_source(columns)
    return [c for c in source["columns"] if c in columns] if source else []


class Origins:
    """Origin of any column of one table.

    Args:
        columns: Column names of the table.
        country: ISO3 code.
        known: `{column: origin}` stated by the study (its loaders); wins over every rule. A key ending in `*` is a prefix.
        rows: Metadata rows of the census columns, by column.
        ratios: `{share: (numerator, denominator)}` of the study.
    """

    def __init__(self, columns: Iterable[str], country: Optional[str] = None, known: Optional[Dict[str, Origin]] = None,
                 rows: Optional[Dict[str, dict]] = None, ratios: Optional[Dict[str, Tuple[str, str]]] = None) -> None:
        self.columns = [str(c) for c in columns]
        self.country, self.known, self.rows, self.ratios = country, known or {}, rows or {}, ratios or {}
        self.globals = _global_locals(self.columns)
        self._memo: Dict[str, Optional[Origin]] = {}

    def get(self, col: str) -> Optional[Origin]:
        """`(source, level)` of `col`, or None where it cannot be established."""
        if col not in self._memo:
            self._memo[col] = None   # stops cycles
            self._memo[col] = self._find(col)
        return self._memo[col]

    def _stated(self, col: str) -> Optional[Origin]:
        if col in self.known:
            return self.known[col]
        return next((o for k, o in self.known.items() if k.endswith("*") and col.startswith(k[:-1])), None)

    def _combine(self, parents: Sequence[str]) -> Optional[Origin]:
        """Coarsest level and all sources of the parents present; None without the first one."""
        found = [o for o in (self.get(p) for p in parents) if o]
        if not found:
            return None
        sources = dict.fromkeys(s for o in found for s in o[0].split(" + "))
        return " + ".join(sources), min((o[1] for o in found), key=_level_coarseness)

    def _find(self, col: str) -> Optional[Origin]:
        stated = self._stated(col)
        if stated:
            return stated
        for pattern, origin in _PRODUCTS:
            if re.fullmatch(pattern, col):
                return origin
        row = self.rows.get(col)
        if row and row.get("level"):
            return row["source"], row["level"]
        if col in self.columns or col in BARE_COLUMN_SOURCE_PREFIX:
            own = self._source_column(col)
            if own:
                return own
        return self._derived(col) or self._twin(col)

    def _source_column(self, col: str) -> Optional[Origin]:
        """Origin by the column's own or recorded source prefix."""
        for prefix, info in _METADATA_SOURCE_INFO.items():
            if col.startswith(prefix) and not _BUFFER.fullmatch(col) and col[len(prefix):] not in _DERIVED:
                return info
        if col == "population":
            return _METADATA_SOURCE_INFO["worldpop_"]
        if col in _DERIVED or col in _ALIASES or col.startswith("elec_"):
            return None
        prefix = BARE_COLUMN_SOURCE_PREFIX.get(col) or _infer_bare_prefix(col, self.country)
        return self._stated(prefix + col) or _METADATA_SOURCE_INFO.get(prefix) if prefix else None

    def _derived(self, col: str) -> Optional[Origin]:
        buffer = _BUFFER.fullmatch(col)
        if buffer:
            return self.get(_BUFFER_BASE[buffer.group(1)])
        if col in _ALIASES:
            return next((o for o in (self.get(p) for p in _ALIASES[col] if p in self.columns) if o), None)
        if col.startswith("dwellings_built_"):
            return self._combine(_year_band_columns(self.columns) or [c for c in self.columns if c.endswith("_dwellings_built_universe")])
        if col in self.ratios:
            return self._combine(self.ratios[col])
        if _DERIVED.get(col) is _WORKPLACES:
            return next((o for o in (self.get(p) for p in _WORKPLACES if p != col) if o), None)
        if col in _DERIVED:
            parents = _DERIVED[col]
            return self._combine(parents) if parents[0] != col and self.get(parents[0]) else None
        if _SHARE_OF_MODES.fullmatch(col):
            modes = [m for m in _COMMUTE_MODES if m in self.columns]
            return self._combine(modes) if len(modes) >= 2 else None
        return None

    def _twin(self, col: str) -> Optional[Origin]:
        """Origin of the local column a global name repeats."""
        local = self.globals.get(col)
        if local and local != col and self.get(local):
            return self.get(local)
        election = re.fullmatch(r"elec_(national|state|municipal)_(left|right|other|democrat|republican|turnout|total)(_share|_rate|_votes)", col)
        if election:
            scope, kind, tail = election.groups()
            kind = {"democrat": "left", "republican": "right"}.get(kind, kind)
            dated = sorted(c for c in self.columns if re.fullmatch(rf"elec_{scope}_\d{{4}}_{kind}{tail}", c))
            return self.get(dated[-1]) if dated else None
        if col.startswith(("elec_", "worldpop_")):
            return None
        twins = sorted((c for c in self.columns if c.endswith("_" + col) and "_" not in c[: -len(col) - 1]), key=lambda c: (c.startswith("worldpop_"), c))
        return self.get(twins[0]) if twins else None
