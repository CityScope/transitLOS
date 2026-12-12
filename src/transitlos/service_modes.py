"""What a GTFS feed offers per mode inside areas on a service day: vehicle km, vehicle hours, route km and stops (the inputs of ``transitlos.costs.network``)."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Dict

import geopandas as gpd
import numpy as np
import polars as pl
import pyproj
import shapely

from .costs.params import GTFS_ROUTE_MODE
from .vehicle_km import _lines_and_weights, active_trips, km_inside, scan_csv


def trip_modes(gtfs_dir: Path) -> pl.DataFrame:
    """``trip_id, mode`` of every trip: the mode of its route type (``costs.params.GTFS_ROUTE_MODE``); trips of other types (ferry, cable car) are left out."""
    trips = scan_csv(gtfs_dir / "trips.txt").select("trip_id", "route_id").collect()
    routes = scan_csv(gtfs_dir / "routes.txt").select("route_id", pl.col("route_type").cast(pl.Int64, strict=False)).collect()
    t = trips.join(routes, on="route_id", how="left")
    return t.with_columns(pl.col("route_type").replace_strict(GTFS_ROUTE_MODE, default=None, return_dtype=pl.Utf8).alias("mode")).drop_nulls("mode").select("trip_id", "mode")


def _trip_hours(gtfs_dir: Path, trips: pl.DataFrame) -> float:
    """Revenue vehicle hours of the trips (first to last stop time, times the runs of the trip)."""
    from .vehicle_km import _secs

    st = scan_csv(gtfs_dir / "stop_times.txt").select("trip_id", "arrival_time", "departure_time").filter(pl.col("trip_id").is_in(trips["trip_id"].to_list())).collect()
    if not len(st):
        return 0.0
    d = (st.with_columns(_secs("arrival_time").alias("a"), _secs("departure_time").alias("d")).group_by("trip_id").agg(((pl.col("a").max()) - pl.col("d").min()).alias("secs")))
    j = trips.join(d, on="trip_id", how="inner")
    return float((j["secs"].fill_null(0) * j["runs"]).sum()) / 3600.0


def service_by_mode(gtfs_dir: Path, day: date, areas_metric: gpd.GeoSeries, to_metric: pyproj.Transformer) -> Dict[str, Dict[str, np.ndarray]]:
    """``{mode: {"vehicle_km", "vehicle_hours", "route_km", "stops"}}`` per area (arrays in the order of ``areas_metric``) on ``day``, per day.

    Vehicle hours inside an area are the vehicle km over the commercial speed of the mode in the whole feed; route km is the length of the mode's lines inside the
    area with the lines of different trips counted once; stops are the distinct stops of the mode inside the area.

    Args:
        gtfs_dir: Unzipped GTFS folder.
        day: Service date.
        areas_metric: Areas in a metric CRS.
        to_metric: Transformer from EPSG:4326 to that CRS.
    """
    n = len(areas_metric)
    trips = active_trips(gtfs_dir, day)
    modes = trip_modes(gtfs_dir)
    out: Dict[str, Dict[str, np.ndarray]] = {}
    if not len(trips):
        return out
    stops = scan_csv(gtfs_dir / "stops.txt").select("stop_id", "stop_lat", "stop_lon").collect().with_columns(
        pl.col("stop_lat").cast(pl.Float64, strict=False), pl.col("stop_lon").cast(pl.Float64, strict=False)).drop_nulls()
    sx, sy = to_metric.transform(stops["stop_lon"].to_numpy(), stops["stop_lat"].to_numpy())
    points = shapely.points(sx, sy)
    stop_ids = np.array(stops["stop_id"].to_list())
    areas = np.asarray(areas_metric.values)
    for mode in sorted(set(modes["mode"].to_list())):
        sub = trips.join(modes.filter(pl.col("mode") == mode), on="trip_id", how="inner").select("trip_id", "runs", "shape_id")
        if not len(sub):
            continue
        km, _ = km_inside(gtfs_dir, sub, areas_metric, to_metric)
        coords, _w = _lines_and_weights(gtfs_dir, sub)
        everywhere = gpd.GeoSeries([shapely.box(-2e7, -2e7, 2e7, 2e7)])
        total_km = float(km_inside(gtfs_dir, sub, everywhere, to_metric)[0][0])
        hours = _trip_hours(gtfs_dir, sub)
        speed = total_km / hours if hours > 0 and total_km > 0 else float("nan")
        route_km = np.zeros(n)
        if coords:
            counts = np.array([len(c) for c in coords])
            flat = np.vstack(coords)
            x, y = to_metric.transform(flat[:, 0], flat[:, 1])
            idx = np.repeat(np.arange(len(coords)), counts)
            ok = np.isfinite(x) & np.isfinite(y)
            keep = np.bincount(idx[ok], minlength=len(coords)) >= 2
            sel = ok & keep[idx]
            lines = shapely.linestrings(np.column_stack([x[sel], y[sel]]), indices=idx[sel])
            union = shapely.union_all(lines)                                   # the same street used by many trips counts once
            for a in range(n):
                route_km[a] = shapely.length(shapely.intersection(union, areas[a])) / 1000.0
        st = scan_csv(gtfs_dir / "stop_times.txt").select("trip_id", "stop_id").filter(pl.col("trip_id").is_in(sub["trip_id"].to_list())).select("stop_id").unique().collect()["stop_id"].to_list()
        served = np.isin(stop_ids, np.array(st))
        count = np.array([int(shapely.contains(areas[a], points[served]).sum()) for a in range(n)], dtype=float)
        out[mode] = {"vehicle_km": km, "vehicle_hours": km / speed if speed == speed else np.zeros(n), "route_km": route_km, "stops": count}
    return out
