"""Street edges with their transit level of service, from a network, a stop table and the scoring.

``prepare_street_network``, ``download_and_prepare_stops`` and ``compute_stop_scores`` fill in what is not given; the
scored stops go as points of interest into ``UrbanAccessAnalyzer``'s ``AccessibilityAnalyzer``. The distance matrix
comes from transitlos' own decay (:mod:`.distance_matrix`, which also sets the distances and groups equivalent stop
scores). Final levels are rounded up onto ``0.0 ... 1.0`` again, because ``exact_edge_access`` can interpolate
between grid points. ``walk_distance_steps`` overrides the derived distances; it is not used by default.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional, Sequence, Union

import geopandas as gpd
import numpy as np
import pandas as pd
import polars as pl
import shapely

from UrbanAccessAnalyzer.api import AccessibilityAnalyzer, AreaOfInterest, PointsOfInterest, StreetNetwork

from transitlos.access.street_network import prepare_street_network
from transitlos.scoring.accessibility_score import accessibility_score
from transitlos.access.distance_matrix import build_intelligent_distance_matrix, ceil_to_grid, ceil_to_grid_array
from transitlos.scoring.mrc import mode_category
from transitlos.scoring.defaults import REGIONS
from transitlos.scoring.stop_scores import compute_stop_scores
from transitlos.transit.stops import download_and_prepare_stops

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any
    from pathlib import Path


def _stops_to_points_of_interest(stops_df: gpd.GeoDataFrame, crs: Any = None) -> PointsOfInterest:
    """Convert a stops GeoDataFrame (lon/lat points + `stop_score`) into a `PointsOfInterest`.

    Args:
        stops_df: GeoDataFrame with a point `geometry` column (lon/lat) and
            a `stop_score` column.
        crs: CRS to reproject `stops_df` into before converting to WKB --
            must match the `StreetNetwork`'s CRS (a projected, metric CRS),
            since `StreetNetwork.snap_points` does no reprojection of its
            own and does a purely coordinate-based nearest-node search. If
            `None`, `stops_df` is used as-is (only correct if it is already
            in the network's CRS).

    Returns:
        `PointsOfInterest` wrapping a Polars DataFrame with a WKB
        `geometry` column and the numeric columns of `stops_df`.

    Note:
        Rows with a missing/empty/NaN-coordinate geometry (real GTFS feeds
        occasionally have stops with blank `stop_lat`/`stop_lon`) are
        dropped here -- `StreetNetwork.snap_points`'s STRtree `.nearest()`
        query raises `ValueError: Cannot determine nearest geometry for
        empty geometry or missing value` on the very first such point
        otherwise, which would abort the whole city's run over a handful of
        bad GTFS rows rather than just excluding those stops.
    """
    if crs is not None:
        stops_df = stops_df.to_crs(crs)
    # `stops_df.geometry.is_empty`/`.isna()` do *not* catch this: a
    # `Point(nan, nan)` reports `is_empty=False` pre-WKB-roundtrip, but
    # `shapely.to_wkb`/`from_wkb` (used just below, and again inside
    # `snap_points`) silently turns NaN-coordinate points into a true empty
    # geometry -- which is exactly what trips the STRtree `.nearest()`
    # error this filter exists to prevent. Checking the raw x/y for
    # finiteness catches it before that round trip.
    xy = shapely.get_coordinates(stops_df.geometry.to_numpy())
    valid = np.isfinite(xy).all(axis=1) if len(xy) == len(stops_df) else np.ones(len(stops_df), dtype=bool)
    n_dropped = int((~valid).sum())
    if n_dropped:
        import warnings

        warnings.warn(f"Dropping {n_dropped} stop(s) with missing/invalid coordinates before snapping to the network")
    stops_df = stops_df[valid]
    pdf = stops_df.drop(columns="geometry")
    wkb = shapely.to_wkb(stops_df.geometry.to_numpy())
    df = pl.from_pandas(pdf).with_columns(pl.Series("geometry", wkb, dtype=pl.Binary))
    return PointsOfInterest(df)


def _buffered_stops_area(aoi: AreaOfInterest, buffer_m: float) -> gpd.GeoDataFrame:
    """The area grown by ``buffer_m``, so stops just outside still serve it."""
    stops_aoi_gdf = aoi.gdf.copy()
    if buffer_m:
        utm_crs = stops_aoi_gdf.estimate_utm_crs()
        stops_aoi_gdf = stops_aoi_gdf.to_crs(utm_crs)
        stops_aoi_gdf["geometry"] = stops_aoi_gdf.geometry.buffer(buffer_m)
        stops_aoi_gdf = stops_aoi_gdf.to_crs(aoi.gdf.crs)
    return stops_aoi_gdf


def _unserved_edges(network: StreetNetwork) -> gpd.GeoDataFrame:
    """Every street edge with level of service 0."""
    import shapely
    import geopandas as gpd

    edges = network.edges
    geom = shapely.from_wkb(edges["geometry_wkb"].to_numpy())
    result = gpd.GeoDataFrame(edges.drop("geometry_wkb").to_pandas(), geometry=geom, crs=network.crs)
    result["level_of_service"] = 0.0
    return result


def _combined_distance_matrix(
    stops: gpd.GeoDataFrame, region: str, max_walk_distance_m: Optional[float]
) -> tuple[gpd.GeoDataFrame, pl.DataFrame]:
    """Stops with ``stop_score_bucket``, and one distance matrix for all modes.

    Each mode's bucket scores are offset so they never collide, and every mode
    is evaluated at the union of all distance steps with its own decay.
    """
    per_mode_bucket_maps: dict[str, dict[float, float]] = {}
    union_distance_steps_m: set[float] = set()
    for mode, mode_stops in stops.groupby("mode_category"):
        _dm, bucket_map, distance_steps_m = build_intelligent_distance_matrix(
            mode_stops["stop_score"].to_numpy(), mode, region=region, max_distance_m=max_walk_distance_m
        )
        per_mode_bucket_maps[mode] = bucket_map
        union_distance_steps_m.update(distance_steps_m)

    union_steps_m = sorted(union_distance_steps_m)
    walking_speed_mps = REGIONS[region].walking_speed_mps

    # Bucket scores are within [0, ~1.05], so steps of 10 are disjoint.
    mode_offset = {mode: 10.0 * i for i, mode in enumerate(sorted(per_mode_bucket_maps))}

    combined_stop_parts = []
    combined_matrix_rows: list[dict] = []
    for mode, mode_stops in stops.groupby("mode_category"):
        mode_stops = mode_stops.copy()
        mode_stops["stop_score_bucket"] = mode_stops["stop_score"].map(per_mode_bucket_maps[mode]) + mode_offset[mode]
        combined_stop_parts.append(mode_stops)

        for bucket_score in sorted(set(per_mode_bucket_maps[mode].values())):
            row = {"poi_score": bucket_score + mode_offset[mode]}
            for d_m in union_steps_m:
                t_min = d_m / walking_speed_mps / 60.0
                row[str(d_m)] = ceil_to_grid(
                    accessibility_score(bucket_score, t_min, mode, region=region)
                )
            combined_matrix_rows.append(row)

    stops = pd.concat(combined_stop_parts).sort_index()
    distance_matrix = pl.DataFrame(combined_matrix_rows) if combined_matrix_rows else pl.DataFrame({"poi_score": []})
    return stops, distance_matrix


def compute_level_of_service(
    aoi: AreaOfInterest,
    feed_source: Union[str, Path, Sequence[Union[str, Path]], None] = None,
    network: Optional[StreetNetwork] = None,
    stops: Optional[gpd.GeoDataFrame] = None,
    region: str = "global",
    cache_dir: Optional[str] = None,
    walk_distance_steps: Sequence[float] = (400, 800, 1200),
    weights: Optional[tuple[float, float, float]] = None,
    pbf_path: Optional[str] = None,
    date_range: Optional[tuple[Union[date, datetime], Union[date, datetime]]] = None,
    score_bins: Optional[int] = 50,
    max_walk_distance_m: Optional[float] = None,
    chunk_h3_resolution: Optional[int] = None,
    chunk_buffer_m: float = 1000.0,
    stops_crop_buffer_m: float = 500.0,
    **stops_kwargs: Any,
) -> gpd.GeoDataFrame:
    """Street edges of an area with their transit level of service (0-100).

    Stops are scored, their walk decay gives the distance matrix per mode, and
    all modes run together so edges are split only once.

    Args:
        aoi: Area of interest.
        feed_source: GTFS paths, used when ``stops`` is None.
        network: Street network; None prepares one.
        stops: Stops, with ``stop_score`` or what is needed to compute it.
        region: Scoring region.
        cache_dir: Cache of the street network.
        walk_distance_steps: Unused.
        weights: Stop score weights.
        pbf_path: OSM extract of the network.
        date_range: Service dates, when stops are loaded here.
        score_bins: Unused.
        max_walk_distance_m: Longest walk searched.
        chunk_h3_resolution: Chunk the search by H3 cells of this resolution.
        chunk_buffer_m: Halo of each chunk.
        stops_crop_buffer_m: Stops are loaded this far outside the area.
        **stops_kwargs: Passed to :func:`download_and_prepare_stops`.

    Returns:
        Edges with ``level_of_service``, all 0 without stops or streets.
    """
    if network is None:
        network = prepare_street_network(aoi, cache_dir=cache_dir, pbf_path=pbf_path)

    if stops is None:
        # Only the stop query is buffered; everything else uses the exact area.
        stops_aoi_gdf = _buffered_stops_area(aoi, stops_crop_buffer_m)
        stops = download_and_prepare_stops(feed_source, aoi=stops_aoi_gdf, date_range=date_range, **stops_kwargs)

    if "stop_score" not in stops.columns:
        stops = compute_stop_scores(stops, region=region, weights=weights)

    if len(stops) == 0 or network.edges.height == 0:
        return _unserved_edges(network)

    stops = stops.copy()
    if "mode_category" not in stops.columns or stops["mode_category"].isna().any():
        rtype = stops["route_type"] if "route_type" in stops.columns else pd.Series([None] * len(stops), index=stops.index)
        stops["mode_category"] = [mode_category(None if pd.isna(rt) else rt) for rt in rtype]

    stops, distance_matrix = _combined_distance_matrix(stops, region, max_walk_distance_m)

    # One run for all modes: separate runs split the edges differently.
    points = _stops_to_points_of_interest(stops, crs=network.crs)
    network, points = network.snap_points(points)

    analyzer = AccessibilityAnalyzer(network, points)
    analyzer.run(
        distance_matrix, poi_score_col="stop_score_bucket",
        chunk_h3_resolution=chunk_h3_resolution, chunk_buffer_m=chunk_buffer_m,
    )
    result = analyzer.to_gdf()
    # Interpolated edge values are put back on the grid, then scaled to 0-100.
    result["level_of_service"] = ceil_to_grid_array(result["access_score"].to_numpy()) * 100.0
    result = result.drop(columns=["access_score"])
    return result


def discretize_score(scores: np.ndarray, bin_width: float = 5.0) -> np.ndarray:
    """Round scores to multiples of `bin_width` within [0, 100].

    Args:
        scores: `level_of_service` values (0-100); NaN stays.
        bin_width: Bin width in score points.

    Returns:
        Array of the same shape.
    """
    snapped = np.round(scores / bin_width) * bin_width
    snapped = np.round(snapped, 10)
    return np.clip(snapped, 0.0, 100.0)
