"""GTFS -> station profiles (up to P (mode, headway, speed) combinations per parent station).

Same method as `transitlos.transit.direction_subset` (feeds grouped by common service day, stops grouped within 150 m, the same departure table, the same candidate
search: three mode tiers x minimum trip speed in 5 km/h steps, headway = the better of the two directions, speed = sum(distance)/sum(time)). The
difference: instead of keeping only the best candidate per station, every candidate is kept, then floors + dominance + the cap (`core.select_profiles`)
choose at most P of them.

Modes: 0 bus, 1 tram, 2 rail (the tier, as `direction_subset` scores it).

    cand = state_candidates(gtfs_dirs, aoi)                # slow part (loads the feeds); cache it
    stations, prof, cutoffs = select(cand, Config(P=10))   # fast; redo with other caps/floors without reloading
"""
from __future__ import annotations


import os
import math

from datetime import date, time as dtime, timedelta
from pathlib import Path
from typing import List, Optional, Sequence

import numpy as np
import pandas as pd
import polars as pl

import logging

from transitlos.access import core
from transitlos.scoring.params import DEFAULT, ScoreParams

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import geopandas as gpd
    from shapely.geometry.base import BaseGeometry
    from typing import Callable
    from pyGTFSHandler.feed import Feed

logger = logging.getLogger(__name__)

# preferred service day (``PTLOS_ANALYSIS_DATE``): feeds are measured on the day most of them share, the nearest to it (``pyGTFSHandler.feed_groups``)
ANALYSIS_DATE = date.fromisoformat(os.environ.get("PTLOS_ANALYSIS_DATE", "2026-10-07"))
SEASON_DAYS = 50   # days before and after it that count as its season
START, END = dtime(6, 0), dtime(22, 0)
STOP_GROUP_M = 150.0
os.environ["GTFS_STOP_GROUPING"] = "complete"   # strict 150 m stations (no two stops of a station farther apart), as the US/Spain/city studies; read by pyGTFSHandler at Feed construction
SPEED_STEP = 5.0
_TIERS = ((0, "bus", 0), (1, "tram", 1), (2, "rail", 2))   # mode id, name, minimum mode rank kept


REQUIRED = ("routes.txt", "trips.txt", "stop_times.txt", "stops.txt")


def usable_feeds(gtfs_dirs: Sequence[Path]) -> List[Path]:
    """Feed folders that really hold a static GTFS (some downloads are not: empty folders, partial zips).

    Args:
        gtfs_dirs: Candidate feed folders.

    Returns:
        The usable folders.
    """
    return [Path(d) for d in gtfs_dirs if all((Path(d) / f).is_file() for f in REQUIRED)]


def drop_duplicate_feeds(gtfs_dirs: Sequence[Path]) -> List[Path]:
    """The same service published twice (agency feed + Mobility Database copy, ...) would count every trip twice and change the stop clustering;
    keep the larger copy, as the original study does.

    Args:
        gtfs_dirs: Feed folders.

    Returns:
        The folders without the duplicates.
    """
    from pyGTFSHandler.utils.feed_dedupe import drop_duplicate_feeds as _drop
    import os
    tol = float(os.environ.get("PTLOS_DEDUPE_TOL_M", "0"))   # a study whose feeds export one line twice with stops a few metres apart sets it (Spain: 30)
    return _drop(list(gtfs_dirs), service_date=ANALYSIS_DATE, stop_tolerance_m=tol)   # of two copies, the one running on the analysis date


def feed_route_modes(feed: Feed) -> pl.DataFrame:
    """``route_id -> scoring_mode`` from each route's GTFS ``route_type`` (BRT marker 702 -> tram), by the Feed's final ids.

    With several feeds the Feed renames a repeated id to ``<id>_file_<n>``; modes joined from the raw routes.txt files
    would be lost or taken from another feed.

    Args:
        feed: A loaded pyGTFSHandler Feed.

    Returns:
        ``route_id, scoring_mode`` table.
    """
    from transitlos.scoring.mrc import mode_category
    if feed.routes is None:
        return pl.DataFrame(schema={"route_id": pl.Utf8, "scoring_mode": pl.Utf8})
    r = feed.routes.lf.select(["route_id", "route_type"]).collect()
    rts = [3 if rt is None else int(rt) for rt in r["route_type"].to_list()]   # empty route_type: bus (the GTFS default for local routes)
    modes = ["tram" if rt == 702 else mode_category(rt) for rt in rts]
    return pl.DataFrame({"route_id": r["route_id"].cast(pl.Utf8), "scoring_mode": modes}).unique("route_id", keep="first")


def feed_candidates(feed: Feed, analysis_date: date, route_modes: pl.DataFrame, start: dtime = START, end: dtime = END, step: float = SPEED_STEP, speed_method: Optional[str] = None, window_min: Optional[float] = None,
                    window_direction: Optional[str] = None, departures: Optional[pl.DataFrame] = None) -> pd.DataFrame:
    """Every (tier, minimum speed) candidate of every parent station: columns parent_station, mode, cutoff, headway_min, speed_kmh.

    ``speed_method`` / ``window_min`` / ``window_direction``: how the speed at the station is measured
    (`transitlos.transit.direction_subset.departures_with_direction`); ``None`` = its defaults (straight line, 15 min, both sides).

    Args:
        feed: A loaded pyGTFSHandler Feed.
        analysis_date: Service date.
        route_modes: ``route_id -> scoring_mode`` table.
        start: Start of the scoring window.
        end: End of the scoring window.
        step: Minimum-speed step (km/h).
        speed_method: ``"straight"`` or ``"shape"``; ``None`` = the default (straight).
        window_min: Minutes on each side of the station; ``None`` = 15.
        window_direction: ``"both"``, ``"forward"`` or ``"backward"``; ``None`` = both.
        departures: The departure table (:func:`feed_departures`) when already computed.

    Returns:
        One row per candidate.
    """
    from transitlos.transit.direction_subset import direction_headway_minutes, _to_seconds
    df = feed_departures(feed, analysis_date, route_modes, start, end, speed_method, window_min, window_direction) if departures is None else departures
    if df.is_empty():
        return pd.DataFrame(columns=["parent_station", "mode", "cutoff", "headway_min", "speed_kmh"])
    s_sec, e_sec = _to_seconds(start), _to_seconds(end)
    st = df["parent_station"].to_numpy()
    bounds = np.flatnonzero(np.r_[True, st[1:] != st[:-1], True])
    t_all, sec_all, rank_all = df["departure_time"].to_numpy(), df["sector"].to_numpy(), df["rank"].to_numpy()
    spd_all, dist_all, tm_all = df["speed_kmh"].to_numpy(), df["dist_m"].to_numpy(), df["time_s"].to_numpy()
    rows = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        t, sec, rank, spd, dist, tm = t_all[a:b], sec_all[a:b], rank_all[a:b], spd_all[a:b], dist_all[a:b], tm_all[a:b]
        for mode, _, min_rank in _TIERS:
            in_tier = rank >= min_rank
            if not in_tier.any():
                continue
            known = spd[in_tier]
            known = known[np.isfinite(known)]
            top = math.floor(known.max() / step) * step if known.size else 0.0
            seen = set()
            for i in range(int(round(top / step)) + 1):
                cutoff = i * step
                keep = in_tier & (~np.isfinite(spd) | (spd >= cutoff))
                n_keep = int(keep.sum())
                if n_keep == 0 or n_keep in seen:
                    continue
                seen.add(n_keep)
                hw = min(direction_headway_minutes(t[keep & (sec == s)], s_sec, e_sec) for s in (0, 1))
                ok = keep & np.isfinite(dist) & np.isfinite(tm) & (tm > 0)
                if not math.isfinite(hw) or not ok.any():
                    continue
                rows.append((st[a], mode, cutoff, hw, float(dist[ok].sum() / 1000.0 / (tm[ok].sum() / 3600.0))))
    return pd.DataFrame(rows, columns=["parent_station", "mode", "cutoff", "headway_min", "speed_kmh"])


def feed_departures(feed: Feed, analysis_date: date, route_modes: pl.DataFrame, start: dtime = START, end: dtime = END, speed_method: Optional[str] = None, window_min: Optional[float] = None, window_direction: Optional[str] = None) -> pl.DataFrame:
    """One row per departure at a parent station (`transitlos.transit.direction_subset.departures_with_direction`, the defaults of the study).

    Args:
        feed: A loaded pyGTFSHandler Feed.
        analysis_date: Service date.
        route_modes: ``route_id -> scoring_mode`` table.
        start: Start of the scoring window.
        end: End of the scoring window.
        speed_method: ``"straight"`` or ``"shape"``; ``None`` = the default (straight).
        window_min: Minutes on each side of the station; ``None`` = 15.
        window_direction: ``"both"``, ``"forward"`` or ``"backward"``; ``None`` = both.

    Returns:
        ``parent_station, departure_time, route_id, sector, rank, dist_m, time_s, speed_kmh`` sorted by station and time.
    """
    from transitlos.transit import direction_subset as ds
    return ds.departures_with_direction(feed, analysis_date, start, end, route_modes, speed_method or ds.SPEED_METHOD,
                                        ds.SPEED_WINDOW_MIN if window_min is None else window_min, window_direction or ds.SPEED_WINDOW_DIRECTION)


def feed_routes(feed: Feed, departures: pl.DataFrame, max_shapes: int = 4) -> tuple:
    """The routes of the departures (for the map editor): one row per route (route_id, short / long name, colour, mode 0 bus 1 tram 2 rail)
    and its main shapes (up to `max_shapes` shapes run by at least 10 % of its trips, as LINESTRINGs, EPSG:4326).

    Args:
        feed: The loaded pyGTFSHandler Feed the departures come from.
        departures: :func:`feed_departures` of that feed.
        max_shapes: Shapes kept per route.

    Returns:
        ``(routes DataFrame, shapes GeoDataFrame with route_id, n_trips, geometry)``.
    """
    import geopandas as gpd

    used = departures.group_by("route_id").agg(pl.col("rank").max()).to_pandas()
    r = feed.routes.lf.collect().to_pandas()
    r["route_id"] = r["route_id"].astype(str)
    for c in ("route_short_name", "route_long_name", "route_color", "route_text_color"):
        if c not in r.columns:
            r[c] = ""
    r = used.merge(r[["route_id", "route_short_name", "route_long_name", "route_color", "route_text_color"]], on="route_id", how="left")
    r = r.rename(columns={"rank": "mode"}).fillna("")
    shapes = gpd.GeoDataFrame({"route_id": [], "n_trips": []}, geometry=[], crs=4326)
    try:
        lf = feed.lf.select(["route_id", "shape_id", "trip_id"]).unique().collect()
        cnt = (lf.with_columns(pl.col("route_id").cast(pl.Utf8)).filter(pl.col("route_id").is_in(used["route_id"].tolist()))
               .group_by(["route_id", "shape_id"]).agg(pl.len().alias("n_trips")).to_pandas())
        g = feed.shapes.gdf
        g = (g.to_crs(4326) if g.crs is not None else g.set_crs(4326))[["shape_id", "geometry"]]
        cnt = gpd.GeoDataFrame(cnt.merge(g, on="shape_id", how="inner"), geometry="geometry", crs=4326)
        cnt = cnt[cnt.geometry.geom_type == "LineString"]
        tot = cnt.groupby("route_id")["n_trips"].transform("sum")
        cnt = cnt[cnt["n_trips"] >= 0.1 * tot].sort_values(["route_id", "n_trips"], ascending=[True, False]).groupby("route_id").head(max_shapes)
        shapes = gpd.GeoDataFrame(cnt[["route_id", "n_trips"]].reset_index(drop=True), geometry=cnt.geometry.to_list(), crs=4326)
    except Exception as exc:   # no usable shape table: the editor draws the route through its stations instead
        logger.warning("route shapes unavailable: %s", exc)
    return r, shapes


def service_groups(gtfs_dirs: Sequence[Path], season: Optional[tuple] = None, workers: int = 4) -> pd.DataFrame:
    """The feeds that can be measured together and the service day of each group (``pyGTFSHandler.feed_groups``), without copies of a feed.

    Args:
        gtfs_dirs: Feed folders.
        season: First and last day looked at (ISO dates); default :data:`SEASON_DAYS` around :data:`ANALYSIS_DATE`.
        workers: Feeds read at once.

    Returns:
        ``feed``, ``group``, ``day``, ``service``, ``path``, ``own_day``, ``error``; no group for a feed without service.
    """
    from pyGTFSHandler.feed_groups import feed_groups

    first, last = season or [(ANALYSIS_DATE + timedelta(days=k)).isoformat() for k in (-SEASON_DAYS, SEASON_DAYS)]
    return feed_groups(drop_duplicate_feeds(usable_feeds(list(gtfs_dirs))), ANALYSIS_DATE.isoformat(), first, last, workers=workers)


def weighted_stations(feed: Feed, parents: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Real stops of the stations in `parents` (column parent_station) with the station location as the centroid of its stop_ids weighted by their
    service (stop_times rows of the loaded window, proportional to 1/headway) -- so a station sits where its service is, not at the plain mean.
    Returns (stops: stop_id, stop_name, stop_lat, stop_lon, parent_station, weight; stations: parent_station, lat, lon).

    Args:
        feed: A loaded pyGTFSHandler Feed.
        parents: Table with a ``parent_station`` column.
    """
    st = feed.stops.lf.select([c for c in ("stop_id", "stop_name", "stop_lat", "stop_lon", "parent_station") if c in feed.stops.lf.collect_schema().names()]).collect().to_pandas()
    st["stop_id"] = st["stop_id"].astype(str)
    if "parent_station" not in st.columns:
        st["parent_station"] = st["stop_id"]
    w = feed.stop_times.lf.select(pl.col("stop_id").cast(pl.Utf8)).group_by("stop_id").agg(pl.len().alias("weight")).collect(engine="streaming").to_pandas()
    st = st.merge(w, on="stop_id", how="inner")   # only stops with service
    st = st[st.parent_station.isin(parents.parent_station)].copy()
    st["wlat"] = st.stop_lat * st.weight
    st["wlon"] = st.stop_lon * st.weight
    g = st.groupby("parent_station")
    stations = pd.DataFrame({"lat": g.wlat.sum() / g.weight.sum(), "lon": g.wlon.sum() / g.weight.sum()}).reset_index()
    return st.drop(columns=["wlat", "wlon"]), stations


def route_keys(feed: Feed) -> dict:
    """``{route_id: "<feed folder>:<route_id of the feed's own file>"}``: the same line has the same key whatever feeds it is loaded with."""
    from pyGTFSHandler.utils.trip_dedupe import base_service_id

    folders = [Path(d).name for d in feed.gtfs_dir]
    rows = feed.routes.lf.select(pl.col("route_id").cast(pl.Utf8), pl.col("file_id").cast(pl.Int64)).unique().collect()
    return {r: f"{folders[f]}:{base_service_id(r)}" for r, f in rows.iter_rows()}


def route_data(feed: Feed, departures: pl.DataFrame, stations: pd.DataFrame, prefix: str) -> tuple:
    """``(departures, routes, shapes)`` of a feed (group) for the map editor (``web.export.export_routes``): the departures with their station's ``station_lat`` / ``station_lon``, the routes and
    their shapes (:func:`feed_routes`), with the ids of :func:`route_keys`.

    Args:
        feed: The loaded pyGTFSHandler Feed.
        departures: :func:`feed_departures` of it.
        stations: ``parent_station``, ``lat``, ``lon`` (:func:`weighted_stations`).
        prefix: Text before every parent station id.
    """
    routes, shapes = feed_routes(feed, departures)
    d = departures.to_pandas().merge(stations.rename(columns={"lat": "station_lat", "lon": "station_lon"}), on="parent_station", how="inner").drop(columns=["speed_kmh"])
    d["parent_station"] = prefix + d["parent_station"].astype(str)   # the candidates are built per parent station of a group
    keys = route_keys(feed)
    for t in (d, routes, shapes):
        t["route_id"] = t["route_id"].astype(str).map(keys)
    return d, routes, shapes


def group_candidates(gtfs_dirs: Sequence[Path], day: date, area: gpd.GeoDataFrame, prefix: str = "", log: Callable = print, own: Optional[BaseGeometry] = None, stops_sink: list | None = None,
                     routes_sink: list | None = None, speed_method: Optional[str] = None, window_min: Optional[float] = None, window_direction: Optional[str] = None,
                     may_compete: Optional[Callable] = None, trips_sink: list | None = None) -> pd.DataFrame:
    """Candidates of the stations of feeds loaded together on one day; the service several feeds publish is counted once (``Feed(resolve_feed_conflicts=...)``).

    Args:
        gtfs_dirs: Feed folders of one group (:func:`service_groups`).
        day: Its service day.
        area: The area the feeds are cut to.
        prefix: Text before the parent station ids of ``routes_sink``.
        log: Progress function.
        own: Keep only the stations inside (``area`` may have a margin around it).
        stops_sink: Receives the real stops with the station they belong to.
        routes_sink: Receives :func:`route_data`.
        speed_method: See :func:`feed_candidates`.
        window_min: See :func:`feed_candidates`.
        window_direction: See :func:`feed_candidates`.
        may_compete: Feed routes that may have competitors, by the law of the country (``pyGTFSHandler.feed.Feed``); None: every route.
        trips_sink: Receives the trips of the day, kept or repeated (``Feed.day_trips``; :mod:`transitlos.transit.repeated_trips`).

    Returns:
        ``lat, lon, mode, cutoff, headway_min, speed_kmh``; empty without departures.
    """
    import shapely
    from pyGTFSHandler.feed import Feed

    none = pd.DataFrame(columns=["lat", "lon", "mode", "cutoff", "headway_min", "speed_kmh"])
    feed = Feed(gtfs_dirs=[str(d) for d in gtfs_dirs], aoi=area, start_date=day - timedelta(days=1), end_date=day + timedelta(days=1), stop_group_distance=STOP_GROUP_M,
                may_compete=may_compete)
    feed.dedupe_trips_for_day(day)
    if trips_sink is not None and feed.day_trips is not None:
        trips_sink.append(feed.day_trips)
    modes = feed_route_modes(feed)
    deps = feed_departures(feed, day, modes, speed_method=speed_method, window_min=window_min, window_direction=window_direction)
    if deps.is_empty():
        return none
    if feed.feed_conflicts is not None and feed.feed_conflicts.height:
        lost = feed.feed_conflicts.filter(pl.col("n_removed") > 0)
        log(f"{lost['stop_pattern_id'].n_unique()} stop patterns published twice: {lost['n_removed'].sum():.0f} trips removed")
    stops, xy = weighted_stations(feed, deps.select("parent_station").unique().to_pandas())
    if own is not None:
        xy = xy[shapely.contains_xy(own, xy["lon"].to_numpy(), xy["lat"].to_numpy())]
        deps = deps.filter(pl.col("parent_station").is_in(xy["parent_station"].tolist()))
    c = feed_candidates(feed, day, modes, departures=deps)
    if c.empty:
        return none
    if routes_sink is not None:
        routes_sink.append(route_data(feed, deps, xy, prefix))
    if stops_sink is not None:   # every real stop_id at its own location, with the station (rounded lat/lon = the station key of `select`) it belongs to
        stops_sink.append(stops.merge(xy.rename(columns={"lat": "station_lat", "lon": "station_lon"}), on="parent_station", how="inner").drop(columns="parent_station"))
    return c.merge(xy, on="parent_station", how="inner").drop(columns="parent_station")


def state_candidates(gtfs_dirs: Sequence[Path], state_aoi: gpd.GeoDataFrame, log: Callable = print, stops_sink: list | None = None, speed_method: Optional[str] = None, window_min: Optional[float] = None,
                     window_direction: Optional[str] = None, routes_sink: list | None = None, trips_sink: list | None = None) -> pd.DataFrame:
    """Candidates of all stations inside an area: the feeds of each group of :func:`service_groups` together (:func:`group_candidates`).

    Args:
        gtfs_dirs: Feed folders of the area.
        state_aoi: The area.
        log: Progress function.
        stops_sink: Receives the real stops of each feed group.
        speed_method: See :func:`feed_candidates`.
        window_min: See :func:`feed_candidates`.
        window_direction: See :func:`feed_candidates`.
        routes_sink: Receives :func:`route_data` of each feed group.
        trips_sink: See :func:`group_candidates`.

    Returns:
        The candidates.
    """
    groups = service_groups(gtfs_dirs)
    for r in groups[groups["group"].isna()].itertuples():
        log(f"feed {r.feed} not used: {r.error}")
    frames = []
    for k, g in groups.dropna(subset=["group"]).groupby("group"):
        day = g["day"].iloc[0].date()
        log(f"group {int(k)}: {len(g)} feeds on {day}")
        options = dict(area=state_aoi, log=log, stops_sink=stops_sink, routes_sink=routes_sink, trips_sink=trips_sink, speed_method=speed_method, window_min=window_min, window_direction=window_direction)
        try:
            frames.append(group_candidates(g["path"].tolist(), day, prefix=f"g{int(k)}:", **options))
        except Exception as exc:   # noqa: BLE001 - one bad feed must not discard the others
            log(f"group {int(k)} failed ({exc!r}); feeds one by one")
            for i, path in enumerate(g["path"]):
                try:
                    frames.append(group_candidates([path], day, prefix=f"g{int(k)}_{i}:", **options))
                except Exception as exc2:   # noqa: BLE001
                    log(f"feed {path} skipped: {exc2!r}")
    frames = [f for f in frames if len(f)]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["lat", "lon", "mode", "cutoff", "headway_min", "speed_kmh"])


def select(cand: pd.DataFrame, cfg: core.Config = core.Config(), params: ScoreParams = DEFAULT) -> tuple[pd.DataFrame, core.Profiles, np.ndarray]:
    """Group candidates by station location (same place in different feed groups = one station), apply floors/dominance/cap.
    Returns (stations DataFrame [lat, lon, n_candidates, n_profiles, dropped, feed_group if the candidates have it], core.Profiles, selected candidate rows).

    Args:
        cand: Candidates from :func:`state_candidates` (with a ``feed_group`` column: stations of different groups are never joined).
        cfg: Caps and floors.
        params: Scoring parameters.
    """
    cand = cand.copy()
    cand["key"] = list(zip(cand.lat.round(6), cand.lon.round(6), *([cand["feed_group"]] if "feed_group" in cand else [])))   # groups measured on other days keep their stations apart
    cand["sid"] = pd.factorize(cand["key"])[0]
    cand = cand.sort_values("sid", kind="stable").reset_index(drop=True)
    S = int(cand.sid.max()) + 1 if len(cand) else 0
    counts = np.bincount(cand.sid.to_numpy(), minlength=S)
    off = np.r_[0, np.cumsum(counts)].astype(np.int32)
    idx, n, dr = core.select_profiles(off, cand["mode"].to_numpy(), cand.headway_min.to_numpy(), cand.speed_kmh.to_numpy(), cfg, params)
    P = cfg.P
    mode = np.full((S, P), -1, dtype=np.int8); h = np.zeros((S, P), dtype=np.float32); v = np.zeros((S, P), dtype=np.float32)
    cut = np.zeros((S, P), dtype=np.float32)
    ok = idx >= 0
    rows = np.where(ok, idx, 0)
    mode[ok] = cand["mode"].to_numpy()[rows][ok]
    h[ok] = cand.headway_min.to_numpy()[rows][ok]
    v[ok] = cand.speed_kmh.to_numpy()[rows][ok]
    cut[ok] = cand.cutoff.to_numpy()[rows][ok]
    first = cand.drop_duplicates("sid").sort_values("sid")
    stations = pd.DataFrame({"lat": first.lat.to_numpy(), "lon": first.lon.to_numpy(), "n_candidates": counts, "n_profiles": n, "dropped": dr})
    if "feed_group" in cand:
        stations["feed_group"] = first["feed_group"].to_numpy()
    keep = n > 0   # a station with no profile left (all below the floors) is not stored at all
    prof = core.Profiles(mode[keep], h[keep], v[keep])
    stations = stations[keep].reset_index(drop=True)
    stations["cutoff_json"] = [",".join(f"{c:g}" for c in row[m >= 0]) for row, m in zip(cut[keep], mode[keep])]
    return stations, prof, cut[keep]


def save_routes(parts: list, files: list, log: Callable = print) -> None:
    """The map editor's route data of every feed group (``state_candidates(routes_sink=...)`` items) as three parquet files: departures, routes, route shapes.

    Args:
        parts: ``(departures, routes, shapes)`` per feed group.
        files: The three target paths, in that order.
        log: Progress sink.
    """
    import geopandas as gpd

    dep = pd.concat([p[0] for p in parts], ignore_index=True) if parts else pd.DataFrame(
        columns=["departure_time", "route_id", "sector", "rank", "dist_m", "time_s", "station_lat", "station_lon"])
    rt = pd.concat([p[1] for p in parts], ignore_index=True) if parts else pd.DataFrame(columns=["route_id", "mode"])
    sh = [p[2] for p in parts if len(p[2])]
    shp = gpd.GeoDataFrame(pd.concat(sh, ignore_index=True), geometry="geometry", crs=4326) if sh else gpd.GeoDataFrame(
        {"route_id": [], "n_trips": []}, geometry=[], crs=4326)
    dep.to_parquet(files[0]); rt.to_parquet(files[1]); shp.to_parquet(files[2])
    log(f"route data: {len(rt)} routes, {len(dep)} departures, {len(shp)} shapes")
