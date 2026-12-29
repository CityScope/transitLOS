"""Costs of a transit network (a place, an area): operating, construction (set-up) and annual value, each in real money, price adjusted and income adjusted.

    from transitlos.costs.network import ModeService, network_costs
    out = network_costs({"bus": ModeService(vehicle_km=5e6, vehicle_hours=3e5, route_km=400, stops=900)}, country="MX", population=1.2e6)
    out["all"]["operating"]["income"]       # operating cost in mean yearly incomes of the region

The three measures:
  * ``maintenance``: yearly maintenance of the infrastructure and of the vehicles (``vehicle_maintenance``: these alone);
  * ``service``: yearly operation (drivers, energy, administration); ``operating`` = service + maintenance, ``service_operating`` = service + vehicle maintenance;
  * ``construction``: what it costs to build the network that exists (infrastructure, stations and vehicles), one time, at today's prices;
  * ``annual``: the value per year: ``depreciation`` (``construction`` over the life of each asset) plus ``maintenance``;
  * ``fleet``: vehicles (whole trains) with the spare ones. A change of headway scales ``vehicle_capital``, ``vehicle_depreciation``, ``vehicle_maintenance`` and ``service``.
Money: ``real`` (million USD 2023 at market exchange rates: what the region pays), ``price`` (the same in US prices, i.e. purchasing power parity dollars: the
region's price level taken out; construction already comes in these dollars from the Transit Costs Project, operation is the US cost function) and ``income``
(the PPP value over the mean yearly income per person of the region: how many mean yearly incomes it takes). Construction differences that come from efficiency
(Spain builds cheaper than the US at any price level) stay in all three.
Regions are states or provinces, never smaller; a place without a regional table takes its country's level.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

from . import params as P
from .model import _annuity, construction_cost, infrastructure_maintenance, service_rates, vehicle_cost


@dataclass
class ModeService:
    """What a mode offers in an area per year.

    Attributes:
        vehicle_km: Revenue km per year of vehicles (whole trains).
        vehicle_hours: Revenue hours per year of vehicles (whole trains).
        route_km: Km of route (one direction counted once) inside the area.
        stops: Stops or stations inside the area.
        vehicles: Vehicles (whole trains) running at the busiest moment; the fleet adds the turning at the ends and the spare ones. None = vehicle hours over the hours a vehicle
            works per day and 365 (US National Transit Database).
        alignment: Share of the route km by alignment (``underground``, ``overground``, ``bridge``, ``mixed``); None = ``params.DEFAULT_ALIGNMENT``.
        station_alignment: The same for the stops; None = as the route km.
        separation: BRT separation level.
    """

    vehicle_km: float = 0.0
    vehicle_hours: float = 0.0
    route_km: float = 0.0
    stops: float = 0.0
    vehicles: Optional[float] = None
    alignment: Optional[Dict[str, float]] = None
    station_alignment: Optional[Dict[str, float]] = None
    separation: str = "separated"


def _mode_costs(mode: str, s: ModeService, country: str) -> Dict[str, float]:
    """``{"offer", "operating", "construction", "annual"}`` of one mode, million USD 2023 (PPP) and vehicle km per year."""
    from .model import service_hours_per_day

    shares = s.alignment or P.DEFAULT_ALIGNMENT[mode]
    vehicles = s.vehicles if s.vehicles is not None else (s.vehicle_hours / (service_hours_per_day(mode, country) * 365.0) if s.vehicle_hours else 0.0)
    vehicles *= 1.0 + P.SPARE + (P.LAYOVER if s.vehicles is not None else 0.0)
    cars, rate = P.cars_per_train(mode, country), service_rates(mode, country)   # US rates in PPP dollars: the price level enters in `_money`
    service, veh_maint = cars * s.vehicle_hours * rate["hour"], cars * s.vehicle_km * rate["km"]
    maint = building = annual_infra = 0.0
    at_stops = s.station_alignment or shares
    for alignment in dict.fromkeys((*shares, *at_stops)):
        km, stops = s.route_km * shares.get(alignment, 0.0), (s.stops * at_stops.get(alignment, 0.0) if s.route_km > 0 else 0.0)
        if km <= 0 and stops <= 0:
            continue
        c = construction_cost(mode, alignment, km, stops, country, s.separation)
        building += c["total_musd"] * 1e6
        maint += infrastructure_maintenance(mode, alignment, km, "US")
        life = P.FIXED_LIFE_YEARS["tunnel" if alignment == "underground" else "elevated" if alignment == "bridge" else "brt" if mode in ("bus", "brt") else "at_grade"]
        annual_infra += (c["line_musd"] * _annuity(life) + c["stations_musd"] * _annuity(P.FIXED_LIFE_YEARS["station"])) * 1e6
    veh = vehicle_cost(mode, None, cars * vehicles, country) * 1e6
    veh_annual = veh * _annuity(P.VEHICLE_LIFE_YEARS[mode])
    return {"offer": s.vehicle_km, "fleet": vehicles, **{k: v / 1e6 for k, v in {
        "construction": building + veh, "vehicle_capital": veh, "depreciation": annual_infra + veh_annual, "vehicle_depreciation": veh_annual, "maintenance": maint + veh_maint, "vehicle_maintenance": veh_maint,
        "service": service, "service_operating": service + veh_maint, "operating": service + veh_maint + maint, "annual": annual_infra + veh_annual + maint + veh_maint}.items()}}


#: the money of a network (`network_costs`)
MONEY = ("construction", "vehicle_capital", "depreciation", "vehicle_depreciation", "maintenance", "vehicle_maintenance", "service", "service_operating", "operating", "annual")


def _money(ppp_musd: float, country: str, region: str) -> Dict[str, float]:
    """``real`` (market USD), ``price`` (PPP USD) and ``income`` (mean yearly incomes) of a value given in million PPP USD."""
    inc = P.mean_income(country, region)
    return {"real": ppp_musd * P.price_level(country), "price": ppp_musd, "income": ppp_musd * 1e6 / inc if inc == inc and inc > 0 else float("nan")}


def network_costs(services: Dict[str, ModeService], country: str, region: str = "", population: float = 0.0) -> Dict[str, dict]:
    """Costs of a network by mode and for all modes together.

    Args:
        services: ``{mode: ModeService}`` for the modes the area has (``bus``, ``brt``, ``tram``, ``metro``, ``rail``).
        country: ISO country code.
        region: State or province (the level of the income and price tables); empty = the country.
        population: Residents of the area (adds the per 1,000 residents values).

    Returns:
        ``{mode or "all": {"offer": vehicle km per year, "fleet": vehicles, <one of MONEY>: {"real", "price", "income"}, "per_1000": {...}}}``; ``real`` and ``price`` in
        million USD 2023, ``income`` in mean yearly incomes.
    """
    per_mode = {m: _mode_costs(m, s, country) for m, s in services.items()}
    out: Dict[str, dict] = {}
    for key, parts in (*per_mode.items(), ("all", None)):
        src = parts if parts is not None else {k: sum(p[k] for p in per_mode.values()) for k in ("offer", "fleet", *MONEY)}
        row = {"offer": src["offer"], "fleet": src["fleet"], **{k: _money(src[k], country, region) for k in MONEY}}
        if population:
            row["per_1000"] = {"offer": src["offer"] / population * 1000.0, **{k: {v: x * 1000.0 / population for v, x in row[k].items()} for k in MONEY}}
        out[key] = row
    return out


#: the modes of the headway scenarios (bus, tram, train)
SCENARIO_MODES = (("bus", "brt"), ("tram",), ("metro", "rail"))


def scenario_money(costs: Dict[str, dict], today: tuple, whole: Optional[tuple] = None) -> Dict[str, object]:
    """What a page needs to show the money of a network today and with other headways (`__money.scenario`, ``score_money.js``); million USD at PPP.

    Args:
        costs: `network_costs` of the area.
        today: Vehicles [bus, tram, train] running today in the model that counts the vehicles of a scenario; the change it finds is a share of these, applied to the costs of the area's own fleet.
        whole: ``(costs, vehicles)`` of the whole network the area is part of: a vehicle costs in every area what it costs there, so the money of the areas adds up to that of the network.

    Returns:
        ``build`` (the whole network), ``value`` and ``maint`` and ``run`` per year, and ``modes``: per mode its [vehicles' price, their depreciation, maintenance and service per year], and ``today``.
    """
    price = lambda m, k: float(((costs.get(m) or {}).get(k) or {}).get("price") or 0.0)   # noqa: E731
    keys = ("vehicle_capital", "vehicle_depreciation", "vehicle_maintenance", "service")
    if whole is None:
        modes = [[sum(price(m, k) for m in group) for k in keys] for group in SCENARIO_MODES]
    else:
        every, fleet = whole
        modes = [[sum(float(((every.get(m) or {}).get(k) or {}).get("price") or 0.0) for m in group) * (today[i] / fleet[i] if fleet[i] > 0 else 0.0) for k in keys] for i, group in enumerate(SCENARIO_MODES)]
    return {"build": round(price("all", "construction"), 2), "value": round(price("all", "annual"), 3), "maint": round(price("all", "maintenance"), 3), "run": round(price("all", "service"), 3),
            "modes": [[round(x, 4) for x in m] for m in modes], "today": [round(float(x), 3) for x in today]}


def client_rates(country: str, region: str = "", alignments: Optional[Dict[str, dict]] = None) -> Dict[str, dict]:
    """The rates a page needs to cost an edit of the network (a line added or deleted, a headway changed) without Python.

    Per mode: operating cost per vehicle hour and per vehicle km, construction cost per route km and per stop (at the alignment mix of the place, else the default one), vehicle (train) price, the
    annuity factors, maintenance per route km, hours a vehicle works per day; and the price level and mean income of the region.

    Args:
        country: ISO country code.
        region: State or province.
        alignments: ``{mode: {"line": shares, "stations": shares}}`` of the place (``transit.track_alignment``); a mode without it takes ``params.DEFAULT_ALIGNMENT``.
    """
    from .model import service_hours_per_day

    rates: Dict[str, dict] = {}
    for mode in P.MODES:
        rate, cars = service_rates(mode, country), P.cars_per_train(mode, country)     # per train
        own = (alignments or {}).get(mode) or {}
        shares = own.get("line") or P.DEFAULT_ALIGNMENT[mode]
        at_stops = own.get("stations") or shares
        build_km = sum(sh * construction_cost(mode, a, 1.0, 0, country)["line_musd"] for a, sh in shares.items()) * 1e6
        build_stop = sum(sh * construction_cost(mode, a, 1.0, 1, country)["stations_musd"] for a, sh in at_stops.items()) * 1e6
        life = {a: P.FIXED_LIFE_YEARS["tunnel" if a == "underground" else "elevated" if a == "bridge" else "brt" if mode in ("bus", "brt") else "at_grade"] for a in shares}
        annuity = sum(sh * _annuity(life[a]) for a, sh in shares.items())
        rates[mode] = {
            "op_hour": rate["hour"] * cars, "op_km": rate["km"] * cars,   # PPP dollars: the page multiplies by `price_level` for market money
            "build_km": build_km, "build_stop": build_stop, "build_annuity": annuity, "stop_annuity": _annuity(P.FIXED_LIFE_YEARS["station"]),
            "maint_km": sum(sh * infrastructure_maintenance(mode, a, 1.0, "US") for a, sh in shares.items()),
            "vehicle": vehicle_cost(mode, None, cars, country) * 1e6, "vehicle_annuity": _annuity(P.VEHICLE_LIFE_YEARS[mode]), "hours_per_vehicle_day": service_hours_per_day(mode, country) / (1.0 + P.SPARE),     # of the whole fleet
        }
    return {"modes": rates, "price_level": P.price_level(country), "mean_income": P.mean_income(country, region)}
