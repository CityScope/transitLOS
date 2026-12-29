"""A study unit (a county, a province, a district ...) processed with a margin, so its cells see the stops and streets across its border.

    area = prepare_area(folder, unit, reach_m=50000, metric_crs=3035, feed_roots=[gtfs_root], clip=spain_union)   # margin 25 km, chosen from the reach
    keep = cells_inside(cells, unit_geometry)          # the merge of a state or country keeps only the cells whose centre is in the unit

``prepare_area`` writes ``<folder>/<unit_file>`` (the unit itself, EPSG:4326), ``<folder>/aoi.gpkg`` (the unit plus the margin, optionally cut or snapped by the
study) and hard-links the feeds that have stops in the area into ``<folder>/gtfs`` (no copy). Everything specific to a country (block groups, the national
border, the street extract to download) is passed in or done by the caller.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

import geopandas as gpd
import numpy as np

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry


def buffer_for_reach(reach_m: float) -> float:
    """The margin of a unit for a maximum search reach: half of it (a cell and a station up to ``reach_m`` apart are then both inside the zone of one unit; see ``access.chunks``)."""
    return float(reach_m) / 2.0


def halo_of(unit: gpd.GeoDataFrame, halo_m: float, metric_crs: int, clip: Optional[BaseGeometry] = None, snap: Optional[Callable] = None) -> BaseGeometry:
    """The unit plus a margin of ``halo_m`` metres, as a shapely geometry in lon/lat.

    Args:
        unit: The unit's polygons (any CRS).
        halo_m: Margin width in metres, measured in ``metric_crs``.
        metric_crs: EPSG code of an equal-distance or equal-area projection of the country.
        clip: Optional shapely geometry (lon/lat): the margin is cut by it (e.g. the national border, so nothing outside the country is processed).
        snap: Optional ``f(ring) -> geometry`` that replaces the plain margin (e.g. the whole census units that meet it).
    """
    ring = gpd.GeoSeries(unit.to_crs(metric_crs).buffer(halo_m).to_crs(4326).values, crs=4326).union_all()
    if snap is not None:
        ring = snap(ring)
    if clip is not None:
        ring = ring.intersection(clip)
    return ring


def link_feeds(folder: Path, roots: Sequence[Union[str, Path]], area: BaseGeometry) -> list:
    """Hard-link the feed folders of ``roots`` that have stops in ``area`` into ``<folder>/gtfs``; returns the folders linked (existing ones are kept)."""
    from transitlos.transit.feed_select import feeds_for_area

    (folder / "gtfs").mkdir(parents=True, exist_ok=True)
    linked = []
    for d in feeds_for_area(list(roots), area):
        dst = folder / "gtfs" / d.name
        if not dst.exists():
            dst.mkdir()
            for f in d.iterdir():
                if f.is_file():
                    os.link(f, dst / f.name)
        linked.append(dst)
    return linked


def prepare_area(folder: Path, unit: gpd.GeoDataFrame, reach_m: Optional[float], metric_crs: int, feed_roots: Sequence[Union[str, Path]], clip: Optional[BaseGeometry] = None,
                 snap: Optional[Callable] = None, unit_file: str = "county.gpkg", halo_m: Optional[float] = None) -> BaseGeometry:
    """Create the area folder of one unit (see the module docstring); returns the area (unit plus margin) as a shapely geometry in lon/lat.

    Args:
        folder: Area folder (created).
        unit: The unit's polygons.
        reach_m: Maximum search reach of the study (the longest distance from a cell to a station, over all stations): the margin is half of it,
            chosen automatically (``buffer_for_reach``).
        metric_crs: Projection for the margin.
        feed_roots: Folders of feeds to choose from.
        clip: Optional geometry cutting the margin (national border).
        snap: Optional replacement of the plain margin.
        unit_file: Name of the file holding the unit itself.
        halo_m: Margin override in metres (only for a study that does not merge the candidate lists of neighbouring units yet: it then needs the whole reach).
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    unit = unit.to_crs(4326)[["geometry"]]
    unit.to_file(folder / unit_file, driver="GPKG")
    area = halo_of(unit, buffer_for_reach(reach_m) if halo_m is None else halo_m, metric_crs, clip=clip, snap=snap)
    if not (folder / "aoi.gpkg").exists():
        gpd.GeoDataFrame(geometry=[area], crs=4326).to_file(folder / "aoi.gpkg", driver="GPKG")
    link_feeds(folder, feed_roots, area)
    return area


def cells_inside(cells: Sequence[str], geometry: BaseGeometry) -> np.ndarray:
    """True for the H3 cells (hex strings) whose centre lies in ``geometry`` (shapely, lon/lat)."""
    import h3
    import shapely

    pts = np.array([h3.cell_to_latlng(str(c))[::-1] for c in cells], float).reshape(-1, 2)
    return shapely.contains_xy(geometry, pts[:, 0], pts[:, 1])
