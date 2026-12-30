"""The services that reach the cells of a run, one row per option, and the survey unit every cell lies in: what the score of an area and the fits read."""
from __future__ import annotations

from typing import Sequence

import numpy as np
import polars as pl

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import geopandas as gpd

#: speeds are clipped per mode (km/h; bus, tram, rail): end-to-end speeds of express and intercity services reach 300 km/h
SPEED_CLIP = {0: (5.0, 150.0), 1: (5.0, 150.0), 2: (5.0, 150.0)}     # km/h counted by the score; the maps show the real speed


def profile_table(mode: np.ndarray, h: np.ndarray, v: np.ndarray) -> pl.DataFrame:
    """A station's service options as rows ``stop, mode, h, v`` from arrays of one row per station and one column per option (``core.Profiles``)."""
    n, k = np.shape(mode)
    t = pl.DataFrame({"stop": np.repeat(np.arange(n, dtype=np.int32), k), "mode": np.asarray(mode, np.int16).ravel(), "h": np.asarray(h, np.float32).ravel(), "v": np.asarray(v, np.float32).ravel()})
    return t.filter((pl.col("mode") >= 0) & (pl.col("h") > 0))


def items_from_scores(options: pl.DataFrame, cell_stops: pl.LazyFrame, cell_h3: Sequence[str], speed_clip: dict | None = None, max_d: float = np.inf, max_h: float = np.inf) -> pl.DataFrame:
    """The service items of the given cells from the files of a run.

    Args:
        options: the service options of the run's stations (:func:`profile_table`).
        cell_stops: the run's cell table (``pl.scan_parquet(cell_stops.parquet)``): `h3` and, for each of the K nearest stations, `stop_k` (station index, -1 none) and `dist_k` (m).
        cell_h3: the H3 ids of the cells, in the order of the fit data's cells.
        speed_clip: `{mode: (low, high)}` km/h (default `SPEED_CLIP`).
        max_d: Longest walk (m) kept.
        max_h: Longest headway (min) kept.

    Returns:
        One row per item: `cell` (index into `cell_h3`), `mode`, `h`, `v`, `d`, by cell and mode; of the same mode, headway and speed at several stations of a cell the nearest is kept.
    """
    clip = SPEED_CLIP if speed_clip is None else speed_clip
    lo, hi = (pl.col("mode").replace_strict({k: b[i] for k, b in clip.items()}, return_dtype=pl.Float32) for i in (0, 1))
    k = sum(c.startswith("stop_") for c in cell_stops.collect_schema().names())
    cells = pl.LazyFrame({"h3": cell_h3}, schema={"h3": pl.String}).with_row_index("cell").with_columns(pl.col("cell").cast(pl.Int32)).join(cell_stops.with_columns(pl.col("h3").cast(pl.String)), on="h3")
    near = pl.concat([cells.select("cell", pl.col(f"stop_{i}").cast(pl.Int32).alias("stop"), pl.col(f"dist_{i}").cast(pl.Float32).alias("d")).filter(pl.col("stop") >= 0) for i in range(k)])
    items = near.filter(pl.col("d") <= max_d).join(options.lazy().filter(pl.col("h") <= max_h), on="stop").group_by("cell", "mode", "h", "v").agg(pl.col("d").min())
    return items.with_columns(pl.col("v").clip(lo, hi)).sort("cell", "mode", "d", "h", "v").collect()


def assign_units(cell_h3: Sequence[str], units: gpd.GeoDataFrame, nearest_within_m: float = 100.0) -> np.ndarray:
    """The index of the unit each cell's centre lies in (-1 outside every unit). `units`: a GeoDataFrame in EPSG:4326 (or any crs). Units drawn
    without the streets leave a street cell's centre outside: it goes to the nearest unit within `nearest_within_m`."""
    import shapely
    from geohierarchy.h3_vector import cell_centres, cell_ids

    units = units.to_crs(4326).reset_index(drop=True)
    lat, lon = cell_centres(cell_ids(cell_h3))
    out = np.full(len(lat), -1, np.int64)
    if not len(out) or not len(units):
        return out
    points = shapely.points(lon, lat)
    unit, cell = shapely.STRtree(points).query(units.geometry.to_numpy(), predicate="contains")     # by polygon: each is prepared once for all its cells
    k = np.lexsort((unit, cell))[::-1]      # of overlapping units the first one stays
    out[cell[k]] = unit[k]
    miss = np.flatnonzero(out < 0)
    if len(miss) and nearest_within_m > 0:
        b = units.total_bounds
        crs = "EPSG:%d" % ((32600 if (b[1] + b[3]) / 2 >= 0 else 32700) + int(((b[0] + b[2]) / 2 + 180) // 6) + 1)
        import geopandas as gpd

        near, areas = gpd.GeoSeries(points[miss], crs=4326).to_crs(crs).to_numpy(), units.to_crs(crs).geometry.to_numpy()
        unit, cell = shapely.STRtree(near).query(areas, predicate="dwithin", distance=nearest_within_m)     # most cells have no unit that near: only those that do are measured
        k = np.lexsort((unit, shapely.distance(near[cell], areas[unit]), cell))[::-1]
        out[miss[cell[k]]] = unit[k]
    return out
