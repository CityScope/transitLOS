"""Trips that repeat a service another feed (or another trip) gives on the service day: found by the scoring, left out of the vehicle km, the costs, the timetables and the lines."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Collection, Dict, FrozenSet, Sequence

import polars as pl

FILE = "repeated_trips.parquet"


def combine(tables: Sequence[pl.DataFrame]) -> pl.DataFrame:
    """The trips removed in every area they were read in: one that an area keeps is a service.

    Args:
        tables: ``Feed.day_trips`` (``feed, trip_id, kept``) of each area.

    Returns:
        ``feed, trip_id``.
    """
    if not tables:
        return pl.DataFrame(schema={"feed": pl.Utf8, "trip_id": pl.Utf8})
    return pl.concat(tables).group_by("feed", "trip_id").agg(pl.col("kept").any()).filter(~pl.col("kept")).select("feed", "trip_id").sort("feed", "trip_id")


def save(folder: Path, trips: pl.DataFrame) -> None:
    """Writes the trips of :func:`combine` to the scoring folder of a place."""
    trips.write_parquet(Path(folder) / FILE)


def load(folder: Path) -> Dict[str, FrozenSet[str]]:
    """``{feed: trip ids}`` of :func:`save`; empty without a file."""
    f = Path(folder) / FILE
    return {k: frozenset(v) for k, v in pl.read_parquet(f).group_by("feed").agg("trip_id").iter_rows()} if f.is_file() else {}


def mark(trip_ids: Collection[str]) -> str:
    """Short text that changes with the trips: part of the name of a cache."""
    return hashlib.md5("\n".join(sorted(trip_ids)).encode()).hexdigest()[:8] if trip_ids else ""


def repeated_routes(active: pl.DataFrame, trips: pl.DataFrame, trip_ids: Collection[str]) -> set:
    """The routes that run on the day and whose trips are all repeated.

    Args:
        active: The trips of the day (``trip_id``).
        trips: ``trip_id, route_id`` of the feed.
        trip_ids: The repeated trips.
    """
    day = active.select("trip_id").join(trips.select("trip_id", "route_id"), on="trip_id")
    whole = day.group_by("route_id").agg(pl.col("trip_id").is_in(list(trip_ids)).all().alias("all"))
    return set(whole.filter("all")["route_id"].to_list())
