"""What a GTFS feed offers per mode inside areas on a service day: vehicle km, vehicle hours, route km and stops (the inputs of ``transitlos.costs.network``)."""
from __future__ import annotations

from typing import Any

from datetime import date
from pathlib import Path
from typing import Collection, Dict

import geopandas as gpd
import numpy as np
import polars as pl
import pyproj
import shapely

from transitlos.costs.params import GTFS_ROUTE_MODE
from transitlos.transit.track_alignment import USUAL, stop_pairs
from transitlos.transit.vehicle_km import _lines_and_weights, active_trips, km_inside, scan_csv

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry
    from typing import Iterator
    from typing import Sequence


def trip_modes(gtfs_dir: Path) -> pl.DataFrame:
    """``trip_id, mode`` of every trip: the mode of its route type (``costs.params.GTFS_ROUTE_MODE``); trips of other types (ferry, cable car) are left out."""
    trips = scan_csv(gtfs_dir / "trips.txt").select("trip_id", "route_id").collect()
    routes = scan_csv(gtfs_dir / "routes.txt").select("route_id", pl.col("route_type").str.strip_chars().cast(pl.Int64, strict=False)).collect()
    t = trips.join(routes, on="route_id", how="left")
    return t.with_columns(pl.col("route_type").replace_strict(GTFS_ROUTE_MODE, default=None, return_dtype=pl.Utf8).alias("mode")).drop_nulls("mode").select("trip_id", "mode")


def _hours_and_fleet(gtfs_dir: Path, trips: pl.DataFrame) -> tuple:
    """Revenue vehicle hours of the trips (first to last stop time, times the runs of the trip) and the vehicles on the road at the busiest moment of the day (a trip that repeats by
    frequency counts with the vehicles it keeps running over a day of ``SERVICE_DAY_H`` hours)."""
    from transitlos.transit.vehicle_km import _secs

    st = scan_csv(gtfs_dir / "stop_times.txt").select("trip_id", "arrival_time", "departure_time").filter(pl.col("trip_id").is_in(trips["trip_id"].to_list()))
    d = st.with_columns(_secs("arrival_time").alias("a"), _secs("departure_time").alias("d")).group_by("trip_id").agg(pl.col("a").max(), pl.col("d").min()).collect()
    j = trips.join(d, on="trip_id", how="inner").drop_nulls(["a", "d"]).filter(pl.col("a") > pl.col("d"))
    if not len(j):
        return 0.0, 0.0
    secs, runs = (j["a"] - j["d"]).to_numpy(), j["runs"].to_numpy()
    once = runs <= 1
    fleet = float((secs[~once] * runs[~once]).sum()) / (SERVICE_DAY_H * 3600.0)
    if once.any():
        t = np.concatenate([j["d"].to_numpy()[once], j["a"].to_numpy()[once]])
        step = np.concatenate([np.ones(once.sum()), -np.ones(once.sum())])
        fleet += float(np.cumsum(step[np.lexsort((step, t))]).max())
    return float((secs * runs).sum()) / 3600.0, fleet


#: hours of service of a line that is given by its headway only
SERVICE_DAY_H = 16.0
#: half the width (m) of the corridor whose lines are one piece of infrastructure: the directions and branches of a railway are drawn apart, two streets are not one
CORRIDOR_M = {"bus": 15.0, "brt": 15.0, "tram": 20.0, "metro": 100.0, "rail": 100.0}
#: platforms closer than twice this (m) are one station; the two poles of a bus stop are two
STATION_M = {"brt": 60.0, "tram": 60.0, "metro": 100.0, "rail": 100.0}


def corridor(lines: Sequence[BaseGeometry], mode: str) -> BaseGeometry:
    """The band (metric polygon) covered by ``lines``, ``CORRIDOR_M`` wide on each side: lines drawn next to each other are one corridor."""
    r = CORRIDOR_M.get(mode, 20.0)
    return shapely.union_all(shapely.buffer(shapely.simplify(np.asarray(lines), r / 5.0), r, cap_style="flat", quad_segs=2))


def corridor_km(band: BaseGeometry, area: BaseGeometry, mode: str) -> float:
    """Km of a `corridor` inside ``area``: its surface over its width."""
    return float(shapely.area(shapely.intersection(band, area))) / (2.0 * CORRIDOR_M.get(mode, 20.0)) / 1000.0


def station_count(points: Sequence[BaseGeometry], area: BaseGeometry, mode: str) -> float:
    """Stops of ``points`` (metric) inside ``area``, the platforms of one station together (``STATION_M``)."""
    inside = np.asarray(points)[shapely.contains(area, points)] if len(points) else []
    if not len(inside) or mode not in STATION_M:
        return float(len(inside))
    return float(shapely.get_num_geometries(shapely.union_all(shapely.buffer(inside, STATION_M[mode]))))


def mode_parts(gtfs_dir: Path, day: date, to_metric: pyproj.Transformer, without: Collection[str] = ()) -> Iterator[dict]:
    """The service of a feed on ``day``, one mode at a time, without the trips ``without`` (``vehicle_km.active_trips``).

    Yields:
        ``{"mode", "trips", "total_km", "speed", "fleet", "lines", "points", "pairs"}``: the active trips, the vehicle km of the whole feed, its commercial speed (km/h, NaN without times), the vehicles at the
        busiest moment, the lines (metric, None without any), the served stops (metric points) and a function that gives the `stop_pairs`.
    """
    trips = active_trips(gtfs_dir, day, without)
    modes = trip_modes(gtfs_dir)
    if not len(trips):
        return
    stops = scan_csv(gtfs_dir / "stops.txt").select("stop_id", "stop_lat", "stop_lon").collect().with_columns(
        pl.col("stop_lat").str.strip_chars().cast(pl.Float64, strict=False), pl.col("stop_lon").str.strip_chars().cast(pl.Float64, strict=False)).drop_nulls()
    sx, sy = to_metric.transform(stops["stop_lon"].to_numpy(), stops["stop_lat"].to_numpy())
    points = shapely.points(sx, sy)
    stop_ids = np.array(stops["stop_id"].to_list())
    everywhere = gpd.GeoSeries([shapely.box(-2e7, -2e7, 2e7, 2e7)])
    for mode in sorted(set(modes["mode"].to_list())):
        sub = trips.join(modes.filter(pl.col("mode") == mode), on="trip_id", how="inner").select("trip_id", "runs", "shape_id")
        if not len(sub):
            continue
        coords, _w = _lines_and_weights(gtfs_dir, sub)
        total_km = float(km_inside(gtfs_dir, sub, everywhere, to_metric)[0][0])
        hours, fleet = _hours_and_fleet(gtfs_dir, sub)
        lines = None
        if coords:
            counts = np.array([len(c) for c in coords])
            flat = np.vstack(coords)
            x, y = to_metric.transform(flat[:, 0], flat[:, 1])
            idx = np.repeat(np.arange(len(coords)), counts)
            ok = np.isfinite(x) & np.isfinite(y)
            keep = np.bincount(idx[ok], minlength=len(coords)) >= 2
            sel = ok & keep[idx]
            lines = shapely.linestrings(np.column_stack([x[sel], y[sel]]), indices=idx[sel])
        ids = sub["trip_id"].to_list()
        st = scan_csv(gtfs_dir / "stop_times.txt").select("trip_id", "stop_id").filter(pl.col("trip_id").is_in(ids)).select("stop_id").unique().collect()["stop_id"].to_list()

        def pairs(sub: Any = sub, ids: Any = ids) -> Any:
            times = scan_csv(gtfs_dir / "stop_times.txt").select("trip_id", "stop_id", "stop_sequence").filter(pl.col("trip_id").is_in(ids)).collect()
            return stop_pairs(times, sub, stops.with_columns(x=pl.Series(sx), y=pl.Series(sy)))

        yield {"mode": mode, "trips": sub, "total_km": total_km, "speed": total_km / hours if hours > 0 and total_km > 0 else float("nan"), "fleet": fleet, "lines": lines,
               "points": points[np.isin(stop_ids, np.array(st))], "pairs": pairs}


def area_offer(gtfs_dir: Path, part: dict, areas_metric: gpd.GeoSeries, to_metric: pyproj.Transformer) -> Dict[str, np.ndarray]:
    """``vehicle_km``, ``vehicle_hours`` and ``vehicles`` per area of a mode of a feed (``part`` of `mode_parts`)."""
    km, _ = km_inside(gtfs_dir, part["trips"], areas_metric, to_metric)
    n, speed, total = len(areas_metric), part["speed"], part["total_km"]
    return {"vehicle_km": km, "vehicle_hours": km / speed if speed == speed else np.zeros(n), "vehicles": part["fleet"] * km / total if total > 0 else np.zeros(n)}


def service_by_mode(gtfs_dir: Path, day: date, areas_metric: gpd.GeoSeries, to_metric: pyproj.Transformer, tracks: Dict[str, dict] | None = None, without: Collection[str] = ()) -> Dict[str, Dict[str, np.ndarray]]:
    """``{mode: {"vehicle_km", "vehicle_hours", "route_km", "stops", "vehicles"}}`` per area (arrays in the order of ``areas_metric``) on ``day``, per day.

    Vehicle hours inside an area are the vehicle km over the commercial speed of the mode in the whole feed; route km is the length of the mode's lines inside the
    area with lines side by side counted once (`corridor_km`); stops are the stations of the mode inside the area (`station_count`); vehicles are those running at
    the busiest moment, shared out by vehicle km. Vehicles are whole trains, not cars.

    Args:
        gtfs_dir: Unzipped GTFS folder.
        day: Service date.
        areas_metric: Areas in a metric CRS.
        to_metric: Transformer from EPSG:4326 to that CRS.
        tracks: Collects ``{mode: {"bands": [...], "points": [...], "pairs": [...]}}`` over several feeds, for ``route_km`` and ``stops`` of all of them together (`shared_tracks`) and the
            tracks they run on (``track_alignment``; ``pairs`` only for the modes on rails).
        without: See ``vehicle_km.active_trips``.
    """
    n = len(areas_metric)
    out: Dict[str, Dict[str, np.ndarray]] = {}
    areas = np.asarray(areas_metric.values)
    for part in mode_parts(gtfs_dir, day, to_metric, without):
        mode, lines, points = part["mode"], part["lines"], part["points"]
        route_km = np.zeros(n)
        if lines is not None:
            x0, y0, x1, y1 = areas_metric.total_bounds
            lines = shapely.clip_by_rect(lines[shapely.intersects(lines, shapely.box(x0 - 500, y0 - 500, x1 + 500, y1 + 500))], x0 - 500, y0 - 500, x1 + 500, y1 + 500)      # a national feed reaches far beyond
            band = corridor(shapely.get_parts(lines), mode)
            route_km = np.array([corridor_km(band, areas[a], mode) for a in range(n)])   # the same street or track used by many trips counts once
            if tracks is not None:
                tracks.setdefault(mode, {"bands": [], "points": []})["bands"].append(band)
        count = np.array([station_count(points, areas[a], mode) for a in range(n)], dtype=float)
        if tracks is not None:
            t = tracks.setdefault(mode, {"bands": [], "points": []})
            t["points"].append(points)
            if mode in USUAL:
                t.setdefault("pairs", []).append(part["pairs"]())
        out[mode] = {**area_offer(gtfs_dir, part, areas_metric, to_metric), "route_km": route_km, "stops": count}
    return out


def shared_tracks(tracks: Dict[str, dict], areas_metric: gpd.GeoSeries) -> Dict[str, Dict[str, np.ndarray]]:
    """``{mode: {"route_km", "stops"}}`` per area of several feeds together (``tracks`` of `service_by_mode`): a track or station two operators share counts once."""
    areas, out = np.asarray(areas_metric.values), {}
    for m, t in tracks.items():
        band = shapely.union_all(t["bands"]) if t["bands"] else None
        points = np.concatenate(t["points"]) if t["points"] else np.array([])
        out[m] = {"route_km": np.array([corridor_km(band, a, m) if band is not None else 0.0 for a in areas]), "stops": np.array([station_count(points, a, m) for a in areas])}
    return out
