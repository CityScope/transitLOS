"""Hexagons without people that the tiles draw: an id and the level of service, in no table and no statistic."""
from __future__ import annotations

from typing import Iterable, Optional

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from geohierarchy.h3_vector import cell_ids, cell_text, parents

SCORES = ("level_of_service", "level_of_service_literature")


def outlines(ids: Iterable[str]) -> np.ndarray:
    """The hexagons of cell ids (EPSG:4326)."""
    import h3

    return np.array([shapely.Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(c)]) for c in ids], object)


def at_resolution(empty: pd.DataFrame, res: int, have: Iterable[str], area: Optional[np.ndarray] = None) -> pd.DataFrame:
    """``h3_cell`` and the scores of the empty cells at a resolution: the mean of the empty ones inside a coarser cell.

    Args:
        empty: ``cell`` (numbers of one resolution) and :data:`SCORES`.
        res: H3 resolution, not finer.
        have: Ids of the cells the table has: they are left out.
        area: Cells (sorted numbers of ``res``) to keep; None: all.
    """
    cols = [c for c in SCORES if c in empty]
    if not len(empty):
        return pd.DataFrame(columns=["h3_cell", *cols])
    t = empty.assign(cell=parents(empty["cell"].to_numpy(np.uint64), res)).groupby("cell", as_index=False)[cols].mean()
    t = t[~t["cell"].isin(cell_ids(pd.Series(have, dtype=object)) if len(have) else [])]
    if area is not None:
        t = t[t["cell"].isin(area)]
    return pd.DataFrame({"h3_cell": cell_text(t["cell"].to_numpy(np.uint64)).astype(object), **{c: t[c].to_numpy(np.float32) for c in cols}})


def add(level: gpd.GeoDataFrame, empty: Optional[pd.DataFrame], res: int) -> gpd.GeoDataFrame:
    """The hexagons of a level with the empty ones after them; their other columns have no value."""
    if empty is None or not len(empty):
        return level
    new = at_resolution(empty, res, level["h3_cell"].astype(str).tolist())
    new = gpd.GeoDataFrame(new[[c for c in new if c in level]].assign(**{level.geometry.name: outlines(new["h3_cell"])}), geometry=level.geometry.name, crs=4326).to_crs(level.crs)
    return pd.concat([level, new], ignore_index=True) if len(new) else level
