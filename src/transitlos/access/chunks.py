"""scoring cells in chunks: a big area is processed piece by piece (counties, provinces, low-resolution H3 cells), every piece with a buffer of half the search reach.

    chunks = plan_chunks(counties, reach_m=20000)                      # key, area, zone = area + reach/2
    for ch in chunks:                                                  # one process per chunk; the caller crops streets and stations to ch.zone
        part = chunk_candidates(net_zone, lat, lon, prof, cfg, params, station_ids=ids)    # the candidate lists BEFORE the cap, global station ids
    cells = merge_candidates([own, *neighbours], prof_global, cfg, params, cells=own_cells)   # union per cell, the cap once, only the chunk's own cells

Why half the reach is enough: a cell c and a station s at most `reach` apart are both inside one chunk's zone. If c is within reach/2 of the border of the
chunk that contains s, the chunk containing s computes c (it lies in its buffer) and sees s; otherwise s is within reach/2 beyond the border of c's own chunk,
so c's own chunk sees it. So the union of the candidate lists of every chunk whose zone contains the cell is complete, whatever the number of chunks that meet there.
The caps are NOT applied per chunk (only dominance, which a union cannot undo wrongly): :func:`merge_candidates` applies the cap once on the union.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional, Sequence

import geopandas as gpd
import numpy as np
import shapely

from transitlos.access import core
from transitlos.access.cells import CellStops, compute_cell_stops
from transitlos.scoring.params import DEFAULT, ScoreParams

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable
    from UrbanAccessAnalyzer.csr_network import CsrNetwork
    from pathlib import Path
    from typing import Union

EMPTY = 65535


@dataclass(frozen=True)
class Chunk:
    """One piece of the area: its own geometry and the zone (geometry + buffer) in which it computes cells."""
    key: str
    area: shapely.Geometry     # EPSG:4326
    zone: shapely.Geometry     # EPSG:4326, area buffered by `buffer_m`


def plan_chunks(areas: gpd.GeoDataFrame, reach_m: float, key_col: str = "id", buffer_m: Optional[float] = None) -> list[Chunk]:
    """Chunks from polygons (counties, provinces, H3 cells...), each with a buffer of half the search reach.

    Args:
        areas: Polygons, one per chunk, with a ``key_col`` column.
        reach_m: The search reach (metres), ``Config.max_walk_m``.
        key_col: Column with the chunk key.
        buffer_m: Buffer override (default ``reach_m / 2``).
    """
    buf = reach_m / 2.0 if buffer_m is None else buffer_m
    a = areas.to_crs(4326)
    utm = a.estimate_utm_crs() if len(a) else None
    zones = a.geometry.to_crs(utm).buffer(buf).to_crs(4326) if utm is not None else a.geometry
    return [Chunk(str(k), g, z) for k, g, z in zip(a[key_col], a.geometry, zones)]


def h3_areas(aoi: gpd.GeoDataFrame | shapely.Geometry, resolution: int = 5, key_col: str = "id") -> gpd.GeoDataFrame:
    """Low-resolution H3 cells covering an area, as chunk polygons.

    Args:
        aoi: Area (EPSG:4326 geometry, or a GeoDataFrame).
        resolution: H3 resolution of the chunks (5 is about 250 km2).
        key_col: Name of the key column.
    """
    import h3
    geom = aoi.to_crs(4326).union_all() if isinstance(aoi, gpd.GeoDataFrame) else aoi
    cells = set()
    for poly in (geom.geoms if hasattr(geom, "geoms") else [geom]):
        cells |= set(h3.geo_to_cells(shapely.geometry.mapping(poly), resolution))
    rows = [(c, shapely.Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(c)])) for c in sorted(cells)]
    return gpd.GeoDataFrame({key_col: [r[0] for r in rows]}, geometry=[r[1] for r in rows], crs=4326)


def chunk_candidates(net: CsrNetwork, lat: np.ndarray, lon: np.ndarray, prof: core.Profiles, cfg: core.Config = core.Config(), params: ScoreParams = DEFAULT, resolution: int = 10,
                     max_snap_m: float = 1000.0, station_ids: Optional[np.ndarray] = None, reach: Optional[np.ndarray] = None, limit: object = None) -> CellStops:
    """One chunk: the candidate stations of every cell of its (cropped) street network, BEFORE the cap (floors and dominance applied).

    Args:
        net: Street network of the chunk zone (``CsrNetwork``).
        lat: Latitudes of the stations inside the zone.
        lon: Longitudes of the stations inside the zone.
        prof: Profiles of those stations (same order).
        cfg: Caps and floors; the cap is lifted here (``K = Kcand``) and applied by :func:`merge_candidates`.
        params: Scoring parameters.
        resolution: H3 resolution of the cells.
        max_snap_m: Stations farther than this from a street are not used.
        station_ids: Global station index of each station of this chunk (so the parts of several chunks can be merged); default 0..n-1.
        reach: Optional float32 search reach per station of this chunk (metres).
        limit: Optional longest straight line to a street of every cell (see :func:`compute_cell_stops`).
    """
    res = compute_cell_stops(net, lat, lon, prof, replace(cfg, K=cfg.Kcand, new_rules=0), params, resolution, max_snap_m, reach=reach, limit=limit)
    if station_ids is not None:
        ids = np.asarray(station_ids, dtype=np.int32)
        res.station = np.where(res.station >= 0, ids[np.clip(res.station, 0, None)], -1).astype(np.int32)
    return res


def merge_candidates(parts: Sequence[CellStops], prof: core.Profiles, cfg: core.Config = core.Config(), params: ScoreParams = DEFAULT,
                     cells: Optional[np.ndarray] = None) -> CellStops:
    """Union of the candidate lists of several chunk runs per cell, then the cap once (the shortest distance per station counts).

    Args:
        parts: Results of :func:`chunk_candidates` (global station ids) of every chunk whose zone contains the cells.
        prof: Profiles of ALL stations (global ids).
        cfg: Caps and floors of the final result.
        params: Scoring parameters.
        cells: Cells to return (uint64 H3 ids), e.g. the chunk's own cells; default every cell found.
    """
    cs, ss, ds = [], [], []
    for p in parts:
        n = p.station.shape[1]
        cs.append(np.repeat(p.cells, n)); ss.append(p.station.ravel()); ds.append(p.dist.ravel())
    cell = np.concatenate(cs); st = np.concatenate(ss); di = np.concatenate(ds)
    ok = st >= 0
    if cells is not None:
        ok &= np.isin(cell, cells)
    cell, st, di = cell[ok], st[ok], di[ok]
    order = np.argsort(cell, kind="stable")
    cell, st, di = cell[order], st[order], di[order]
    out_cells, first = np.unique(cell, return_index=True)
    counts = np.diff(np.r_[first, len(cell)])
    width = int(counts.max()) if len(counts) else 1
    slot = np.arange(len(cell)) - np.repeat(first, counts)
    row = np.repeat(np.arange(len(out_cells)), counts)
    in_st = np.full((len(out_cells), width), -1, dtype=np.int32); in_di = np.full((len(out_cells), width), EMPTY, dtype=np.uint16)
    in_st[row, slot] = st; in_di[row, slot] = di
    ost, od, of, ocr = core.cap_cells(in_st, in_di, prof, cfg, params)
    stats = {"parts": len(parts), "cells": int(len(out_cells)), "width": width}
    return CellStops(out_cells, ost, od, of, ocr, stats)


def take_profiles(prof: core.Profiles, idx: np.ndarray) -> core.Profiles:
    """The profiles of the stations ``idx`` (the stations inside a chunk's zone), in that order."""
    idx = np.asarray(idx, dtype=np.int64)
    return core.Profiles(prof.mode[idx], prof.h[idx], prof.v[idx])


def save_part(part: CellStops, path: Union[str, Path]) -> None:
    """Write a chunk's candidate lists (global station ids) as a parquet file: ``cells`` (uint64) and the ``station_<k>`` / ``dist_<k>`` columns."""
    import pandas as pd

    df = pd.DataFrame({"cell": part.cells})
    for k in range(part.station.shape[1]):
        df[f"station_{k}"] = part.station[:, k]
        df[f"dist_{k}"] = part.dist[:, k]
    df.to_parquet(path)


def load_part(path: Union[str, Path], keep: Optional[Callable] = None) -> CellStops:
    """Read a file written by :func:`save_part` (flags and statistics are not kept).

    Args:
        path: The parquet file.
        keep: Optional ``f(cells) -> cells``: only these cells are kept, column by column, so a big part of which few cells are needed takes little memory.
    """
    import pyarrow.parquet as pq

    f = pq.ParquetFile(path)
    n = sum(c.startswith("station_") for c in f.schema_arrow.names)
    cells = f.read(columns=["cell"])["cell"].to_numpy().astype(np.uint64)
    sel = np.flatnonzero(np.isin(cells, keep(cells))) if keep is not None else slice(None)
    cells = cells[sel]
    st = np.empty((len(cells), n), np.int32)
    di = np.empty((len(cells), n), np.uint16)
    for k in range(n):
        t = f.read(columns=[f"station_{k}", f"dist_{k}"])
        st[:, k] = t[f"station_{k}"].to_numpy()[sel]
        di[:, k] = t[f"dist_{k}"].to_numpy()[sel]
    z = np.zeros(len(cells), np.uint8)
    return CellStops(cells, st, di, z, z.copy(), {})


def zones_containing(chunks: Sequence["Chunk"], cells_lonlat: np.ndarray) -> list:
    """For each chunk, the indices of the points (lon, lat rows) that lie in its zone."""
    return [np.flatnonzero(shapely.contains_xy(c.zone, cells_lonlat[:, 0], cells_lonlat[:, 1])) for c in chunks]
