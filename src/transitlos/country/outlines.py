"""The shapes a nation-wide page needs without its tiles: which unit and municipality the map centre is in (the area selector of the top bar) and the contours of the UN metropolitan areas and urban cores.

``stats_chunks/outlines/county.json.gz``    ``{unit id: {"b": bounding box, "c": a point inside, "r": outer rings}}`` of every processing unit
``stats_chunks/outlines/p_<unit>.json.gz``  the same for the municipalities of a unit
``stats_chunks/outlines/b_<unit>.json.gz``   ``{id: bounding box}`` of the districts and sections of a unit
``stats_chunks/outlines/boxes.json.gz``      ``{"metro" | "core": {id: bounding box}}`` of the UN metropolitan areas and urban cores
``stats_chunks/un_areas.geojson``           the contour of every area of ``metro_map.json`` and ``core_map.json``, with its ``name`` and ``kind`` (``metro`` or ``core``)
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

from .spec import CountrySpec
from .tables import census_frame

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

    from shapely.geometry.base import BaseGeometry

FOLDER = "outlines"
COUNTY_TOLERANCE, PLACE_TOLERANCE, AREA_TOLERANCE = 0.004, 0.0008, 0.0008   # degrees


def _shape(geom: BaseGeometry, tolerance: float) -> dict:
    parts = [p for p in shapely.get_parts(geom.simplify(tolerance)) if p.geom_type == "Polygon"]
    parts.sort(key=lambda p: -p.area)
    c = parts[0].representative_point()
    return {"b": [round(v, 4) for v in geom.bounds], "c": [round(c.x, 4), round(c.y, 4)], "r": [[[round(x, 4), round(y, 4)] for x, y in p.exterior.coords] for p in parts]}


def _dump(shapes: dict, f: Path) -> None:
    f.write_bytes(gzip.compress(json.dumps(shapes, separators=(",", ":")).encode(), 9, mtime=0))


def write_outlines(spec: CountrySpec, codes: list, out: Union[str, Path]) -> int:
    """Writes the outlines of the units ``codes`` and of their municipalities into ``out`` (``stats_chunks``); returns how many municipalities."""
    d = Path(out) / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    units, n = spec.polygons(), 0
    _dump({c: _shape(units.geometry[c], COUNTY_TOLERANCE) for c in codes}, d / "county.json.gz")
    for c in codes:
        t = census_frame(spec, c, spec.levels[2])
        shapes = {str(i): _shape(g, PLACE_TOLERANCE) for i, g in zip(t["GEOID"], t.geometry) if g is not None and not g.is_empty}
        _dump(shapes, d / f"p_{c}.json.gz")
        n += len(shapes)
    return n


def write_boxes(spec: CountrySpec, codes: list, out: Union[str, Path]) -> int:
    """Writes the bounding boxes of the districts, sections and UN areas, for the button of the ranking that moves the map to a row; returns how many. Needs ``metro_map.json`` and ``core_map.json``."""
    from ..map.metro_areas import UN_LEVELS

    d, n, parts = Path(out) / FOLDER, 0, []
    d.mkdir(parents=True, exist_ok=True)
    edges = {"minx": "min", "miny": "min", "maxx": "max", "maxy": "max"}
    listed = lambda t: {str(i): [round(v, 4) for v in row] for i, row in zip(t.index, t[list(edges)].to_numpy().tolist())}   # noqa: E731
    for c in codes:
        t = census_frame(spec, c, spec.levels[3])
        ids = t["GEOID"].astype(str)
        b = t.geometry.bounds.assign(section=ids.to_numpy(), muni=spec.parent_of(ids, "municipality", t).astype(str).to_numpy())
        b = b[b["minx"].notna()]
        boxes = listed(b.set_index("section"))
        if "district" in spec.section_digits:
            district = pd.Series(spec.parent_of(b["section"], "district", t.loc[b.index])).astype(str).to_numpy()
            boxes.update(listed(b.groupby(district)[list(edges)].agg(edges)))
        _dump(boxes, d / f"b_{c}.json.gz")
        n += len(boxes)
        parts.append(b)
    b, areas = pd.concat(parts, ignore_index=True), {}
    for kind, (file, _, unit) in UN_LEVELS.items():
        f = Path(out) / file
        m = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        areas[kind] = listed(b.groupby(b[unit].map(m.get(unit, {})))[list(edges)].agg(edges))
        n += len(areas[kind])
    _dump(areas, d / "boxes.json.gz")
    return n


def write_un_contours(spec: CountrySpec, codes: list, out: Union[str, Path]) -> int:
    """Writes ``un_areas.geojson`` from the municipalities (metropolitan areas) and the sections (urban cores) the areas are made of; returns how many areas."""
    from ..map.metro_areas import UN_LEVELS, metro_lines_geojson

    features, level_of = [], {"muni": spec.levels[2], "section": spec.levels[3]}
    for kind, (file, _, unit) in UN_LEVELS.items():
        f = Path(out) / file
        m = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        if not m.get("areas"):
            continue
        parts = []
        for c in codes:
            t = census_frame(spec, c, level_of[unit])[["GEOID", "geometry"]]
            t = t.assign(area=t["GEOID"].astype(str).map(m[unit]))
            parts.append(t[t["area"].notna()])
        t = pd.concat(parts, ignore_index=True)
        g = gpd.GeoDataFrame({"area": list(t["area"])}, geometry=shapely.make_valid(t["geometry"].to_numpy()), crs=4326)
        g = g.dissolve("area").reset_index()
        g["geometry"] = [shapely.union_all([shapely.Polygon(p.exterior) for p in shapely.get_parts(x) if p.geom_type == "Polygon"]) for x in g.geometry]   # no inner rings: slivers between the parts
        g["name"] = g["area"].map(m["areas"])
        for f in metro_lines_geojson(g, "name", AREA_TOLERANCE)["features"]:
            f["properties"]["kind"] = kind
            features.append(f)
    (Path(out) / "un_areas.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(features)
