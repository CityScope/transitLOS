"""Attributes of the routes of a stop group: the unique values over the lines that stop there.

A stop table (``download_and_prepare_stops``) lists, per stop group, the ids of the routes that serve it (``route_ids``, ``;`` separated) and the feed
(``source_feed``). A table of route attributes (``feed_id``, ``route_id`` and any columns, e.g. a route level or an authority level kept by a downloader) gives
each stop group the sorted unique values of every attribute over its routes, joined with ``; `` in a column named after the attribute (``route_level`` -> ``route_levels``).
"""
from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd


def attach_route_attributes(stops: pd.DataFrame, routes: pd.DataFrame, columns: Optional[Iterable[str]] = None, feed_col: str = "source_feed",
                            route_col: str = "route_ids", sep: str = ";") -> pd.DataFrame:
    """Copy of ``stops`` with, for each attribute column of ``routes``, the unique values over the routes of each stop group.

    Args:
        stops: Stop table with ``route_col`` (route ids joined by ``sep``) and ``feed_col``.
        routes: Route attributes: ``feed_id``, ``route_id`` and the attribute columns.
        columns: Attribute columns to carry (default: every column except ``feed_id`` and ``route_id``).
        feed_col: Feed column of ``stops``; compared with ``routes['feed_id']`` as strings.
        route_col: Column of ``stops`` with the route ids of the group.
        sep: Separator of ``route_col``.

    Returns:
        ``stops`` plus ``<attribute>s`` columns; empty text where no route of the group has the attribute (route ids are compared without surrounding spaces).
    """
    columns = list(columns) if columns is not None else [c for c in routes.columns if c not in ("feed_id", "route_id")]
    r = routes[["feed_id", "route_id"] + columns].copy()
    r["feed_id"] = r["feed_id"].astype(str).str.strip()
    r["route_id"] = r["route_id"].astype(str).str.strip()
    ex = pd.DataFrame({"i": stops.index, "feed": stops[feed_col].astype(str).str.strip(), "route": stops[route_col].fillna("").astype(str).str.split(sep)}).explode("route")
    ex["route"] = ex["route"].astype(str).str.strip()
    ex = ex.merge(r, left_on=["feed", "route"], right_on=["feed_id", "route_id"], how="left")
    out = stops.copy()
    for c in columns:
        vals = ex.dropna(subset=[c])
        vals = vals[vals[c].astype(str) != ""].groupby("i")[c].agg(lambda x: "; ".join(sorted(set(x.astype(str)))))
        out[f"{c}s"] = vals.reindex(out.index).fillna("")
    return out
