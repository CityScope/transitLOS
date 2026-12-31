"""The scoring and the share model of a country, as fitted by :mod:`transitlos.fit.national` (``national.json``): one set of curves and one relation between level of service and transit share.

A stop pattern is worth mode x headway x speed x walk and a cell takes its best pattern; the level of service is never more than 100.
The transit share is a straight line of it and of that around (:mod:`transitlos.fit.relation`), the same everywhere: none without service, the mean share at the mean level of service and 90 % at a level of
service of 100, which sets the scale of the score (the mean level of service is the mean share / 0.9). The density and the census move the share of a place without moving the line. What is around a place is
that of the disk around its res-8 hexagon.
"""
from __future__ import annotations

import json
from pathlib import Path

import h3
import numpy as np
import polars as pl

from geohierarchy.h3_convolution import disk_sum
from geohierarchy.h3_vector import cell_centres, cell_ids, cell_text, parents

from ..scoring import curve_specs, share_link
from ..scoring import params as sp
from . import empty_cells
from .spec import CountrySpec
from .stops import counted_lines

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional
    from typing import Sequence
    from typing import Union

V_UNIT, V_TOP = 30.0, 150.0         # km/h: a speed score of 1 in the fits, the fastest that counts (transitlos.fit.national)
V_ONE = 27.5                        # km/h: a speed score of 1 on the map
H_MIN, WALK_FLAT = 3.0, 114.8       # minutes, metres
H_MAX, WALK_MAX = 240.0, 2500.0     # services beyond these count nothing
AREA8 = 0.7373                      # km2 of a res-8 cell
MODES = {"bus": 0, "tram": 1, "rail": 2}
SAME_STATION_M = 10.0               # stations this close are one place: a stop shows the best of them
SAME_ID_M = 150.0                   # rows of one stop_id this close are one stop
ORIGIN_GAP = 20                     # empty rows left between far apart islands in the hexagon grid


def factor(c: dict) -> float:
    """What mode x headway x speed x walk is multiplied by on the map: ``scale`` of the curves, which sets what a level of service of 100 stands for (``TOP`` of :mod:`transitlos.fit.national`), for a speed
    score that is 1 at :data:`V_ONE`."""
    return round(float(c.get("scale", 1.0)) * (V_ONE / V_UNIT) ** float(c["speed"]), 5)


def mode_values(c: dict) -> tuple:
    """Bus, tram, rail (1): the surveys have too few trams to fit theirs, which is half-way."""
    bus = float(c["bus"])
    return bus, (1 + bus) / 2, 1.0


def top(c: dict) -> Optional[float]:
    """The most a stop is worth (``top`` of the curves) on the scale of the score, 1 at most; None without a limit."""
    return None if c.get("top") is None else min(1.0, float(c["top"]) * float(c.get("scale", 1.0)))


def specs(fit: dict) -> dict:
    """The curves as the few parameters the map's Custom score offers (``transitlos.scoring.curve_specs``)."""
    c = fit["curves"]
    return {"walk": {**c["walk"], "max": WALK_MAX}, "headway": {**c["headway"], "max": H_MAX}, "speed": {"kind": "power", "ref": V_ONE, "b": round(float(c["speed"]), 4), "top": V_TOP, "hi": V_TOP}}


def band(fit: dict) -> dict:
    """What the map draws around the curves: the range of those that explain the shares about as well (``band`` of :func:`transitlos.fit.evidence.estimate`)."""
    b = fit["band"]
    x, ends = np.linspace(0, V_TOP, 31), b["speed"][1:]
    y = [np.maximum(x, sp.V_LOW) / V_ONE for _ in ends]
    y = np.sort([v ** e for v, e in zip(y, ends)], axis=0)
    modes = [[round(v, 3) for v in (e, (1 + e) / 2, 1.0)] for e in b["bus"][1:]]
    return {"headway": b["headway"], "walk": b["walk"], "speed": [x.tolist(), *y.round(3).tolist()], "mode": modes}


def params(fit: dict) -> sp.ScoreParams:
    """The curves as the shared scoring parameters: what is above a level of service of 100 ends there."""
    s, C = specs(fit), sp.Curve.from_function
    curve = lambda name, x: curve_specs.values(name, s[name], x)   # noqa: E731
    return sp.ScoreParams(mrc=mode_values(fit["curves"]), walk_speed=1.3, plateau_m=0.0, t0_base=(10.0, 10.0, 10.0), k=0.0, p_shape=1.0, agg="product", cap=False, stop_top=top(fit["curves"]), scale=factor(fit["curves"]),
                          headway_curve=C(lambda h: curve("headway", h), 1.0, 1440.0, 512, "log"), speed_curve=C(lambda v: curve("speed", v), 0.0, V_TOP, 641),
                          walk_curve=C(lambda u: curve("walk", u * curve_specs.METRES_PER_U), 0.0, 6.0, 1201))


def preset(fit: dict) -> dict:
    """The scoring as a preset of the map."""
    p = json.loads(params(fit).to_json())
    for c in ("headway_curve", "speed_curve", "walk_curve"):
        p[c]["y"] = [round(v, 5) for v in p[c]["y"]]
    return {"name": fit["name"], "params": p, "custom": specs(fit), "band": band(fit), "gamma": 1.0, "run": "national"}


def options(spec: CountrySpec) -> pl.DataFrame:
    """The service options of every station."""
    from ..access.items import profile_table

    z = np.load(spec.scoring / "profiles.npz")
    return profile_table(z["mode"], z["h"], z["v"])


def best(spec: CountrySpec, code: str, cells: pl.Series, stations: pl.DataFrame, p: sp.ScoreParams) -> np.ndarray:
    """The best pattern's value of every cell (1 = rail every 3 minutes at ``V_UNIT`` at the door)."""
    from ..access.items import items_from_scores

    it = items_from_scores(stations, pl.scan_parquet(spec.unit(code) / "scoring" / "cell_stops.parquet"), cells, spec.speed_clip, WALK_MAX, H_MAX)
    out = np.zeros(len(cells))
    np.maximum.at(out, it["cell"].to_numpy(), sp.ptlos(*(it[c].to_numpy() for c in ("d", "mode", "h", "v")), p))
    return out


def modifiers(fit: dict, cells: Union[str, Path], ids: np.ndarray) -> tuple:
    """The res-8 hexagons of a country (sorted numbers) and their densities and census ``X`` as the fit has them, never further than the survey units go.

    Args:
        fit: The model.
        cells: Path of ``cells.parquet`` (:mod:`.fit_data`).
        ids: Cells that need a hexagon, also those without people.
    """
    names = [s[0] for s in fit["scales"]]
    t = pl.read_parquet(cells, columns=["id", "own", "pop", *(n for n in names if not n.startswith("density_"))]).filter("own").drop("own")
    c8 = np.unique(np.r_[parents(t["id"].to_numpy(), 8), parents(ids, 8)])
    inv = np.searchsorted(c8, parents(t["id"].to_numpy(), 8))
    agg = lambda x: np.bincount(inv, x, len(c8))   # noqa: E731
    pop = t["pop"].to_numpy().astype(float)
    people, X = agg(pop), []
    for name, mean, sd, low, high in fit["scales"]:
        if name.startswith("density_"):
            k = int(name.split("_")[1])
            v = np.log1p(disk_sum(c8, people, k=k) / ((3 * k * (k + 1) + 1) * AREA8))
        else:
            v = t[name].cast(pl.Float64).fill_null(np.nan).to_numpy()
            if name.startswith("street_"):
                v = np.log1p(disk_sum(c8, agg(np.nan_to_num(v)), k=1) / (7 * AREA8))
            else:
                ok = np.isfinite(v)
                known = agg(pop * ok)
                v = np.where(known > 0.3 * people, agg(pop * np.where(ok, v, 0)) / np.maximum(known, 1e-9), np.nan)
                v = np.log(v) if name == "incomePerCapitaMean" else v
        x = np.where(np.isfinite(v), (np.clip(v, low, high) - mean) / sd, 0)
        X += [x, x ** 2] if name.startswith("density_") else [x]
    return c8, np.column_stack(X)


def share(fit: dict, model: str, cells: np.ndarray, s: np.ndarray, pop: np.ndarray, c8: np.ndarray, X: np.ndarray) -> np.ndarray:
    """The transit share (transit / (transit + motorized)) of every cell of the country (``cells``: their numbers) at the level of service ``s`` (0-1). ``model``: ``fit`` or ``literature``; ``c8``, ``X``: :func:`modifiers`."""
    m, at = fit[model], np.searchsorted(c8, parents(cells, 8))
    pop = pop + 1e-6        # a hexagon without people has the level of service of its cells
    people = np.column_stack([np.bincount(at, pop * s, len(c8)), np.bincount(at, pop, len(c8))])
    mean = lambda t: t[:, 0] / np.maximum(t[:, 1], 1e-9)   # noqa: E731
    add, odds, times = around(m, X @ np.array(m["b"]), mean(people), mean(disk_sum(c8, people, k=m["disk"])))
    return np.minimum(share_link.share_of(100 * (s + add[at]), {"slope": m["k"], "base": 0.0}, odds[at]) * times[at], 1)


def around(m: dict, moved: np.ndarray, own: np.ndarray, near: np.ndarray) -> tuple:
    """What every hexagon adds to the level of service of its cells, to the log-odds of their share and what it multiplies it by (``national_share.js`` has the same). ``moved``: its densities and census times
    their strengths, ``own``: its people's mean level of service, ``near``: that of the disk around it."""
    c, d = m["moved_line"]
    both = own + m["near"] * near
    return m["near"] * near, share_link.limited(moved - c - d * both, both, m["m"]), np.maximum(1 + m["level"] + m["tilt"] * (both - m["m"]), 0)


def score_cells(spec: CountrySpec, fit: dict, cells: Union[str, Path]) -> dict:
    """Writes ``scoring/fit_cells_national.parquet`` (``h3, los_fit, share_fit, pop``) of every unit and returns the lines from level of service to share of the two scorings (a place
    with as much service around as its own).

    Args:
        spec: The country; its units have ``own_cells.parquet``, ``cell_stops.parquet`` and ``scores_default.parquet`` (the literature score).
        fit: The model.
        cells: Path of ``cells.parquet``.
    """
    p, stations = params(fit), options(spec)
    parts, folder = [], lambda c: spec.unit(c) / "scoring"
    for own in sorted((Path(spec.root) / spec.units_folder).glob("*/scoring/own_cells.parquet")):
        code = own.parents[1].name
        t = pl.scan_parquet(spec.downloads(code) / "h3_res11.parquet").select(h3=pl.col("h3_cell").cast(pl.String), pop=pl.col("population").cast(pl.Float64).fill_null(0).fill_nan(0))
        t = t.join(pl.scan_parquet(own).select(h3=pl.col("h3_cell").cast(pl.String)), on="h3", how="semi").unique("h3", keep="first", maintain_order=True)
        t = t.join(pl.scan_parquet(folder(code) / "scores_default.parquet").select(pl.col("h3").cast(pl.String), lit=pl.col("los").cast(pl.Float64) / 100), on="h3", how="left", maintain_order="left").collect()
        parts.append(t.select(pl.lit(code).alias("code"), "h3", pl.Series("s", np.minimum(best(spec, code, t["h3"], stations, p), 1)), "pop", pl.col("lit").fill_null(0)))
        empty = empty_cells.score(spec, code, lambda c: 100 * np.minimum(best(spec, code, pl.Series(c), stations, p), 1))
        print(code, len(t), "and empty", empty, flush=True)
    d = pl.concat(parts)
    ids, s, w, lit = cell_ids(d["h3"]), d["s"].to_numpy(), d["pop"].to_numpy(), d["lit"].to_numpy()
    hexagons = modifiers(fit, cells, ids)
    y, literature = share(fit, "fit", ids, s, w, *hexagons), share(fit, "literature", ids, lit, w, *hexagons)
    d = d.with_columns(pl.Series("los_fit", (100 * s).astype(np.float32)), pl.Series("share_fit", y.astype(np.float32)))
    for (code,), g in d.group_by("code", maintain_order=True):
        g.select("h3", "los_fit", "share_fit", "pop").write_parquet(folder(code) / "fit_cells_national.parquet")
    for name, a, b in (("fit", s, y), ("literature", lit, literature)):
        print(f"{spec.country}, {name}: level of service {100 * np.average(a, weights=w):.1f}, transit share {np.average(b, weights=w):.3f}")
    return {n: {"slope": round(fit[k]["k"] * (1 + fit[k]["near"]), 5), "base": 0.0} for n, k in (("Fit", "fit"), ("Literature", "literature"))}


def station_service(spec: CountrySpec, t: pl.DataFrame, mode: np.ndarray, p: sp.ScoreParams) -> tuple:
    """``(headway, speed, station)`` of every stop: the best pattern of its mode at the stations (the lines of one feed within 150 m, as the cells use them) no more than ``SAME_STATION_M`` farther than the
    nearest one with that mode. Not a number and -1 if none."""
    st = pl.read_parquet(spec.scoring / "stations.parquet", columns=["lat", "lon"])
    z = np.load(spec.scoring / "profiles.npz")
    k = 16
    from geohierarchy.sphere import sphere_xyz
    from scipy.spatial import cKDTree

    d, i = cKDTree(sphere_xyz(st["lat"].to_numpy(), st["lon"].to_numpy())).query(sphere_xyz(t["stop_lat"].to_numpy(), t["stop_lon"].to_numpy()), k=k, distance_upper_bound=150.0)
    h, v, station = np.full(len(t), np.nan), np.full(len(t), np.nan), np.full(len(t), -1)
    first, top = np.full(len(t), np.inf), np.full(len(t), -1.0)
    for j in range(k):
        rows = np.nonzero(np.isfinite(d[:, j]) & (d[:, j] <= first + SAME_STATION_M))[0]
        if not len(rows):
            continue
        s = i[rows, j]
        ok = (z["mode"][s] == mode[rows, None]) & (z["h"][s] > 0)
        val = np.where(ok, sp.stop_score(np.maximum(z["mode"][s], 0), np.maximum(z["h"][s], 1.0), z["v"][s], p), -1.0)
        b, q = val.argmax(axis=1), val.max(axis=1)
        first[rows] = np.where(ok.any(axis=1), np.minimum(first[rows], d[rows, j]), first[rows])
        up = q > top[rows]
        to, s, b = rows[up], s[up], b[up]
        h[to], v[to], station[to], top[to] = z["h"][s, b], z["v"][s, b], s, q[up]
    return h, v, station


def same_stops(ids: Sequence, lat: np.ndarray, lon: np.ndarray) -> list:
    """Rows that are one stop listed by several feeds: the same ``stop_id`` within ``SAME_ID_M`` of the first; returns the groups of two or more."""
    from geohierarchy.sphere import sphere_xyz

    xyz, by = sphere_xyz(lat, lon), {}
    for r, i in enumerate(ids):
        by.setdefault(i, []).append(r)
    out = []
    for rows in by.values():
        while len(rows) > 1:
            near = np.linalg.norm(xyz[rows] - xyz[rows[0]], axis=1) <= SAME_ID_M
            if near.sum() > 1:
                out.append([r for r, n in zip(rows, near) if n])
            rows = [r for r, n in zip(rows, near) if not n]
    return out


def score_stops(spec: CountrySpec, fit: dict) -> None:
    """Writes ``results/stops_fit.parquet`` of every unit: the score of its stops."""
    p = params(fit)
    lo, hi = np.array([spec.speed_clip[i] for i in range(3)]).T
    f = spec.scoring / "station_lines.parquet"
    lines = dict(pl.read_parquet(f).iter_rows()) if f.is_file() else {}
    own = total = 0
    for f in sorted((Path(spec.root) / spec.units_folder).glob("*/results/stops_by_id.parquet")):
        t = pl.read_parquet(f, columns=["stop_id", "stop_lat", "stop_lon", "scoring_mode", "mode_category", "headway_minutes", "avg_speed_kmh", "route_info"])
        mode = t.select(pl.coalesce(pl.col("scoring_mode").cast(pl.String), pl.col("mode_category").cast(pl.String))).to_series().replace_strict(MODES, default=0, return_dtype=pl.Int64).to_numpy().copy()
        sh, sv, station = station_service(spec, t, mode, p)
        own, total = own + int(np.isfinite(sh).sum()), total + len(t)
        h = np.where(np.isfinite(sh), sh, t["headway_minutes"].cast(pl.Float64).to_numpy())
        v = np.where(np.isfinite(sv), sv, t["avg_speed_kmh"].cast(pl.Float64).to_numpy())
        info = t["route_info"].to_list()
        score = np.where(np.isfinite(h), sp.stop_score(mode, np.nan_to_num(h, nan=999.0), np.clip(np.nan_to_num(v, nan=5.0), lo[mode], hi[mode]), p), -1.0)
        for rows in same_stops(t["stop_id"].to_list(), t["stop_lat"].to_numpy(), t["stop_lon"].to_numpy()):   # one stop: the service of its best row, the lines of all
            best = rows[int(np.argmax(score[rows]))]
            joined = ";".join(dict.fromkeys(x for r in rows for x in (info[r] or "").split(";") if x)) or None
            for r in rows:
                h[r], v[r], station[r], mode[r], info[r] = h[best], v[best], station[best], mode[best], joined
        hh, vv = np.nan_to_num(h, nan=999.0), np.clip(np.nan_to_num(v, nan=5.0), lo[mode], hi[mode])
        pl.DataFrame({"stop_id": t["stop_id"], "score_station": station, "route_info": pl.Series(counted_lines(info, station, lines), dtype=pl.String), "headway_minutes": h, "avg_speed_kmh": v, "mrc_score": sp.mrc(mode, p), "frequency_score": sp.headway_score(hh, p),
                      "speed_score": sp.speed_score(vv, p), "stop_score": sp.stop_score(mode, hh, vv, p)}).write_parquet(f.with_name("stops_fit.parquet"))
    print(f"stops: {total}, with their station's service {own / total:.1%}")


def grid(cells: np.ndarray, center: Sequence[float]) -> tuple:
    """Hexagon coordinates (i, j) of res-8 cells, with the empty bands between groups of cells cut to ``ORIGIN_GAP``: distances up to it stay right. ``center``: (lon, lat) of the country."""
    o = h3.latlng_to_cell(*center[::-1], 8)
    ij = np.array([h3.cell_to_local_ij(o, c) for c in cells])
    out = []
    for v in ij.T:
        u = np.unique(v)
        step = np.minimum(np.diff(u, prepend=u[0]), ORIGIN_GAP)
        out.append(np.cumsum(step)[np.searchsorted(u, v)])
    return out[0].astype(np.uint16), out[1].astype(np.uint16)


DISKS = range(17)                    # those the fit sums over (transitlos.fit.national)


def write_disks(folder: Union[str, Path], center: Sequence[float], sizes: Sequence[int] = DISKS) -> None:
    """``disk_<k>_<n>.npy``: for every res-8 cell of the fit the rows of hexagons of its disk ``k``, each as a piece ``[first, last)`` of the cells sorted by hexagon row (``order_<n>.npy``): a sum over the
    disk is then ``2 k + 1`` differences of one running sum. ``centres_<n>.npy``: their longitudes and latitudes. (The fit runs in an interpreter without h3.)"""
    folder = Path(folder)
    c = pl.read_parquet(folder / "cells.parquet", columns=["id", "place", "unit"])
    c8 = np.unique(parents(c.filter((pl.col("unit") >= 0).any().over("place"))["id"].to_numpy(), 8))     # the places with a survey: those of the fit
    for f in (*folder.glob("disk_*.npy"), *folder.glob("order_*.npy"), *folder.glob("centres_*.npy")):
        f.unlink()
    i, j = (x.astype(np.int64) for x in grid(cell_text(c8), center))
    wide = 100_000      # more than any row is long
    key = (i + 50) * wide + j + 50
    order = np.argsort(key)
    np.save(folder / f"order_{len(c8)}.npy", order)
    np.save(folder / f"centres_{len(c8)}.npy", np.stack(cell_centres(c8)[::-1]))
    for k in sizes:
        a = np.arange(-k, k + 1)
        first = np.searchsorted(key[order], key[:, None] + a * wide + np.maximum(-k, a - k))
        last = np.searchsorted(key[order], key[:, None] + a * wide + np.minimum(k, a + k), side="right")
        np.save(folder / f"disk_{k}_{len(c8)}.npy", np.stack([first, last]).astype(np.int32))
