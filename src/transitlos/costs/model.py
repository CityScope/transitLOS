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
        base = P.RAIL_AT_GRADE_MUSD if alignment in ("overground", "mixed") else base * P.table("construction")["regional_rail_ratio"]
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
    if mode == "rail" and alignment != "underground":
        return P.RAIL_STATION_MUSD * f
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


def vehicle_cost(mode: str, kind: Optional[str] = None, count: float = 1, country: str = "US") -> float:
    """Purchase price of vehicles (million USD 2023, PPP like every cost here): per bus, per tram, per metro car or per rail car.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        kind: Vehicle type (``diesel``, ``articulated``, ``electric`` for bus; see ``params.VEHICLE_KIND``); None = the usual one of the mode.
        count: Number of vehicles.
        country: ISO country code: its market price, over its price level.
    """
    kinds = P.VEHICLE_KIND.get(mode, {})
    return P.vehicle_usd(mode, country) / 1e6 / P.price_level(country) * (kinds[kind] if kind else next(iter(kinds.values()), 1.0)) * count


def service_hours_per_day(mode: str, country: str = "US") -> float:
    """Revenue hours a vehicle works per day on average (US National Transit Database: vehicle revenue hours over vehicles in maximum service and 365 days)."""
    if P.running_efficiency(mode, country) < 1:
        return P.RAIL_HOURS_PER_DAY
    return float(P.table("operations_us")["modes"][P.NTD_MODE[mode]]["hours_per_vehicle_day"])


def service_rates(mode: str, country: str = "US") -> Dict[str, float]:
    """US cost of running one vehicle (a rail car, not a train), USD 2023: ``hour`` (drivers, energy, administration) and ``km`` (maintenance of the vehicle).

    From the national totals of the mode (National Transit Database): the cost per hour and per km times the share of each function. The maintenance of the infrastructure is not in it
    (`infrastructure_maintenance`), except for buses, which have none of their own: stops and depots go with the hours.
    """
    m = P.table("operations_us")["modes"][P.NTD_MODE[mode]]
    apart = m["share"]["vehicle_maintenance"] + (0.0 if mode == "bus" else m["share"]["facility_maintenance"])
    k = P.running_efficiency(mode, country)
    return {"hour": k * m["usd_per_vehicle_hour"] * (1.0 - apart), "km": k * m["usd_per_vehicle_km"] * m["share"]["vehicle_maintenance"]}


def operating_cost(mode: str, vehicle_hours: float, vehicle_km: float = 0.0, country: str = "US", efficiency: float = 1.0) -> float:
    """Annual cost of running a service (USD 2023) with the maintenance of its vehicles: hours x cost per hour + km x cost per km, scaled by the country price level.

    The rates are those of the US (`service_rates`); other countries are scaled by their price level (labour is most of the cost) and by ``efficiency``, which is 1 unless you know the
    operator's cost level: no public table gives operating efficiency by country.

    Args:
        mode: ``bus``, ``brt``, ``tram``, ``metro`` or ``rail``.
        vehicle_hours: Revenue vehicle hours per year (cars for metro and rail).
        vehicle_km: Revenue vehicle km per year.
        country: ISO country code.
        efficiency: Cost multiplier of the operator against the US average (below 1 = cheaper).
    """
    r = service_rates(mode, country)
    return (vehicle_hours * r["hour"] + vehicle_km * r["km"]) * P.price_level(country) * efficiency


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
    per_km = 2.0 * P.table("operations_us")["modes"][P.NTD_MODE[mode]]["facility_maintenance_usd_per_route_km_year"]     # the table counts each direction of a line
    per_km /= sum(share * P.MAINTENANCE_ALIGNMENT_FACTOR[a] for a, share in P.DEFAULT_ALIGNMENT[mode].items())             # and is the mean of the usual mix of alignments
    return per_km * P.MAINTENANCE_ALIGNMENT_FACTOR[alignment] * length_km * P.price_level(country)


def _annuity(life_years: float, rate: float = P.DISCOUNT_RATE) -> float:
    return rate / (1 - (1 + rate) ** -life_years) if rate > 0 else 1.0 / life_years


def annual_cost(mode: str, alignment: str, length_km: float, stations: int, vehicles: int, vehicle_hours: float, vehicle_km: float = 0.0, country: str = "US",
                separation: str = "separated", vehicle_kind: Optional[str] = None) -> Dict[str, float]:
    """Cost of a line per year (USD 2023): construction and vehicles over their lives, infrastructure maintenance and operation.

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
    veh = vehicle_cost(mode, vehicle_kind, vehicles, country) * 1e6 * _annuity(P.VEHICLE_LIFE_YEARS[mode])
    mnt = infrastructure_maintenance(mode, alignment, length_km, country)
    ops = operating_cost(mode, vehicle_hours, vehicle_km, country)
    return {"construction": capital, "vehicles": veh, "maintenance": mnt, "operation": ops, "total": capital + veh + mnt + ops}
