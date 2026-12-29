"""Where in a city an area is, in a few words: "Lirquén, Penco · 12 km N". The names are the places and municipalities of OpenStreetMap; the graphs show them on the dot of the area.

    names = describe(cells_xy, people, area_of_cell, n, places, municipalities, centre)
    cells = middle_cells(cells_xy, people, area_of_cell, n)      # a cell in the middle of every area, for the map to go to
    write_places("places.json", places, municipalities, centre)   # for the names the page looks up itself (web/frontend/dotcard.js)
"""
from __future__ import annotations

from typing import Union

import json
import re
from pathlib import Path
from typing import List, Optional, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd
import polars as pl
import shapely
from scipy.spatial import cKDTree

#: ``place`` values, the smallest first: a small area is named after the smallest place in it, a large one after the largest
PLACES = ("neighbourhood", "quarter", "suburb", "borough", "village", "town")
FALLBACK = ("hamlet",)      # only where nothing else is near
SMALL_M = 700.0             # an area whose people live within this radius is small
NEAR_M = 2000.0             # no place in the area: the nearest one up to here
DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def readable(tags: dict) -> Optional[str]:
    """The name of a feature: its own, or the English one when it is not written in Latin letters."""
    name = tags.get("name")
    if name and not re.search(r"[^\u0000-\u024f\u1e00-\u1eff\u2010-\u2027]", name):
        return name
    return tags.get("name:en") or tags.get("int_name") or name


def load_names(area: gpd.GeoDataFrame, pbf: Union[str, Path], admin_levels: Sequence[int] = (6, 7, 8)) -> tuple:
    """``(places, municipalities)`` of an extract inside ``area`` (EPSG:4326): GeoDataFrames ``name, kind, geometry`` and ``name, level, geometry``."""
    from pygeofeatures.osm import load_features

    def frame(t: pl.DataFrame, key: str, column: str) -> gpd.GeoDataFrame:
        tags = [json.loads(x) for x in t["tags"]]
        g = gpd.GeoDataFrame({"name": [readable(x) for x in tags], column: [x.get(key) for x in tags]}, geometry=shapely.from_wkb(t["geometry"].to_numpy()), crs=4326)
        return g[g["name"].notna()].reset_index(drop=True)

    places = frame(load_features({"place": [*PLACES, *FALLBACK, "city"]}, area, pbf=pbf, elements=("node",)), "place", "kind")
    towns = frame(load_features({"boundary": "administrative", "admin_level": [str(v) for v in admin_levels]}, area, pbf=pbf, elements=("relation",)), "admin_level", "level")
    return places, towns[towns.geom_type.isin(["Polygon", "MultiPolygon"])].reset_index(drop=True)


def describe(xy: np.ndarray, people: np.ndarray, of: np.ndarray, n: int, places: gpd.GeoDataFrame, municipalities: gpd.GeoDataFrame, centre: Optional[Sequence[float]] = None) -> List[str]:
    """One text per area.

    Args:
        xy: Metric positions of the cells of the areas.
        people: Residents of the cells.
        of: Area (0 .. n - 1) of every cell.
        n: Number of areas.
        places, municipalities: :func:`load_names`, in the same CRS.
        centre: ``(x, y)`` of the city's centre; the distance to it and its direction end the text.
    """
    w = np.bincount(of, people, n)
    mid = np.column_stack([np.bincount(of, people * xy[:, k], n) / np.where(w > 0, w, np.nan) for k in (0, 1)])
    radius = np.sqrt(np.bincount(of, people * ((xy - mid[of]) ** 2).sum(1), n) / np.where(w > 0, w, np.nan))
    rank = {k: i for i, k in enumerate(PLACES)}
    main = places[places["kind"].isin(PLACES)].reset_index(drop=True)
    pxy, prank = shapely.get_coordinates(main.geometry.to_numpy()), main["kind"].map(rank).to_numpy(float)
    names, inside = main["name"].to_numpy(object), np.full(len(main), -1)
    if len(main):
        d, i = cKDTree(xy).query(pxy, distance_upper_bound=300.0)      # the area a place is in: that of the nearest cell
        inside[np.isfinite(d)] = of[i[np.isfinite(d)]]
    other = places[places["kind"].isin((*PLACES, *FALLBACK))].reset_index(drop=True)
    near = cKDTree(shapely.get_coordinates(other.geometry.to_numpy())) if len(other) else None
    found: List[Optional[str]] = [None] * n
    for k, g in pd.Series(np.arange(len(main)))[inside >= 0].groupby(inside[inside >= 0]):
        g = g.to_numpy()
        far = np.hypot(*(pxy[g] - mid[k]).T)
        order = np.lexsort((far, prank[g] if radius[k] <= SMALL_M else -prank[g]))
        found[k] = names[g[order[0]]]
    towns = [None] * n
    ok = np.flatnonzero(np.isfinite(mid[:, 0]))
    if len(municipalities):
        i, m = shapely.STRtree(municipalities.geometry.to_numpy()).query(shapely.points(mid[ok]), predicate="within")
        size = municipalities.geometry.area.to_numpy()
        for a, b in sorted(zip(i, m), key=lambda t: -size[t[1]]):      # the smallest one around the area comes last
            towns[ok[a]] = municipalities["name"].iloc[b]
    out = []
    for k in range(n):
        if not np.isfinite(mid[k, 0]):
            out.append("")
            continue
        if found[k] is None and near is not None:
            d, i = near.query(mid[k])
            if d <= NEAR_M:
                found[k] = other["name"].iloc[i]
        parts = [p for p in dict.fromkeys((found[k], towns[k])) if p]
        text = ", ".join(parts)
        if centre is not None:
            dx, dy = mid[k, 0] - centre[0], mid[k, 1] - centre[1]
            km = np.hypot(dx, dy) / 1000.0
            if km >= 1:
                text += (" · " if text else "") + f"{km:.0f} km {DIRECTIONS[int(np.round(np.degrees(np.arctan2(dx, dy)) / 45.0)) % 8]}"
        out.append(text)
    return out


def middle_cells(xy: np.ndarray, people: np.ndarray, of: np.ndarray, n: int) -> np.ndarray:
    """The cell of every area nearest to the centre of its people; -1 without any."""
    w = np.bincount(of, people, n)
    mid = np.column_stack([np.bincount(of, people * xy[:, k], n) / np.where(w > 0, w, np.nan) for k in (0, 1)])
    order = np.argsort(-((xy - mid[of]) ** 2).sum(1), kind="stable")      # the nearest one is written last
    out = np.full(n, -1)
    out[of[order]] = order
    return out


def write_places(path: Union[str, Path], places: gpd.GeoDataFrame, municipalities: gpd.GeoDataFrame, centre: Optional[Sequence[float]] = None) -> int:
    """Writes ``{name, lon, lat, town: [index in towns, -1], towns, centre: [lon, lat] | null}`` for the page; returns the number of places.

    Args:
        path: The file.
        places, municipalities: :func:`load_names`, in one metric CRS.
        centre: ``(x, y)`` of the city's centre in that CRS.
    """
    at = np.full(len(places), -1)
    if len(municipalities):
        i, m = shapely.STRtree(municipalities.geometry.to_numpy()).query(places.geometry.to_numpy(), predicate="within")
        size = municipalities.geometry.area.to_numpy()
        order = np.argsort(-size[m], kind="stable")      # the smallest one comes last
        at[i[order]] = m[order]
    used = np.unique(at[at >= 0])
    ll = shapely.get_coordinates(places.geometry.to_crs(4326).to_numpy()).round(4)
    c = None if centre is None else shapely.get_coordinates(gpd.GeoSeries(gpd.points_from_xy([centre[0]], [centre[1]]), crs=places.crs).to_crs(4326).to_numpy())[0].round(4).tolist()
    out = {"name": places["name"].tolist(), "lon": ll[:, 0].tolist(), "lat": ll[:, 1].tolist(), "town": np.where(at >= 0, np.searchsorted(used, at), -1).tolist(), "towns": municipalities["name"].iloc[used].tolist() if len(used) else [], "centre": c}
    Path(path).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(places)
