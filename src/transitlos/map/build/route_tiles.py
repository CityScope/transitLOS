"""The route lines of a nation-wide map as vector tiles, so a move of the map reads the lines of the view and never a whole region's file.

The chunk files stay beside them, light (joined and thinned lines), for the card of one line, which needs its whole shape."""
from __future__ import annotations

from typing import Union

import json
from pathlib import Path

import geopandas as gpd
import shapely

from .route_layer import ROUTE_MODE_MIN_ZOOM

LAYER = "routes"
MAX_ZOOM = 13          # a tile unit is under 1 m there: closer views draw the same tiles larger
TOLERANCE = 1.5e-5     # degrees (~1.5 m): thinner than any drawn line


def _light(features: list) -> gpd.GeoDataFrame:
    """The features with their pieces joined end to end and the points that change nothing left out."""
    geom = shapely.from_geojson([json.dumps(f["geometry"]) for f in features])
    geom = shapely.set_precision(shapely.simplify(shapely.line_merge(geom), TOLERANCE), 1e-5, mode="pointwise")
    g = gpd.GeoDataFrame([f["properties"] for f in features], geometry=geom, crs=4326)
    return g[~g.geometry.is_empty]


def add_straight(map_dir: Union[str, Path], straight: dict) -> int:
    """The lines without a shape (``{region: frame with route_label, mode, color}``, stops joined by straight lines) go to the regions' files with ``straight``: the card of a line shows them, the
    map does not. Can be run again."""
    n = 0
    for name, g in straight.items():
        f = Path(map_dir) / "routes_chunks" / f"{name}.json"
        f.parent.mkdir(exist_ok=True)      # a country whose feeds have no shape at all
        c = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"type": "FeatureCollection", "features": [], "styles": {}}
        c["features"] = [x for x in c["features"] if not x["properties"].get("straight")]
        geom = shapely.set_precision(g.geometry.to_numpy(), 1e-5, mode="pointwise")
        for q, label, mode, color in zip(geom, g["route_label"], g["mode"], g["color"]):
            if not q.is_empty:
                c["features"].append({"type": "Feature", "geometry": json.loads(shapely.to_geojson(q)), "properties": {"route_label": str(label), "mode": mode, "color": color, "straight": 1}})
                n += 1
        f.write_text(json.dumps(c, separators=(",", ":")), encoding="utf-8")
    return n


def write_route_tiles(map_dir: Union[str, Path]) -> dict:
    """``tiles/routes.pmtiles`` from the files of ``routes_chunks``, which are rewritten light; -> what the page needs to draw them. Can be run again on a built map."""
    import pandas as pd
    from freestiler import freestile

    d, frames, styles = Path(map_dir), [], {}
    for f in sorted((d / "routes_chunks").glob("*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        rest = [x for x in c["features"] if x["properties"].get("straight")]
        c["features"] = [x for x in c["features"] if not x["properties"].get("straight")]
        if not c["features"]:
            continue
        g = _light(c["features"])
        frames.append(g)
        for k, v in (c.get("styles") or {}).items():
            styles.setdefault(k, v)
        c["features"] = [{"type": "Feature", "geometry": json.loads(shapely.to_geojson(q)), "properties": p} for q, p in zip(g.geometry, g.drop(columns="geometry").to_dict("records"))] + rest
        f.write_text(json.dumps(c, separators=(",", ":")), encoding="utf-8")
    lines = pd.concat(frames, ignore_index=True).explode(index_parts=False, ignore_index=True)
    (d / "tiles").mkdir(exist_ok=True)
    low = min(ROUTE_MODE_MIN_ZOOM.values())
    freestile(lines, d / "tiles" / "routes.pmtiles", layer_name=LAYER, min_zoom=low, max_zoom=MAX_ZOOM, generate_ids=False, quiet=True)
    return {"url": "pmtiles://tiles/routes.pmtiles/{z}/{x}/{y}", "layer": LAYER, "minzoom": low, "maxzoom": MAX_ZOOM, "bounds": [float(x) for x in lines.total_bounds], "styles": styles}
