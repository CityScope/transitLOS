"""Universe (what a figure is counted among), source field names and units of the map's columns, read from the pyCensus schemas."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .origins import _ALIASES, _BUFFER, _BUFFER_BASE, _DERIVED, _WORKPLACES
from .sources import BARE_COLUMN_SOURCE_PREFIX, _infer_bare_prefix, strip_source_prefix
from .zoom_levels import _level_coarseness

NONE = "–"
ALL_RESIDENTS = "All residents"
#: ISO3 -> schema country names.
_COUNTRIES = {"USA": ("usa",), "MEX": ("mexico",), "DEU": ("germany",), "ESP": ("spain", "euskadi"), "ISR": ("israel",), "CAN": ("canada",),
              "AND": ("andorra",), "TWN": ("taiwan",), "CHL": ("chile",)}
#: Sources whose columns carry another prefix than their own name.
_PREFIX_OF_SOURCE = {"religion": "usrc_", "toronto": "statcan_", "adrh": "ine_", "ine_manzana": "ine_cl_", "eustat_municipal": "eustat_",
                     "cbs_commute": "cbscommute_"}
_HOUSEHOLDS, _EMPLOYED = "All households", "Employed residents"
#: Published rates a study renames: column -> (source field's feature name, universe stated by its definition).
_RENAMED = {
    **{f"cbs_{k}_rate": (f"cbs_{v}Rate", u) for k, v, u in (
        ("renter", "householdsRenter", _HOUSEHOLDS), ("owner", "householdsOwner", _HOUSEHOLDS), ("no_vehicle", "householdsNoVehicle", _HOUSEHOLDS),
        ("households_2plus_vehicle", "households2plusVehicle", _HOUSEHOLDS), ("households_with_young_children", "householdsWithYoungChildren", _HOUSEHOLDS),
        ("households_with_young_adults", "householdsWithYoungAdults", _HOUSEHOLDS), ("households_with_parking", "householdsWithParking", _HOUSEHOLDS),
        ("foreign_resident", "foreignResident", ALL_RESIDENTS), ("institutionalized_resident", "institutionalizedResident", ALL_RESIDENTS),
        ("employment", "employment", "Labour force aged 15 and over"), ("self_employed", "selfEmployed", _EMPLOYED),
        ("work_outside_locality", "workOutsideLocality", _EMPLOYED), ("academic_degree", "academicDegree", "Residents aged 25 and over"),
        ("labor_force_participation", "laborForceParticipation", "Residents aged 15 and over"),
        ("top_wage_decile_employees", "topWageDecileEmployees", "Salaried employees"))},
    **{f"cbs_population_share_{k}": (f"cbs_populationShare{v}", ALL_RESIDENTS) for k, v in (("0_19", "019"), ("20_64", "2064"), ("65_plus", "65plus"))},
}
#: Column the harmonised universes are copied from (first present) -> plain words.
_HARMONISED = {
    "educationUniversePopulation": (("acs5_population25plus", "Residents aged 25 and over"), ("inegi_population15plus", "Residents aged 15 and over"),
                                    ("moi_population15plus", "Residents aged 15 and over"), ("eustat_population10plus", "Residents aged 10 and over")),
    "workingAgePopulation": (("acs5_population16plus", "Residents aged 16 and over"), ("eustat_population16plus", "Residents aged 16 and over"),
                             ("inegi_population15plus", "Residents aged 15 and over"), ("moi_population15plus", "Residents aged 15 and over"),
                             ("statcan_age15To64Years", "Residents aged 15 and over")),
}
_WORDS = {
    "population": ALL_RESIDENTS, "households": "All households", "dwellings": "All dwellings", "occupiedDwellings": "Occupied dwellings",
    "educationUniversePopulation": "Residents of the age counted by the education table", "workingAgePopulation": "Residents of working age",
    "laborForce": "Labour force", "employedResidents": "Employed residents", "povertyPopulation": "Residents whose poverty status is determined",
    "acs5_workers": "Workers aged 16 and over", "workplaces": "All workplaces", "adultPopulation": "Adult residents",
}
#: Columns the study computes: universe.
_STUDY = {
    "transit_share": "Trips by transit or motorized vehicle", "transit_over_motorized_share": "Trips by transit or motorized vehicle",
    "walk_share": "All trips", "bike_share": "All trips", "active_share": "All trips",
    "walk_commute_share": "All commuters", "bike_commute_share": "All commuters", "car_commute_share": "All commuters", "active_commute_share": "All commuters",
    "population_overestimation_vs_census": NONE, "population_underestimation_vs_census": NONE,
    "worldpop_overestimation_share": "WorldPop population estimate (worldpop_residents)", "worldpop_underestimation_share": "Census residents (census_residents)",
    "gba_overestimation_share": "Built-area population estimate (gba_builtSurfacePopulation)", "gba_underestimation_share": "Census residents (census_residents)",
    "workplaces_share": "Residents plus workplaces (pop_workplaces_total)", "cars_per_capita": ALL_RESIDENTS + " (population)",
    "people_per_household": "All households (households)", "cars_per_household_ratio": "All households (households)",
}
_LANDUSE = re.compile(r"(commercial|farmland|forest|industrial|park|protected|public|residential|sea|unbuildable|water)_share")
_NONE_NAMES = re.compile(r"level_of_service.*|urbanization_smod|area_m2|area_.*_(metro|core)|area_municipality|landuse|.*(_density|_per_km2.*|Index|_index)|.*PerKm2.*|"
                         r"populationDensity|(municipality|metro|functional_area)_population|streetBetweenness.*|streetHarmonic.*|socialStatus.*")
#: Universe that the name itself tells, asked last: a mean or rate is of the units it is taken over.
_BY_NAME = tuple((re.compile(p), u) for p, u in (
    (r"(over65|under18|poverty)_share|(above|below)(Half)?MedianShare\d+|ageMean|ageMedian|(births|deaths)_period.*|(birth|death)_rate.*|netmig_.*", ALL_RESIDENTS),
    (r"income(Gross|Net)PersonMean|incomePerCapita\w*|incomePerConsumptionUnit\w+|income_personal.*", ALL_RESIDENTS),
    (r"householdSizeMean|singlePersonHouseholdsShare|(renter|owner)_rate|incomeGrossHouseholdMean|incomeNetHouseholdMean|meanHouseholdIncome|income_family.*", _HOUSEHOLDS),
    (r"incomeSource\w+Share", "Total income"), (r"labor_force_rate", "Residents of working age"), (r"tourist_dwellings_share.*", _WORDS["dwellings"]),
    (r"(serpavi|emal)_rent.*|rent_per_\w+", "Rented dwellings"), (r"(emcapv|donpmus|imepeod|tpemode|midhh)_\w*trips\w*", "All trips"),
))
#: `_DERIVED` entries that name a single column or no denominator: asked from the schemas instead.
_BY_SCHEMA = ("workplaces_share",)
#: Counts of things, not of residents: never a part of the population.
_THINGS = re.compile(r"(congregations|buildingCount|BuildingCount|BusinessCount|establishments)$")
#: Fields of the columns made by a study.
_STUDY_FIELDS = {
    "level_of_service": "GTFS stops and times, OpenStreetMap streets", "level_of_service_literature": "GTFS stops and times, OpenStreetMap streets",
    "urbanization_smod": "GHS-SMOD class", "area_m2": "H3 cell geometry", "gba_builtSurfacePopulation": "gba_builtFloorArea, census_residents",
    "gba_builtAreaPopulationEstimate": "gba_builtFloorArea, census_residents", "gba_builtFloorArea": "footprint, height",
    "gba_builtFloorAreaMax": "footprint, height", "gba_builtFloorAreaMedian": "footprint, height", "gba_buildingFootprintArea": "footprint",
    "gba_buildingFootprintMax": "footprint", "gba_buildingFootprintMedian": "footprint", "gba_buildingHeightMax": "height",
    "gba_buildingHeightMedian": "height", "gba_buildingCount": "footprint",
}


def _root() -> Optional[Path]:
    try:
        import pycensus
    except ImportError:
        return None
    return Path(pycensus.__file__).parent


@lru_cache(maxsize=1)
def _schemas() -> List[Tuple[str, str, Dict[str, dict]]]:
    """`(column prefix, country, {feature_name: feature})` of every pyCensus source schema, client schemas first."""
    root = _root()
    out: List[Tuple[str, str, Dict[str, dict]]] = []
    if root is None:
        return out
    paths = sorted(root.glob("census/worldwide/schema/*_schema.json")) + sorted(root.glob("clients/*/schema/*_schema.json")) + sorted(root.rglob("schema.json"))
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        features = data.get("features") if isinstance(data, dict) else None
        if not features:
            continue
        source = data.get("source") or path.name.removesuffix("_schema.json")
        country = data.get("country") or (features[0].get("country") or "")
        out.append((_PREFIX_OF_SOURCE.get(source, f"{source}_"), str(country), {f["feature_name"]: f for f in features if "feature_name" in f}))
    return out


@lru_cache(maxsize=1)
def _global() -> Dict[str, dict]:
    root = _root()
    if root is None:
        return {}
    try:
        return {f["feature_name"]: f for f in json.loads((root / "census" / "global_schema.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {}


class Columns:
    """Schema facts of the columns of one table.

    Args:
        columns: Column names.
        country: ISO3 code.
        ratios: `{share: (numerator, denominator)}` of the study.
    """

    def __init__(self, columns: Sequence[str], country: Optional[str] = None, ratios: Optional[Dict[str, Tuple[str, str]]] = None) -> None:
        self.columns = {str(c) for c in columns}
        self.country = country or ""
        self.ratios = ratios or {}

    def feature(self, col: str) -> Tuple[str, dict]:
        """`(source prefix, schema feature)` of `col`; `("", {})` when no source schema has it."""
        col = _RENAMED.get(col, (col,))[0]
        countries = _COUNTRIES.get(self.country, ())
        schemas = _schemas()
        for prefix, _, features in schemas:
            if col.startswith(prefix) and col[len(prefix):] in features:
                return prefix, features[col[len(prefix):]]
        recorded = BARE_COLUMN_SOURCE_PREFIX.get(col) or _infer_bare_prefix(col, self.country)
        for prefix, _, features in schemas:
            if recorded and prefix == recorded and col in features:
                return prefix, features[col]
        for prefix, country, features in schemas:   # a column named in full, or a bare one of a source of this country
            if col in features and country in countries + ("worldwide", ""):
                return ("" if col.startswith(prefix) or col.startswith("elec_") else prefix), features[col]
        return "", {}

    def _column(self, prefix: str, name: str) -> str:
        """The column of this table that holds `name` of the source `prefix`."""
        return prefix + name if prefix + name in self.columns else name

    def words(self, column: str) -> str:
        """Plain words for a universe column, followed by the column."""
        logical = strip_source_prefix(column)
        text = next((w for c, w in _HARMONISED.get(logical, ()) if c in self.columns), None) or _WORDS.get(column) or _WORDS.get(logical)
        if not text:
            definition = self.feature(column)[1].get("info") or _global().get(logical, {}).get("info")
            text = str(definition or logical).split("(")[0].strip(" .")
            text = re.sub(r"^((Total )?[Nn]umber of |Total - )", "", text)
            text = text[:1].upper() + text[1:]
        return f"{text} ({column})"

    def _relative_to(self, col: str) -> str:
        """Universe column stated by a schema, or ''."""
        prefix, feature = self.feature(col)
        logical = col[len(prefix):] if prefix and col.startswith(prefix) else strip_source_prefix(col)
        rel = feature.get("relative_to") or _global().get(col, {}).get("relative_to") or _global().get(logical, {}).get("relative_to")
        if not rel:
            return ""
        base = re.sub(r"(_share|_rate)$", "", logical)
        if base != logical and rel.startswith(base):   # a share relative to its own numerator: the universe of that numerator
            rel = self.feature(self._column(prefix, rel))[1].get("relative_to") or "population"
        return self._column(prefix, rel)

    def universe(self, col: str) -> str:
        """What `col` is counted among, in plain words; "none" for densities and indices; "" where nothing states it."""
        logical = strip_source_prefix(col)
        if col in self.ratios:
            return self.words(self.ratios[col][1])
        if col in _STUDY:
            return _STUDY[col]
        if col in _RENAMED:
            return _RENAMED[col][1]
        parts = _DERIVED.get(col, ())
        if col.endswith(("_share", "_rate")) and col not in _BY_SCHEMA:
            if len(parts) == 2 and parts is not _WORKPLACES:
                return ALL_RESIDENTS if parts[1] == "population" else self.words(parts[1])
            if len(parts) == 1 and parts[0] in self.columns:
                return self.universe(parts[0])
        if _LANDUSE.fullmatch(col):
            return "Area of the cell (area_m2)"
        if _BUFFER.fullmatch(col) or _NONE_NAMES.fullmatch(col) or _NONE_NAMES.fullmatch(logical):
            return NONE
        if col.startswith(("elec_", "cec_elec_")) or re.match(r"^\d{4}_(president|senate)_", col):
            return "Registered voters" if "turnout" in col else "Valid votes cast"
        if _THINGS.search(logical):
            return "All " + re.sub(r"(?<=[a-z])(?=[A-Z])", " ", logical.removesuffix("Count")).lower() + ("s" if logical.endswith("Count") else "")
        if logical in ("population", "residents", "census_residents", "worldpop_residents", "pop_approx") or col == "gba_builtSurfacePopulation":
            return ALL_RESIDENTS
        if logical in ("households", "dwellings", "workplaces"):   # not parts of the population
            return _WORDS[logical]
        rel = self._relative_to(col)
        if rel:
            return ALL_RESIDENTS if strip_source_prefix(rel) == "population" else self.words(rel)
        if logical.endswith("_universe") or logical == "povertyPopulation":
            return ALL_RESIDENTS if logical == "povertyPopulation" else NONE
        if col in _ALIASES:
            twin = next((c for c in _ALIASES[col] if c in self.columns), None)
            return self.universe(twin) if twin else ""
        if col in _DERIVED and _DERIVED[col] is _WORKPLACES:
            return _WORDS["workplaces"]
        if col in ("pop_workplaces_total", "populationAndWorkplaces"):
            return "All residents and workplaces"
        return next((u for p, u in _BY_NAME if p.fullmatch(col) or p.fullmatch(logical)), "")

    def original(self, col: str, depth: int = 0) -> str:
        """The source's own field name(s), or the fields a derived column is made of; "" where no schema states them."""
        if depth > 4:
            return ""
        if col in _STUDY_FIELDS:
            return _STUDY_FIELDS[col]

        def of(c: str) -> str:
            return self.original(c, depth + 1) or c

        buffer = _BUFFER.fullmatch(col)
        if buffer:
            return f"{of(_BUFFER_BASE[buffer.group(1)])}, area"
        if col in self.ratios:
            return " / ".join(of(c) for c in self.ratios[col])
        prefix, feature = self.feature(col)
        name = str(feature.get("original_name") or "")
        election = re.match(r"(?:cec_)?elec_\w+?_\d{4}[a-z]*_(.+)$", col)
        if election and name in ("", feature.get("feature_name")):
            kind = election.group(1)
            if kind == "total_votes":
                return "valid votes"
            if kind == "turnout_rate":
                return "ballots cast / registered voters"
            return ("party votes" if kind.startswith("party_") else f"{kind.split('_')[0]}-wing party votes" if kind.startswith(("left", "right")) else "other parties' votes") + " / valid votes"
        if name and name != feature.get("feature_name"):
            return name
        logical = col[len(prefix):] if prefix and col.startswith(prefix) else strip_source_prefix(col)
        base = re.sub(r"(_share|_rate)$", "", logical)
        if base != logical:   # a share the loader computes: numerator / universe
            num = next((prefix + base + e for e in ("Adherents", "Population", "") if prefix + base + e in self.columns), "")
            rel = self._relative_to(col)
            if num and rel:
                return f"{of(num)} / {of(rel)}"
        if name:
            return name
        if col in _ALIASES:
            return next((of(c) for c in _ALIASES[col] if c in self.columns), "")
        if col in _DERIVED:
            parts = [c for c in _DERIVED[col] if c in self.columns]
            if parts:
                return ", ".join(of(c) for c in (parts[:1] if _DERIVED[col] is _WORKPLACES else parts))
        if col.endswith("_density") and col[: -len("_density")] in self.columns:
            return f"{of(col[: -len('_density')])}, area"
        if col == "pop_density" or col == "population_density":
            return f"{of('population')}, area"
        return ""

    def level(self, col: str, level: str) -> str:
        """`level`, coarsened where the source's schema publishes nothing that fine."""
        levels = self.feature(col)[1].get("native_levels") or []
        if not level or not levels:
            return level
        finest = max((str(x) for x in levels), key=_level_coarseness)
        return finest.replace("_", " ") if _level_coarseness(finest) < _level_coarseness(level) else level

    def definition(self, col: str) -> str:
        """First two sentences of the source schema's definition, without check notes."""
        text = str(self.feature(col)[1].get("definition") or "")
        parts = [p for p in re.split(r"(?<=[.])\s+(?=[A-Z'\"])", text.strip()) if not re.search(r"verified|live\b|global_schema|schema\b|matches .* exactly", p, re.I)]
        return " ".join(parts[:2]).strip()

    def unit(self, col: str, unit: str) -> str:
        """The schema's unit where it states one; no percent sign on ratios that are not percentages."""
        feature = self.feature(col)[1]
        stated = str(feature.get("unit") or "")
        if feature.get("type") == "count" and unit == "%":
            return "count"
        if re.search(r"sexRatio|_per_(household|capita)|dependencyRatio", col):
            return stated if stated != "%" else ""
        if stated and unit in ("", "%", "count") and not stated.startswith("share"):
            return stated
        return unit


