"""Where the services of a network run: the share underground, on bridges and at grade, of its lines and its stations, from the tracks of OpenStreetMap.

GTFS says neither, and many feeds have no route shapes. Every service is put on the tracks between its stops (``pygeofeatures.transport.railways.worldwide.osm``); a stretch of track, and a station, counts by the number of
services that use it, so the busy lines weigh more than the quiet ones.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import polars as pl
import shapely

from transitlos.costs.params import DEFAULT_ALIGNMENT

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry
    from typing import Sequence

#: how much longer a track of a kind that a mode seldom uses counts when the way of a service is looked for (the usual kinds: 1)
SELDOM = 3.0
USUAL = {"tram": ("tram", "light_rail"), "metro": ("subway", "monorail", "light_rail"), "rail": ("rail", "narrow_gauge", "light_rail")}
#: least part of the service km that has to be found on the tracks for the shares to stand for the mode
MIN_FOUND = 0.5


def stop_pairs(stop_times: pl.DataFrame, trips: pl.DataFrame, stops: pl.DataFrame) -> pl.DataFrame:
    """``x0, y0, x1, y1, services``: how many services of a day run between two consecutive stops.

    Args:
        stop_times: ``trip_id, stop_id, stop_sequence``.
        trips: ``trip_id, runs``.
        stops: ``stop_id, x, y`` (metric).
    """
    t = (stop_times.lazy().join(trips.lazy().select("trip_id", "runs"), on="trip_id").join(stops.lazy().select("stop_id", "x", "y"), on="stop_id")
         .with_columns(pl.col("stop_sequence").cast(pl.Int64, strict=False)).sort("trip_id", "stop_sequence")
         .with_columns(x1=pl.col("x").shift(-1).over("trip_id"), y1=pl.col("y").shift(-1).over("trip_id")).drop_nulls(["x1", "y1"]))
    return t.group_by(x0="x", y0="y", x1="x1", y1="y1").agg(services=pl.col("runs").sum().cast(pl.Float64)).sort("x0", "y0", "x1", "y1").collect()


def _shares(alignment: np.ndarray, weight: np.ndarray, mode: str) -> Dict[str, float]:
    """Shares that sum to 1; what is at grade is split as usual between own right of way and traffic (a tram: OpenStreetMap seldom says it)."""
    total, out = weight.sum(), {}
    for a in np.unique(alignment):
        part = weight[alignment == a].sum() / total
        if a != "overground":
            out[str(a)] = part
            continue
        ground = {k: v for k, v in DEFAULT_ALIGNMENT[mode].items() if k in ("overground", "mixed")}
        out.update({k: part * v / sum(ground.values()) for k, v in ground.items()})
    return {a: round(float(v), 4) for a, v in out.items() if v > 0}


def tracks_used(tracks: Dict[str, dict], railways: pl.DataFrame, areas_metric: Sequence[BaseGeometry], to_metric: object) -> Dict[str, tuple]:
    """``{mode: (pairs, their straight lines, the TrackUse of pycensus)}`` of the modes on rails that touch the areas (arguments of `alignment_by_area`)."""
    from pygeofeatures.transport.railways.worldwide.osm import services_on_tracks

    everywhere, out = shapely.union_all(list(areas_metric)), {}
    for mode, t in tracks.items():
        if mode not in USUAL or not t.get("pairs"):
            continue
        pairs = pl.concat(t["pairs"]).group_by("x0", "y0", "x1", "y1", maintain_order=True).agg(pl.col("services").sum())
        lines = shapely.linestrings(pairs.select("x0", "y0", "x1", "y1").to_numpy().reshape(-1, 2, 2))
        near = shapely.intersects(everywhere, lines)
        pairs, lines = pairs.filter(pl.Series(near)), lines[near]
        out[mode] = (pairs, lines, services_on_tracks(railways, pairs, to_metric, {k: 1.0 if k in USUAL[mode] else SELDOM for k in railways["kind"].unique()}))
    return out


def alignment_by_area(tracks: Dict[str, dict], railways: pl.DataFrame, areas_metric: Sequence[BaseGeometry], to_metric: object, used: Optional[Dict[str, tuple]] = None) -> List[Dict[str, dict]]:
    """``{mode: {"line": shares, "stations": shares, "found": part of the service km that is on a track}}`` per area.

    A mode is left out of an area where less than ``MIN_FOUND`` of its service km is found on the tracks (an extract that ends before, tracks missing from the map): its usual mix applies there.

    Args:
        tracks: ``{mode: {"pairs": [stop_pairs of a feed, ...]}}`` as `service_modes.service_by_mode` collects them.
        railways: ``pygeofeatures.transport.railways.worldwide.osm.load_railways(..., service_tracks=True)``.
        areas_metric: Areas in a metric CRS.
        to_metric: Transformer from EPSG:4326 to that CRS.
        used: `tracks_used` of the same arguments, when it is known already.
    """
    areas = list(areas_metric)
    out: List[Dict[str, dict]] = [{} for _ in areas]
    for mode, (pairs, lines, use) in (used if used is not None else tracks_used(tracks, railways, areas, to_metric)).items():
        if not use.found.any():
            continue
        services = pairs["services"].to_numpy()
        track, call = use.tracks, use.calls
        km, stops = (track["length_m"] * track["services"]).to_numpy(), call["services"].to_numpy()
        for n, area in enumerate(areas):
            shapely.prepare(area)
            straight = shapely.length(shapely.intersection(lines, area)) * services
            on = shapely.contains_xy(area, track["x"].to_numpy(), track["y"].to_numpy())
            if not on.any() or straight[use.found].sum() < MIN_FOUND * straight.sum():
                continue
            at = shapely.contains_xy(area, call["x"].to_numpy(), call["y"].to_numpy())
            line = _shares(track["alignment"].to_numpy()[on], km[on], mode)
            out[n][mode] = {"line": line, "stations": _shares(call["alignment"].to_numpy()[at], stops[at], mode) if at.any() else line, "found": round(float(straight[use.found].sum() / straight.sum()), 3) if straight.sum() > 0 else 1.0}
    return out
