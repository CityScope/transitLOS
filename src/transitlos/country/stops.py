"""The stop symbols of the feeds whose service day is not the day the unit tables were made for (``data/scoring/feed_days.json``).

Their stations are in the scoring, which measures every feed on its own day; the unit tables (``results/stops_by_id.parquet``), made for one day, lack them. A stop where another feed already has a
symbol of the same mode (the metro and the suburban trains of one station) gives that symbol its lines instead: the card of the stop lists the lines of both.
"""
from __future__ import annotations

import json
import re
from typing import Collection, Mapping, Optional, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from geohierarchy.sphere import sphere_xyz
from scipy.spatial import cKDTree

from ..transit.feed_stops import feed_stops
from .spec import CountrySpec

NEAR_M = 60.0        # a symbol of the same mode this close is the same stop
GONE_M = 100.0       # a line with a symbol this close needs no other
STATION_M = 150.0    # a stop farther than this from every scored station is not in the scoring


def line_label(info: str) -> str:
    """Mode and name of a line of ``route_info``, without the operator in front of a number ('ALSA - 712')."""
    label, _, _, mode, _ = info.split("~")
    return mode + "|" + re.sub(r"^[a-z]+ - (?=\w*\d)", "", label.replace("_", " ").strip().lower())


def station_lines(spec: CountrySpec) -> int:
    """Writes ``data/scoring/station_lines.parquet``: the lines (:func:`line_label`) of every scoring station, from the nearest stops of the feeds of its group; returns how many stations have some."""
    stations = pd.read_parquet(spec.scoring / "stations.parquet", columns=["lat", "lon", "feed_group"])
    feeds = pd.read_parquet(spec.scoring / "feed_groups.parquet").dropna(subset=["group"])
    out: dict = {}
    for f in feeds.itertuples():
        g = stations[stations["feed_group"] == f.group]
        s = feed_stops(spec.feeds / f.feed, str(f.day)[:10])
        if s.empty or g.empty:
            continue
        far, at = cKDTree(sphere_xyz(g["lat"], g["lon"])).query(sphere_xyz(s["stop_lat"], s["stop_lon"]))
        for info, k in zip(s["route_info"][far <= STATION_M], g.index[at[far <= STATION_M]]):
            out.setdefault(int(k), set()).update(line_label(x) for x in str(info).split(";") if x.count("~") == 4)
    pd.DataFrame({"station": list(out), "lines": [sorted(v) for v in out.values()]}).to_parquet(spec.scoring / "station_lines.parquet")
    return len(out)


def counted_lines(info: Sequence[Optional[str]], station: np.ndarray, lines: Mapping[int, Collection[str]]) -> list:
    """``route_info`` of every stop with each line marked as one of the scoring ``station`` the stop takes its score from (1) or not (0); unchanged where the station has no ``lines``."""
    out = []
    for text, k in zip(info, station):
        have = lines.get(int(k))
        if have is None or not isinstance(text, str):
            out.append(text)
            continue
        out.append(";".join(x[:x.rindex("~")] + ("~1" if line_label(x) in have else "~0") if x.count("~") == 4 else x for x in text.split(";")))
    return out


def add_lines(drawn: pd.DataFrame, near: pd.DataFrame) -> dict:
    """The lines of the stops ``near`` that no symbol of ``drawn`` within ``GONE_M`` has, for the nearest symbol of the mode: ``{row of drawn: [route_info, ...]}``, marked as not among the lines that give
    the score (the scoring never adds the services of two stations)."""
    out: dict = {}
    for mode, g in near.groupby("mode_category"):
        d = drawn[drawn["mode_category"] == mode]
        tree, xy = cKDTree(sphere_xyz(d["stop_lat"], d["stop_lon"])), sphere_xyz(g["stop_lat"], g["stop_lon"])
        have = [{line_label(x) for x in str(v or "").split(";") if x.count("~") == 4} for v in d["route_info"]]
        first = tree.query(xy)[1]
        for info, to, around in zip(g["route_info"], first, tree.query_ball_point(xy, GONE_M)):
            known = set().union(*(have[k] for k in around))
            for x in str(info).split(";"):
                if x.count("~") == 4 and x.split("~")[3] == mode and line_label(x) not in known:
                    out.setdefault(d.index[to], []).append(x[:x.rindex("~")] + "~0")
                    known.add(line_label(x))
                    have[to].add(line_label(x))
    return out


def add_missing(spec: CountrySpec) -> int:
    """Adds every stop with service on its feed's day and no symbol of its mode within ``NEAR_M`` to the table of its unit (rows with ``feed`` set are replaced),
    and the lines of the others to the symbol there (``own_info`` keeps the lines a symbol had); returns how many stops."""
    files = sorted((spec.root / spec.units_folder).glob("*/results/stops_by_id.parquet"))
    tables = {f: pd.read_parquet(f) for f in files}
    tables = {f: (t[t["feed"].isna()] if "feed" in t else t) for f, t in tables.items()}
    tables = {f: (t.assign(route_info=t["own_info"].where(t["own_info"].notna(), t["route_info"])) if "own_info" in t else t.assign(own_info=None)) for f, t in tables.items()}
    drawn = pd.concat([t[["stop_lat", "stop_lon", "mode_category", "route_info"]] for t in tables.values()], keys=list(tables))
    trees = {m: cKDTree(sphere_xyz(g["stop_lat"], g["stop_lon"])) for m, g in drawn.groupby("mode_category")}
    station = pd.read_parquet(spec.scoring / "stations.parquet", columns=["lat", "lon"])
    stations, found = cKDTree(sphere_xyz(station["lat"], station["lon"])), []
    near = []
    for name, day in sorted(json.loads((spec.scoring / "feed_days.json").read_text()).items()):
        s = feed_stops(spec.feeds / name, str(day)[:10])
        if s.empty:
            print(name, day, "no service", flush=True)
            continue
        xy = sphere_xyz(s["stop_lat"], s["stop_lon"])
        ok, has = stations.query(xy)[0] <= STATION_M, np.zeros(len(s), bool)
        for m, tree in trees.items():
            has |= (s["mode_category"] == m).to_numpy() & (tree.query(xy)[0] <= NEAR_M)
        near.append(s[ok & has])
        ok &= ~has
        if ok.any():
            print(name, day, int(ok.sum()), "of", len(s), s.loc[ok, "mode_category"].value_counts().to_dict(), flush=True)
            found.append(s[ok])
    lines = add_lines(drawn, pd.concat(near, ignore_index=True)) if near else {}
    print("lines given to", len(lines), "symbols", flush=True)
    for (f, i), x in lines.items():
        t = tables[f]
        t.loc[i, "own_info"] = t.loc[i, "route_info"]
        t.loc[i, "route_info"] = ";".join([*filter(None, [t.loc[i, "route_info"]]), *x])
    if not found and not lines:
        return 0
    new, areas = (pd.concat(found, ignore_index=True) if found else pd.DataFrame({"stop_lon": [], "stop_lat": []})), spec.polygons().geometry
    for f, t in tables.items():
        n = new[shapely.contains_xy(areas[f.parents[1].name], new["stop_lon"].to_numpy(), new["stop_lat"].to_numpy())]
        t = pd.concat([t.drop(columns=["geometry"], errors="ignore").assign(feed=None), n], ignore_index=True)
        gpd.GeoDataFrame(t, geometry=gpd.points_from_xy(t["stop_lon"], t["stop_lat"]), crs=4326).to_parquet(f)
    return len(new)
