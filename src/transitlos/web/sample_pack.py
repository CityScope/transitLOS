"""The transit map's nested sample (see ``fancymaps.sampling``): the cells that stand in for every unit of every level, with the stop references the page needs to rescore them.

One store per area serves the stats panel, the ranking and the colouring: the page loads, per tile, the blocks of the level it shows (``sample_db.js``). The scorings the sample is guaranteed
for: every preset (fit, literature...), the first preset with the headways times ``headway_factors`` and the scenarios of the pack. The exact unit means of the presets are stored per level.
"""
from __future__ import annotations

from typing import Union

import json
from pathlib import Path
from typing import Mapping, Optional, Sequence

import numpy as np

from fancymaps import sampling as S

from . import cellscore as C

LEVELS = (3, 4, 5, 6, 7, 8, 9, 10, 11)   # H3 resolutions of the hexagons, coarsest first (9 and finer are the cells of the zoomed-in map, read only for the tiles on screen)
EMPTY = 1e-4   # people of a cell where the census counts nobody
WHOLE_ROWS = 8000   # blocks with at most this many rows are one file for the whole area; bigger ones are per tile, so a view reads only its tiles
TILE_RES = 6
EXACT_MAX_RES = 8
HEADWAYS = (0.5, 0.25, 2.0)   # all headways times these: scorings the sample is made for
STATS_TOL = 3.0   # error of one row of the statistics (a cell of the area's sample); over the thousands of rows of an area it averages out to a few hundredths of a point


#: scalings of single parameters of the first preset that stand for the edits a user makes in the configuration (the sample is guaranteed for these too, not only for the baked scorings)
PARAM_VARIATIONS = (("walk_speed", 0.6), ("walk_speed", 1.6), ("h_sat", 0.5), ("h_sat", 2.0), ("v_anchor", 0.7), ("v_anchor", 1.4), ("v_bonus", 0.0), ("plateau_m", 300.0))


def _for_sampling(unit: np.ndarray, empty: np.ndarray) -> np.ndarray:
    """The unit of every cell as the sample needs it (-1: not in it): a unit where people live is sampled from the cells they live in; one where nobody lives is one cell, its colour on the map."""
    out = np.where(empty, -1, unit)
    lived = np.zeros(int(unit.max(initial=-1)) + 1, bool)
    lived[out[out >= 0]] = True
    alone = np.flatnonzero(empty & (unit >= 0))
    alone = alone[~lived[unit[alone]]]
    alone = alone[np.argsort(unit[alone], kind="stable")]
    _, first, count = np.unique(unit[alone], return_index=True, return_counts=True)
    middle = alone[first + count // 2]
    out[middle] = unit[middle]
    return out


def _scorings(web: Path, presets: Sequence[dict], headway_factors: Sequence[float], rows: Optional[np.ndarray] = None) -> dict:
    sc = {p["name"]: C.cell_scores(web, p["params"], rows=rows) for p in presets}
    base = presets[0]
    for k, f in PARAM_VARIATIONS:
        pr = dict(base["params"])
        if k in pr and isinstance(pr[k], (int, float)):
            pr[k] = pr[k] * f if pr[k] else (f if k == "plateau_m" else pr[k])
            sc[f"{base['name']} {k} x{f:g}"] = C.cell_scores(web, pr, rows=rows)
    h0 = C.read_array(web, "stop_h.bin", np.float32)
    for f in headway_factors:
        prof = {"md": C.read_array(web, "stop_mode.bin", np.int8), "hh": (h0 * f).astype(np.float32), "vv": C.read_array(web, "stop_v.bin", np.float32), "np": C.read_array(web, "stop_np.bin", np.int32)}
        sc[f"{base['name']} headway x{f:g}"] = C.cell_scores(web, base["params"], profiles=prof, rows=rows)
    try:
        for nm in C.scenario_names(web):
            sc[f"{base['name']} {nm}"] = C.cell_scores(web, base["params"], profiles=C.scenario_profiles(web, nm), rows=rows)
    except FileNotFoundError:
        pass
    return sc


def _read_pack(web: Path) -> tuple:
    """``(people, H3 ids, lon/lat or None, stations, distances)`` of every cell of a pack."""
    meta = json.loads((web / "meta.json").read_text())
    nc, K = int(meta["nc"]), int(meta["K"])
    cols = list(meta.get("count_columns") or [])
    cnt = C.read_array(web, "cell_counts.bin", np.float32).reshape(nc, -1)
    pop = cnt[:, cols.index("Population") if "Population" in cols else 0].astype(np.float64)
    try:
        ll = C.read_array(web, "cell_ll.bin", np.float32).reshape(nc, 2)
    except FileNotFoundError:
        ll = None
    return pop, C.read_array(web, "cell_h3.bin", np.uint64), ll, C.read_array(web, "cell_station.bin", np.int32).reshape(nc, K), C.read_array(web, "cell_dist.bin", np.uint16).reshape(nc, K)


def useful_stops(web: Path, presets: Sequence[dict], cst: np.ndarray, cdist: np.ndarray, share: float = 0.5, factors: Sequence[float] = (0.25, 1.0)) -> tuple:
    """The stops of every cell that can matter for its score: those worth at least ``share`` of the best stop's under a preset (with the headways as they are and times ``factors``).

    The others are blanked and the kept ones moved to the front, so a row's stops compress to those it uses (a cell reaches up to fifteen, a few of them count)."""
    keep = np.zeros(cst.shape, bool)
    h0 = C.read_array(web, "stop_h.bin", np.float32)
    base = {"md": C.read_array(web, "stop_mode.bin", np.int8), "vv": C.read_array(web, "stop_v.bin", np.float32), "np": C.read_array(web, "stop_np.bin", np.int32)}
    for p in presets:
        for f in factors:
            v = C.stop_values(web, p["params"], cst, cdist, profiles={**base, "hh": (h0 * f).astype(np.float32)})
            keep |= (v > 0) & (v >= share * v.max(1, keepdims=True))
    keep[:, 0] |= ~keep.any(1)
    keep &= cst >= 0
    o = np.argsort(~keep, axis=1, kind="stable")
    s, d, k = (np.take_along_axis(x, o, 1) for x in (cst, cdist, keep))
    width = max(1, int(k.sum(1).max()))
    return np.where(k, s, -1)[:, :width].astype(np.int32), np.where(k, d, 0)[:, :width].astype(np.uint16)


def build_pack(web_dir: Union[str, Path], presets: Sequence[dict], out_dir: Union[str, Path], levels: Sequence[int] = LEVELS, extra_units: Optional[Mapping[str, tuple]] = None,
               headway_factors: Sequence[float] = HEADWAYS, tol: float = 1.0) -> dict:
    """Writes the nested sample of an area's pack (``web_dir``: ``<city>/web/<city>``) to ``out_dir``; returns the index.

    ``extra_units``: ``{name: (unit index per cell, [unit ids], approximate H3 resolution)}`` for census units and the like; every level is sampled in order of its resolution (a census tract
    next to H3 res 7, a county next to res 5), so each level reuses the rows of the coarser ones.
    """
    web, out = Path(web_dir), Path(out_dir)
    pop, ids, ll, cst, cdist = _read_pack(web)
    empty = ~(pop > 0)
    pop = np.where(pop > 0, pop, EMPTY)     # the map draws these cells too (its population may come from another source than the census): they get a score and no say in any mean
    scorings = _scorings(web, presets, headway_factors)
    key = S.rank_key(list(scorings.values()))
    names = [p["name"] for p in presets]
    units, uids, order = [], {}, {}
    for name, (u, ids_, res_) in (extra_units or {}).items():
        units.append((name, np.asarray(u))); uids[name] = list(ids_); order[name] = float(res_) - 0.5
    for r in levels:
        p = S.h3_parent(ids, r)
        un, inv = np.unique(p, return_inverse=True)
        units.append((f"h3_{r}", inv)); uids[f"h3_{r}"] = [format(int(x), "x") for x in un] if r <= EXACT_MAX_RES else []   # the unit of a cell is its H3 parent: only the coarse levels list their units (their exact means)
        order[f"h3_{r}"] = float(r)
    units.sort(key=lambda t: order[t[0]])
    exact = {}
    for nm, u in units:
        uu = np.where(pop > 0, u, -1)
        if not uids[nm]:
            continue
        n_u = len(uids[nm])
        tot = np.bincount(uu[uu >= 0], weights=pop[uu >= 0], minlength=n_u)
        mean = {pn: np.bincount(uu[uu >= 0], weights=pop[uu >= 0] * scorings[pn][uu >= 0], minlength=n_u) / np.maximum(tot, 1e-9) for pn in names}
        exact[nm] = {"people": np.round(tot, 1).tolist(), "exact": {k: [None if t <= 0 else round(float(x), 2) for x, t in zip(v, tot)] for k, v in mean.items()}}
    units = [(nm, _for_sampling(u, empty)) for nm, u in units]
    s, d = useful_stops(web, presets, cst, cdist)
    stops = {"cst": s, "cdist": d}
    meta = {"K": int(s.shape[1]), "baked": names, "scorings": list(scorings)}
    return S.build(out, ids, pop, key, None, units, uids, scorings, tile_res=TILE_RES, tol=tol, extra_groups={"stops": stops}, level_extra=exact, lonlat=ll,
                   implicit=[n for n, _ in units if n.startswith("h3_")], gzip=True, bundle_tiles=True, whole_rows=WHOLE_ROWS, meta=meta)


def build_stats_pack(web_dir: Union[str, Path], presets: Sequence[dict], out_dir: Union[str, Path], areas: Mapping[str, Sequence[str]], headway_factors: Sequence[float] = HEADWAYS) -> dict:
    """The store that scores the rows of the statistics (``areas``: ``{area: H3 ids of its rows}``, one level per area, the first one's rows used again by the others); returns the index.

    The statistics cover the whole area with few cells, the map the cells in view with more: they are two stores, so neither loads the other's rows."""
    web = Path(web_dir)
    pop, ids, _, cst, cdist = _read_pack(web)
    areas = {a: np.array([int(x, 16) for x in c], np.uint64) for a, c in areas.items() if len(c)}
    unit = {}
    for a, cells in areas.items():
        o = np.argsort(cells)
        par = S.h3_parent(ids, int((int(cells[0]) >> 52) & 15))
        at = o[np.minimum(np.searchsorted(cells[o], par), len(o) - 1)]
        unit[a] = np.where((cells[at] == par) & (pop > 0), at, -1)
    rows = np.flatnonzero(np.any([u >= 0 for u in unit.values()], axis=0))     # only the cells under the rows are scored
    scorings = _scorings(web, presets, headway_factors, rows)
    s, d = useful_stops(web, presets, cst[rows], cdist[rows])
    return S.build(out_dir, ids[rows], pop[rows], S.rank_key(list(scorings.values())), None, [(a, u[rows]) for a, u in unit.items()],
                   {a: [format(int(x), "x") for x in c] for a, c in areas.items()}, scorings, tile_res=3, tol=STATS_TOL, extra_groups={"stops": {"cst": s, "cdist": d}}, gzip=True,
                   whole_rows=10 ** 9, bundle_tiles=False, rows=lambda n: 1, meta={"K": int(s.shape[1]), "baked": [p["name"] for p in presets], "scorings": list(scorings)})


def census_units(web_dir: Union[str, Path]) -> dict:
    """The census units of an area's pack as ``extra_units`` (``cell_bg.bin`` / ``cell_tract.bin`` and the ids of ``meta.json``); US block-group ids give the counties and the states too."""
    from .page_data import read_meta

    web = Path(web_dir)
    meta = read_meta(web)
    out = {}
    if str(meta.get("unit_label") or "").startswith("H3"):   # a place without census units: its units are hexagons, which are levels already
        return out
    for fn, key, name, res in (("cell_bg.bin", "bg_ids", "blockgroup", 8), ("cell_tract.bin", "tract_ids", "tract", 7)):
        ids = meta.get(key) or []
        if not ids or not (web / fn).is_file():
            continue
        u = np.fromfile(web / fn, np.int32)
        out[name] = (u, ids, res)
        if name == "blockgroup" and (not meta.get("unit_label") or meta["unit_label"] == "Census block group"):   # US: the county and the state are the first digits of a block-group id
            for n, k, rr in (("county", 5, 5), ("state", 2, 3)):
                pre = [str(i)[:k] for i in ids]
                names = sorted(set(pre))
                lut = np.array([names.index(p) for p in pre] + [-1], np.int32)
                out[n] = (lut[np.where(u >= 0, u, len(ids))], names, rr)
    return out
