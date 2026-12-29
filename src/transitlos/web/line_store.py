"""The routes' shapes of an area (``routes/lines.json``) in a compact form: ``{"v": 2, "l": [[route, [x0, y0, dx, dy, ...]], ...]}``, coordinates in 1e-5 degrees, each point as the step from
the one before. A third of the GeoJSON to download; ``edit.js`` turns it back into features."""
from __future__ import annotations

from typing import Union

import json
from pathlib import Path

SCALE = 1e5


def pack_lines(fc: dict) -> dict:
    """GeoJSON (LineString features with property ``r``) -> the compact form."""
    out = []
    for f in fc["features"]:
        x0 = y0 = 0; flat = []
        for lon, lat in f["geometry"]["coordinates"]:
            x, y = round(lon * SCALE), round(lat * SCALE)
            if flat and x == x0 and y == y0:
                continue
            flat += [x - x0, y - y0]; x0, y0 = x, y
        out.append([f["properties"]["r"], flat])
    return {"v": 2, "l": out}


def unpack_lines(j: dict) -> dict:
    """The compact form (or a GeoJSON, left as it is) -> GeoJSON."""
    if j.get("v") != 2:
        return j
    feats = []
    for r, flat in j["l"]:
        x = y = 0; c = []
        for i in range(0, len(flat), 2):
            x += flat[i]; y += flat[i + 1]; c.append([round(x / SCALE, 5), round(y / SCALE, 5)])
        feats.append({"type": "Feature", "properties": {"r": r}, "geometry": {"type": "LineString", "coordinates": c if len(c) > 1 else c * 2}})
    return {"type": "FeatureCollection", "features": feats}


def read_lines(path: Union[str, Path]) -> dict:
    p = Path(path)
    return unpack_lines(json.loads(p.read_text())) if p.is_file() else {"type": "FeatureCollection", "features": []}


def write_lines(path: Union[str, Path], fc: dict) -> None:
    Path(path).write_text(json.dumps(pack_lines(fc), separators=(",", ":")))
