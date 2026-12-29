"""One station table (stations + profiles) for a whole country, built region by region and shared by every unit run (county, province) of the unit-by-unit process.

    stations, prof, cut = build(regions, cfg, params)          # regions: [(feed folders, area GeoDataFrame)], e.g. one per state
    save(folder, stations, prof, cut, extra) / load(folder)    # stations.parquet (lat, lon, cropped + extra columns) and profiles.npz
"""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd
import polars as pl
import shapely

from transitlos.access import core
from transitlos.scoring import params as sc
from transitlos.transit import profiles as pr
from transitlos.transit import repeated_trips

from typing import TYPE_CHECKING

EDITOR_KINDS = ("departures", "routes", "shapes", "names")

if TYPE_CHECKING:
    import geopandas as gpd
    from shapely.geometry.base import BaseGeometry
    from typing import Callable
    from transitlos.scoring.params import ScoreParams

EDGE_M = 300.0   # largest distance of a stop to its unit in the gaps and off the coast of Spain is 280 m; the first stop abroad is at 320 m


def build(regions: Sequence, cfg: core.Config, params: ScoreParams = sc.DEFAULT, log: Callable = print) -> tuple[pd.DataFrame, core.Profiles, np.ndarray]:
    """Candidates of every region (``(feed folders, area)`` or ``(feed folders, area with a margin, the region itself)``: only the region's own stations are kept), a station present in several regions counted once (same rounded lat/lon, the first candidate rows win), one ``select``.


    Returns:
        ``(stations DataFrame [lat, lon, cropped], core.Profiles, cut)``.
    """
    frames = []
    for i, (dirs, area, *own) in enumerate(regions):
        if not len(dirs):
            continue
        c = pr.state_candidates(list(dirs), area, log=log)
        if own:   # the area has a margin around the region: the trips are whole there, the stations of the margin belong to the neighbours
            c = c[shapely.contains_xy(own[0], c.lon.to_numpy(), c.lat.to_numpy())]
        log(f"region {i + 1}/{len(regions)}: {len(c)} candidates")
        frames.append(c)
    cand = pd.concat(frames, ignore_index=True)
    cand["_k"] = list(zip(cand.lat.round(6), cand.lon.round(6)))
    region = np.concatenate([np.full(len(f), j) for j, f in enumerate(frames)])
    cand["_r"] = region
    best = cand.groupby("_k")["_r"].transform("min")   # a station seen by two regions keeps the rows of the first region
    cand = cand[cand["_r"] == best].drop(columns=["_k", "_r"])
    stations, prof, cut = pr.select(cand, cfg, params)
    st = pd.DataFrame({"lat": stations.lat.to_numpy(), "lon": stations.lon.to_numpy(), "cropped": stations.dropped.to_numpy().astype(np.uint8)})
    return st, prof, cut


def _unit(job: tuple) -> tuple:
    """Candidates (and editor files) of one unit and feed group, in a worker process."""
    unit, own, group, paths, day, margin_m, crs, routes_dir, may_compete = job
    import geopandas as gpd
    from pyGTFSHandler.errors import NoServiceError

    area = gpd.GeoDataFrame(geometry=gpd.GeoSeries([own], crs=4326).to_crs(crs).buffer(margin_m).to_crs(4326).values, crs=4326)
    said: list = []
    try:
        near = [p for p in paths if _stops_in(p, area.geometry.iloc[0])]
        if not near:
            return unit, group, None, "", []
        stops, routes = ([], []) if routes_dir else (None, None)
        trips: list = []
        c = pr.group_candidates(near, day, area, prefix=f"{unit}_{group}:", log=said.append, own=own, stops_sink=stops, routes_sink=routes, may_compete=may_compete, trips_sink=trips)
        if routes:
            names = stops[0].sort_values("weight", ascending=False).drop_duplicates(["station_lat", "station_lon"])[["station_lat", "station_lon", "stop_name"]].set_axis(["lat", "lon", "name"], axis=1)
            for kind, table in zip(EDITOR_KINDS, (*routes[0], names)):
                table.to_parquet(Path(routes_dir) / f"{unit}_{group}_{kind}.parquet")
        return unit, group, c, f"{len(near)} feeds; " + "; ".join(said), trips
    except NoServiceError:
        return unit, group, None, "", []
    except Exception as exc:  # noqa: BLE001 - reported by the caller, which stops
        return unit, group, None, "ERROR " + repr(exc)[:300], []


def _stops_in(feed: Path, area: BaseGeometry) -> bool:
    """Whether a feed has a stop inside the area."""
    from pyGTFSHandler.utils.stops_without_trips import read_stops

    s = read_stops(feed)
    return bool(len(s)) and bool(shapely.contains_xy(area, s["lon"].to_numpy(), s["lat"].to_numpy()).any())


def with_edges(units: gpd.GeoSeries, edge_m: float, metric_crs: int = 3035) -> gpd.GeoSeries:
    """The units, each with the land or water within ``edge_m`` that no unit covers: a station's mean point can fall in a gap between two units or off the coast.

    Args:
        units: Polygons (EPSG:4326), by name.
        edge_m: Width of the edge (m).
        metric_crs: CRS of the width.

    Returns:
        The larger polygons (EPSG:4326), without new overlaps.
    """
    flat = units.to_crs(metric_crs)
    taken, out = flat.union_all(), []
    for shape in flat:
        edge = shape.buffer(edge_m).difference(taken)
        out.append(shapely.union(shape, edge))
        taken = shapely.union(taken, edge)
    return type(units)(out, index=units.index, crs=metric_crs).to_crs(4326)


def build_by_unit(feeds: Sequence, units: gpd.GeoSeries, cfg: core.Config, season: tuple, params: ScoreParams = sc.DEFAULT, margin_m: float = 25_000.0, metric_crs: int = 3035, edge_m: float = EDGE_M,
                  routes_dir: Path | None = None, workers: int = 3, log: Callable = print, may_compete: Callable | None = None) -> tuple[pd.DataFrame, core.Profiles, np.ndarray, pd.DataFrame, pl.DataFrame]:
    """As :func:`build` for a country whose feeds cover different dates: the feeds that share a service day are measured together (``profiles.service_groups``, decided once for the country), unit by unit.

    Args:
        feeds: Feed folders.
        units: Polygons of the units (EPSG:4326), by name; a station belongs to the unit it is in.
        cfg: Search configuration.
        season: First and last day looked at for the service day (ISO dates).
        params: Scoring parameters.
        margin_m: The feeds are read this far around the unit: more than a vehicle covers in the speed window.
        metric_crs: CRS of the margin and the edge.
        edge_m: A station outside every unit belongs to a unit this near (:func:`with_edges`).
        routes_dir: Folder for the editor's tables, ``<unit>_<group>_<kind>.parquet``; None writes none.
        workers: Units measured at once (a large one takes about 14 GB).
        log: Progress function.
        may_compete: Feed routes that may have competitors, by the law of the country (``pyGTFSHandler.feed.Feed``); None: every route. It goes to other processes: a function of a module.

    Returns:
        ``(stations [lat, lon, cropped, feed_group], core.Profiles, cut, groups, repeated trips)``, the last from :func:`transitlos.transit.repeated_trips.combine`.
    """
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from multiprocessing import get_context

    groups = pr.service_groups(feeds, season)
    log(groups.groupby("group").agg(day=("day", "first"), feeds=("feed", "size"), service=("service", "mean")).to_string())
    if routes_dir:
        Path(routes_dir).mkdir(parents=True, exist_ok=True)
        for f in Path(routes_dir).glob("*.parquet"):
            f.unlink()
    size = {p: (Path(p) / "stop_times.txt").stat().st_size for p in groups["path"]}
    jobs = [(str(u), own, int(k), g["path"].tolist(), g["day"].iloc[0].date(), margin_m, metric_crs, routes_dir, may_compete)
            for k, g in sorted(groups.dropna(subset=["group"]).groupby("group"), key=lambda x: -sum(size[p] for p in x[1]["path"])) for u, own in with_edges(units, edge_m, metric_crs).items()]
    frames, trips = [], []
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn"), max_tasks_per_child=1) as pool:
        for i, j in enumerate(as_completed([pool.submit(_unit, job) for job in jobs])):
            unit, group, c, said, day_trips = j.result()
            trips += day_trips
            if said.startswith("ERROR"):
                raise RuntimeError(f"unit {unit}, group {group}: {said}")
            if said:
                log(f"{i + 1}/{len(jobs)} unit {unit} group {group}: {0 if c is None else len(c)} candidates; {said}")
            if c is not None and len(c):
                frames.append(c.assign(feed_group=group))
    stations, prof, cut = pr.select(pd.concat(frames, ignore_index=True), cfg, params)
    st = pd.DataFrame({"lat": stations.lat.to_numpy(), "lon": stations.lon.to_numpy(), "cropped": stations.dropped.to_numpy().astype(np.uint8), "feed_group": stations.feed_group.to_numpy()})
    return st, prof, cut, groups, repeated_trips.combine(trips)


def attach_levels(stations: pd.DataFrame, stops: pd.DataFrame, radius_m: float = 150.0, crs: int = 3857) -> pd.DataFrame:
    """``stations`` plus ``route_levels``: the unique route levels (``; `` joined) of the ``stops`` (``lat``, ``lon``, ``route_levels``) within ``radius_m`` of each station."""
    from pyproj import Transformer
    from scipy.spatial import cKDTree

    out = stations.copy()
    out["route_levels"] = ""
    if stops.empty or stations.empty:
        return out
    tf = Transformer.from_crs(4326, crs, always_xy=True)
    sx, sy = tf.transform(stations.lon.to_numpy(), stations.lat.to_numpy())
    px, py = tf.transform(stops.lon.to_numpy(), stops.lat.to_numpy())
    near = cKDTree(np.c_[sx, sy]).query_ball_point(np.c_[px, py], r=radius_m * 1.0)   # per stop: the stations within the radius
    levels: dict = {}
    for lv, hits in zip(stops.route_levels.to_numpy(), near):
        for h in hits:
            levels.setdefault(h, set()).update(lv.split("; "))
    out["route_levels"] = [ "; ".join(sorted(levels[i])) if i in levels else "" for i in range(len(out))]
    return out


def save(folder: Path, stations: pd.DataFrame, prof: core.Profiles, cut: np.ndarray) -> None:
    """Write ``stations.parquet`` and ``profiles.npz`` to ``folder``."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stations.to_parquet(folder / "stations.parquet")
    np.savez(folder / "profiles.npz", mode=prof.mode, h=prof.h, v=prof.v, cut=cut)


def load(folder: Path) -> tuple[pd.DataFrame, core.Profiles]:
    """``(stations DataFrame, core.Profiles)`` written by :func:`save`."""
    folder = Path(folder)
    z = np.load(folder / "profiles.npz")
    return pd.read_parquet(folder / "stations.parquet"), core.Profiles(z["mode"], z["h"], z["v"])
