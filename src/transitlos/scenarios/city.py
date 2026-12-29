"""What other headways would give a city: the level of service, transit share, vehicles and cost of the scenarios its map opens with (``scenarios.goals``), by area.

    net = CityNet.load(city_dir)
    routes = route_table(net, city_dir)
    result = scenarios(net, routes, params, classes, country, areas, link, offsets)

``dial_x0.5``: every route runs twice as often. ``goal_classes``: the cheapest increases of frequency that bring every inhabited cell to the level of service goal of its degree of urbanization.
``share_classes``: the same for its transit share goal (needs the city's relation ``link``). The search is the one of the countries (``access.headway_core``), on every cell; the level of service it reaches is then
measured as the map shows it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

import geopandas as gpd
import numpy as np
import shapely

from geohierarchy.h3_vector import cell_centres, parent_rows

from ..scoring.share_link import score_for_share, share_of
from . import goals as G
from . import headway as hw
from .line_people import line_shares, overlapping

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from transitlos.access.city_net import CityNet
    from transitlos.scoring.params import ScoreParams


def area_masks(cells: np.ndarray, files: Mapping[str, Path]) -> Dict[str, np.ndarray]:
    """``{area: whether the centre of each cell is in it}`` for the areas whose polygon file exists."""
    lat, lon = cell_centres(cells)
    out = {}
    for name, f in files.items():
        if Path(f).is_file():
            shape = gpd.read_file(f).to_crs(4326).geometry.union_all()
            shapely.prepare(shape)
            out[name] = shapely.contains_xy(shape, lon, lat)
    return out


def area_people(cells: np.ndarray, weight: np.ndarray, hexagons: Sequence[str], people: Sequence) -> tuple:
    """``(people of every cell, people of the area)``: the people of the area's hexagons spread over the cells in them by ``weight``. People of hexagons without a cell (no station in reach) are in the total
    only, at level of service 0, so a mean with it is the one of the page's top bar and ranking."""
    people = np.array([x if x is not None and x > 0 else 0 for x in people], float)
    row, w = parent_rows(hexagons, np.asarray(cells).astype(np.uint64)), np.where(weight > 0, weight, 1e-6)
    k = row >= 0
    total = np.bincount(row[k], w[k], len(people))
    return np.where(k, people[row] * w / np.where(k, total[row], 1), 0.0), float(people.sum())


def goals_of(classes: np.ndarray, inhabited: np.ndarray, goals: Sequence[float]) -> np.ndarray:
    """The goal of every cell's degree of urbanization class (0 = none)."""
    has = inhabited & (classes < len(G.CLASSES))
    return np.where(has, np.array([*goals, 0.0])[np.minimum(classes, len(G.CLASSES))], 0.0)


def line_parts(net: CityNet, lines: Sequence[int], areas: Mapping[str, np.ndarray], people: Optional[Mapping[str, tuple]] = None) -> Dict[str, np.ndarray]:
    """``{area: part of every line}`` of the people it serves (``scenarios.line_people``), for the inhabited ones of ``areas`` (as in :func:`scenarios`); ``lines``: numbers of the net's routes."""
    pop = net.pop
    lived = [a for a, inside in areas.items() if pop[inside].sum() > 0]
    code, sets = overlapping(np.array([people[a][0] > 0 if people and a in people else areas[a] for a in lived]).reshape(len(lived), len(pop)))
    part = line_shares(np.asarray(net.cst).reshape(len(pop), -1), [net.stations_of[i] for i in lines], pop, code, len(sets)) @ sets
    return {a: part[:, k] for k, a in enumerate(lived)}


def scenarios(net: CityNet, routes: List[dict], params: ScoreParams, classes: Optional[np.ndarray], country: str, areas: Mapping[str, np.ndarray], link: Optional[dict] = None, offsets: Optional[np.ndarray] = None,
              people: Optional[Mapping[str, tuple]] = None, level: Optional[np.ndarray] = None) -> Dict[str, dict]:
    """Solves the scenarios of one scoring.

    Args:
        net: The city (``access.city_net.CityNet``).
        routes: Its routes (``access.city_net.route_table``).
        params: The scoring.
        classes: Degree of urbanization class of every cell (``scenarios.goals.CLASSES``); None = only the base and the dial.
        country: Two-letter code, for the prices of the vehicles.
        areas: ``{area: mask of the cells}``.
        link: The city's relation from level of service to transit share (``scoring.share_link``).
        offsets: Shift of every cell on it.
        people: ``{area: (people of every cell, people of the area)}`` (:func:`area_people`); default: the net's people in the area.
        level: Level of service of every cell today (0-100), when known.

    Returns:
        ``{scenario: {steps, cells_below_goal, people_below_goal, route_factors, vehicles, cost_usd, areas: {area: {people, los, share, los_change, share_change,
        vehicles}}}}``: the vehicles of an area are its part of those of every line, by the people the line serves (``scenarios.line_people``).
    """
    fast, shown, pop, idx = net.compiled(params), net.compiled(params, as_shown=True), net.pop, np.array([r["idx"] for r in routes], int)
    today = 100.0 * shown.cells(shown.base) if level is None else level
    fleet, price = np.array([hw.vehicles(r["length"], r["v"], r["h"]) for r in routes]), np.zeros(net.n_routes)
    modes = np.array([r["mode"] for r in routes], int)
    price[idx] = fleet * np.array([hw.price(country, m) for m in range(3)])[modes]
    dial = np.ones(net.n_routes)
    dial[idx] = G.DEFAULT_HEADWAY_X
    solved = {"base": (np.ones(net.n_routes), today, {}), "dial_x0.5": (dial, 100.0 * shown.cells(shown.values(dial)), {})}
    goals = {}
    if classes is not None:
        goals["goal_classes"] = goals_of(classes, pop > 0, G.default_goals())
        if link:
            wanted = goals_of(classes, pop > 0, np.array(G.default_shares()) / 100)
            goals["share_classes"] = np.where(wanted > 0, score_for_share(wanted, link, offsets), 0.0)
    for name, goal in goals.items():
        factor, s, steps = fast.search(goal / 100, price)
        below = (goal > 0) & (100.0 * s < goal - 1e-4)
        solved[name] = factor, 100.0 * shown.cells(shown.values(factor)), {"steps": steps, "cells_below_goal": int(below.sum()), "people_below_goal": float(pop[below].sum()),
                                   "route_factors": {r["id"]: float(factor[r["idx"]]) for r in routes if factor[r["idx"]] != 1.0}}
    out, part = {}, line_parts(net, idx, areas, people)
    for name, (factor, s, more) in solved.items():
        moved = fleet * (1.0 / factor[idx] - 1.0)
        c, share, at = hw.cost(routes, factor[idx], country), share_of(s, link, offsets), {}
        for area, inside in areas.items():
            w = pop[inside]
            if w.sum() <= 0:
                continue
            every, total = people[area] if people and area in people else (np.where(inside, pop, 0), float(w.sum()))
            v = moved * part[area]
            at[area] = {"people": total, "vehicles": [float(x) for x in np.bincount(modes, v, 3)], "los": float(every @ s) / total, "share": None if share is None else float(np.average(share[inside], weights=w))}
            b = out["base"]["areas"][area] if out else at[area]
            at[area].update(los_change=at[area]["los"] - b["los"], share_change=None if share is None else at[area]["share"] - b["share"])
        out[name] = {**more, "vehicles": [float(x) for x in c["vehicles"]], "cost_usd": float(c["cost"]), "areas": at}
    return out


def money_by_area(costs: Mapping[str, dict], solved: Mapping[str, dict]) -> Dict[str, dict]:
    """``{area: costs.network.scenario_money}`` of a city: the costs of its areas (``costs.network.network_costs``) with the scenarios of :func:`scenarios`. The vehicles of today are those that twice the
    frequency adds; one costs in every area what it costs in the area with the largest network."""
    from ..costs.network import scenario_money

    today = {a: v["vehicles"] for a, v in ((solved.get("dial_x0.5") or {}).get("areas") or {}).items() if v.get("vehicles") and (costs.get(a) or {}).get("all")}
    if not today:
        return {}
    widest = max(today, key=lambda a: costs[a]["all"]["construction"]["price"] or 0.0)
    return {a: scenario_money(costs[a], v, (costs[widest], today[widest])) for a, v in today.items()}
