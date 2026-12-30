"""The areas of the observed transit shares, for the card of a hexagon or census area (``frontend/mapcards.js``).

``survey_areas/<H3 res 5 cell>.json``: ``{"areas": {i: [level, name, observed, walk, "walk"|"active", res-10 cells of the area, {scoring: mean level of service}, survey year or null]}, "cells": {i: [H3 cells inside the res-5 cell, compacted]}}``
and ``survey_areas/index.json``, the res-5 cells that have a file. Shares 0-1, level of service 0-100. A cell belongs to the area that holds its centre, the smaller one where areas overlap.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional, Union

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

RES, BLOCK = 10, 5      # resolution of the areas' cells; of the files
FOLDER = "survey_areas"
#: what the sources call their areas -> the text on the page
NAMES = {"municipality": "Municipality", "district": "District", "neighbourhood": "Neighborhood", "survey_zone": "Survey zone", "macrozone": "Survey zone"}
WALKS = (("walk_share", "walk"), ("active_share", "active"))


def _cells(areas: gpd.GeoDataFrame) -> pd.DataFrame:
    """``h3, area`` at :data:`RES`, one row per cell."""
    import h3
    from h3ronpy import ContainmentMode
    from h3ronpy.vector import geometry_to_cells

    def inside(g) -> np.ndarray:
        # part by part and flat: h3ronpy reads neither heights nor the lines a repaired outline can hold
        parts = [np.asarray(geometry_to_cells(p, RES, containment_mode=ContainmentMode.ContainsCentroid), np.uint64) for p in shapely.get_parts(shapely.get_parts(shapely.force_2d(g))) if p.geom_type == "Polygon"]
        return np.unique(np.concatenate(parts)) if parts else np.zeros(0, np.uint64)

    found = [inside(g) for g in areas.geometry]
    # the larger areas first, so the smaller one is the last and stays
    order = np.argsort(-areas.to_crs(6933).area.to_numpy(), kind="stable")
    d = pd.DataFrame({"h3": np.concatenate([found[i] for i in order]), "area": np.repeat(order, [len(found[i]) for i in order])}).drop_duplicates("h3", keep="last")
    taken, extra = set(d["h3"].tolist()), []
    for i in np.flatnonzero([len(f) == 0 for f in found]):      # no centre inside: the cell of a point of the area, if free
        p = areas.geometry.iloc[i].representative_point()
        c = h3.api.basic_int.latlng_to_cell(p.y, p.x, RES)
        if c not in taken:
            taken.add(c)
            extra.append((c, i))
    if extra:
        d = pd.concat([d, pd.DataFrame(extra, columns=["h3", "area"]).astype({"h3": np.uint64})], ignore_index=True)
    return d.reset_index(drop=True)


def write(folder: Union[str, Path], areas: gpd.GeoDataFrame, cells: pd.DataFrame, scorings: list, names: Optional[Callable] = None) -> int:
    """Writes the files.

    Args:
        folder: The data folder of the page.
        areas: Polygons with ``level`` (text on the page), ``share`` (0-1) and optionally ``name``, ``year`` (of the survey, 0 = unknown), ``walk`` (0-1) and ``walk_kind`` (``walk`` or ``active``).
        cells: Populated cells: ``h3`` (uint64, resolution :data:`RES` or finer), ``pop``, the columns of ``scorings`` (level of service 0-100) and, for areas without ``walk``, ``walk_share`` or ``active_share``.
        scorings: Names of the level of service columns.
        names: ``(areas, h3, area of each cell, pop) -> one name per area``.

    Returns:
        Number of areas written.
    """
    import h3
    from geohierarchy.h3_vector import parents

    out = Path(folder) / FOLDER
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.json"):
        f.unlink()
    areas = areas.to_crs(4326).reset_index(drop=True)
    n, own = len(areas), _cells(areas) if len(areas) else pd.DataFrame({"h3": [], "area": []})
    at = pd.Series(own["area"].to_numpy(), index=own["h3"].to_numpy())
    area = at.reindex(parents(cells["h3"].to_numpy(np.uint64), RES)).fillna(-1).to_numpy(int) if len(cells) else np.zeros(0, int)
    k = area >= 0
    of, pop, inside = area[k], cells["pop"].to_numpy(float)[k], cells[k]

    def mean(column: str) -> np.ndarray:
        v = pd.to_numeric(inside[column], errors="coerce").to_numpy(float)
        w = np.where(np.isfinite(v), pop, 0.0)
        total = np.bincount(of, w, n)
        return np.where(total > 0, np.bincount(of, w * np.nan_to_num(v), n) / np.maximum(total, 1e-9), np.nan)

    los = {s: mean(s) for s in scorings}
    walk = areas["walk"].to_numpy(float).copy() if "walk" in areas else np.full(n, np.nan)
    kind = areas["walk_kind"].tolist() if "walk_kind" in areas else ["walk"] * n
    for column, what in WALKS:
        if column in cells.columns:
            v = mean(column)
            for i in np.flatnonzero(~np.isfinite(walk) & np.isfinite(v)):
                walk[i], kind[i] = v[i], what
    text = areas["name"].fillna("").astype(str).tolist() if "name" in areas else [""] * n
    if names is not None:
        text = names(areas, cells["h3"].to_numpy(np.uint64)[k], of, pop)
    count = np.bincount(own["area"].to_numpy(int), minlength=n)
    share = areas["share"].to_numpy(float)
    year = pd.to_numeric(areas["year"], errors="coerce").fillna(0).astype(int).tolist() if "year" in areas else [0] * n
    rows = [[areas["level"].iloc[i], text[i], round(float(share[i]), 4), round(float(walk[i]), 4) if np.isfinite(walk[i]) else None, kind[i], int(count[i]),
             {s: round(float(v[i]), 2) for s, v in los.items() if np.isfinite(v[i])}, year[i] or None] for i in range(n)]
    files: dict = {}
    if len(own):
        for (block, i), g in own.assign(block=parents(own["h3"].to_numpy(np.uint64), BLOCK)).groupby(["block", "area"])["h3"]:
            f = files.setdefault(h3.int_to_str(int(block)), {"areas": {}, "cells": {}})
            f["areas"][str(i)] = rows[i]
            f["cells"][str(i)] = sorted(h3.int_to_str(c) for c in h3.api.basic_int.compact_cells(g.tolist()))
    dump = lambda d: json.dumps(d, separators=(",", ":"), ensure_ascii=False)      # noqa: E731
    for block, d in files.items():
        (out / f"{block}.json").write_text(dump(d), encoding="utf-8")
    (out / "index.json").write_text(dump(sorted(files)), encoding="utf-8")
    return int((count > 0).sum())


def year_text(years) -> str:
    """The years of the surveys as text: ``2022``, ``2013-2023``; empty when unknown."""
    y = sorted({int(v) for v in pd.to_numeric(pd.Series(list(years)), errors="coerce").dropna() if v > 0})
    return "" if not y else str(y[0]) if len(y) == 1 else f"{y[0]}\u2013{y[-1]}"
