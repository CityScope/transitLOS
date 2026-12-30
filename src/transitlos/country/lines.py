"""The lines of a country for the map: their course (``data/route_lines``) and their timetable at every stop (``data/line_times``), one file per feed, so a feed that changes is the only one read again."""
from __future__ import annotations

import itertools
import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry
    from typing import Iterable
    from typing import Optional
    from typing import Union


def feeds(spec: CountrySpec) -> list:
    """The feed folders of the country."""
    return sorted(p for p in spec.feeds.iterdir() if p.is_dir())


def _join(parts: list) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), geometry="geometry", crs=4326) if parts else gpd.GeoDataFrame({"has_real_shape": []}, geometry=[], crs=4326)


def without_repeated(spec: CountrySpec, feed: Path, lines: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """``lines`` of a feed without the routes whose trips are all repeated on its service day (``transit.repeated_trips``)."""
    from transitlos.transit.repeated_trips import load, repeated_routes
    from transitlos.transit.vehicle_km import active_trips, scan_csv

    trip_ids, day = load(spec.scoring).get(feed.name), spec.feed_days().get(feed.name)
    if not trip_ids or day is None or not len(lines):
        return lines
    gone = repeated_routes(active_trips(feed, date.fromisoformat(day)), scan_csv(feed / "trips.txt").select("trip_id", "route_id").collect(), trip_ids)
    return lines[~lines["route_id"].astype(str).isin(gone)]


def _current(f: Path, feed: Path) -> bool:
    """Whether the file made from a feed is there and no older than the feed."""
    return f.is_file() and f.stat().st_mtime >= (feed / "stop_times.txt").stat().st_mtime


def feed_lines(spec: CountrySpec, feed: Path) -> gpd.GeoDataFrame:
    """The feed's routes with a real shape (``transitlos.map.routes.build_route_lines``), made again only when the feed is newer."""
    f = (spec.data / "route_lines") / f"{feed.name}.parquet"
    if _current(f, feed):
        return gpd.read_parquet(f)
    from transitlos.map.routes import build_route_lines

    g = build_route_lines(feed)
    if len(g):
        g["geometry"] = shapely.simplify(g.geometry.to_numpy(), 0.00005)
        g = g[~g.geometry.is_empty]
    (spec.data / "route_lines").mkdir(parents=True, exist_ok=True)
    g.to_parquet(f)
    return g


def feed_straight(spec: CountrySpec, feed: Path) -> gpd.GeoDataFrame:
    """The feed's routes without a shape, their stops joined by straight lines: not drawn on the map, only when the card of the line is open."""
    f = (spec.data / "route_lines") / "straight" / f"{feed.name}.parquet"
    if _current(f, feed):
        return gpd.read_parquet(f)
    from transitlos.map.routes import build_route_lines

    try:
        g = build_route_lines(feed, exclude_no_shape_routes=False)
    except Exception as exc:  # noqa: BLE001 -- one broken feed must not stop the others
        print(f"feed {feed.name}: skipped ({exc!r})", flush=True)
        return gpd.GeoDataFrame({"has_real_shape": []}, geometry=[], crs=4326)
    g = g[~g["has_real_shape"].astype(bool)] if len(g) else g
    f.parent.mkdir(parents=True, exist_ok=True)
    g.to_parquet(f)
    return g


def straight_lines(spec: CountrySpec, workers: int = 6) -> gpd.GeoDataFrame:
    """:func:`feed_straight` of every feed."""
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as ex:
        parts = [h for f, g in zip(feeds(spec), ex.map(feed_straight, itertools.repeat(spec), feeds(spec))) if len(h := without_repeated(spec, f, g))]
    return _join(parts)


def all_lines(spec: CountrySpec) -> gpd.GeoDataFrame:
    """The routes with a real shape of every feed."""
    parts = []
    for feed in feeds(spec):
        try:
            g = without_repeated(spec, feed, feed_lines(spec, feed))
        except Exception as exc:  # noqa: BLE001 -- one broken feed must not stop the others
            print(f"feed {feed.name}: skipped ({exc!r})", flush=True)
            continue
        if len(g):
            parts.append(g)
        print(feed.name, len(g), flush=True)
    return _join(parts)


def cut(lines: gpd.GeoDataFrame, polygon: BaseGeometry) -> gpd.GeoDataFrame:
    """The routes inside a polygon, cut at its border."""
    hit = lines[lines.intersects(polygon)]
    if hit.empty:
        return hit
    out = hit.copy()
    out["geometry"] = shapely.intersection(hit.geometry.to_numpy(), polygon)
    out = out[~out.geometry.is_empty & out.geometry.geom_type.isin(["LineString", "MultiLineString", "GeometryCollection"])]
    return out.reset_index(drop=True)


def _times(spec: CountrySpec, feed: str, day: str, without: frozenset) -> str:
    """Computes a feed's file when it is missing, of another day or with other repeated trips; what went wrong, or ''."""
    from transitlos.transit.repeated_trips import mark
    from transitlos.web.line_times import feed_line_times

    f = spec.data / "line_times" / f"{feed}.json"
    key = {"day": day, "without": mark(without)}
    if f.is_file() and {"without": "", **json.loads(f.read_text(encoding="utf-8"))}.items() >= key.items():
        return ""
    try:
        aoi = spec.polygons()[["geometry"]].dissolve()
        part = feed_line_times(spec.feeds / feed, date.fromisoformat(day), aoi, without) or {"stations": [], "lines": []}
    except Exception as exc:  # noqa: BLE001 -- one broken feed must not stop the others
        return repr(exc)[:200]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({**key, **part}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return ""


def times(spec: CountrySpec, map_dir: Optional[Union[str, Path]] = None, only: Optional[Iterable[str]] = None, workers: int = 4) -> None:
    """The timetable of every line at its stops, for the cards of the map (``transitlos.web.line_times``): each feed on the service day the scoring measured it on, kept in
    ``data/line_times``.

    Args:
        spec: The country.
        map_dir: Folder of the map; None = only the files of the feeds.
        only: Feeds to compute; None = all.
        workers: Feeds at a time.
    """
    from transitlos.transit.repeated_trips import load
    from transitlos.web.line_times import write_line_times

    days, repeated = spec.feed_days(only), load(spec.scoring)
    size = lambda k: -(spec.feeds / k / "stop_times.txt").stat().st_size   # noqa: E731
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"), max_tasks_per_child=1) as pool:
        jobs = {pool.submit(_times, spec, k, days[k], repeated.get(k, frozenset())): k for k in sorted(days, key=size)}
        for i, j in enumerate(as_completed(jobs)):
            print(f"{i + 1}/{len(jobs)} {jobs[j]} {j.result()}", flush=True)
    if map_dir:
        print(write_line_times(map_dir, [json.loads(f.read_text(encoding="utf-8")) for k in sorted(days) if (f := spec.data / "line_times" / f"{k}.json").is_file()]))
