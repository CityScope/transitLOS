"""Load a GTFS feed and build a per-stop table of raw transit level-of-service inputs.

Wraps `pyGTFSHandler.feed.Feed` loading plus its `FeedAnalysisMixin` methods
(`get_headway_at_stops`, `get_speed_at_stops`, `add_stop_coords`) into a
single call that produces the raw inputs `transitlos.scoring` needs:
`headway_minutes` (from `get_headway_at_stops`, already returned in minutes)
and `avg_speed_kmh` (from `get_speed_at_stops`'s `speed` column, which is
already km/h -- see its implementation: `(distance_weight/1000) /
(time_weight/3600)`).

Honesty note on reliability: `get_headway_at_stops` returns only a harmonic
*mean* headway per stop/route, not a distribution, so there is no headway
coefficient-of-variation (`headway_cv`) available from pyGTFSHandler today.
This module does **not** fabricate one -- the returned frame's `headway_cv`
column is all-null, and `stop_scores.compute_stop_scores` documents how it
handles that honestly (it does not silently assume perfect reliability
without saying so).
"""

from __future__ import annotations

from typing import List

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional, Sequence, Union

import geopandas as gpd
import polars as pl
from pyGTFSHandler.feed import Feed

from transitlos.transit.stop_routes import add_route_lists, expand_to_platforms, label_routes

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any

#: Days from today, both ways, searched for the representative date when no `date_range` is given. Bounded so the pick
#: cannot drift past a main agency's calendar; both ways because a downloaded feed may already have expired.
_REPRESENTATIVE_DATE_HORIZON_DAYS = 60


DAY_TYPES = ("weekday", "saturday", "sunday")


def pick_analysis_date(feed: Feed, route_types: Union[list, int, str, None] = None, day_type: str = "weekday") -> date:
    """Automatically pick the analysis day for `feed` (no hard-coded dates needed): a working weekday, a Saturday or a Sunday.

    1. `feed.get_representative_date` over the part of the feed's calendar within
       `_REPRESENTATIVE_DATE_HORIZON_DAYS` of today (or the whole calendar if that
       doesn't overlap -- stale/historical feeds).
    2. Sanity check against total scheduled trips per day of that type (for weekdays: Mon-Fri, public holidays
       excluded) in that window: if the pick has under 80% of the busiest such day's trips (real case: Taipei's `tdx_bus`,
       a sparse baseline plus a short dense span the station-median score can't tell apart),
       use the middle date among those days with >= 95% of the maximum trips.

    Raises:
        ValueError: if the feed has no dates to pick from.

    Args:
        feed: A loaded pyGTFSHandler Feed.
        route_types: Optional route type filter.
        day_type: "weekday" (default), "saturday" or "sunday".

    Returns:
        The analysis date.
    """
    if day_type not in DAY_TYPES:
        raise ValueError(f"day_type must be one of {DAY_TYPES}, not {day_type!r}")
    cal_lo = getattr(feed.calendar, "min_date", None)
    cal_hi = getattr(feed.calendar, "max_date", None)
    # get_representative_date counts active services over all stacked feeds, so a minor operator's long calendar can pull the
    # day past a main agency's validity and drop all its stops: hence the horizon.
    today = date.today()
    lo = hi = None
    if cal_lo is not None and cal_hi is not None:
        c_lo = max(cal_lo, today - timedelta(days=_REPRESENTATIVE_DATE_HORIZON_DAYS))
        c_hi = min(cal_hi, today + timedelta(days=_REPRESENTATIVE_DATE_HORIZON_DAYS))
        if c_lo <= c_hi:
            lo, hi = c_lo, c_hi
    picked = feed.get_representative_date(start_date=lo, end_date=hi, date_type=day_type, route_types=route_types)
    if picked is None:
        lo = hi = None
        picked = feed.get_representative_date(start_date=None, end_date=None, date_type=day_type, route_types=route_types)
    if picked is None:
        raise ValueError("feed exposes no service-intensity dates to pick an analysis day from")
    try:
        per_service = dict(feed.trips.lf.group_by("service_id").len().collect().iter_rows())
        days = feed.calendar.get_services_in_date_range(lo, hi, date_type=None)
        if day_type != "weekday":
            days = feed.calendar.filter_by_date_type(days, day_type, None, None)
        else:
            try:  # public holidays (network lookup by the feed's mean stop location); falls back to weekdays only
                xy = feed.stops.lf.select(pl.col("stop_lon").mean(), pl.col("stop_lat").mean()).collect().row(0)
                days = feed.calendar.filter_by_date_type(days, "workday", xy[0], xy[1])
            except Exception as exc:
                import warnings
                warnings.warn(f"pick_analysis_date: holiday lookup failed ({exc}); excluding weekends only")
                days = feed.calendar.filter_by_date_type(days, "weekday", None, None)
        counts = {str(r[0]): sum(per_service.get(sid, 0) for sid in r[1]) for r in days.select("date", "service_ids").iter_rows()}
        best = max(counts.values(), default=0)
        if best > 0 and counts.get(picked.isoformat(), 0) < 0.8 * best:
            good = sorted(d for d, n in counts.items() if n >= 0.95 * best)
            picked = date.fromisoformat(good[len(good) // 2])
    except Exception as exc:  # the guard is best-effort; keep the representative-date pick
        import warnings
        warnings.warn(f"pick_analysis_date: sanity check skipped: {exc}")
    return picked


def _lowest_route_id(
    headway_df: pl.DataFrame, feed: Feed, analysis_date: date, start_time: Union[datetime, time],
    end_time: Union[datetime, time], route_types: Optional[Union[list, int, str]], at: str, how: str,
) -> pl.DataFrame:
    """Name a combined headway by the lowest ``route_id`` of its direction, which also fixes the speed joined to it.

    pyGTFSHandler returns an arbitrary one of the combined routes.
    """
    routes = feed.get_headway_at_stops(
        date=analysis_date, start_time=start_time, end_time=end_time,
        route_types=route_types, by="route_id", at=at, how="all", mix_directions=False,
    )
    routes = routes.collect() if isinstance(routes, pl.LazyFrame) else routes
    order = ["headway", "route_id"] if how == "best" else ["route_id"]
    keys = [at, "direction_id"]
    lowest = (
        routes.sort([*keys, *order])
        .unique(subset=keys, keep="first", maintain_order=True)
        .select(at, pl.col("direction_id").cast(pl.Int64), pl.col("route_id").alias("_route_id"))
    )
    return (
        headway_df.with_columns(pl.col("direction_id").cast(pl.Int64))
        .join(lowest, on=keys, how="left", nulls_equal=True)
        .with_columns(pl.coalesce("_route_id", "route_id").alias("route_id"))
        .drop("_route_id")
    )


def _route_level_table(
    feed: Feed, analysis_date: date, start_time: Union[datetime, time], end_time: Union[datetime, time],
    route_types: Optional[Union[list, int, str]], by: str, at: str, how: str,
    speed_method: str, window_min: float, window_direction: str,
) -> pl.DataFrame:
    """Headway (aggregated by ``how``) and fastest speed per ``at`` group."""
    headway_lf = feed.get_headway_at_stops(
        date=analysis_date, start_time=start_time, end_time=end_time,
        route_types=route_types, by=by, at=at, how=how,
        mix_directions=False,
    )
    headway_df = headway_lf.collect() if isinstance(headway_lf, pl.LazyFrame) else headway_lf
    if by == "route_id" and how in ("add", "best") and "direction_id" in headway_df.columns:
        headway_df = _lowest_route_id(headway_df, feed, analysis_date, start_time, end_time, route_types, at, how)
    if "shape_directions" in headway_df.columns:
        headway_df = headway_df.with_columns(pl.col("shape_directions").list.sort())
    headway_df = headway_df.rename({"headway": "headway_minutes"})
    headway_df = headway_df.with_columns(pl.lit(None, dtype=pl.Float64).alias("headway_cv"))

    # Speed has no "add" or "best": how="max" whatever `how` is (another value leaves the rows ungrouped).
    speed_df = feed.get_speed_at_stops(
        date=analysis_date, start_time=start_time, end_time=end_time,
        route_types=route_types, by=by, at=at, how="max",
        window_min=window_min, distance=speed_method, direction=window_direction,
    )
    speed_df = speed_df.rename({"speed": "avg_speed_kmh"})

    join_cols = [c for c in (at, by) if c in headway_df.columns and c in speed_df.columns]
    stops_df = headway_df.join(
        speed_df.select(join_cols + ["avg_speed_kmh"]), on=join_cols, how="left"
    )
    return stops_df


def download_and_prepare_stops(
    feed_source: Union[str, Path, Sequence[Union[str, Path]]],
    aoi: Optional[gpd.GeoDataFrame] = None,
    date_range: Optional[tuple[Union[date, datetime], Union[date, datetime]]] = None,
    start_time: Union[datetime, time] = time.min,
    end_time: Union[datetime, time] = time.max,
    route_types: Optional[Union[list, int, str]] = None,
    by: str = "route_id",
    at: str = "parent_station",
    how: str = "add",
    scoring: str = "direction_best",
    speed_method: str = "straight",
    window_min: float = 15.0,
    window_direction: str = "both",
    **kwargs: Any,
) -> gpd.GeoDataFrame:
    """Load a GTFS feed and build the stop table.

    Args:
        feed_source: GTFS folders or zips, as ``Feed(gtfs_dirs=...)`` takes them.
        aoi: Area the stops are limited to.
        date_range: ``(start, end)``; the analysis day is ``start``. None picks
            one with :func:`pick_analysis_date` (slow).
        start_time: Start of the daily window.
        end_time: End of the daily window.
        route_types: GTFS route types to keep.
        by: Route grouping of the ``"route"`` scoring.
        at: Stop identity column, ``"parent_station"`` or ``"stop_id"``.
        how: Headway aggregation of the ``"route"`` scoring; ``"add"`` combines routes.
        scoring: ``"direction_best"`` (best stop score from the merged departures
            per direction, parent stations only) or ``"route"``.
        speed_method: ``"straight"`` line distance or ``"shape"``.
        window_min: Minutes around the stop the speed is measured over.
        window_direction: ``"both"``, ``"forward"`` or ``"backward"``.
        **kwargs: Passed to ``Feed``.

    Returns:
        Points (EPSG:4326) with ``headway_minutes``, ``headway_cv`` (null),
        ``avg_speed_kmh`` and route columns; one row per real stop when ``at``
        is ``"parent_station"``.

    Raises:
        ValueError: If no date or no station can be analysed.
    """
    start_date = date_range[0] if date_range else None
    end_date = date_range[1] if date_range else None

    feed = Feed(
        gtfs_dirs=feed_source,
        aoi=aoi,
        start_date=start_date,
        end_date=end_date,
        route_types=route_types,
        **kwargs,
    )

    analysis_date = start_date
    if analysis_date is None:
        analysis_date = pick_analysis_date(feed, route_types)
        analysis_date = datetime(analysis_date.year, analysis_date.month, analysis_date.day)

    use_direction_best = scoring == "direction_best" and at == "parent_station"
    if use_direction_best:
        stops_df = _direction_best_table(feed, analysis_date, start_time, end_time, speed_method, window_min, window_direction)
    else:
        stops_df = _route_level_table(
            feed, analysis_date, start_time, end_time, route_types, by, at, how,
            speed_method, window_min, window_direction,
        )

    stops_df = label_routes(feed, stops_df, by, use_direction_best)

    own_mode_df = None
    stop_route_list = None
    if at in stops_df.columns:
        stops_df, own_mode_df, stop_route_list = add_route_lists(feed, stops_df, at)

    if at == "parent_station":
        # Each platform keeps its own marker and shares the station's values.
        stops_df = expand_to_platforms(feed, stops_df, own_mode_df, at)

    if stop_route_list is not None and "stop_id" in stops_df.columns:
        stops_df = stops_df.join(stop_route_list, on="stop_id", how="left")

    stops_df = stops_df if "stop_lat" in stops_df.columns and "stop_lon" in stops_df.columns else feed.add_stop_coords(stops_df)
    if isinstance(stops_df, pl.DataFrame):
        # The joins above keep no order: fix it, so two runs give the same table.
        stops_df = stops_df.sort(
            [c for c in (at, "stop_id", "route_id", "direction_id") if c in stops_df.columns], maintain_order=True
        )
    stops_pd = stops_df.to_pandas() if isinstance(stops_df, pl.DataFrame) else stops_df

    geometry = gpd.points_from_xy(stops_pd["stop_lon"], stops_pd["stop_lat"])
    return gpd.GeoDataFrame(stops_pd, geometry=geometry, crs="EPSG:4326")


def _direction_best_table(feed: Feed, analysis_date: Union[date, datetime], start_time: Union[time, datetime], end_time: Union[time, datetime], speed_method: str="straight", window_min: float=15.0,
                          window_direction: str="both") -> pl.DataFrame:
    """Parent-station table from `scoring.direction_subset.best_stop_scores_by_direction` in the columns the rest of this function expects."""
    from transitlos.transit.direction_subset import best_stop_scores_by_direction
    from transitlos.scoring.mrc import mode_category

    day = analysis_date.date() if isinstance(analysis_date, datetime) else analysis_date
    if hasattr(feed, "dedupe_trips_for_day"):
        feed.dedupe_trips_for_day(day)
    routes_obj = feed.routes.lf if hasattr(feed.routes, "lf") else feed.routes
    routes = (routes_obj.collect() if isinstance(routes_obj, pl.LazyFrame) else routes_obj).select("route_id", "route_type")

    def _mode(rt: Any) -> str:
        try:
            return mode_category(int(rt))
        except (TypeError, ValueError):
            return "bus"

    modes = routes.select("route_id", pl.col("route_type").map_elements(_mode, return_dtype=pl.Utf8).alias("scoring_mode"))
    best = best_stop_scores_by_direction(feed, day, modes, start_time if isinstance(start_time, time) else start_time.time(), end_time if isinstance(end_time, time) else end_time.time(),
                                        speed_method=speed_method, window_min=window_min, window_direction=window_direction)
    if best.empty:
        raise ValueError("no parent station has a valid headway/speed on the analysis date")
    canonical = {"bus": 3, "tram": 0, "rail": 2}
    df = pl.from_pandas(best).rename({"parent_station": "parent_station"})
    return df.with_columns(
        pl.lit(None, dtype=pl.Float64).alias("headway_cv"),
        pl.col("scoring_mode").replace_strict(canonical, default=3, return_dtype=pl.Int64).alias("route_type"),
        pl.col("route_ids").str.split(";").list.first().alias("route_id"),
    )


def download_and_prepare_stops_per_feed(
    gtfs_dirs: Sequence[Union[str, Path]],
    **kwargs: Any,
) -> gpd.GeoDataFrame:
    """:func:`download_and_prepare_stops` on every feed alone, concatenated.

    For feeds whose calendars share no good date. Stations are not merged across
    feeds.

    Args:
        gtfs_dirs: One GTFS folder or zip per feed.
        **kwargs: Passed to :func:`download_and_prepare_stops`. ``date_range``
            may be ``{folder name: (start, end)}``; unpinned feeds pick their
            own day with :func:`pick_analysis_date`.

    Returns:
        The stops of all feeds.

    Raises:
        ValueError: If every feed fails.
    """
    import warnings

    explicit_date_range = kwargs.pop("date_range", None)
    aoi = kwargs.get("aoi")
    route_types = kwargs.get("route_types")

    per_feed_results = []
    for gtfs_dir in gtfs_dirs:
        try:
            if isinstance(explicit_date_range, dict):
                feed_date_range = explicit_date_range.get(Path(gtfs_dir).name)
            else:
                feed_date_range = explicit_date_range
            if feed_date_range is None:
                probe_feed = Feed(gtfs_dirs=gtfs_dir, aoi=aoi, route_types=route_types)
                picked = pick_analysis_date(probe_feed, route_types)
                feed_date_range = (picked, picked)
            per_feed_results.append(
                download_and_prepare_stops(gtfs_dir, **{**kwargs, "date_range": feed_date_range})
            )
        except Exception as exc:
            warnings.warn(f"download_and_prepare_stops_per_feed: skipping feed {gtfs_dir!r}: {exc}")

    if not per_feed_results:
        raise ValueError(f"download_and_prepare_stops_per_feed: every feed in {list(gtfs_dirs)!r} failed")

    import pandas as pd

    combined = pd.concat(per_feed_results, ignore_index=True)
    return gpd.GeoDataFrame(combined, geometry="geometry", crs=per_feed_results[0].crs)


def _proximity_cluster_ids(lon: float, lat: float, distance_m: float = 150.0) -> List[int]:
    """Union-find clustering of points within `distance_m` of each other.

    Uses a flat equirectangular projection (accurate enough at ~150m scale)
    plus `scipy.spatial.cKDTree.query_pairs` to find all point pairs within
    `distance_m`, then unions them. Returns a list of small-int cluster ids
    aligned to the input arrays (every point gets a cluster, including
    singletons with no neighbor).
    """
    import numpy as np
    from scipy.spatial import cKDTree

    n = len(lon)
    if n == 0:
        return []
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    lat_r = np.radians(np.asarray(lat, dtype=float))
    lon_r = np.radians(np.asarray(lon, dtype=float))
    earth_radius_m = 6371000.0
    x = earth_radius_m * lon_r * np.cos(lat_r)
    y = earth_radius_m * lat_r
    pts = np.column_stack([x, y])
    tree = cKDTree(pts)
    for a, b in tree.query_pairs(r=distance_m):
        union(a, b)

    roots = [find(i) for i in range(n)]
    renumber = {root: idx for idx, root in enumerate(sorted(set(roots)))}
    return [renumber[r] for r in roots]


def build_parent_station_keys(
    stops_meta_df: pl.DataFrame,
    distance_m: float = 150.0,
) -> pl.DataFrame:
    """Add ``station_key``: the GTFS ``parent_station``, else a cluster of unlinked stops within ``distance_m``.

    Feeds often split a station into unlinked stops (platforms, entrances). Rows are not merged.

    Args:
        stops_meta_df: A polars DataFrame with at least `stop_id`, `stop_lat`,
            `stop_lon` columns (as on `feed.stops`), and optionally
            `parent_station`.
        distance_m: Proximity threshold in meters for the spatial fallback.
            Defaults to 150m per the clustering requirement.

    Returns:
        `stops_meta_df` with a `station_key` column added: `parent_station`
        where present, else `"cluster_<n>"` for stops grouped purely by
        proximity. Each individual `stop_id` keeps its own row/coordinates --
        this only adds the grouping key, it does not collapse rows.
    """
    df = stops_meta_df
    has_real_parent = "parent_station" in df.columns and df["parent_station"].is_not_null().any()

    if not has_real_parent:
        lon = df["stop_lon"].to_list()
        lat = df["stop_lat"].to_list()
        cluster_ids = _proximity_cluster_ids(lon, lat, distance_m=distance_m)
        return df.with_columns(
            pl.Series("station_key", [f"cluster_{c}" for c in cluster_ids])
        )

    # Real parent_station present for at least some stops: use it where set,
    # and spatially cluster only the remaining unlinked stops (falling back
    # to proximity within that subset, per-row spatial clusters get merged
    # with any parent_station group they land within distance_m of).
    unlinked_mask = df["parent_station"].is_null()
    unlinked = df.filter(unlinked_mask)
    linked = df.filter(~unlinked_mask)

    station_key = df["parent_station"].to_list()
    if len(unlinked) > 0:
        # Cluster unlinked stops against themselves AND against the centroid
        # of each real parent_station group, so an unlinked platform 20m from
        # a named station joins that station instead of forming its own.
        station_centroids = (
            linked.group_by("parent_station")
            .agg(pl.col("stop_lon").mean().alias("stop_lon"), pl.col("stop_lat").mean().alias("stop_lat"))
        )
        combined_lon = station_centroids["stop_lon"].to_list() + unlinked["stop_lon"].to_list()
        combined_lat = station_centroids["stop_lat"].to_list() + unlinked["stop_lat"].to_list()
        combined_ids = _proximity_cluster_ids(combined_lon, combined_lat, distance_m=distance_m)

        n_stations = len(station_centroids)
        station_ids = combined_ids[:n_stations]
        unlinked_ids = combined_ids[n_stations:]
        station_names = station_centroids["parent_station"].to_list()
        cluster_to_station = {cid: name for cid, name in zip(station_ids, station_names)}

        unlinked_keys = [
            cluster_to_station.get(cid, f"cluster_{cid}") for cid in unlinked_ids
        ]
        key_iter = iter(unlinked_keys)
        station_key = [
            (k if k is not None else next(key_iter)) for k in station_key
        ]

    return df.with_columns(pl.Series("station_key", station_key))
