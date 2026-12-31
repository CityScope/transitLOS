"""Resolution (high, medium, low, very low) of the native units of a column: the rule of ``geohierarchy.resolution`` for each polygon, summarised by people."""
from __future__ import annotations

import logging
import re
from typing import Dict, Iterable, List, Mapping, Optional

import geopandas as gpd
import numpy as np
from geohierarchy.resolution import HIGH, MEDIUM, NAMES

log = logging.getLogger(__name__)
#: Units of about a hectare or less, or of one cell of 1 km2: high by the area limits of the rule.
SMALL_UNITS = {"100mgrid", "building", "osmpolygon", "h3cell", "1kmgrid", "transaction"}
#: Names of one level in different sources: the municipality of each country.
MUNICIPAL = ("municipality", "gemeinde", "comuna", "locality", "parish")
#: Names of the census block.
BLOCKS = ("block", "manzana")
#: Unit -> larger unit of the same census that contains it: high when the larger one is.
INSIDE = {"disseminationblock": "disseminationarea", "block": "blockgroup"}


def _plain(level: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(level).lower())


def people_label(labels: np.ndarray, people: Optional[np.ndarray] = None) -> Optional[int]:
    """The label that at least half of the people have, or a better one.

    Args:
        labels: Label per polygon.
        people: Residents per polygon; None = polygons count the same.
    """
    w = np.ones(len(labels)) if people is None else np.where(np.isfinite(people), people, 0.0)
    if not w.sum() > 0:
        return None
    return next(k for k in sorted(NAMES, reverse=True) if w[labels >= k].sum() >= w.sum() / 2)


def level_labels(census_by_level: Optional[Mapping[str, gpd.GeoDataFrame]]) -> Dict[str, int]:
    """Label of every census level that has polygons: ``{level: label}``."""
    out: Dict[str, int] = {}
    for level, frame in (census_by_level or {}).items():
        if "geometry" not in getattr(frame, "columns", ()) or not len(frame):
            continue
        try:
            from pycensus.land import urbanization

            people = frame["population"].to_numpy(float) if "population" in frame.columns else None
            label = people_label(urbanization.polygon_resolution(gpd.GeoDataFrame(geometry=frame.geometry.to_numpy(), crs=frame.crs)), people)
        except (ImportError, OSError, ValueError) as exc:   # the grid of urban cells could not be read
            log.warning("no resolution of %s: %s", level, exc)
            continue
        if label is not None:
            out[level] = label
    return out


def match(level: str, known: Mapping[str, object]) -> Optional[object]:
    """The entry of ``known`` (by level name) for a unit, whatever its spelling: "census section" is the level "section"."""
    name, plain = _plain(level), {_plain(k): v for k, v in known.items()}
    if name in plain:
        return plain[name]
    for names in (MUNICIPAL, BLOCKS):
        if name in names:
            return next((plain[m] for m in names if m in plain), None)
    return next((v for k, v in plain.items() if len(k) > 4 and name.endswith(k)), None)


def label_of(native_levels: Iterable[str], labels: Mapping[str, int]) -> Optional[int]:
    """The worst label of the native units of a column; None if one of them is unknown.

    Args:
        native_levels: Units of the column's sources.
        labels: Labels of the levels with polygons (:func:`level_labels`) and of other units.
    """
    found: List[int] = []
    for level in native_levels:
        name = _plain(level)
        value = HIGH if name in SMALL_UNITS else match(level, labels)
        if value is None and name in INSIDE and match(INSIDE[name], labels) == HIGH:
            value = HIGH
        if value is None:
            return None
        found.append(value)
    return min(found) if found else None


def cell_labels(cells: Iterable[str], polygons: gpd.GeoDataFrame) -> np.ndarray:
    """Label of the polygon that holds the centre of each H3 cell (-1 outside)."""
    import h3
    from pycensus.land import urbanization

    p = gpd.GeoDataFrame(geometry=polygons.geometry.to_numpy(), crs=polygons.crs)
    label = urbanization.polygon_resolution(p)
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    points = gpd.GeoDataFrame(geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326).to_crs(p.crs)
    j = points.sjoin(p, predicate="within")
    j = j[~j.index.duplicated()]
    out = np.full(len(points), -1, np.int8)
    out[j.index.to_numpy()] = label[j["index_right"].to_numpy()]
    return out


def column_labels(rows: Iterable[dict]) -> Dict[str, int]:
    """Label of every column of the metadata rows.

    A column with a stated unit but no label counts as very low: nothing shows that it is
    better. Columns without a stated unit are not in the result. The names ``<prefix>*`` give the label of a source: that of most of its columns.
    """
    code = {name: k for k, name in NAMES.items()}
    out: Dict[str, int] = {}
    prefixes: Dict[str, List[int]] = {}
    for row in rows:
        value = code.get(str(row.get("resolution") or ""))
        if value is None:
            if not row.get("native_levels"):
                continue
            value = 0
        out[row["column"]] = value
        prefixes.setdefault(row["column"].split("_")[0] + "_", []).append(value)
    for prefix, values in prefixes.items():
        out[prefix + "*"] = max(set(values), key=values.count)
    return out


def fine_columns(columns: Iterable[str], labels: Optional[Mapping[str, int]], minimum: int = MEDIUM) -> List[str]:
    """The columns of at least medium resolution, or whose resolution is not known.

    Args:
        columns: Column names.
        labels: :func:`column_labels`; a column without a label takes that of its source prefix.
        minimum: Lowest label.
    """
    known = labels or {}
    return [c for c in columns if known.get(c, known.get(c.split("_")[0] + "_*", HIGH)) >= minimum]


def label_rows(rows: Iterable[dict], labels: Mapping[str, int]) -> None:
    """Sets ``resolution`` ("high" ... "very low", "" if unknown) of the metadata rows."""
    for row in rows:
        value = label_of(row.get("native_levels") or [], labels)
        row["resolution"] = "" if value is None else NAMES[value]
