"""The data of the map editor of a nation-wide map (``web/frontend/edit.js`` with ``opt.parts``): every line of the country with its stations, and every departure at every station of the scoring pack.

From ``data/editor_routes/<unit>_<feed group>_<kind>.parquet`` (written with the stations: ``run.national``), in ``<map folder>/web/<country>/routes/``, all gzipped: ``routes.json``, ``dep_<tile>.bin``,
``stop_part.bin`` (the unit of each station, an index of ``parts``) and per unit ``lines_<unit>.json`` and ``names_<unit>.json``.
"""
from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

DETOUR = 1.3        # street distance / straight distance, for the stations drawn by the user
TILE_DEG = 0.1


def _gz(path: Path, raw: bytes) -> None:
    path.with_name(path.name + ".gz").write_bytes(gzip.compress(raw, 9, mtime=0))
    path.unlink(missing_ok=True)


def pack_stations(spec: CountrySpec, web: Path) -> np.ndarray:
    """The row of ``stations.parquet`` of every station of the map's pack, which keeps the used ones in the same order, as float32."""
    ll = np.frombuffer(gzip.decompress((Path(web) / "stop_lonlat.bin.gz").read_bytes()), np.float32).reshape(-1, 2)
    xy = pd.read_parquet(spec.scoring / "stations.parquet", columns=["lat", "lon"])[["lon", "lat"]].to_numpy(np.float32)
    used, i = np.empty(len(ll), int), 0
    for j, p in enumerate(ll):
        while xy[i, 0] != p[0] or xy[i, 1] != p[1]:
            i += 1
        used[j] = i
        i += 1
    return used


def write(spec: CountrySpec, out_dir: Union[str, Path]) -> dict:
    """Write the route files of the map editor."""
    from transitlos.access.station_table import EDITOR_KINDS
    from transitlos.transit.profiles import END, START
    from transitlos.web.export import export_routes
    from transitlos.web.line_store import pack_lines, unpack_lines

    web = Path(out_dir) / spec.web
    st = pd.read_parquet(spec.scoring / "stations.parquet")[["lat", "lon"]]     # their exact place is what the departures are joined by
    used = pack_stations(spec, web)
    lat, lon = st["lat"].to_numpy()[used], st["lon"].to_numpy()[used]
    parts_in = sorted(f.name.removesuffix("_departures.parquet") for f in (spec.data / "editor_routes").glob("*_departures.parquet"))
    read = lambda k, f: (gpd if k == "shapes" else pd).read_parquet(spec.data / "editor_routes" / f"{f}_{k}.parquet")  # noqa: E731
    info = export_routes(web, lat, lon, [tuple(read(k, f) for k in EDITOR_KINDS[:3]) for f in parts_in], START.hour * 3600 + START.minute * 60, END.hour * 3600 + END.minute * 60, tile_deg=TILE_DEG, detour=DETOUR, simplify_m=12.0)
    r = web / "routes"
    prov, code = spec.polygons().reset_index(), "GEOID"
    pts = gpd.GeoDataFrame({"i": np.arange(len(lat))}, geometry=gpd.points_from_xy(lon, lat), crs=4326)
    parts = sorted(prov[code].astype(str))
    own = gpd.sjoin_nearest(pts.to_crs(spec.metric_crs), prov[[code, "geometry"]].to_crs(spec.metric_crs)).drop_duplicates("i").sort_values("i")[code].astype(str)
    part = pd.Index(parts).get_indexer(own).astype(np.uint8)
    _gz(r / "stop_part.bin", part.tobytes())
    j = json.loads((r / "routes.json").read_text())
    assert len(j["routes"]) < 65536, "the departures hold the line as uint16"
    j["parts"] = parts
    _gz(r / "routes.json", json.dumps(j, separators=(",", ":"), ensure_ascii=False).encode())
    of = [set(part[x["st"]].tolist()) for x in j["routes"]]
    feats = unpack_lines(json.loads((r / "lines.json").read_text()))["features"]
    (r / "lines.json").unlink()
    names = pd.concat([read("names", f) for f in parts_in], ignore_index=True)
    at = {k: i for i, k in enumerate(zip(np.round(lat, 6), np.round(lon, 6)))}
    said = {}
    for a, b, n in zip(names["lat"].round(6), names["lon"].round(6), names["name"].fillna("").astype(str)):
        if (a, b) in at and n:
            said.setdefault(at[a, b], n)
    for p, c in enumerate(parts):
        _gz(r / f"lines_{c}.json", json.dumps(pack_lines({"features": [f for f in feats if p in of[f["properties"]["r"]]]}), separators=(",", ":")).encode())
        _gz(r / f"names_{c}.json", json.dumps({s: n for s, n in said.items() if part[s] == p}, separators=(",", ":"), ensure_ascii=False).encode())
    for f in r.glob("dep_*.bin"):
        _gz(f, f.read_bytes())
    info["mb"] = round(sum(f.stat().st_size for f in r.iterdir()) / 1e6, 1)
    return info


def build(spec: CountrySpec, out_dir: Union[str, Path]) -> dict:
    """Write the editor's route files anew."""
    shutil.rmtree(Path(out_dir) / spec.web / "routes", ignore_errors=True)
    info = write(spec, out_dir)
    print(info, flush=True)
    return info
