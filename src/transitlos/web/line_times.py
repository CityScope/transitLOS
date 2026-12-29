"""The timetable of the lines for the cards of a national map: every line with its stops and, at each stop, the headway and speed of that line alone.

A city page reads this from the departures of its editor (``export.export_routes``); a country has too many of them. Here each line is written once with its figures already computed
(:func:`transitlos.web.export.service_at_stations`, the same rule), into the squares of ``TILE_DEG`` degrees it runs through, so a card reads the one file of the place that was clicked.

    parts = [feed_line_times(d, day, aoi) for d, day in feeds]
    write_line_times(map_dir, [p for p in parts if p])          # line_times/<x>_<y>.json, line_times/index.json
"""
from __future__ import annotations

from typing import Union
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import geopandas as gpd

import json
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Collection, List, Optional, Sequence

import numpy as np
import pandas as pd

TILE_DEG = 0.25


def feed_line_times(gtfs_dir: Union[str, Path], day: date, aoi: gpd.GeoDataFrame, max_speed: Optional[float] = None, without: Collection[str] = ()) -> Optional[dict]:
    """The lines of one feed on its service day.

    Args:
        gtfs_dir: Feed folder.
        day: The service day the headways are measured on.
        aoi: The area (GeoDataFrame).
        max_speed: Cap of the speeds (km/h), as in the scoring.
        without: Trips to leave out (:mod:`transitlos.transit.repeated_trips`).

    Returns:
        ``{"stations": [[lon, lat, name]], "lines": [{id, name, long, color, text, mode, trips, km, h, v, st, hs, vs, tiles}]}`` (``st`` indexes ``stations``) or None without service.
    """
    from pyGTFSHandler.feed import Feed
    from transitlos.transit import profiles as pr
    from transitlos.transit.direction_subset import _to_seconds
    from transitlos.web.export import service_at_stations

    feed = Feed(gtfs_dirs=[str(gtfs_dir)], aoi=aoi, start_date=day - timedelta(days=1), end_date=day + timedelta(days=1), stop_group_distance=pr.STOP_GROUP_M)
    if without:
        feed.drop_trips(without)
    dep = pr.feed_departures(feed, day, pr.feed_route_modes(feed))
    if dep.is_empty():
        return None
    routes, shapes = pr.feed_routes(feed, dep)
    d = dep.select("parent_station", "departure_time", "route_id", "sector", "dist_m", "time_s").to_pandas()
    stops, xy = pr.weighted_stations(feed, d[["parent_station"]].drop_duplicates())
    names = stops.sort_values("weight", ascending=False).drop_duplicates("parent_station").set_index("parent_station")["stop_name"]
    xy = xy.reset_index(drop=True)
    ids, rid = {p: i for i, p in enumerate(xy.parent_station)}, {r: i for i, r in enumerate(routes.route_id)}
    d["station"], d["route"] = d.parent_station.map(ids), d.route_id.map(rid)
    d = d.dropna(subset=["station", "route"]).astype({"station": int, "route": int})
    t0, t1 = _to_seconds(pr.START), _to_seconds(pr.END)
    d["t"] = d.departure_time - t0
    d = d.sort_values(["station", "route", "sector", "t"], kind="stable")
    if d.empty:
        return None
    h, v = service_at_stations(d, float(t1 - t0))
    n = d.groupby(["route", "station"]).size()
    t = pd.DataFrame({"h": h, "v": v.clip(upper=max_speed) if max_speed else v, "n": n})
    square = lambda x, y: f"{int(np.floor(x / TILE_DEG))}_{int(np.floor(y / TILE_DEG))}"   # noqa: E731
    km, seen = {}, {}
    if len(shapes):
        length = shapes.to_crs(shapes.estimate_utm_crs()).length / 1000
        km = length.groupby(shapes.route_id.to_numpy()).max().to_dict()
        for r, g in zip(shapes.route_id, shapes.geometry):   # the squares a line passes, stops or not
            seen.setdefault(r, set()).update(square(x, y) for x, y in np.asarray(g.segmentize(TILE_DEG / 4).coords)[:, :2])
    hexa = lambda c: "#" + c if len(c := str(c or "").strip().lstrip("#")) == 6 else ""   # noqa: E731
    r2 = lambda x, k: None if not np.isfinite(x) else round(float(x), k)   # noqa: E731
    lines = []
    for i, g in t.groupby(level=0):
        r, st = routes.iloc[i], g.index.get_level_values(1).to_numpy()
        tiles = set(seen.get(r.route_id, ())) | {square(xy.lon[s], xy.lat[s]) for s in st}
        lines.append({"id": str(r.route_id), "name": str(r.route_short_name).strip(), "long": str(r.route_long_name).strip(), "color": hexa(r.route_color), "text": hexa(r.route_text_color), "mode": int(r["mode"]),
                      "trips": round(float(g.n.median()), 1), "km": round(float(km.get(r.route_id, 0.0)), 1), "h": r2(g.h.median(), 1), "v": r2(g.v.median(), 1),
                      "st": st.tolist(), "hs": [r2(x, 1) for x in g.h], "vs": [r2(x, 0) for x in g.v], "tiles": sorted(tiles)})
    return {"stations": [[round(float(x), 5), round(float(y), 5), str(names.get(p) or "")] for p, x, y in zip(xy.parent_station, xy.lon, xy.lat)], "lines": lines}


def write_line_times(map_dir: Union[str, Path], parts: Sequence[dict]) -> dict:
    """``line_times/<x>_<y>.json`` (the lines that pass each square, complete, with their stations) and ``line_times/index.json`` (the squares there are)."""
    out = Path(map_dir) / "line_times"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    by: dict[str, List[tuple]] = {}
    for p, part in enumerate(parts):
        for i, line in enumerate(part["lines"]):
            for k in line["tiles"]:
                by.setdefault(k, []).append((p, i))
    size = 0
    for k, items in by.items():
        pos: dict = {}
        lines = []
        for p, i in items:
            line = {a: b for a, b in parts[p]["lines"][i].items() if a != "tiles"}
            line["st"] = [pos.setdefault((p, s), len(pos)) for s in line["st"]]
            lines.append(line)
        text = json.dumps({"stations": [parts[p]["stations"][s] for p, s in pos], "lines": lines}, separators=(",", ":"), ensure_ascii=False)
        (out / f"{k}.json").write_text(text, encoding="utf-8")
        size += len(text)
    (out / "index.json").write_text(json.dumps({"deg": TILE_DEG, "tiles": sorted(by)}, separators=(",", ":")))
    return {"tiles": len(by), "lines": sum(len(p["lines"]) for p in parts), "bytes": size}
