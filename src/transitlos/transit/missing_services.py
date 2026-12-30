"""Signs in the timetables that services of a place are missing from the feeds. A place with such a sign counts in no fit, error or local level, and is marked in the ranking.

It is decided from the timetables and the map, never from the error of a fit nor from a survey, so it holds for places without one:
  * the bus lines mapped in OpenStreetMap that no line of the feeds follows, and the mapped bus stops where nothing calls;
  * a big town where most people have no bus every hour, or a town with hardly any service near its people;
  * people next to stops that a feed publishes without any trip.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Iterable

import numpy as np
import pandas as pd
from geohierarchy.h3_vector import cell_centres
from geohierarchy.sphere import sphere_xyz
from pyGTFSHandler.utils.stops_without_trips import read_stops
from scipy.spatial import cKDTree

NEAR_M, AROUND_M = 400, 500
SAME_STOP_M, IDLE_M, MIN_STOPS = 120, 150, 4     # two sources place the same stop up to this far apart; a mapped stop farther than IDLE_M from every served one is not served


def people_mean(cells: pd.DataFrame, values: np.ndarray, n: int) -> np.ndarray:
    """People-weighted mean of a value of the cells per unit (0 .. n - 1)."""
    return np.bincount(cells["unit"], cells["pop"] * values, n) / np.maximum(np.bincount(cells["unit"], cells["pop"], n), 1e-9)


def without_trips(cells: pd.DataFrame, n: int, feeds: Iterable) -> tuple:
    """Per unit, the shares of its people (a) near a stop without trips and no served one, (b) with more than a quarter of the stops around them without trips.

    Args:
        cells: ``id`` (H3 as an integer), ``unit`` (0 .. n - 1) and ``pop``.
        n: Number of units.
        feeds: Folders of the unpacked feeds.
    """
    with ThreadPoolExecutor(6) as ex:
        s = [t for t in ex.map(read_stops, feeds) if len(t)]
    if not s:
        return np.zeros(n), np.zeros(n)
    s = pd.concat(s, ignore_index=True)
    on = s["served"].astype(bool).to_numpy()
    served, idle = cKDTree(sphere_xyz(s["lat"][on], s["lon"][on])), sphere_xyz(s["lat"][~on], s["lon"][~on])
    if not len(idle) or not on.any():
        return np.zeros(n), np.zeros(n)
    away = served.query(idle, workers=-1)[0]     # a stop that another feed serves at the same place is not missing
    at = sphere_xyz(*cell_centres(cells["id"].to_numpy()))
    far, close = idle[away > 150], idle[away > 25]
    alone = np.isfinite(cKDTree(far).query(at, distance_upper_bound=NEAR_M, workers=-1)[0]) & ~np.isfinite(served.query(at, distance_upper_bound=NEAR_M, workers=-1)[0]) if len(far) else np.zeros(len(at), bool)
    a = cKDTree(close).query_ball_point(at, AROUND_M, return_length=True, workers=-1) if len(close) else np.zeros(len(at))
    b = served.query_ball_point(at, AROUND_M, return_length=True, workers=-1)
    return people_mean(cells, alone, n), people_mean(cells, a / np.maximum(a + b, 1) > 0.25, n)


def mapped(cells: pd.DataFrame, n: int, stops: pd.DataFrame, calls: pd.DataFrame, lines: pd.DataFrame) -> pd.DataFrame:
    """What OpenStreetMap maps near the people of every unit and the feeds do not have.

    A mapped line (with :data:`MIN_STOPS` stops or more) is in the feeds when one line of them calls near half of its stops; it can share every stop with other lines and still be missing.

    Args:
        cells: As in :func:`without_trips`.
        n: Number of units.
        stops, calls: ``pygeofeatures.transport.transit_lines.load_bus_lines``.
        lines: ``lat, lon, line`` of the services that run on the day measured (``pyGTFSHandler.utils.stops_without_trips.read_lines``).

    Returns:
        Per unit: ``near_line`` (share of its people near a mapped line), ``lines_gone`` (mean share of the mapped lines around them that are not in the feeds), ``stops_gone`` (share of its people
        near a mapped stop where nothing calls, without any served stop) and ``stops``, ``stops_idle`` (mapped stops of the unit, and those where nothing calls).
    """
    at, out = sphere_xyz(*cell_centres(cells["id"].to_numpy())), pd.DataFrame(0.0, index=range(n), columns=["near_line", "lines_gone", "stops_gone", "stops", "stops_idle"])
    if not len(stops) or not len(cells):
        return out
    xyz = lambda t: sphere_xyz(t["lat"].to_numpy(float), t["lon"].to_numpy(float))   # noqa: E731
    places = lines.drop_duplicates(["lat", "lon"])[["lat", "lon"]].reset_index(drop=True)
    served = cKDTree(xyz(places)) if len(places) else None
    gap = served.query(xyz(stops), workers=-1)[0] if served else np.full(len(stops), np.inf)
    idle = stops[gap > IDLE_M]
    if len(idle):
        no_feed = served.query(at, workers=-1)[0] > NEAR_M if served else np.ones(len(at), bool)
        out["stops_gone"] = people_mean(cells, np.isfinite(cKDTree(xyz(idle)).query(at, distance_upper_bound=NEAR_M, workers=-1)[0]) & no_feed, n)
    d, i = cKDTree(at).query(xyz(stops), distance_upper_bound=1000)
    unit = cells["unit"].to_numpy()[np.minimum(i, len(at) - 1)]
    out["stops"] = np.bincount(unit[np.isfinite(d)], minlength=n)
    out["stops_idle"] = np.bincount(unit[np.isfinite(d) & (gap > IDLE_M)], minlength=n)

    c = calls[calls["line"].map(calls.groupby("line").size()) >= MIN_STOPS]
    s = stops[stops["id"].isin(c["stop"])]
    if s.empty:
        return out
    size, best = c.groupby("line").size(), pd.Series(dtype=float)
    if served:
        hits = served.query_ball_point(xyz(s), SAME_STOP_M)
        k = pd.DataFrame({"stop": np.repeat(s["id"].to_numpy(), [len(h) for h in hits]), "p": np.concatenate([np.asarray(h, int) for h in hits])})
        k = k.merge(lines.merge(places.assign(p=places.index), on=["lat", "lon"])[["p", "line"]].rename(columns={"line": "feed"}), on="p")[["stop", "feed"]].drop_duplicates()
        best = c.merge(k, on="stop").groupby(["line", "feed"]).size().groupby("line").max()
    gone = (best.reindex(size.index).fillna(0) / size) < 0.5
    g = c.assign(gone=c["line"].map(gone)).groupby("stop")["gone"].agg(["sum", "size"]).reindex(s["id"])
    d, i = cKDTree(xyz(s)).query(at, k=12, distance_upper_bound=NEAR_M, workers=-1)
    lost, every = np.append(g["sum"].to_numpy(float), 0)[i].sum(1), np.append(g["size"].to_numpy(float), 0)[i].sum(1)
    out["near_line"], out["lines_gone"] = people_mean(cells, every > 0, n), people_mean(cells, lost / np.maximum(every, 1), n)
    return out


def service_flags(people: np.ndarray, any90: np.ndarray, bus60: np.ndarray, alone: np.ndarray, idle: np.ndarray, on_map: pd.DataFrame, town: object = True) -> list:
    """``(reason, places it holds for)`` for every sign.

    Args:
        people: People of every place.
        any90: Share of them with a service at least every 90 minutes within 500 m (lines that leave together leave long gaps: a town with 40 buses a day can miss a limit of one hour).
        bus60: Share of them with a bus at least every hour.
        alone, idle: :func:`without_trips`.
        on_map: :func:`mapped`.
        town: Where the place is a whole town (a part of a city may have no bus).
    """
    m = {c: on_map[c].to_numpy(float) for c in on_map}
    complete = (m["near_line"] > 0.7) & (m["lines_gone"] < 0.1)      # every mapped line is in the feeds: the service is as thin as it looks
    evidence = (people >= 5_000) | (m["stops_idle"] >= 5)            # one village stop mapped without service says little
    return [("mapped lines not in the feeds", evidence & (m["lines_gone"] >= 0.4)),
            ("mapped stops without service", (m["stops_gone"] >= 0.4) & (m["stops_idle"] >= np.maximum(10, 0.5 * m["stops"]))),
            ("little service", town & (people > 50_000) & ~complete & ((any90 < 0.3) | ((bus60 < 0.5) & (m["lines_gone"] >= 1 / 3)))),
            ("hardly any service", (people > 20_000) & (any90 < 0.1)),
            ("stops without trips", evidence & (alone > 0.2))]
