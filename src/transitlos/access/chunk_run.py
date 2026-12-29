"""The unit-by-unit  run (counties, provinces ...) on top of ``chunks``: candidate lists of every unit, then the merge across neighbours.

    zone = unit zone (unit + buffer = half the maximum reach, ``chunks.plan_chunks``)
    part = unit_part(net, lat, lon, prof, zone, cfg, params, station_ids=ids, reach=reach)   # one process per unit; its street network covers the zone
    chunks.save_part(part, folder / "scoring" / "part.parquet")
    merged = merge_unit(own_area, own_key, parts_of_all_units, prof_all, cfg, params)        # after every unit has run: union per cell, one cap, own cells only

``lat``/``lon``/``prof`` are those of ALL stations of the study (global ids = row numbers); the unit takes the stations inside its zone. A cell computed by two
units (one in the buffer of the other) keeps the union of both candidate lists, so every pair of cell and station up to the full reach apart is seen by one of them.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np
import shapely

from transitlos.access import chunks, core
from transitlos.access.cells import CellStops
from transitlos.scoring.params import DEFAULT, ScoreParams

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry
    from UrbanAccessAnalyzer.csr_network import CsrNetwork
    from pathlib import Path
    from typing import Sequence
    from typing import Union
    import pandas as pd


def stations_in(zone: BaseGeometry, lat: np.ndarray, lon: np.ndarray, margin_deg: float = 0.0) -> np.ndarray:
    """Indices of the stations inside ``zone`` (shapely, lon/lat), optionally widened by ``margin_deg``."""
    z = zone.buffer(margin_deg) if margin_deg else zone
    return np.flatnonzero(shapely.contains_xy(z, np.asarray(lon, float), np.asarray(lat, float)))


def unit_part(net: CsrNetwork, lat: np.ndarray, lon: np.ndarray, prof: core.Profiles, zone: BaseGeometry, cfg: core.Config = core.Config(), params: ScoreParams = DEFAULT, resolution: int = 10,
              reach: Optional[np.ndarray] = None, max_snap_m: float = 1000.0, limit: object = None) -> CellStops:
    """The candidate lists (before the cap, global station ids) of one unit.

    Args:
        net: Street network of the unit's zone.
        lat: Latitudes of ALL stations.
        lon: Longitudes of ALL stations.
        prof: Profiles of ALL stations.
        zone: The unit's area plus its buffer (shapely, lon/lat).
        cfg: Configuration (the cap is lifted here, applied by :func:`merge_unit`).
        params: Scoring parameters.
        resolution: H3 resolution of the cells.
        reach: Optional search reach per station of ALL stations (metres).
        max_snap_m: Stations farther than this from a street are not used.
        limit: Optional longest straight line to a street of every cell (:func:`transitlos.access.cells.compute_cell_stops`).
    """
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    ids = stations_in(zone, lat, lon)
    if len(ids) == 0:
        z = np.zeros(0, np.uint8)
        return CellStops(np.zeros(0, np.uint64), np.zeros((0, 1), np.int32), np.zeros((0, 1), np.uint16), z, z.copy(), {"stations": 0})
    return chunks.chunk_candidates(net, lat[ids], lon[ids], chunks.take_profiles(prof, ids), cfg, params, resolution, max_snap_m, station_ids=ids,
                                   reach=None if reach is None else np.ascontiguousarray(np.asarray(reach, np.float32)[ids]), limit=limit)


def own_cells(cells: np.ndarray, area: BaseGeometry) -> np.ndarray:
    """The H3 cells (uint64) whose centre lies in ``area`` (shapely, lon/lat)."""
    import h3

    ll = np.array([h3.cell_to_latlng(f"{int(c):x}")[::-1] for c in cells], float).reshape(-1, 2)
    return cells[shapely.contains_xy(area, ll[:, 0], ll[:, 1])]


MERGE_CELLS = 250_000   # cells merged at once


def merge_unit(area: BaseGeometry, parts: Dict[str, Tuple[object, CellStops]], prof: core.Profiles, cfg: core.Config = core.Config(), params: ScoreParams = DEFAULT) -> CellStops:
    """The final stations of the cells inside ``area``: the union of the candidate lists of every unit whose zone contains them, then the cap once.

    Args:
        area: The unit's own area (shapely, lon/lat); only its cells are returned.
        parts: ``{unit key: (zone, part)}`` of every unit whose zone meets ``area`` (the unit itself included).
        prof: Profiles of ALL stations.
        cfg: Final caps and floors.
        params: Scoring parameters.
    """
    near = [p for z, p in parts.values() if z.intersects(area) and len(p.cells)]
    cells = own_cells(np.unique(np.concatenate([p.cells for p in near])), area) if near else np.zeros(0, np.uint64)
    if not len(cells):   # no station within reach of the unit
        z = np.zeros(0, np.uint8)
        return CellStops(cells, np.zeros((0, 1), np.int32), np.zeros((0, 1), np.uint16), z, z.copy(), {"parts": len(near), "cells": 0, "width": 0})
    if len(cells) <= MERGE_CELLS:
        return chunks.merge_candidates(near, prof, cfg, params, cells=cells)
    out = []   # a cell's result depends on its own candidates only: blocks of cells keep the memory of a big unit bounded
    for a in range(0, len(cells), MERGE_CELLS):
        b = cells[a:a + MERGE_CELLS]
        cut = [CellStops(*(x[k] for x in (p.cells, p.station, p.dist, p.flag, p.cropped)), {}) for p in near for k in [np.isin(p.cells, b)]]
        out.append(chunks.merge_candidates(cut, prof, cfg, params, cells=b))
    width = max(r.station.shape[1] for r in out)
    pad = lambda x, v: np.pad(x, ((0, 0), (0, width - x.shape[1])), constant_values=v)  # noqa: E731
    stats = {"parts": len(near), "cells": int(sum(len(r.cells) for r in out)), "width": max(r.stats["width"] for r in out)}
    return CellStops(np.concatenate([r.cells for r in out]), np.concatenate([pad(r.station, -1) for r in out]), np.concatenate([pad(r.dist, chunks.EMPTY) for r in out]),
                     np.concatenate([r.flag for r in out]), np.concatenate([r.cropped for r in out]), stats)


def run_part(folder: Union[str, Path], stations: pd.DataFrame, prof: core.Profiles, cfg: core.Config, params: ScoreParams = DEFAULT, resolution: int = 10, reach: Optional[np.ndarray] = None,
             limit: object = None) -> CellStops:
    """One unit's part from its folder (``streets`` = the network of the zone, ``aoi.gpkg`` = the zone), written to ``<folder>/scoring/part.parquet``."""
    from pathlib import Path

    import geopandas as gpd
    from UrbanAccessAnalyzer.csr_network import CsrNetwork as Net

    folder = Path(folder)
    (folder / "scoring").mkdir(exist_ok=True)
    zone = gpd.read_file(folder / "aoi.gpkg").to_crs(4326).union_all()
    part = unit_part(Net.load(folder / "streets"), stations.lat.to_numpy(), stations.lon.to_numpy(), prof, zone, cfg, params, resolution, reach, limit=limit)
    chunks.save_part(part, folder / "scoring" / "part.parquet")
    return part


def run_merge(folder: Union[str, Path], folders: Sequence[Union[str, Path]], prof: core.Profiles, cfg: core.Config, params: ScoreParams = DEFAULT, resolution: int = 10) -> dict:
    """The final cells of one unit from the parts of ``folders`` (those with a part whose zone meets the unit): writes ``scoring/cell_stops.parquet``,
    ``scoring/scores_default.parquet`` and ``scoring/run.json``. The unit's own area is ``<folder>/county.gpkg``."""
    import json
    from pathlib import Path

    import geopandas as gpd
    import pandas as pd

    folder = Path(folder)
    area = gpd.read_file(folder / "county.gpkg").to_crs(4326).union_all()
    parts = {}
    for f in map(Path, folders):
        if (f / "scoring" / "part.parquet").exists():
            zone = gpd.read_file(f / "aoi.gpkg").to_crs(4326).union_all()
            if zone.intersects(area):   # only the neighbours, and of them only the cells of this unit
                parts[f.name] = (zone, chunks.load_part(f / "scoring" / "part.parquet", keep=lambda c: own_cells(c, area)))
    res = merge_unit(area, parts, prof, cfg, params)
    los, slot, pidx = core.recompute_cells(res.station, res.dist, prof, params)
    ids = np.array([f"{int(c):x}" for c in res.cells])
    cdf = pd.DataFrame({"h3": ids})
    for k in range(res.station.shape[1]):
        cdf[f"stop_{k}"] = res.station[:, k]
        cdf[f"dist_{k}"] = res.dist[:, k]
    cdf["flag"] = res.flag
    cdf["cropped"] = res.cropped
    out = folder / "scoring"
    cdf.to_parquet(out / "cell_stops.parquet")
    pd.DataFrame({"h3": ids, "los": los, "slot": slot, "profile": pidx}).to_parquet(out / "scores_default.parquet")
    info = {"unit": folder.name, "cells": int(len(ids)), "neighbours": sorted(parts), "resolution": resolution, "config": cfg.__dict__}
    (out / "run.json").write_text(json.dumps(info, indent=1, default=float))
    return info
