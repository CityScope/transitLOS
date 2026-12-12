"""Files for the browser: the compact binary tables the front-end needs to recompute scores and catchments (see frontend/).

    export_for_browser(out_dir, lat, lon, prof, res, params, counts=None, count_labels=None)

writes   meta.json                 sizes, bbox, the default ScoreParams (JSON), the shape catalog, the names of the census count columns
         stop_{mode,h,v,np}.bin    station profiles  int8 / float32 / float32 [S*P], int32 [S];   stop_lonlat.bin float32 [S*2]
         cell_station.bin, cell_dist.bin   int32 [nc*K], uint16 [nc*K]
         cell_counts.bin           float32 [nc*ncol]: census counts of each cell (population, jobs, ...), the numbers summed per winning stop
         cell_geom.bin             float32 [nc*14]: centre then 6 vertices, lon,lat (the demo viewer draws these; a production map gets geometry from tiles)
         viewer.html, score.js, editor.js, glmap.js     copied from frontend/
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np

from . import shapes
from .scoring import DEFAULT, Curve, ScoreParams
from typing import Optional, Sequence

FRONTEND = Path(__file__).resolve().parent / "frontend"


def shape_catalog() -> dict:
    """Presets for each curve, as tables (JSON), keyed by name -- what a UI offers in its 'shape' drop-downs."""
    def c(x) -> dict:
        return {"kind": x.kind, "lo": x.lo, "hi": x.hi, "scale": x.scale, "y": list(x.y)}
    return {
        "headway_curve": {"default (log-linear elasticity)": c(Curve()), "exponential (scale 40 min)": c(shapes.headway_exponential()), "power (exponent 0.6)": c(shapes.headway_power()),
                          "logistic (mid 30 min)": c(shapes.headway_logistic()), "steps (5/10/20/30/60/120 min)": c(shapes.headway_step())},
        "speed_curve": {"default (Hill, anchor 30 km/h)": c(Curve()), "linear 5-40 km/h": c(shapes.speed_linear()), "logistic (mid 20 km/h)": c(shapes.speed_logistic()),
                        "steps (10/20/30/45 km/h)": c(shapes.speed_step())},
        "walk_curve": {"default ((1+u)^-1)": c(Curve()), "exponential": c(shapes.walk_exponential()), "gaussian": c(shapes.walk_gaussian()), "linear to u=3": c(shapes.walk_linear()),
                       "logistic (mid u=2)": c(shapes.walk_logistic()), "hard buffer (plateau radius)": c(shapes.walk_hard_buffer())},
    }


def publish_frontend(out) -> None:
    """Copies the scripts and writes the stamped, version-addressed viewer page into `out`.

    Args:
        out: Output folder of the map.
    """
    out = Path(out)
    for f in ("score.js", "editor.js", "glmap.js", "fit.js", "scenarios.js"):
        shutil.copy(FRONTEND / f, out / f)
    from transitlos.map.buildstamp import write_stamped
    import hashlib, re
    page = (FRONTEND / "viewer.html").read_text(encoding="utf-8")
    page = re.sub(r'<script src="([\w.-]+\.js)"', lambda m: f'<script src="{m.group(1)}?v={hashlib.sha1((out / m.group(1)).read_bytes()).hexdigest()[:10]}"', page)   # a changed script is a new URL
    write_stamped(out / "viewer.html", page)


def export_for_browser(out_dir, lat: float, lon: float, prof, res, params: ScoreParams = DEFAULT, geometry: bool = True, counts: Optional[Sequence[int]]=None, count_labels: Optional[Sequence[str]]=None, extra_meta=None, points=None) -> dict:
    """`points` (optional DataFrame: stop_lon, stop_lat, station, stop_name): the real stop_ids drawn on the map (each coloured/sized/selected as its station).

    Args:
        out_dir: Output folder (created).
        lat: Station latitudes.
        lon: Station longitudes.
        prof: Station profiles.
        res: Cell stations (:class:`CellStops`).
        params: Default scoring parameters.
        geometry: Also write the cell geometry.
        counts: Optional ``[cells, columns]`` counts.
        count_labels: Names of the count columns.
        extra_meta: Extra fields for ``meta.json``.
        points: Optional real stops (see above).

    Returns:
        The ``meta.json`` contents.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    S, P = prof.S, prof.P
    nc, K = res.station.shape
    prof.mode.astype(np.int8).tofile(out / "stop_mode.bin")
    prof.h.astype(np.float32).tofile(out / "stop_h.bin")
    prof.v.astype(np.float32).tofile(out / "stop_v.bin")
    prof.n.astype(np.int32).tofile(out / "stop_np.bin")
    res.station.astype(np.int32).tofile(out / "cell_station.bin")
    res.dist.astype(np.uint16).tofile(out / "cell_dist.bin")
    np.column_stack([np.asarray(lon), np.asarray(lat)]).astype(np.float32).tofile(out / "stop_lonlat.bin")
    cols = list(counts.columns) if counts is not None else []
    if counts is not None:
        counts.to_numpy(dtype=np.float32).tofile(out / "cell_counts.bin")
    meta = {"S": int(S), "P": int(P), "nc": int(nc), "K": int(K), "params": json.loads(params.to_json()), "catalog": shape_catalog(),
            "count_columns": cols, "count_labels": [(count_labels or {}).get(c, c) for c in cols],
            "stations_lonlat": [float(np.min(lon)), float(np.min(lat)), float(np.max(lon)), float(np.max(lat))] if len(lat) else None}
    if extra_meta:
        meta.update(extra_meta)
    if geometry:
        import h3
        g = np.zeros((nc, 14), dtype=np.float32)
        for i, c in enumerate(res.cells):
            cid = f"{int(c):x}"
            la, lo = h3.cell_to_latlng(cid)
            g[i, 0], g[i, 1] = lo, la
            b = h3.cell_to_boundary(cid)   # (lat, lon) pairs; pentagons have 5 vertices: the last one is repeated
            for j in range(6):
                lt, ln = b[j % len(b)]
                g[i, 2 + 2 * j], g[i, 3 + 2 * j] = ln, lt
        g.tofile(out / "cell_geom.bin")
        np.asarray(res.cells, dtype="<u8").tofile(out / "cell_h3.bin")   # the cells' H3 ids: the page need not compute 1-2 million of them
        meta["has_ids"] = True
        meta["bbox"] = [float(g[:, 0::2].min()), float(g[:, 1::2].min()), float(g[:, 0::2].max()), float(g[:, 1::2].max())]
    if points is not None and len(points):
        np.column_stack([points.stop_lon.to_numpy(), points.stop_lat.to_numpy()]).astype(np.float32).tofile(out / "pt_lonlat.bin")
        points.station.to_numpy().astype(np.int32).tofile(out / "pt_station.bin")
        (out / "pt_names.json").write_text(json.dumps([str(x).replace("_", " ") for x in points.stop_name]))
        meta["points"] = int(len(points))
    (out / "meta.json").write_text(json.dumps(meta))
    publish_frontend(out)
    return meta


def export_routes(out_dir, station_lat, station_lon, parts, start_sec: float, end_sec: float, tile_deg: float = 0.05, detour: float = 1.3,
                  simplify_m: float = 8.0) -> dict:
    """Route data of the map editor (frontend/edit.js): which routes serve each station and their departures, so the browser can change a route
    (speed, headway, mode, deleted) and rebuild the profiles of the stations it serves exactly as `profiles.feed_candidates` + `select` do.

    writes   routes/routes.json      window, detour factor, the routes (id, name, colours, mode, stations) and the departure tiles (per tile its
                                     stations and their offsets)
             routes/lines.json       GeoJSON of the routes' main shapes (property r = route index), simplified
             routes/dep_<tile>.bin   per tile (n departures, sorted by station, route, direction, time): float32 dist_m[n], float32 time_s[n],
                                     uint16 t[n] (s after the window start), uint16 route[n], uint8 sector[n], uint8 rank[n] (0 bus 1 tram 2 rail),
                                     uint8 part[n] (the parent station of a feed group it belongs to: the server builds the candidates of each
                                     part on its own and pools them at a station several parts share)

    Args:
        out_dir: The area's browser folder (the one of :func:`export_for_browser`).
        station_lat: Latitudes of the exported stations (the station keys of `profiles.select`).
        station_lon: Their longitudes.
        parts: ``profiles.state_candidates(routes_sink=...)`` items: ``(departures, routes, shapes)``.
        start_sec: Start of the scoring window (s after midnight).
        end_sec: Its end.
        tile_deg: Tile size of the departure files (degrees).
        detour: Street distance / straight distance of the area (new stations of the editor use it).
        simplify_m: Simplification tolerance of the route lines (m).

    Returns:
        Counts of what was written.
    """
    import geopandas as gpd
    import pandas as pd

    out = Path(out_dir) / "routes"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    # station keys rounded as profiles.select rounds them (numpy; Python's round() merges stations a rounding step apart)
    key = {k: i for i, k in enumerate(zip(np.round(np.asarray(station_lat, float), 6), np.round(np.asarray(station_lon, float), 6)))}
    deps = pd.concat([p[0] for p in parts], ignore_index=True) if parts else pd.DataFrame()
    routes = pd.concat([p[1] for p in parts], ignore_index=True).drop_duplicates("route_id") if parts else pd.DataFrame()
    shapes = pd.concat([p[2] for p in parts if len(p[2])], ignore_index=True) if any(len(p[2]) for p in parts) else pd.DataFrame()
    if deps.empty:
        (out / "routes.json").write_text(json.dumps({"routes": [], "tiles": {}}))
        return {"routes": 0, "departures": 0}
    deps["station"] = [key.get(k, -1) for k in zip(np.round(deps.station_lat.to_numpy(float), 6), np.round(deps.station_lon.to_numpy(float), 6))]
    deps = deps[deps.station >= 0]
    ridx = {r: i for i, r in enumerate(routes.route_id)}
    deps["route"] = deps.route_id.map(ridx)
    deps = deps[deps.route.notna()].astype({"route": np.int64})
    src = deps["parent_station"].astype(str) if "parent_station" in deps.columns else deps["route_id"].astype(str).str.split(":").str[0]
    deps["part"] = (pd.Series(list(zip(deps["station"], src))).groupby(deps["station"].to_numpy()).transform(lambda x: pd.factorize(x)[0])
                    .to_numpy().clip(0, 255).astype(np.uint8))
    deps["t"] = np.clip(np.round(deps.departure_time.to_numpy(float) - start_sec), 0, 65535).astype(np.uint16)
    deps = deps.sort_values(["station", "route", "sector", "t"], kind="stable")
    lat = np.asarray(station_lat, float); lon = np.asarray(station_lon, float)
    deps["tile"] = [f"{int(np.floor(lon[s] / tile_deg))}_{int(np.floor(lat[s] / tile_deg))}" for s in deps.station.to_numpy()]
    tiles = {}
    for tk, g in deps.groupby("tile", sort=True):
        st = g.station.to_numpy()
        bounds = np.flatnonzero(np.r_[True, st[1:] != st[:-1], True])
        n = len(g)
        buf = b"".join([g.dist_m.to_numpy(np.float32).tobytes(), g.time_s.to_numpy(np.float32).tobytes(), g.t.to_numpy(np.uint16).tobytes(),
                        g.route.to_numpy(np.uint16).tobytes(), g.sector.to_numpy(np.uint8).tobytes(), g["rank"].to_numpy(np.uint8).tobytes(),
                        g.part.to_numpy(np.uint8).tobytes()])
        (out / f"dep_{tk}.bin").write_bytes(buf)
        tiles[tk] = {"n": int(n), "s": st[bounds[:-1]].tolist(), "o": bounds.tolist()}
    served = deps.groupby("route").station.agg(lambda x: sorted(set(x.tolist())))
    # departures a route makes in the window: the median over its stations of the departures there (every trip passes a station once per direction)
    trips = deps.groupby(["route", "station"]).size().groupby("route").median()
    km_by_route: dict = {}
    if len(shapes):
        gk = gpd.GeoDataFrame(shapes, geometry="geometry", crs=4326)
        gk = gk[gk.route_id.isin(ridx)]
        if len(gk):
            gk = gk.to_crs(gk.estimate_utm_crs())
            km_by_route = (gk.geometry.length / 1000.0).groupby(gk.route_id.to_numpy()).max().to_dict()   # the longest shape of the route, one direction
    rl = []
    for i, r in routes.reset_index(drop=True).iterrows():
        col = str(r.get("route_color") or "").strip().lstrip("#")
        txt = str(r.get("route_text_color") or "").strip().lstrip("#")
        rl.append({"id": str(r.route_id), "name": str(r.get("route_short_name") or "").strip(), "long": str(r.get("route_long_name") or "").strip(),
                   "color": ("#" + col) if len(col) == 6 else "", "text": ("#" + txt) if len(txt) == 6 else "", "mode": int(r["mode"]),
                   "st": served.get(i, []), "trips": round(float(trips.get(i, 0.0)), 1), "km": round(float(km_by_route.get(str(r.route_id), 0.0)), 2)})
    feats = []
    if len(shapes):
        g = gpd.GeoDataFrame(shapes, geometry="geometry", crs=4326)
        g = g[g.route_id.isin(ridx)]
        utm = g.estimate_utm_crs()
        g = g.to_crs(utm)
        g["geometry"] = g.geometry.simplify(simplify_m)
        g = g.to_crs(4326)
        for rid, geom in zip(g.route_id, g.geometry):
            if geom is None or geom.is_empty:
                continue
            feats.append({"type": "Feature", "properties": {"r": ridx[rid]},
                          "geometry": {"type": "LineString", "coordinates": [[round(x, 5), round(y, 5)] for x, y in geom.coords]}})
    (out / "lines.json").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))
    (out / "routes.json").write_text(json.dumps({"window": [float(start_sec), float(end_sec)], "tile_deg": tile_deg, "detour": float(detour),
                                                 "routes": rl, "tiles": tiles}, separators=(",", ":")))
    return {"routes": len(rl), "departures": int(len(deps)), "tiles": len(tiles), "lines": len(feats)}


def detour_factor(lat: float, lon: float, cell_h3, stop0, dist0, n: int = 200_000) -> float:
    """Median street distance / straight distance from cells to their nearest station (pairs over 150 m): the editor's new stations use it.

    Args:
        lat: Station latitudes.
        lon: Station longitudes.
        cell_h3: H3 ids (strings) of the cells.
        stop0: Nearest station of each cell (-1 = none).
        dist0: Street distance (m) to it (65535 = none).
        n: Sample size.
    """
    import h3
    import numpy as np

    rng = np.random.default_rng(0)
    cell_h3 = np.asarray(cell_h3)
    rows = rng.choice(len(cell_h3), size=min(n, len(cell_h3)), replace=False)
    s = np.asarray(stop0)[rows]; d = np.asarray(dist0, float)[rows]; ok = (s >= 0) & (d < 65535)
    ll = np.array([h3.cell_to_latlng(h) for h in cell_h3[rows][ok]])
    la, lo = np.asarray(lat, float)[s[ok]], np.asarray(lon, float)[s[ok]]
    dy = (ll[:, 0] - la) * 110574.0; dx = (ll[:, 1] - lo) * 111320.0 * np.cos(np.radians(la))
    st = np.hypot(dx, dy); keep = st > 150
    return float(np.clip(np.median(d[ok][keep] / st[keep]), 1.0, 3.0)) if keep.any() else 1.3


def write_cell_ids(web_dir) -> int:
    """`cell_h3.bin` (uint64 H3 id per cell) for a web folder written before the ids were exported: from the cell centres of `cell_geom.bin` at the folder's resolution
    (a centre-to-vertex distance over 200 m is a res-8 cell, as the page reads it). Sets `has_ids` in meta.json. Returns the number of cells.

    Args:
        web_dir: A state / city folder of the flex web data.
    """
    import json

    import h3
    import numpy as np

    d = Path(web_dir)
    meta = json.loads((d / "meta.json").read_text())
    nc, R = meta["nc"], meta.get("cell_res") or 10
    g = np.fromfile(d / "cell_geom.bin", np.float32).reshape(nc, 14)
    lon, lat = g[:, 0].astype(np.float64), g[:, 1].astype(np.float64)
    dx = (g[:, 2] - g[:, 0]) * np.cos(np.radians(lat)) * 111320.0
    dy = (g[:, 3] - g[:, 1]) * 110574.0
    res = np.where(np.hypot(dx, dy) > 200, 8, R)
    ids = np.fromiter((int(h3.latlng_to_cell(la, lo, int(r)), 16) for la, lo, r in zip(lat, lon, res)), dtype="<u8", count=nc)
    ids.tofile(d / "cell_h3.bin")
    meta["has_ids"] = True
    (d / "meta.json").write_text(json.dumps(meta))
    return nc
