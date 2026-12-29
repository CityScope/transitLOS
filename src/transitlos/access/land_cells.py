"""Which H3 cells of an area get a level of service, and how far in a straight line they may be from a street.

    limit = LandCells.of_area(bounds, water, inhabited, stations, resolution=11)      # water: polygons of lakes, rivers and the sea (pygeofeatures.landuse)
    compute_cell_stops(net, ..., limit=limit)

The map shows every cell within ``NEAR_BUILT_M`` of a built area or residents, within ``NEAR_STOP_M`` of a station, or on land where building is allowed (``LandCells.shown``). A cell a street touches always
has a level of service; a shown one without a street has it up to ``BUILT_M`` from the nearest one, any other up to ``OPEN_M``. A cell in a water body never counts: the centre in the water, or, for a cell
with a built area, at least ``WET_SHARE`` of it.
"""
from __future__ import annotations

from typing import Iterable, Optional, Sequence

import numpy as np

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry
    from pathlib import Path
    from typing import Union

BUILT_M = 500.0      # longest straight line to a street of a shown cell
OPEN_M = 100.0       # and of any other
NEAR_BUILT_M = 200.0
NEAR_STOP_M = 800.0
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

    def __init__(self, built: np.ndarray, water_centre: np.ndarray, water_most: np.ndarray, near: Sequence[int] = ()) -> None:
        self.built, self.water_centre, self.water_most = (np.unique(np.asarray(x, np.uint64)) for x in (built, water_centre, water_most))
        near = np.union1d(self.built, np.asarray(near, np.uint64))
        self.shown = near[~self._wet(near)]      # the cells the map shows, sorted

    @classmethod
    def of_area(cls, bounds: Sequence[float], water: Iterable[BaseGeometry], inhabited: Optional[np.ndarray] = None, stations: Optional[tuple] = None, zoned: Iterable[BaseGeometry] = (),
                resolution: int = 11, cache_dir: Optional[Union[str, Path]] = None) -> "LandCells":
        """From the buildings of the GlobalBuildingAtlas around the box ``bounds`` (west, south, east, north).

        Args:
            bounds: The box (degrees).
            water: Polygons of the water.
            inhabited: Cells with residents (uint64).
            stations: ``(latitudes, longitudes)`` of the stations.
            zoned: Polygons of the land where building is allowed.
            resolution: H3 resolution.
            cache_dir: Cache of the buildings.
        """
        import shapely
        from geohierarchy.h3_convolution import dilate
        from h3ronpy.vector import coordinates_to_cells
        from pygeofeatures.buildings.worldwide.gba import built_cells

        built = built_cells(tuple(bounds), resolution, cache_dir)
        if inhabited is not None:
            built = np.union1d(built, np.asarray(inhabited, np.uint64))
        w = shapely.make_valid(np.asarray(water))
        w = shapely.intersection(w[shapely.intersects(w, shapely.box(*bounds))], shapely.box(*bounds))
        near = [dilate(built, NEAR_BUILT_M), polygon_cells(list(zoned), resolution)]
        if stations is not None and len(stations[0]):
            near.append(dilate(np.asarray(coordinates_to_cells(np.asarray(stations[0], float), np.asarray(stations[1], float), resolution)).astype(np.uint64), NEAR_STOP_M))
        return cls(built, polygon_cells(w, resolution), covered_cells(w, built, resolution), np.unique(np.concatenate(near)))

    def _wet(self, cells: np.ndarray) -> np.ndarray:
        return np.where(_inside(cells, self.built), _inside(cells, self.water_most), _inside(cells, self.water_centre))

    def __call__(self, cells: np.ndarray) -> np.ndarray:
        cells = np.asarray(cells, np.uint64)
        out = np.where(_inside(cells, self.shown), BUILT_M, OPEN_M)
        out[self._wet(cells)] = -1.0
        return out
