"""The cost parameters: the tables derived from public data (``data/*.json``, see ``tools/derive_transit_costs.py``) and the assumptions that no public table gives.

Every number carries a ``basis``: ``sourced`` (read from a published table), ``derived`` (computed from published data by ``tools/derive_transit_costs.py``) or
``assumed`` (an engineering judgement; replace it when a source is found). The sources are listed in ``docs/guide/costs-sources.md`` under the ids used here.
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
NTD_MODE = {"bus": "bus", "brt": "brt", "tram": "light_rail", "metro": "metro", "rail": "regional_rail"}   # a tram of today is the 30 m car of US light rail, not the small heritage car of its streetcars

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
RAIL_STATION_FACTOR = 0.5       # an underground regional rail station relative to a metro station (assumed)
RAIL_STATION_MUSD = 5.0         # a regional rail station above ground: platforms, roofs, access (assumed)

#: regional rail at grade (million USD per km, world level at 2023 prices, stations not included). The European Commission's unit cost study gives 8.2 million EUR per km (+-16 %) for new conventional
#: lines: about 18 million PPP dollars of 2023, over the mean country factor of Europe (0.75). The urban rail projects of the Transit Costs Project cost several times that. Source id: ec-rail-2018.
RAIL_AT_GRADE_MUSD = 24.0

#: tram / light rail on its own right of way costs the at-grade unit cost; in mixed traffic less (assumed); metro and rail at grade need full segregation (assumed)
TRAM_MIXED_FACTOR = 0.5
HEAVY_AT_GRADE_FACTOR = 1.2

#: price of a new vehicle in market USD of 2023: a bus (12 m, the mix of diesel and electric bought today), a tram (30-40 m), a metro car and a regional rail car. Vehicles are traded between
#: countries, so a price does not follow the price level of the country (`vehicle_cost` turns it into PPP dollars). From contracts and price surveys (``docs/guide/costs-sources.md``) where VEHICLE_SOURCED
#: says so, else the value of the nearest market (assumed).
VEHICLE_USD = {
    "US": {"bus": 0.65, "tram": 5.5, "metro": 2.9, "rail": 5.2},
    "CA": {"bus": 0.65, "tram": 4.4, "metro": 3.5, "rail": 4.5},
    "ES": {"bus": 0.40, "tram": 3.3, "metro": 1.65, "rail": 1.8},
    "DE": {"bus": 0.45, "tram": 4.5, "metro": 1.9, "rail": 2.2},
    "IL": {"bus": 0.42, "tram": 3.8, "metro": 1.9, "rail": 2.0},
    "TW": {"bus": 0.35, "tram": 3.3, "metro": 1.7, "rail": 1.8},
    "CN": {"bus": 0.25, "tram": 2.5, "metro": 1.1, "rail": 1.5},
    "CL": {"bus": 0.32, "tram": 3.3, "metro": 1.6, "rail": 1.8},
    "MX": {"bus": 0.30, "tram": 3.3, "metro": 1.6, "rail": 1.8},
    "default": {"bus": 0.42, "tram": 3.8, "metro": 1.7, "rail": 1.9},
}
VEHICLE_SOURCED = {("US", "bus"), ("US", "tram"), ("US", "metro"), ("US", "rail"), ("CA", "metro"), ("ES", "metro"), ("ES", "rail"), ("DE", "tram")}
#: other kinds of a mode, relative to its price above (an electric bus 897 against 591 thousand USD, an articulated one 60-80 % more)
VEHICLE_KIND = {"bus": {"standard": 1.0, "diesel": 0.9, "electric": 1.4, "articulated": 1.6}, "brt": {"articulated": 1.6, "electric_articulated": 2.2}}
#: cars of a train: the US from the National Transit Database (car miles over train miles, 2023), elsewhere assumed; a tram is one vehicle
CARS_PER_TRAIN = {"US": {"metro": 7.7, "rail": 5.9}, "default": {"metro": 6.0, "rail": 5.0}}
#: running cost of a regional train against the US rate per car: US commuter trains carry several conductors and work at the rush hour only; in Europe a train km is contracted at about 10-15 EUR
#: (assumed: 0.4 gives that), and a train works about 10 hours a day instead of 5.6
RAIL_EFFICIENCY = {"US": 1.0, "CA": 1.0, "default": 0.4}
RAIL_HOURS_PER_DAY = 10.0
#: vehicles bought per vehicle running at the busiest moment: turning at the ends of the line, and the spare vehicles in the workshop (FTA: at most 20 % of the peak fleet)
LAYOVER, SPARE = 0.15, 0.20
#: years an asset lasts: vehicles from the FTA useful life benchmarks (Transit Asset Management), works assumed. The yearly value of an asset is its cost over its life (DISCOUNT_RATE 0: no interest).
VEHICLE_LIFE_YEARS = {"bus": 14, "brt": 14, "tram": 31, "metro": 31, "rail": 39}
FIXED_LIFE_YEARS = {"tunnel": 100, "elevated": 80, "at_grade": 50, "station": 60, "brt": 30}
DISCOUNT_RATE = 0.0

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
    "rail": {"overground": 0.97, "bridge": 0.02, "underground": 0.01},
}
#: stops served by a GTFS route type -> our mode (5 cable car, 6 gondola, 7 funicular, 4 ferry are not costed)
GTFS_ROUTE_MODE = {0: "tram", 1: "metro", 2: "rail", 3: "bus", 5: "tram", 11: "bus", 12: "metro",
                   # the extended types: every number of the hundreds (704 = local bus, 101 = high speed rail, 200 = coach, 702 = the BRT marker of pyGTFSHandler)
                   **{k + i: m for k, m in ((100, "rail"), (200, "bus"), (300, "rail"), (400, "metro"), (500, "metro"), (600, "metro"), (700, "bus"), (800, "bus"), (900, "tram")) for i in range(100)}}


def cars_per_train(mode: str, country: str = "") -> float:
    """Cars of a train of the mode (1 for buses and trams)."""
    return CARS_PER_TRAIN.get(country_code(country) if country else "", CARS_PER_TRAIN["default"]).get(mode, 1.0)


def running_efficiency(mode: str, country: str = "") -> float:
    """Running cost of a vehicle of the mode against the US rate, at equal prices."""
    return RAIL_EFFICIENCY.get(country_code(country) if country else "", RAIL_EFFICIENCY["default"]) if mode == "rail" else 1.0


def vehicle_usd(mode: str, country: str = "") -> float:
    """Price of a new vehicle (a rail car, not a train) in market USD."""
    c = VEHICLE_USD.get(country_code(country) if country else "", VEHICLE_USD["default"])
    return 1e6 * c["bus" if mode == "brt" else mode]


def scenario_prices(country: str) -> list:
    """Thousand market USD of a [bus, tram, train] for the headway scenarios (``scenarios.headway``, ``web/frontend/scenarios.js``); the train is the mean of a metro and a regional train."""
    train = sum(vehicle_usd(m, country) * cars_per_train(m, country) for m in ("metro", "rail")) / 2
    return [round(vehicle_usd("bus", country) / 1e3), round(vehicle_usd("tram", country) / 1e3), round(train / 1e3, -2)]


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
