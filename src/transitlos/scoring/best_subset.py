# -*- coding: utf-8 -*-
"""Best mode tier and minimum route speed per parent station.

A stop scores as the best subset of its routes, not necessarily all of them:

* mode tier: ``bus`` keeps every route, ``tram`` keeps tram and rail, ``rail`` only rail;
* speed cutoff: the tier's route speeds floored to 2 km/h (a small set that still covers every outcome of the
  rounded levels of service); a route stays when it is at least that fast.

A stop's headway cannot be summed from route headways, and asking pyGTFSHandler for every subset is far too slow. So
the ``how="all"`` table is read once per feed and ``how="add"`` is repeated on it: ``1 / sum(1 / h)`` within each
``direction_id``, then the better direction. Speed is ``sum(distance_weight) / sum(time_weight)`` of the kept routes,
which equals what ``get_speed_at_stops(how="mean")`` gives for them. The subset with the highest ``stop_score`` wins.
"""

from __future__ import annotations

from typing import Any

import math

from datetime import date, datetime, time
from typing import Optional, Union

import pandas as pd
import polars as pl

from pyGTFSHandler.feed import Feed
from transitlos.scoring.frequency import frequency_score
from transitlos.scoring.mrc import mrc_score
from transitlos.scoring.speed import speed_score
from transitlos.scoring.stop_score import stop_score as compute_final_stop_score

#: Ordered coarsest (most inclusive) to finest (least inclusive) -- see
#: module docstring. `higher_tiers[mode]` is which `scoring_mode` values
#: stay in scope once that tier is the minimum.
_MODE_TIERS: dict[str, set[str]] = {
    "bus": {"bus", "tram", "rail"},
    "tram": {"tram", "rail"},
    "rail": {"rail"},
}

#: Feeds `mrc_score`/`compute_stop_scores` a representative literal
#: `route_type` for a resolved scoring_mode -- see
#: `gtfs_stage._SCORING_MODE_TO_CANONICAL_ROUTE_TYPE` (kept in sync;
#: duplicated here to avoid a circular import between the two modules).
_SCORING_MODE_TO_CANONICAL_ROUTE_TYPE = {"bus": 3, "tram": 0, "rail": 2}

#: Speed-cutoff bucket (km/h), see the module docstring.
_SPEED_BUCKET_KMH = 2.0


def _combined_headway_from_subset(rows: list[dict]) -> Optional[float]:
    """Replicate `_get_headway_at_stops(how="add", mix_directions=False)` on a route subset.

    `rows` are `(route_id, direction_id, headway_minutes)` entries for ONE
    `parent_station`, already restricted to a candidate subset of
    `route_id`s (the caller's job). Groups by `direction_id`, harmonic-sums
    headways WITHIN each direction, then returns whichever direction's
    combined headway is lowest (best) -- exactly the real algorithm's
    `mix_directions=False` path, just run here in memory on however many
    of a stop's routes the caller chose to keep, instead of on all of them.
    """
    by_direction: dict[object, list[float]] = {}
    for r in rows:
        h = r["headway_minutes"]
        if h is None or h <= 0:
            continue
        by_direction.setdefault(r["direction_id"], []).append(h)

    best_headway = None
    for headways in by_direction.values():
        combined = 1.0 / sum(1.0 / h for h in headways)
        if best_headway is None or combined < best_headway:
            best_headway = combined
    return best_headway


def _weighted_speed(distances: list[float], times: list[float]) -> Optional[float]:
    """`sum(distance) / sum(time) * 3.6` (km/h), matching `get_speed_at_stops(how="mean")`."""
    pairs = [(d, t) for d, t in zip(distances, times) if d is not None and t is not None and t > 0]
    if not pairs:
        return None
    total_d = sum(d for d, _ in pairs)
    total_t = sum(t for _, t in pairs)
    return (total_d / 1000.0) / (total_t / 3600.0)


def feed_route_modes(feed: Feed, route_modes: pl.DataFrame) -> pl.DataFrame:
    """``route_id, scoring_mode`` for the Feed's final route ids.

    The Feed renames repeated ids (``<id>_file_<n>``) and trims them, so each is mapped back to its own feed's id through
    ``file_id``. A route still without a mode takes that of its ``route_type``, never just "bus".
    """
    from transitlos.scoring.mrc import mode_category

    routes = feed.routes.lf.select(["route_id", "file_id", "route_type"]).collect() if feed.routes is not None else None
    if routes is None or routes.is_empty():
        return route_modes.select(["route_id", "scoring_mode"])
    routes = routes.with_columns(pl.col("route_id").cast(pl.Utf8), pl.col("file_id").cast(pl.Int64))
    suffix = pl.format("_file_{}", pl.col("file_id"))
    routes = routes.with_columns(
        pl.when(pl.col("route_id").str.ends_with(suffix)).then(pl.col("route_id").str.head(pl.col("route_id").str.len_chars() - suffix.str.len_chars()))
        .otherwise(pl.col("route_id")).alias("_orig_id")
    ).with_columns(pl.col("_orig_id").str.strip_chars())
    rm = route_modes.with_columns(pl.col("route_id").cast(pl.Utf8).str.strip_chars().alias("_orig_id"))
    if "file_id" in rm.columns:
        keys = ["_orig_id", "file_id"]
        if "route_type" in rm.columns:
            # The route_type must agree too: when the Feed skips a feed folder (no stop inside the AOI) the later feeds' file ids no
            # longer match their position in the list the modes were built from, and an id such as "1" then picked up another feed's
            # mode (rail then scores as bus). A route without an agreeing row takes its own type.
            routes = routes.with_columns(pl.col("route_type").cast(pl.Int64, strict=False).alias("_rt"))
            rm = rm.with_columns(pl.col("route_type").cast(pl.Int64, strict=False).alias("_rt"))
            keys = keys + ["_rt"]
        rm = rm.with_columns(pl.col("file_id").cast(pl.Int64)).select(keys + ["scoring_mode"]).unique(keys, keep="first")
        joined = routes.join(rm, on=keys, how="left")
    else:
        rm = rm.select(["_orig_id", "scoring_mode"]).unique("_orig_id", keep="first")
        joined = routes.join(rm, on="_orig_id", how="left")

    def by_type(rt: Any) -> str:
        try:
            return "tram" if int(rt) == 702 else mode_category(int(rt))   # 702 = the BRT marker (pyGTFSHandler.downloaders.usa.brt)
        except (TypeError, ValueError):
            return "bus"

    fallback = pl.Series([by_type(v) for v in joined["route_type"].to_list()], dtype=pl.Utf8)
    return joined.with_columns(pl.coalesce([pl.col("scoring_mode"), fallback]).alias("scoring_mode")).select(["route_id", "scoring_mode"])


def _station_route_tables(
    feed: Feed, analysis_date: Union[date, datetime], route_modes: pl.DataFrame,
    start_time: Union[datetime, time], end_time: Union[datetime, time],
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Headway per (station, route, direction) and speed parts per (station, route)."""
    headway = feed.get_headway_at_stops(
        analysis_date, start_time, end_time, by="route_id", at="parent_station", how="all"
    )
    if isinstance(headway, pl.LazyFrame):
        headway = headway.collect()
    headway = headway.select(["parent_station", "route_id", "direction_id", "headway"]).rename(
        {"headway": "headway_minutes"}
    )
    headway = headway.with_columns(pl.col("route_id").cast(pl.Utf8))

    speed = feed.get_speed_at_stops(
        analysis_date, start_time, end_time, by="route_id", at="parent_station", how="mean"
    )
    speed = speed.select(["parent_station", "route_id", "distance_weight", "time_weight"])
    speed = speed.with_columns(pl.col("route_id").cast(pl.Utf8))
    speed = speed.join(
        feed_route_modes(feed, route_modes).unique("route_id", keep="first"),
        on="route_id",
        how="left",
    )
    speed = speed.with_columns(pl.col("scoring_mode").fill_null("bus"))   # only reached for routes the Feed's own table lacks
    speed = speed.with_columns(
        (pl.col("distance_weight") / 1000.0 / (pl.col("time_weight") / 3600.0)).alias("route_speed_kmh")
    )
    return headway, speed


def _speed_cutoffs(tier_rows: list[dict]) -> list[float]:
    """Candidate minimum speeds: the routes' own speeds, floored to the bucket."""
    # Floored, so every route passes at least its own cutoff.
    bucketed_speeds = sorted(
        {
            math.floor(r["route_speed_kmh"] / _SPEED_BUCKET_KMH) * _SPEED_BUCKET_KMH
            for r in tier_rows
            if r["route_speed_kmh"] is not None
        }
    )
    # Without any speed, one trial that keeps everything.
    return bucketed_speeds or [0.0]


def _best_station_option(
    parent_station: object, rows: list[dict], station_headway_rows: list[dict], region: str
) -> Optional[dict]:
    """The highest scoring (mode tier, speed cutoff) of one station, or None."""
    best = None
    # Several (tier, cutoff) pairs can keep the same routes.
    headway_cache: dict[frozenset, Optional[float]] = {}

    for tier_name, tier_modes in _MODE_TIERS.items():
        tier_rows = [r for r in rows if r["scoring_mode"] in tier_modes]
        if not tier_rows:
            continue

        for cutoff in _speed_cutoffs(tier_rows):
            kept = [
                r
                for r in tier_rows
                if r["route_speed_kmh"] is None or r["route_speed_kmh"] >= cutoff
            ]
            if not kept:
                continue

            kept_ids = [str(r["route_id"]) for r in kept]
            cache_key = frozenset(kept_ids)
            if cache_key not in headway_cache:
                subset_headway_rows = [r for r in station_headway_rows if r["route_id"] in cache_key]
                headway_cache[cache_key] = _combined_headway_from_subset(subset_headway_rows)
            combined_headway = headway_cache[cache_key]
            combined_speed = _weighted_speed(
                [r["distance_weight"] for r in kept], [r["time_weight"] for r in kept]
            )
            if combined_headway is None or combined_speed is None:
                continue

            canonical_route_type = _SCORING_MODE_TO_CANONICAL_ROUTE_TYPE[tier_name]
            mrc = mrc_score(route_type=canonical_route_type, headway_cv=None, region=region)
            sp = speed_score(combined_speed, region=region)
            fr = frequency_score(combined_headway, region=region)
            score = compute_final_stop_score(mrc, sp, fr, region=region)

            if best is None or score > best["stop_score"]:
                best = {
                    "parent_station": parent_station,
                    "route_ids": ";".join(sorted(kept_ids)),
                    "scoring_mode": tier_name,
                    "headway_minutes": combined_headway,
                    "avg_speed_kmh": combined_speed,
                    "min_speed_cutoff_kmh": cutoff,
                    "mrc_score": mrc,
                    "speed_score": sp,
                    "frequency_score": fr,
                    "stop_score": score,
                }
    return best


def best_subset_stop_scores_route_based(
    feed: Feed,
    analysis_date: Union[date, datetime],
    route_modes: pl.DataFrame,
    start_time: Union[datetime, time] = time(6, 0),
    end_time: Union[datetime, time] = time(22, 0),
    region: str = "global",
) -> pd.DataFrame:
    """Best mode tier and minimum route speed per station, from route-level headways.

    Args:
        feed: Loaded ``pyGTFSHandler`` feed.
        analysis_date: Service day.
        route_modes: ``route_id, scoring_mode``.
        start_time: Start of the daily window.
        end_time: End of the daily window.
        region: Scoring region.

    Returns:
        One row per station with a valid combination: ``parent_station,
        route_ids, scoring_mode, headway_minutes, avg_speed_kmh,
        min_speed_cutoff_kmh, mrc_score, speed_score, frequency_score,
        stop_score``.
    """
    # The service day is selected: trips that publish the same service twice (feeds repeated, frequencies next to timetables) are
    # removed once, before any headway is computed (no-op when the Feed was loaded for this one day).
    if hasattr(feed, "dedupe_trips_for_day"):
        feed.dedupe_trips_for_day(analysis_date)
    headway, speed = _station_route_tables(feed, analysis_date, route_modes, start_time, end_time)

    headway_by_station = {
        station[0] if isinstance(station, tuple) else station: group.to_dicts()
        for station, group in headway.group_by("parent_station")
    }

    results = []
    for parent_station, group in speed.sort("parent_station", "route_id").group_by("parent_station", maintain_order=True):
        parent_station = parent_station[0] if isinstance(parent_station, tuple) else parent_station
        best = _best_station_option(
            parent_station, group.to_dicts(), headway_by_station.get(parent_station, []), region
        )
        if best is not None:
            results.append(best)

    return pd.DataFrame(results)


def best_subset_stop_scores(
    feed: Feed,
    analysis_date: Union[date, datetime],
    route_modes: pl.DataFrame,
    start_time: Union[datetime, time] = time(6, 0),
    end_time: Union[datetime, time] = time(22, 0),
    region: str = "global",
) -> pd.DataFrame:
    """Best mode-tier / minimum-trip-speed combination per parent_station, from the MERGED departures of all routes split in the two
    directions of travel (`transitlos.transit.direction_subset`): route ids play no role, simultaneous departures count once and a
    duplicated timetable changes nothing. Same output columns as `best_subset_stop_scores_route_based` (the previous route-level search)."""
    from transitlos.transit.direction_subset import best_stop_scores_by_direction

    if hasattr(feed, "dedupe_trips_for_day"):
        feed.dedupe_trips_for_day(analysis_date)
    return best_stop_scores_by_direction(feed, analysis_date, feed_route_modes(feed, route_modes), start_time, end_time, region)
