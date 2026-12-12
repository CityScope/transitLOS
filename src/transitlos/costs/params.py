"""The cost parameters: the tables derived from public data (``data/*.json``, see ``tools/derive_transit_costs.py``) and the assumptions that no public table gives.

Every number carries a ``basis``: ``sourced`` (read from a published table), ``derived`` (computed from published data by ``tools/derive_transit_costs.py``) or
``assumed`` (an engineering judgement; replace it when a source is found). The sources are listed in ``docs/COSTS_SOURCES.md`` under the ids used here.
All money is 2023 US dollars at purchasing power parity (the unit of the Transit Costs Project data).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict

DATA = Path(__file__).resolve().parent / "data"

MODES = ("bus", "brt", "tram", "metro", "rail")                # the modes costed; ``rail`` = regional / commuter rail
ALIGNMENTS = ("underground", "overground", "bridge", "mixed")  # ``overground`` = at grade on its own right of way, ``bridge`` = elevated, ``mixed`` = in traffic
BRT_SEPARATION = ("mixed", "lane", "separated", "busway")      # mixed traffic with priority, painted / curbside lane, physically separated lane, fully segregated busway
NTD_MODE = {"bus": "bus", "brt": "brt", "tram": "tram", "metro": "metro", "rail": "regional_rail"}

#: countries without projects in the construction table take the factor of these (mean of the listed countries')
COUNTRY_ALIAS = {"AD": ("ES", "FR")}

#: BRT construction cost per km (million USD, world level at 2023 prices, before the country factor) by separation. Assumed from the range of ITDP's BRT Planning
#: Guide (5 to 20 million USD per km for a BRT with stations; bus priority without works well below that). Source id: itdp-brt-guide.
BRT_UNIT_MUSD_PER_KM = {"mixed": 0.6, "lane": 2.5, "separated": 8.0, "busway": 15.0}

#: cost of one stop / station (million USD, world level, before the country factor) where the Transit Costs Project station cost (metro, underground) does not apply.
#: Assumed. A tram stop and a BRT station are platforms and shelters; a bus stop a pole and a shelter.
STATION_MUSD = {"bus": 0.02, "brt": {"mixed": 0.05, "lane": 0.3, "separated": 1.0, "busway": 2.5}, "tram": 1.5}
#: station cost of metro / rail relative to the underground station of the Transit Costs Project table (assumed from the ratio of station works above and below ground)
STATION_ALIGNMENT_FACTOR = {"underground": 1.0, "bridge": 0.5, "overground": 0.35, "mixed": 0.35}
RAIL_STATION_FACTOR = 0.5       # a regional rail station relative to a metro station (assumed)

#: tram / light rail on its own right of way costs the at-grade unit cost; in mixed traffic less (assumed); metro and rail at grade need full segregation (assumed)
TRAM_MIXED_FACTOR = 0.5
HEAVY_AT_GRADE_FACTOR = 1.2

#: vehicle purchase price (million USD 2023, per vehicle; per car for trams, metro and rail), basis ``sourced`` for buses (Eno Center / CALSTART procurement
#: explorer, Brookings), ``assumed`` for rail vehicles (inflated 2004 purchase prices; replace with procurement data)
VEHICLE_MUSD = {
    "bus": {"diesel": 0.59, "articulated": 1.0, "electric": 0.9},
    "brt": {"articulated": 1.0, "electric_articulated": 1.4},
    "tram": {"low_floor": 3.8},
    "metro": {"car": 2.8},
    "rail": {"emu_car": 3.2},
}
VEHICLE_BASIS = {"bus": "sourced", "brt": "assumed", "tram": "assumed", "metro": "assumed", "rail": "assumed"}
VEHICLE_LIFE_YEARS = {"bus": 14, "brt": 14, "tram": 30, "metro": 35, "rail": 35}
FIXED_LIFE_YEARS = {"tunnel": 100, "elevated": 80, "at_grade": 50, "station": 60, "brt": 30}
DISCOUNT_RATE = 0.05

#: maintenance of the infrastructure relative to a track at grade (underground costs up to 80 % more than the average metro: University of Twente thesis, id wilbrink-2018)
MAINTENANCE_ALIGNMENT_FACTOR = {"underground": 1.8, "bridge": 1.3, "overground": 1.0, "mixed": 0.5}
#: roadway-only modes have no track: the maintenance of a busway per km and year as a share of its construction cost (assumed)
BRT_MAINTENANCE_SHARE = 0.02


@lru_cache(maxsize=None)
def table(name: str) -> dict:
    """One of the derived tables: ``construction``, ``operations_us`` or ``price_level``."""
    return json.loads((DATA / f"{name}.json").read_text())


_ISO3_TO_2 = {"USA": "US", "CAN": "CA", "MEX": "MX", "CHL": "CL", "ESP": "ES", "DEU": "DE", "ISR": "IL", "AND": "AD", "TWN": "TW", "FRA": "FR", "ITA": "IT", "GBR": "UK", "NLD": "NL", "PRT": "PT", "CHN": "CN", "JPN": "JP", "BRA": "BR", "ARG": "AR", "COL": "CO", "PER": "PE", "KOR": "KR", "IND": "IN", "AUS": "AU", "TUR": "TR"}


def country_code(country: str) -> str:
    """The two-letter code of the Transit Costs Project for an ISO 3166 alpha-2 or alpha-3 code (``GB`` and ``GBR`` give ``UK``)."""
    c = country.upper()
    c = _ISO3_TO_2.get(c, c)
    return "UK" if c == "GB" else c


def country_factor(country: str) -> float:
    """Construction cost level of a country relative to the world level, from its own projects (``tools/derive_transit_costs.py``); 1 when unknown.

    Args:
        country: ISO 3166-1 alpha-2 code (``UK`` for the United Kingdom, the code of the Transit Costs Project; ``GB`` is accepted).
    """
    c = country_code(country)
    f: Dict[str, float] = table("construction")["country_factor"]
    if c in f:
        return float(f[c])
    if c in COUNTRY_ALIAS:
        vals = [f[a] for a in COUNTRY_ALIAS[c] if a in f]
        if vals:
            return float(sum(vals) / len(vals))
    return 1.0


def price_level(country: str) -> float:
    """Price level of a country relative to the US (World Bank PPP conversion factor over the exchange rate); 1 when unknown."""
    return float(table("price_level").get(country_code(country), 1.0))


#: share of each mode's route length by alignment when the feed does not say (assumed; replace per place with `ModeService.alignment`): buses and trams run in traffic
#: or in a lane, metro mostly underground in a dense city, regional rail at grade
DEFAULT_ALIGNMENT = {
    "bus": {"mixed": 1.0},
    "brt": {"overground": 1.0},
    "tram": {"mixed": 0.4, "overground": 0.6},
    "metro": {"underground": 0.7, "bridge": 0.1, "overground": 0.2},
    "rail": {"overground": 0.9, "bridge": 0.05, "underground": 0.05},
}
#: stops served by a GTFS route type -> our mode (5 cable car, 6 gondola, 7 funicular, 4 ferry are not costed)
GTFS_ROUTE_MODE = {0: "tram", 1: "metro", 2: "rail", 3: "bus", 11: "bus", 12: "metro", 800: "bus", 100: "rail", 400: "metro", 700: "bus", 900: "tram"}


def mean_income(country: str, region: str = "") -> float:
    """Mean yearly income per person (current international dollars at PPP) of a region (state or province, never smaller) or, without a region table, of the country.

    ``data/region_income.json`` (``{country: {region: income}}``, optional) holds the regions; the country value is the World Bank GNI per capita (PPP).
    """
    c = country_code(country)
    reg = (DATA / "region_income.json")
    if region and reg.exists():
        v = json.loads(reg.read_text()).get(c, {}).get(region)
        if v:
            return float(v)
    return float(table("income")["country"].get(c, float("nan")))
