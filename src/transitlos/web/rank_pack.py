"""The compact data the page needs to rescore a whole city in the browser (used by the ranking and the comparisons of all cities under one scoring).

``write(path, ...)`` writes ``rank_pack.bin`` (gzipped by the page build): the populated cells inside the UN metro area (population > 0, centre inside ``area_mask_un``), each with its K nearest
stations, distances, people and the res-9 cell it belongs to, plus the stop profiles (mode, headway, speed). Scoring them with the page's own ``score.js`` and averaging by people (and by res-9 cell) gives
the level of service of the metro area as the ranking defines it.

Layout: uint32 header length, JSON header ``{n, K, S, P, G}``, then ``cst int32[n*K]``, ``cdist uint16[n*K]``, ``pop float32[n]``, ``grp int32[n]`` (res-9 group of each cell, 0..G-1), 
``areas uint8[n]`` (bits of ``AREA_BITS``), ``unit int32[n]`` (when the header says so), ``md int8[S*P]``, ``hh float32[S*P]``, ``vv float32[S*P]``, ``np int32[S]``.
"""
from __future__ import annotations

from typing import Sequence

import json
from pathlib import Path

import numpy as np


def _inside(lon: np.ndarray, lat: np.ndarray, mask_path: Path) -> np.ndarray:
    from shapely import contains_xy
    from shapely.geometry import shape
    from shapely.ops import unary_union

    g = json.loads(Path(mask_path).read_text())
    from shapely.geometry import Polygon

    holes = []   # the file is a mask: the world with the area cut out of it (the holes are the area)
    for f in g["features"]:
        sh = shape(f["geometry"]) if f.get("geometry") else None
        for pl in (list(sh.geoms) if sh is not None and sh.geom_type == "MultiPolygon" else [sh] if sh is not None else []):
            holes += [Polygon(r) for r in pl.interiors]
    geom = unary_union(holes)
    return contains_xy(geom, lon, lat)


AREA_BITS = {"metro": 1, "core": 2, "official": 4, "municipality": 8}   # the bit of each area in a cell's ``areas`` byte


def write(path: Path, cells_hex: Sequence[str], cst: np.ndarray, cdist: np.ndarray, pop: np.ndarray, md: np.ndarray, hh: np.ndarray, vv: np.ndarray, npr: np.ndarray, mask_path: Path,
          area_cells: dict | None = None, unit: np.ndarray | None = None) -> dict:
    """Write the pack; returns its header. ``cst`` (nc, K) station ids (-1 = none), ``cdist`` (nc, K) metres, ``pop`` (nc,), ``md/hh/vv`` (S, P) stop profiles, ``npr`` (S,) profiles per stop.

    ``area_cells`` {area: H3 cells of the area} (areas of ``AREA_BITS``): the pack then holds every populated cell of any of them (the official region and the municipality can reach beyond the UN metro
    area) and each cell's ``areas`` byte tells which areas contain it; ``unit`` (nc,) is the index of the census / outcome unit of each cell (-1 none), kept as ``unit int32[n]`` for the share mapping; without it the pack holds the cells inside the UN metro area mask only (``areas`` = 1 everywhere)."""
    import h3

    keep = np.flatnonzero(pop > 0)
    ll = np.array([h3.cell_to_latlng(cells_hex[i]) for i in keep])
    inside = _inside(ll[:, 1], ll[:, 0], mask_path) if Path(mask_path).is_file() else np.ones(len(keep), bool)
    ids_all = [str(cells_hex[i]) for i in keep]
    bits = np.where(inside, AREA_BITS["metro"], 0).astype(np.uint8)
    if area_cells:   # the areas' cells are coarser than the page's: a cell belongs to an area through its parent cell of the area's resolution
        bits = np.zeros(len(keep), np.uint8)
        for a, cl in area_cells.items():
            cl = {str(c) for c in cl}
            if not cl:
                continue
            r = h3.get_resolution(next(iter(cl)))
            for j, c in enumerate(ids_all):
                if (c if h3.get_resolution(c) <= r else h3.cell_to_parent(c, r)) in cl:
                    bits[j] |= AREA_BITS[a]
        bits[inside] |= AREA_BITS["metro"]
    sel = bits > 0
    keep, bits = keep[sel], bits[sel]
    ids = [cells_hex[i] for i in keep]
    par = [h3.cell_to_parent(c, 9) if h3.get_resolution(c) >= 9 else c for c in ids]
    uniq = {}
    grp = np.array([uniq.setdefault(p, len(uniq)) for p in par], np.int32)
    hdr = {"n": int(len(keep)), "K": int(cst.shape[1]), "S": int(md.shape[0]), "P": int(md.shape[1]), "G": int(len(uniq)), "areas": True, "unit": unit is not None}
    head = json.dumps(hdr).encode()
    head += b" " * (-len(head) % 4)
    with open(path, "wb") as f:
        f.write(np.uint32(len(head)).tobytes())
        f.write(head)
        for a, t in ((cst[keep], np.int32), (cdist[keep], np.uint16), (pop[keep], np.float32), (grp, np.int32), (bits, np.uint8), *(((unit[keep], np.int32),) if unit is not None else ()), (md, np.int8), (hh, np.float32), (vv, np.float32), (npr, np.int32)):
            f.write(np.ascontiguousarray(a, t).tobytes())
    return {**hdr, "parents": list(uniq)}   # the res-9 cell of each group id (not part of the file: the custom pack lists its rows in this order)
