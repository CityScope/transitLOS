"""Scenarios of the  map in numpy: the same logic as ``frontend/scenarios.js`` (keep the two in step), so that the scenario results can be computed by code
as well as in the browser.

    custom    the editor: users draw lines, delete or add stops, edit the headway of lines (browser only).
    dial      "Frequency dial": the headway of every route of a mode is multiplied by one factor (default scenario: every mode x0.5, i.e. twice the frequency).
    share     "Share goal": a transit share per group (the 4 groups of :func:`groups`); the line from level of service to share turns each share into the score it needs.
    equality  "Equality": headways are raised until the median score of the people counted equals that of the whole population.
    goal      "Service goal": a column is cut into 4 groups of equal numbers of cells; each group gets a minimum score; the cheapest headway reductions that bring
              every cell to its goal are searched, no route beyond ``MAX_FREQ_X`` times its frequency.

Vehicles: a route needs ``cycle / headway`` vehicles, cycle = 2 x length / speed x (1 + LAYOVER). Changing the headway of a route from h to h' needs
``cycle x (1/h' - 1/h)`` more vehicles; the cost is that times the price of a vehicle of its mode in the area's country (``COSTS``, USD, bought new; replace
them with an agency's own through :func:`set_costs`).

The search of the cheapest headways that reach a goal is ``access.headway_core.HeadwayNet.search``, one for cities and countries.
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np

from ..costs.params import VEHICLE_USD, scenario_prices

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any

LAYOVER, MAX_FREQ_X, STEP_X, MAX_HEADWAY_X = 0.15, 3.0, 1.25, 2.0
#: headway factors of the table: 2 levels of less service (x2, x1.41), the timetable as it is (1) and levels of more (frequency x1.25 steps up to x3)
LEVELS = [MAX_HEADWAY_X, math.sqrt(2), 1.0] + [max(STEP_X ** -k, 1 / MAX_FREQ_X) for k in (1, 2, 3, 4, 5)]
LEVELS[-1] = 1 / MAX_FREQ_X
#: vehicle price (thousand market USD): bus, tram, train, by country code of the area (``costs.params.VEHICLE_USD``; the same numbers are in ``frontend/scenarios.js``)
COSTS = {c: scenario_prices("" if c == "default" else c) for c in VEHICLE_USD}
COSTS["AD"] = COSTS["ES"]
_costs = dict(COSTS)


def set_costs(c: dict) -> None:
    """Replace the vehicle prices of some countries (thousand USD: bus, tram, rail)."""
    global _costs
    _costs = {**COSTS, **c}


def price(cc: str, mode: int) -> float:
    """Price in USD of a vehicle of ``mode`` (0 bus, 1 tram, 2 rail) in country ``cc``."""
    return _costs.get(cc, _costs["default"])[mode] * 1000.0


def snap(f: float) -> float:
    """The factor of ``LEVELS`` nearest to ``f`` (in the log)."""
    return min(LEVELS, key=lambda b: abs(math.log(b / f)))


def haversine(a: Sequence[float], b: Sequence[float]) -> float:
    """Metres between two (lon, lat) points (the browser's formula)."""
    R, p = 6371008.8, math.pi / 180
    dy, dx = (b[1] - a[1]) * p, (b[0] - a[0]) * p * math.cos((a[1] + b[1]) * p / 2)
    return R * math.hypot(dx, dy)


def route_lengths(lines: dict, n: int) -> np.ndarray:
    """Length (m) of every route from a ``lines.json`` feature collection (the longest shape of the route), by route index."""
    out = np.zeros(n)
    for f in lines.get("features", []):
        c = f["geometry"]["coordinates"]
        s = sum(haversine(c[i - 1], c[i]) for i in range(1, len(c)))
        r = f["properties"]["r"]
        if s > out[r]:
            out[r] = s
    return out


def straight_length(points: Sequence) -> float:
    """Length (m) of a route the feed gives no line for: its stops ((lon, lat), in any order) joined from one end to the nearest next one, as the page draws it (``edit.js``)."""
    p = np.asarray(points, float)
    if len(p) < 2:
        return 0.0
    k = math.cos(math.radians(p[0, 1]))
    far = lambda i: (((p - p[i]) * (k, 1.0)) ** 2).sum(1)   # noqa: E731
    at, left, out = int(far(0).argmax()), np.ones(len(p), bool), 0.0      # the stop furthest from the first one is an end
    left[at] = False
    while left.any():
        nxt = int(np.where(left, far(at), np.inf).argmin())
        out += haversine(p[at], p[nxt])
        left[nxt], at = False, nxt
    return out


def vehicles(length: float, v: float, h: float) -> float:
    """Vehicles a route needs at headway ``h`` (min): its round trip time over the headway (length in m, v in km/h)."""
    return (2 * length / 1000 / v * 60 * (1 + LAYOVER)) / h if math.isfinite(h) and h > 0 and v > 0 else 0.0


def cost(routes: Sequence[dict], factor: Sequence[float], cc: str) -> dict:
    """Vehicles and cost of a set of headway factors. ``routes``: ``[{mode, length, v, h}]`` (h = base headway); ``factor[r]`` multiplies the headway
    (< 1 = more frequent). Returns ``{vehicles: [bus, tram, rail], byMode, cost}`` of the CHANGE (freed vehicles are valued at the price)."""
    veh = [0.0, 0.0, 0.0]
    for r, f in zip(routes, factor):
        if f is not None and f != 1:
            veh[r["mode"]] += vehicles(r["length"], r["v"], r["h"] * f) - vehicles(r["length"], r["v"], r["h"])
    by_mode = [x * price(cc, m) for m, x in enumerate(veh)]
    return {"vehicles": veh, "byMode": by_mode, "cost": sum(by_mode)}


def groups(values: np.ndarray, positive: bool = False) -> dict:
    """The 4 groups of a goal: the values cut at the quartiles of the cells (log for a column of positive values spanning over a decade), the thresholds
    rounded to 2 significant digits. Returns ``{edges, group, log}``."""
    x = np.asarray(values, float)
    v = np.sort(x[np.isfinite(x)])
    q = lambda p: v[min(len(v) - 1, int(math.floor(p * len(v))))]  # noqa: E731
    log = bool(positive) and len(v) > 0 and v[0] > 0 and q(0.99) / v[0] > 10
    edges = [float(f"{q(p):.2g}") for p in (0.25, 0.5, 0.75)]
    g = np.where(~np.isfinite(x), 0, np.where(x < edges[0], 0, np.where(x < edges[1], 1, np.where(x < edges[2], 2, 3)))).astype(np.uint8)
    return {"edges": edges, "group": g, "log": log}


def as_counts(share: np.ndarray, pop: np.ndarray) -> np.ndarray:
    """A share column (0-1) times the population of each cell is a count."""
    s, p = np.asarray(share, float), np.asarray(pop, float)
    return np.where(np.isfinite(s), s * p, 0.0)


def wmedian(x: np.ndarray, w: np.ndarray) -> float:
    """Weighted median of ``x`` (cells with weight 0 or a non-finite value are left out)."""
    x, w = np.asarray(x, float), np.asarray(w, float)
    ok = (w > 0) & np.isfinite(x)
    if not ok.any():
        return 0.0
    o = np.argsort(x[ok])
    xs, c = x[ok][o], np.cumsum(w[ok][o])
    return float(xs[min(np.searchsorted(c, c[-1] / 2), len(xs) - 1)])


def record(kind: str, name: str, routes: list, factor: np.ndarray, score: np.ndarray, cc: str, **extra: Any) -> dict:
    """Everything a run leaves: the headway factor of every route, the score of every cell, the vehicles and the investment (USD) of the change."""
    c = cost(routes, factor, cc)
    return {"kind": kind, "name": name, "factor": np.asarray(factor, float).copy(), "score": np.asarray(score, np.float32).copy(), "vehicles": c["vehicles"],
            "investment": c["cost"], **extra}


def compare(records: list, places: list, pop: np.ndarray, routes: list, share: np.ndarray, cc: str) -> list:
    """Rows of the comparison. ``places``: ``[{name, cells}]``; ``pop[c]``: people of cell c; ``share[r][k]``: the part of route r's investment that goes to place k
    (the cells the route touches in it; each route sums to 1). Per scenario and place: the investment per person (the investment of the scenario's routes
    whose stations are in the place, divided by the TOTAL people of the place) and the people-weighted mean score."""
    pop = np.asarray(pop, float)
    tot = [float(pop[np.asarray(pl["cells"], int)].sum()) for pl in places]
    rows = []
    for k, pl in enumerate(places):
        cells = np.asarray(pl["cells"], int)
        row = {"name": pl["name"], "population": tot[k], "scenarios": {}}
        for r in records:
            inv = 0.0
            for i in range(len(routes)):
                f = r["factor"][i]
                if f == 1 or not share[i] or not share[i].get(k):
                    continue
                inv += cost([routes[i]], [f], cc)["cost"] * share[i][k]
            sw = float((pop[cells] * r["score"][cells]).sum())
            row["scenarios"][r["name"]] = {"investmentPerPerson": inv / tot[k] if tot[k] > 0 else 0.0, "level": sw / tot[k] if tot[k] > 0 else 0.0}
        rows.append(row)
    return rows


def dial(routes: Sequence[dict], factor_by_mode: Sequence[float]) -> np.ndarray:
    """The headway factor of every route when one factor per mode (bus, tram, rail) multiplies its headway (the default scenario: ``[0.5, 0.5, 0.5]``)."""
    return np.array([factor_by_mode[r["mode"]] for r in routes], float)
