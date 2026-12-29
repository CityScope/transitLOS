"""Which H3 cells of an area get a level of service, and how far in a straight line they may be from a street.

    limit = LandCells.of_area(bounds, water, inhabited, resolution=11)      # water: polygons of lakes, rivers and the sea (pygeofeatures.landuse)
    compute_cell_stops(net, ..., limit=limit)

A cell a street touches always counts; one without a street counts up to ``BUILT_M`` from the nearest one if it has a built area or residents, else up to ``OPEN_M``. A cell in a
water body never counts: the centre in the water, or, for a cell with a built area, at least ``WET_SHARE`` of it.
"""
from __future__ import annotations

from typing import Iterable, Optional, Sequence

import numpy as np

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry
    from pathlib import Path
    from typing import Union

BUILT_M = 500.0      # longest straight line to a street of a cell with a built area
OPEN_M = 100.0       # and of one without
WET_SHARE = 0.7      # a cell with a built area is in the water from this share of its area on


def _inside(cells: np.ndarray, sorted_ids: np.ndarray) -> np.ndarray:
    k = np.searchsorted(sorted_ids, cells)
    k[k >= len(sorted_ids)] = 0
    return sorted_ids[k] == cells if len(sorted_ids) else np.zeros(len(cells), bool)


def water_of(files: Iterable, bounds: Sequence[float]) -> np.ndarray:
    """The polygons (WGS84) of the lakes, rivers and sea that reach into ``bounds``, from files with a ``kind`` (``pygeofeatures.landuse``)."""
    import geopandas as gpd

    out = [np.zeros(0, object)]
    for f in files:
        g = gpd.read_parquet(f, bbox=tuple(bounds), columns=["kind", "geometry"])
        out.append(np.asarray(g.geometry[g["kind"].isin(("water", "sea"))].values))
    return np.concatenate(out)


def polygon_cells(polygons: Iterable[BaseGeometry], resolution: int) -> np.ndarray:
    """Sorted cells (uint64) whose centre lies in one of the polygons (WGS84)."""
    import pyarrow as pa
    import shapely
    from h3ronpy import ContainmentMode
    from h3ronpy.vector import wkb_to_cells

    g = shapely.get_parts(shapely.make_valid(np.asarray(polygons)))
    g = g[(shapely.get_type_id(g) == 3) & ~shapely.is_empty(g)]
    if not len(g):
        return np.zeros(0, np.uint64)
    c = wkb_to_cells(pa.array(shapely.to_wkb(g), pa.binary()), resolution, flatten=True, containment_mode=ContainmentMode.ContainsCentroid)
    return np.unique(np.asarray(pa.array(c).to_numpy(zero_copy_only=False), dtype=np.uint64))


def covered_cells(polygons: Iterable[BaseGeometry], cells: np.ndarray, resolution: int, share: float = WET_SHARE) -> np.ndarray:
    """Those of the ``cells`` (uint64) of which the polygons (WGS84) cover at least ``share``, measured on their 49 parts two resolutions finer."""
    import shapely
    from h3ronpy import change_resolution

    cells, parts = np.unique(np.asarray(cells, np.uint64)), [np.zeros(0, np.uint64)]
    g = shapely.get_parts(shapely.make_valid(np.asarray(polygons)))
    for i in range(0, len(g), 2000):                      # some polygons at a time: the sea has millions of parts, only those of the cells asked for are kept
        fine = polygon_cells(g[i:i + 2000], resolution + 2)
        parts.append(fine[_inside(np.asarray(change_resolution(fine, resolution)).astype(np.uint64), cells)] if len(fine) else fine)
    parent = np.asarray(change_resolution(np.unique(np.concatenate(parts)), resolution)).astype(np.uint64)
    c, n = np.unique(parent, return_counts=True)
    return c[n >= share * 49]


class LandCells:
    """``limit(cells) -> metres``: the longest straight line to a street of each cell, -1 for a cell in the water."""

    def __init__(self, built: np.ndarray, water_centre: np.ndarray, water_most: np.ndarray) -> None:
        self.built, self.water_centre, self.water_most = (np.unique(np.asarray(x, np.uint64)) for x in (built, water_centre, water_most))

    @classmethod
    def of_area(cls, bounds: Sequence[float], water: Iterable[BaseGeometry], inhabited: Optional[np.ndarray] = None, resolution: int = 11, cache_dir: Optional[Union[str, Path]] = None) -> "LandCells":
        """From the buildings of the GlobalBuildingAtlas in the box ``bounds`` (west, south, east, north), the ``inhabited`` cells (uint64) and the polygons of the ``water``."""
        import shapely
        from pygeofeatures.buildings.worldwide.gba import built_cells

        built = built_cells(tuple(bounds), resolution, cache_dir)
        if inhabited is not None:
            built = np.union1d(built, np.asarray(inhabited, np.uint64))
        w = shapely.make_valid(np.asarray(water))
        w = shapely.intersection(w[shapely.intersects(w, shapely.box(*bounds))], shapely.box(*bounds))
        return cls(built, polygon_cells(w, resolution), covered_cells(w, built, resolution))

    def __call__(self, cells: np.ndarray) -> np.ndarray:
        cells = np.asarray(cells, np.uint64)
        built = _inside(cells, self.built)
        out = np.where(built, BUILT_M, OPEN_M)
        out[np.where(built, _inside(cells, self.water_most), _inside(cells, self.water_centre))] = -1.0
        return out
