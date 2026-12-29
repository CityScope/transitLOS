"""The hexagons of the "more transit / more housing" borders of a map in one small file, read whole by the page (``frontend/potcells.js``)."""
from __future__ import annotations

from typing import Union
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import geopandas as gpd

import gzip
import json
from pathlib import Path
from typing import Mapping, Optional, Sequence

import numpy as np
import pandas as pd

#: the columns of a city's file: the density of its curve, that of the hexagon itself, its people, the baked scores and the share of the hexagon that takes no housing
CITY_COLUMNS = ("density", "own_density", "population", "level_of_service", "level_of_service_literature", "unbuildable_share")


def area_of(cells: Sequence[str], areas: gpd.GeoDataFrame) -> np.ndarray:
    """The ``GEOID`` of the area of ``areas`` (a GeoDataFrame in degrees) the centre of every hexagon lies in, None outside them."""
    import h3
    import shapely

    at = np.array([h3.cell_to_latlng(c) for c in cells])
    out = np.full(len(at), None, object)
    point, area = shapely.STRtree(areas.geometry.to_numpy()).query(shapely.points(at[:, 1], at[:, 0]), predicate="within")
    out[point] = areas["GEOID"].astype(str).to_numpy(object)[area]
    return out


def _short(name: str, v: np.ndarray) -> np.ndarray:
    """People and densities with three figures, the scores with one decimal, the shares with two: what the rule can tell apart, in half the bytes."""
    if "population" in name or "density" in name:
        unit = 10.0 ** (np.floor(np.log10(np.maximum(np.abs(v), 1e-3))) - 2)
        return (np.round(v / unit) * unit).astype(np.float32)
    return np.round(v, 1 if name.startswith("level_of_service") else 2).astype(np.float32)


def write(path: Union[str, Path], cells: pd.DataFrame, columns: Sequence[str], areas: Optional[Mapping[str, object]] = None) -> int:
    """Writes the inhabited hexagons: a count and the number of area levels (uint32), the H3 ids (uint64), one float32 column per name of ``columns`` (missing: 0), then for every level of ``areas`` the area
    of each hexagon (uint16 or uint32 as the level needs: its place in the list of ids, from 1; 0: none), and the lists as JSON ``[[level, bytes per number, [ids]], ...]`` with their length (uint32) at the end; gzipped.

    Args:
        path: The file (``markers.bin.gz``).
        cells: ``h3_cell``, ``population`` and ``columns``.
        columns: The columns, in the order the page is told.
        areas: ``{level: areas with GEOID and geometry}``: the coarse census levels of the map, which the potential marks as a whole.

    Returns:
        The number of hexagons.
    """
    d = cells[pd.to_numeric(cells["population"], errors="coerce") > 0].drop_duplicates("h3_cell")
    ids = np.array([int(c, 16) for c in d["h3_cell"]], np.uint64)
    raw = np.array([len(d), len(areas or {})], np.uint32).tobytes() + ids.tobytes()
    raw += b"".join(_short(c, pd.to_numeric(d[c], errors="coerce").fillna(0).to_numpy(float)).tobytes() if c in d else np.zeros(len(d), np.float32).tobytes() for c in columns)
    lists = []
    for level, g in (areas or {}).items():
        of = pd.Categorical(area_of(d["h3_cell"], g))
        kind = np.uint16 if len(of.categories) < 65535 else np.uint32
        raw += b"\0" * (-len(raw) % 4) + (of.codes.astype(np.int64) + 1).astype(kind).tobytes()
        lists.append([level, kind().nbytes, of.categories.tolist()])
    if lists:
        text = json.dumps(lists, separators=(",", ":")).encode()
        raw += text + np.uint32(len(text)).tobytes()
    Path(path).write_bytes(gzip.compress(raw, 9, mtime=0))
    return len(d)
