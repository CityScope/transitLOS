"""Route names, route lists and modes of the stops built by :mod:`transitlos.transit.stops`."""
from __future__ import annotations

from typing import Optional

import polars as pl
from pyGTFSHandler.feed import Feed


def _table(obj: object) -> pl.DataFrame:
    """A feed table as a DataFrame."""
    lf = obj.lf if hasattr(obj, "lf") else obj
    return lf.collect() if isinstance(lf, pl.LazyFrame) else lf


def label_routes(feed: Feed, stops_df: pl.DataFrame, by: str, direction_best: bool) -> pl.DataFrame:
    """Add ``route_label`` (short name, else long name, else id); route tables also get ``route_type``."""
    if direction_best and "route_id" in stops_df.columns:
        routes_lf = feed.routes.lf if hasattr(feed.routes, "lf") else feed.routes
        routes_df = routes_lf.collect() if isinstance(routes_lf, pl.LazyFrame) else routes_lf
        name_cols = [c for c in ("route_short_name", "route_long_name") if c in routes_df.columns]
        if name_cols:
            label_expr = pl.col("route_short_name") if "route_short_name" in name_cols else pl.col("route_long_name")
            if len(name_cols) == 2:
                label_expr = label_expr.fill_null(pl.col("route_long_name"))
            stops_df = stops_df.join(routes_df.select("route_id", label_expr.fill_null(pl.col("route_id")).alias("route_label")).unique(subset=["route_id"], keep="first"), on="route_id", how="left")
    elif by == "route_id" and "route_id" in stops_df.columns:
        routes_lf = feed.routes.lf if hasattr(feed.routes, "lf") else feed.routes
        if routes_lf is not None:
            routes_df = routes_lf.collect() if isinstance(routes_lf, pl.LazyFrame) else routes_lf
            if "route_type" in routes_df.columns:
                route_type_map = routes_df.select("route_id", "route_type").unique(subset=["route_id"], keep="first")
                stops_df = stops_df.join(route_type_map, on="route_id", how="left")
            name_cols = [c for c in ("route_short_name", "route_long_name") if c in routes_df.columns]
            if name_cols:
                route_name_map = routes_df.select("route_id", *name_cols).unique(subset=["route_id"], keep="first")
                stops_df = stops_df.join(route_name_map, on="route_id", how="left")
                label_expr = pl.col("route_short_name") if "route_short_name" in name_cols else pl.lit(None, dtype=pl.Utf8)
                if "route_long_name" in name_cols:
                    label_expr = label_expr.fill_null(pl.col("route_long_name")) if "route_short_name" in name_cols else pl.col("route_long_name")
                stops_df = stops_df.with_columns(
                    label_expr.fill_null(pl.col("route_id")).alias("route_label")
                ).drop([c for c in name_cols])
    return stops_df


def _station_key_map(stops_meta_df: pl.DataFrame, at: str) -> pl.DataFrame:
    """``stop_id, _stop_key``: the parent station of each stop, else itself."""
    if at == "parent_station" and "parent_station" in stops_meta_df.columns:
        key_expr = pl.col("parent_station").fill_null(pl.col("stop_id"))
    else:
        key_expr = pl.col("stop_id")
    return stops_meta_df.select("stop_id", key_expr.alias("_stop_key"))


def _route_labels(routes_df: pl.DataFrame, name_cols: list[str]) -> pl.DataFrame:
    """``route_id, route_label``."""
    label_expr = pl.col("route_short_name") if "route_short_name" in name_cols else pl.col("route_long_name")
    if "route_short_name" in name_cols and "route_long_name" in name_cols:
        label_expr = label_expr.fill_null(pl.col("route_long_name"))
    return routes_df.select(
        "route_id", label_expr.fill_null(pl.col("route_id")).alias("route_label")
    ).unique(subset=["route_id"], keep="first")


def _joined_labels(visits: pl.DataFrame, key: str, column: str) -> pl.DataFrame:
    """One sorted, comma separated route list per ``key``."""
    return (
        visits.drop_nulls([key, "route_label"])
        .unique(subset=[key, "route_label"])
        .group_by(key)
        .agg(pl.col("route_label").sort().alias("_route_labels"))
        .with_columns(pl.col("_route_labels").list.join(", ").alias(column))
        .drop("_route_labels")
    )


def _own_mode_priorities(st_df: pl.DataFrame, tr_df: pl.DataFrame, routes_df: pl.DataFrame) -> pl.DataFrame:
    """Routes of each stop with their mode rank: rail 0, tram 1, bus 2."""
    return (
        st_df.select("trip_id", "stop_id")
        .unique()
        .join(tr_df.select("trip_id", "route_id"), on="trip_id", how="inner")
        .join(routes_df.select("route_id", "route_type"), on="route_id", how="left")
        .drop_nulls(["stop_id", "route_type"])
        .unique(subset=["stop_id", "route_id"])
        .with_columns(
            pl.when(pl.col("route_type").is_in([1, 2]))
            .then(0)
            .when(pl.col("route_type").is_in([0, 5, 12]))
            .then(1)
            .otherwise(2)
            .alias("_priority")
        )
    )


def _own_mode(per_stop_id_routes: pl.DataFrame) -> pl.DataFrame:
    """``stop_id, own_route_type, own_route_id`` of each stop's highest mode."""
    min_priority = per_stop_id_routes.group_by("stop_id").agg(
        pl.col("_priority").min().alias("_min_priority")
    )
    return (
        per_stop_id_routes.join(min_priority, on="stop_id")
        .filter(pl.col("_priority") == pl.col("_min_priority"))
        # The lowest route_id among the stop's highest mode.
        .sort("stop_id", "route_id")
        .unique(subset=["stop_id"], keep="first", maintain_order=True)
        .select(
            "stop_id",
            pl.col("route_type").alias("own_route_type"),
            pl.col("route_id").alias("own_route_id"),
        )
    )


# Modes are listed from the data already joined: recomputing a station's headway per mode (more get_headway_at_stops
# calls) ran out of memory.
def _station_modes(per_stop_id_routes: pl.DataFrame, stop_key_map: pl.DataFrame, at: str) -> pl.DataFrame:
    """``at, station_modes``, e.g. ``"rail + bus"``: every mode of a station."""
    # map_elements needs whole lists, so it runs after the aggregation, not inside agg (there it gets scalars).
    _MODE_NAME_BY_PRIORITY = {0: "rail", 1: "tram", 2: "bus"}
    station_routes = per_stop_id_routes.join(stop_key_map, on="stop_id", how="left").drop_nulls(["_stop_key"])
    station_modes_df = (
        station_routes.select("_stop_key", "_priority").unique()
        .group_by("_stop_key")
        .agg(pl.col("_priority").unique().sort().alias("_priorities"))
        .with_columns(
            pl.col("_priorities")
            .map_elements(
                lambda ps: " + ".join(_MODE_NAME_BY_PRIORITY[p] for p in ps),
                return_dtype=pl.Utf8,
            )
            .alias("station_modes")
        )
        .select(pl.col("_stop_key").alias(at), "station_modes")
    )
    return station_modes_df


def add_route_lists(
    feed: Feed, stops_df: pl.DataFrame, at: str
) -> tuple[pl.DataFrame, Optional[pl.DataFrame], Optional[pl.DataFrame]]:
    """Route lists and modes from ``stop_times``.

    Args:
        feed: Loaded feed.
        stops_df: One row per ``at`` group.
        at: ``"parent_station"`` or ``"stop_id"``.

    Returns:
        ``(stops_df, own_mode, stop_routes)``: the table with ``all_routes`` and
        ``station_modes``, and per ``stop_id`` its own mode and route list
        (None without the needed columns).
    """
    st_df = _table(feed.stop_times)
    tr_df = _table(feed.trips)
    stops_meta_df = _table(feed.stops)
    routes_df = _table(feed.routes)

    name_cols = [c for c in ("route_short_name", "route_long_name") if c in routes_df.columns]
    required = {"trip_id", "stop_id"}.issubset(st_df.columns) and {"trip_id", "route_id"}.issubset(tr_df.columns)
    stop_key_map = own_mode_df = stop_route_list = None
    if required and name_cols and "route_id" in routes_df.columns and "stop_id" in stops_meta_df.columns:
        route_label_all = _route_labels(routes_df, name_cols)
        stop_key_map = _station_key_map(stops_meta_df, at)
        visits = (
            st_df.select("trip_id", "stop_id")
            .unique()
            .join(tr_df.select("trip_id", "route_id"), on="trip_id", how="inner")
            .join(route_label_all, on="route_id", how="left")
        )
        per_station = _joined_labels(
            visits.join(stop_key_map, on="stop_id", how="left"), "_stop_key", "all_routes"
        ).rename({"_stop_key": at})
        stops_df = stops_df.join(per_station, on=at, how="left")
        # Joined by the caller after the platforms are expanded.
        stop_route_list = _joined_labels(visits, "stop_id", "stop_routes")

    if required and "route_type" in routes_df.columns:
        per_stop_id_routes = _own_mode_priorities(st_df, tr_df, routes_df)
        if per_stop_id_routes.height > 0:
            own_mode_df = _own_mode(per_stop_id_routes)
            # The station headway mixes all its modes, so say which they are.
            if stop_key_map is not None:
                station_modes_df = _station_modes(per_stop_id_routes, stop_key_map, at)
                if station_modes_df.height > 0:
                    stops_df = stops_df.join(station_modes_df, on=at, how="left")
    return stops_df, own_mode_df, stop_route_list


def expand_to_platforms(
    feed: Feed, stops_df: pl.DataFrame, own_mode_df: Optional[pl.DataFrame], at: str
) -> pl.DataFrame:
    """One row per real ``stop_id``, with its station's values and its own mode.

    Args:
        feed: Loaded feed.
        stops_df: One row per station.
        own_mode_df: ``stop_id, own_route_type, own_route_id``.
        at: Station column.

    Returns:
        Rows with the stop's own coordinates, name and ``parent_station_name``.
    """
    # add_stop_coords would give one centroid per station; each stop_id keeps its own point instead.
    raw_stops_lf = feed.stops.lf if hasattr(feed.stops, "lf") else feed.stops
    raw_stops_df = raw_stops_lf.collect() if isinstance(raw_stops_lf, pl.LazyFrame) else raw_stops_lf
    keep_cols = [c for c in ("stop_id", "stop_lat", "stop_lon", "stop_name", "parent_station") if c in raw_stops_df.columns]
    raw_stops_df = raw_stops_df.select(keep_cols).unique(subset=["stop_id"], keep="first")
    join_key = pl.col("parent_station").fill_null(pl.col("stop_id")) if "parent_station" in raw_stops_df.columns else pl.col("stop_id")
    raw_stops_df = raw_stops_df.with_columns(join_key.alias(at))

    if "stop_name" in raw_stops_df.columns:
        station_name_map = raw_stops_df.select(
            pl.col("stop_id").alias(at), pl.col("stop_name").alias("parent_station_name")
        ).unique(subset=[at], keep="first")
        raw_stops_df = raw_stops_df.join(station_name_map, on=at, how="left")

    station_cols = [c for c in stops_df.columns if c not in ("stop_lat", "stop_lon", "stop_name")]
    expanded = raw_stops_df.join(stops_df.select(station_cols), on=at, how="inner")

    if own_mode_df is not None and "stop_id" in expanded.columns:
        expanded = expanded.join(own_mode_df, on="stop_id", how="left")
        if "route_type" in expanded.columns:
            expanded = expanded.with_columns(
                pl.coalesce(["own_route_type", "route_type"]).alias("route_type")
            )
        if "route_id" in expanded.columns:
            expanded = expanded.with_columns(
                pl.coalesce(["own_route_id", "route_id"]).alias("route_id")
            )
        expanded = expanded.drop([c for c in ("own_route_type", "own_route_id") if c in expanded.columns])
    return expanded
