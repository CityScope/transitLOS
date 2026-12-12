"""Transit costs: building a line, a station, buying vehicles, maintaining the infrastructure and operating the service, by mode, alignment and country.

    from transitlos.costs import construction_cost, operating_cost
    construction_cost("metro", "underground", length_km=10, stations=9, country="ES")["total_musd"]
    operating_cost("bus", vehicle_hours=100_000, vehicle_km=1_800_000, country="MX")
"""
from __future__ import annotations

from typing import Dict, Optional

from . import params as P


def _check(mode: str, alignment: str) -> None:
    if mode not in P.MODES:
        raise ValueError(f"mode must be one of {P.MODES}, not {mode!r}")
    if alignment not in P.ALIGNMENTS:
        raise ValueError(f"alignment must be one of {P.ALIGNMENTS}, not {alignment!r}")


def unit_cost_per_km(mode: str, alignment: str, country: str = "US", separation: str = "separated") -> float:
    """Construction cost of one km of line without stations (million USD 2023, PPP) in a country.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        alignment: ``underground``, ``overground`` (at grade, own right of way), ``bridge`` (elevated) or ``mixed`` (in traffic).
        country: ISO country code; the country's own cost level applies (Spain builds far cheaper than the US at any price level).
        separation: BRT only: ``mixed``, ``lane``, ``separated`` or ``busway`` (the alignment ``underground`` / ``bridge`` then uses the rail unit cost).

    Returns:
        Million USD per km.
    """
    _check(mode, alignment)
    unit = P.table("construction")["unit_cost_musd_per_km"]
    f = P.country_factor(country)
    if mode == "bus":
        return 0.1 * f if alignment in ("mixed", "overground") else _civil("underground" if alignment == "underground" else "bridge", unit, f) * 0.5
    if mode == "brt" and alignment in ("mixed", "overground"):
        if separation not in P.BRT_SEPARATION:
            raise ValueError(f"separation must be one of {P.BRT_SEPARATION}")
        return P.BRT_UNIT_MUSD_PER_KM[separation] * f
    if alignment == "underground":
        base = unit["tunnel"]
    elif alignment == "bridge":
        base = unit["elevated"]
    else:
        base = unit["at_grade"] * (P.TRAM_MIXED_FACTOR if (mode == "tram" and alignment == "mixed") else 1.0)
        base *= P.HEAVY_AT_GRADE_FACTOR if mode in ("metro", "rail") else 1.0
    if mode == "rail":
        base *= P.table("construction")["regional_rail_ratio"]
    if mode == "brt":
        base *= 0.5       # a busway needs no track: half of the rail civil works (assumed)
    return base * f


def _civil(kind: str, unit: dict, f: float) -> float:
    return unit["tunnel" if kind == "underground" else "elevated"] * f


def station_unit_cost(mode: str, alignment: str = "overground", country: str = "US", separation: str = "separated") -> float:
    """Cost of one station or stop (million USD 2023, PPP).

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        alignment: Alignment of the station (metro and rail stations cost more below ground).
        country: ISO country code (the construction cost level of the country applies).
        separation: BRT separation level.

    Returns:
        Million USD per station.
    """
    _check(mode, alignment)
    f = P.country_factor(country)
    if mode == "bus":
        return P.STATION_MUSD["bus"] * f
    if mode == "brt":
        return P.STATION_MUSD["brt"][separation] * f
    if mode == "tram":
        return P.STATION_MUSD["tram"] * f * (3.0 if alignment == "underground" else 1.0)
    base = P.table("construction")["station_musd"] * P.STATION_ALIGNMENT_FACTOR[alignment] * f
    return base * (P.RAIL_STATION_FACTOR if mode == "rail" else 1.0)


def construction_cost(mode: str, alignment: str, length_km: float, stations: int = 0, country: str = "US", separation: str = "separated") -> Dict[str, float]:
    """Cost of building a line: ``{"line_musd", "stations_musd", "total_musd", "per_km_musd"}`` (million USD 2023, PPP).

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        alignment: ``underground``, ``overground``, ``bridge`` or ``mixed``.
        length_km: Length of the line.
        stations: Number of stations or stops.
        country: ISO country code.
        separation: BRT separation level.
    """
    line = unit_cost_per_km(mode, alignment, country, separation) * length_km
    stn = station_unit_cost(mode, alignment, country, separation) * stations
    return {"line_musd": line, "stations_musd": stn, "total_musd": line + stn, "per_km_musd": (line + stn) / length_km if length_km else float("nan")}


def vehicle_cost(mode: str, kind: Optional[str] = None, count: int = 1) -> float:
    """Purchase price of vehicles (million USD 2023): per bus, per tram, per metro car or per rail car.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        kind: Vehicle type (``diesel``, ``articulated``, ``electric`` for bus; see ``params.VEHICLE_MUSD``); None = the first of the mode.
        count: Number of vehicles.
    """
    kinds = P.VEHICLE_MUSD[mode]
    return kinds[kind or next(iter(kinds))] * count


def service_hours_per_day(mode: str) -> float:
    """Revenue hours a vehicle works per day on average (US National Transit Database: vehicle revenue hours over vehicles in maximum service and 365 days)."""
    return float(P.table("operations_us")["modes"][P.NTD_MODE[mode]]["hours_per_vehicle_day"])


def operating_cost(mode: str, vehicle_hours: float, vehicle_km: float = 0.0, country: str = "US", fixed: bool = True, efficiency: float = 1.0) -> float:
    """Annual cost of operating a service (USD 2023): hours x cost per hour + km x cost per km + the fixed cost of an operator, scaled by the country price level.

    The cost function is fitted across the US agencies of the mode (National Transit Database); other countries are scaled by their price level (labour is most of
    the cost) and by ``efficiency``, which is 1 unless you know the operator's cost level: no public table gives operating efficiency by country.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        vehicle_hours: Revenue vehicle hours per year (cars for trams, metro and rail).
        vehicle_km: Revenue vehicle km per year.
        country: ISO country code.
        fixed: Add the fixed cost of an operator (administration, control centre, depot).
        efficiency: Cost multiplier of the operator against the US average (below 1 = cheaper).
    """
    m = P.table("operations_us")["modes"][P.NTD_MODE[mode]]
    fn = m.get("cost_function")
    if fn:
        usd = vehicle_hours * fn["usd_per_vehicle_hour"] + vehicle_km * fn["usd_per_vehicle_km"] + (fn["fixed_usd_per_year"] if fixed else 0.0)
    else:
        usd = vehicle_hours * m["usd_per_vehicle_hour"]
    return usd * P.price_level(country) * efficiency


def infrastructure_maintenance(mode: str, alignment: str, length_km: float, country: str = "US") -> float:
    """Annual cost of maintaining the infrastructure of a line (USD 2023): track, structures, stations and power; the US per route-km average of the mode scaled by alignment and price level.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        alignment: ``underground``, ``overground``, ``bridge`` or ``mixed``.
        length_km: Length of the line.
        country: ISO country code.
    """
    _check(mode, alignment)
    if mode in ("bus", "brt"):
        return P.BRT_MAINTENANCE_SHARE * unit_cost_per_km(mode, alignment, country) * 1e6 * length_km if mode == "brt" and alignment != "mixed" else 0.0
    per_km = P.table("operations_us")["modes"][P.NTD_MODE[mode]]["facility_maintenance_usd_per_route_km_year"]
    return per_km * P.MAINTENANCE_ALIGNMENT_FACTOR[alignment] * length_km * P.price_level(country)


def _annuity(life_years: float, rate: float = P.DISCOUNT_RATE) -> float:
    return rate / (1 - (1 + rate) ** -life_years)


def annual_cost(mode: str, alignment: str, length_km: float, stations: int, vehicles: int, vehicle_hours: float, vehicle_km: float = 0.0, country: str = "US",
                separation: str = "separated", vehicle_kind: Optional[str] = None) -> Dict[str, float]:
    """Cost of a line per year (USD 2023): construction and vehicles spread over their lives at 5 %, infrastructure maintenance and operation.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        alignment: ``underground``, ``overground``, ``bridge`` or ``mixed``.
        length_km: Length of the line.
        stations: Stations or stops.
        vehicles: Vehicles bought.
        vehicle_hours: Revenue vehicle hours per year.
        vehicle_km: Revenue vehicle km per year.
        country: ISO country code.
        separation: BRT separation level.
        vehicle_kind: Vehicle type of ``vehicle_cost``.

    Returns:
        ``{"construction", "vehicles", "maintenance", "operation", "total"}`` in USD per year.
    """
    c = construction_cost(mode, alignment, length_km, stations, country, separation)
    life = P.FIXED_LIFE_YEARS["tunnel" if alignment == "underground" else "elevated" if alignment == "bridge" else "brt" if mode in ("bus", "brt") else "at_grade"]
    capital = (c["line_musd"] * _annuity(life) + c["stations_musd"] * _annuity(P.FIXED_LIFE_YEARS["station"])) * 1e6
    veh = vehicle_cost(mode, vehicle_kind, vehicles) * 1e6 * _annuity(P.VEHICLE_LIFE_YEARS[mode])
    mnt = infrastructure_maintenance(mode, alignment, length_km, country)
    ops = operating_cost(mode, vehicle_hours, vehicle_km, country)
    return {"construction": capital, "vehicles": veh, "maintenance": mnt, "operation": ops, "total": capital + veh + mnt + ops}
