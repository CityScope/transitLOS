"""A city's transit network as the map holds it (the exported stations, profiles, cells and route departures) with the score of every cell for any `ScoreParams`, and the
change of the headway of routes (`retime`): what the scenarios of the browser compute, run from Python.

    net = CityNet.load(city_dir)                 # city_dir: the city folder (scoring/ for the tables, web/<city>/ for the browser data)
    S = net.cell_scores(params)                  # value of every cell, 0-100 as the map shows it
    f = np.ones(net.n_routes); f[:] = 0.5        # headway factor of every route
    S2 = net.cell_scores(params, net.with_factors(f))
"""
from __future__ import annotations

from typing import Iterable

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import polars as pl

from transitlos.transit import retime
from transitlos.scoring import params as sc

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from transitlos.access.headway_core import HeadwayNet
    from typing import Sequence
    from typing import Union


@dataclass
class Profiles:
    md: np.ndarray   # (S, P) mode, -1 = none
    hh: np.ndarray
    vv: np.ndarray
    np_: np.ndarray  # (S,) number of profiles


def _stop_values(params: sc.ScoreParams, md: np.ndarray, hh: np.ndarray, vv: np.ndarray) -> np.ndarray:
    """Stop score of every station and profile (0 where there is no profile)."""
    return np.where(md >= 0, sc.stop_score(np.maximum(md, 0), hh, vv, params), 0.0)


def _cell_values(params: sc.ScoreParams, md: np.ndarray, hh: np.ndarray, vv: np.ndarray, np_: np.ndarray, cst: np.ndarray, cdist: np.ndarray, K: int, cells: Optional[np.ndarray] = None, ss: Optional[np.ndarray] = None) -> np.ndarray:
    """Value 0-100 of the cells (all, or those of ``cells``): the best over their stations and profiles of stop score x walk decay, then the output transform. ``ss``: the stop scores
    (:func:`_stop_values`) when the caller has them."""
    if ss is None:
        ss = _stop_values(params, md, hh, vv)
    cs = cst.reshape(-1, K) if cells is None else cst.reshape(-1, K)[cells]
    cd = cdist.reshape(-1, K) if cells is None else cdist.reshape(-1, K)[cells]
    best = np.zeros(len(cs))
    for k in range(K):
        s = cs[:, k]
        ok = s >= 0
        si = np.maximum(s, 0)
        n = np.where(ok, np_[si], 0)
        valid = np.arange(int(n.max()) if len(n) else 0)[None, :] < n[:, None]
        r, q = np.nonzero(valid)                              # only the real (cell, profile) pairs: most of the P slots are empty
        if not len(r):
            continue
        sv = ss[si[r], q]
        val = sv * sc.walk_decay(cd[r, k].astype(float), sv, np.maximum(md[si[r], q], 0), params)
        st = np.flatnonzero(np.r_[True, r[1:] != r[:-1]])   # r is sorted: the best of each cell's pairs
        best[r[st]] = np.maximum(best[r[st]], np.maximum.reduceat(val, st))
    o = params.out_transform
    if o and o.get("kind") == "log1p":
        best = np.log1p(best / o["eps"]) / o["ref"]
    return (np.minimum(best, 1.0) if params.cap or o else best) * 100.0


def level_of_hexagons(cells: np.ndarray, people: np.ndarray, level: np.ndarray, hexagons: Sequence[str]) -> np.ndarray:
    """Level of service of each hexagon (H3 text ids of one resolution): the mean of the cells inside it by people; a coarser cell gives its value to the hexagons in it; 0 where no station is in reach."""
    from geohierarchy.h3_vector import parent_rows, parents

    cells = np.asarray(cells, np.uint64)
    row, w = parent_rows(hexagons, cells), np.where(people > 0, people, 1e-6)
    k = row >= 0
    total = np.bincount(row[k], w[k], len(hexagons))
    out, todo = np.bincount(row[k], w[k] * level[k], len(hexagons)) / np.where(total > 0, total, 1), total == 0
    ids, res = np.array([int(x, 16) for x in hexagons], np.uint64), ((cells >> np.uint64(52)) & np.uint64(15)).astype(int)
    for r in sorted(set(res[~k].tolist()), reverse=True):
        at = np.flatnonzero(~k & (res == r))
        at = at[np.argsort(cells[at], kind="stable")]
        up = parents(ids, r)
        p = np.minimum(np.searchsorted(cells[at], up), len(at) - 1)
        hit = todo & (cells[at][p] == up)
        out[hit], todo = level[at[p[hit]]], todo & ~hit
    return out


class CityNet:
    """Stations, profiles, cells and departures of one city."""

    def __init__(self, base: Profiles, cst: np.ndarray, cdist: np.ndarray, K: int, pop: np.ndarray, h3: np.ndarray, routes: List[dict], deps: Dict[int, dict], T: float, build: sc.ScoreParams) -> None:
        self.base, self.cst, self.cdist, self.K, self.pop, self.h3, self.routes, self.deps, self.T, self.build = base, cst, cdist, K, pop, h3, routes, deps, T, build
        self.n_routes = len(routes)
        n = base.md.shape[0]
        cnt = np.zeros(n + 1, np.int64)
        s = cst[cst >= 0]
        np.add.at(cnt, s + 1, 1)
        order = np.argsort(np.where(cst >= 0, cst, n), kind="stable")
        self._st2cell = (np.cumsum(cnt), (order[: len(s)] // K).astype(np.int64))
        self.stations_of = [np.asarray(r["st"], int) for r in routes]
        self.P = base.md.shape[1]

    @staticmethod
    def load(city_dir: Union[str, Path]) -> "CityNet":
        """The network of a city's web folder."""
        d = Path(city_dir)
        name = d.name
        web = d / "web" / name
        meta = json.loads((web / "meta.json").read_text())
        S, P, K, nc = meta["S"], meta["P"], meta["K"], meta["nc"]
        rd = lambda f, t: np.fromfile(web / f, t)  # noqa: E731
        base = Profiles(rd("stop_mode.bin", np.int8).reshape(S, P).astype(np.int64), rd("stop_h.bin", np.float32).reshape(S, P).astype(float),
                        rd("stop_v.bin", np.float32).reshape(S, P).astype(float), rd("stop_np.bin", np.int32).astype(np.int64))
        ncol = len(meta.get("count_columns") or [])
        pop = rd("cell_counts.bin", np.float32).reshape(nc, ncol)[:, 0].astype(float) if ncol else np.ones(nc)
        h3 = rd("cell_h3.bin", np.uint64) if meta.get("has_ids") else None
        rj = json.loads((web / "routes" / "routes.json").read_text())
        T = rj["window"][1] - rj["window"][0]
        sp = pl.read_parquet(d / "scoring" / "stop_profiles.parquet", columns=["lat", "lon"])
        place = lambda lat, lon: (pl.col(lat).cast(pl.Float64).round(6).alias("y"), pl.col(lon).cast(pl.Float64).round(6).alias("x"))   # noqa: E731
        key = sp.with_row_index("station").select("station", *place("lat", "lon")).unique(["y", "x"], keep="last")
        files = sorted((d / "scoring").glob("route_departures_*.parquet"))
        deps: Dict[int, dict] = {}
        if files:
            routes = pl.DataFrame({"route_id": [r["id"] for r in rj["routes"]], "route": np.arange(len(rj["routes"]))})
            dep = (pl.read_parquet(files[0]).with_columns(place("station_lat", "station_lon")).join(key, on=["y", "x"]).join(routes, on="route_id", how="left")
                   .select("station", "route", pl.col("sector").alias("sec"), (pl.col("departure_time").cast(pl.Float64) - rj["window"][0]).alias("t"), "rank", pl.col("dist_m").cast(pl.Float64).alias("dist"),
                           pl.col("time_s").cast(pl.Float64).alias("tm"), pl.col("route_id").str.extract(r"^g(\d+):").cast(pl.Int64).alias("grp"))
                   .sort("station", "route", "sec", "t"))
            cols = {c: dep[c].to_numpy() for c in ("t", "sec", "rank", "dist", "tm", "route", "grp")}
            who, start = np.unique(dep["station"].to_numpy(), return_index=True)
            for s_, i, j in zip(who, start, np.r_[start[1:], len(dep)]):
                deps[int(s_)] = {c: v[i:j] for c, v in cols.items()}
        return CityNet(base, rd("cell_station.bin", np.int32), rd("cell_dist.bin", np.uint16), K, pop, h3, rj["routes"], deps, T, sc.DEFAULT)

    def compiled(self, params: sc.ScoreParams, as_shown: bool = False) -> HeadwayNet:
        """The network as ``access.headway_core.HeadwayNet``, in compiled code: the goal search, and the level of service (0-1) with other headways.

        Args:
            params: The scoring.
            as_shown: Measure like the map (:meth:`cell_scores`): the exported options of a station until one of its lines changes, and the options the editor keeps after that. Not for the search.
        """
        from .headway_core import HeadwayNet

        who, none = sorted(self.deps), {k: np.zeros(0) for k in ("t", "sec", "rank", "dist", "tm", "route", "grp")}
        n = np.zeros(self.base.md.shape[0], np.int64)
        n[who] = [len(self.deps[s]["t"]) for s in who]
        d = {k: np.concatenate([self.deps[s][k] for s in who]) if who else v for k, v in none.items()}
        part = np.unique(d.pop("grp"), return_inverse=True)[1]
        b, shape = self.base, (-1, self.K)
        shown = dict(most_options=self.P, chosen_by=self.build, profiles=(np.where(np.arange(self.P) < b.np_[:, None], b.md, -1), b.hh, b.vv)) if as_shown else {}
        return HeadwayNet({**d, "part": part, "off": np.r_[0, np.cumsum(n)]}, self.T, params, self.cst.reshape(shape), self.stations_of, metres=self.cdist.reshape(shape), **shown)

    def _rebuild(self, prof: Profiles, stations: Iterable[int], fac: Dict[int, float]) -> None:
        """Rebuild (in place) the profiles of ``stations`` from their departures with the headway factors ``fac`` (route -> factor)."""
        qf = lambda m, h, v: float(sc.stop_score(np.array([m]), np.array([h]), np.array([v]), self.build)[0])   # noqa: E731
        changed = {int(s) for r, f in fac.items() if f != 1.0 for s in self.stations_of[r]}
        for s in stations:
            if int(s) not in changed:      # its routes run as today again
                b = self.base
                prof.md[s], prof.hh[s], prof.vv[s], prof.np_[s] = b.md[s], b.hh[s], b.vv[s], b.np_[s]
                continue
            pr = retime.select_profiles(retime.candidates(retime.retimed(self.deps[s], fac, self.T), self.T), self.P, qf)
            prof.md[s], prof.hh[s], prof.vv[s] = -1, 0.0, 0.0
            for j, p in enumerate(pr):
                prof.md[s, j], prof.hh[s, j], prof.vv[s, j] = p["mode"], p["h"], p["v"]
            prof.np_[s] = len(pr)

    def with_factors(self, factor: np.ndarray, base: Optional[Profiles] = None) -> Profiles:
        """The profiles with the headway of route r multiplied by ``factor[r]`` (the stations of the changed routes are rebuilt from their departures)."""
        f = np.asarray(factor, float)
        b = base or self.base
        prof = Profiles(b.md.copy(), b.hh.copy(), b.vv.copy(), b.np_.copy())
        changed = {r for r in range(self.n_routes) if abs(f[r] - 1.0) > 1e-12}
        self._rebuild(prof, sorted({int(s) for r in changed for s in self.stations_of[r] if s in self.deps}), {r: float(f[r]) for r in changed})
        return prof

    def touching(self, route: int) -> np.ndarray:
        """Cells that list a station of ``route``."""
        off, cells = self._st2cell
        s = self.stations_of[route]
        return np.unique(np.concatenate([cells[off[i]:off[i + 1]] for i in s])) if len(s) else np.array([], np.int64)

    def cell_scores(self, params: sc.ScoreParams, prof: Optional[Profiles] = None, cells: Optional[np.ndarray] = None, ss: Optional[np.ndarray] = None) -> np.ndarray:
        """Value 0-100 of every cell (or of ``cells``) under ``params`` with the profiles ``prof`` (default: the exported ones); ``ss``: their stop scores, when known."""
        p = prof or self.base
        return _cell_values(params, p.md, p.hh, p.vv, p.np_, self.cst, self.cdist, self.K, cells, ss)


V_OK = [(5, 150, 15), (5, 150, 18), (10, 150, 40)]   # speed range and usual speed (km/h) by mode, as the browser's scenarios


def route_table(net: CityNet, city_dir: Union[str, Path]) -> List[dict]:
    """The routes the scenarios change, ``[{idx, id, mode, length (m), v (km/h), h (min)}]`` (``score_scenarios.js addRoutes``): the typical headway and speed over up to 5 of the route's
    stations, the length of its longest shape (its stops joined when the feed gives none; the stations chain x 1.3 when it is far off)."""
    from transitlos.scenarios import headway as sn
    from transitlos.web.line_store import read_lines

    web = Path(city_dir) / "web" / Path(city_dir).name / "routes"
    lines = read_lines(web / "lines.json")
    lens = sn.route_lengths(lines, net.n_routes)
    ll = np.fromfile(Path(city_dir) / "web" / Path(city_dir).name / "stop_lonlat.bin", np.float32).reshape(-1, 2)
    med = lambda a, d: (sorted(x for x in a if np.isfinite(x))[len([x for x in a if np.isfinite(x)]) // 2] if any(np.isfinite(x) for x in a) else d)   # noqa: E731
    out = []
    for i, r in enumerate(net.routes):
        st = list(r["st"])
        pick = st if len(st) <= 5 else [st[int(k * (len(st) - 1) / 4)] for k in range(5)]
        hs, vs = [], []
        for s in pick:
            d = net.deps.get(int(s))
            if d is None:
                continue
            m = d["route"] == i
            if not m.any():
                continue
            h = min(retime.headway(np.sort(d["t"][m & (d["sec"] == 0)]), net.T), retime.headway(np.sort(d["t"][m & (d["sec"] != 0)]), net.T))
            hs.append(h)
            ok = m & np.isfinite(d["dist"]) & np.isfinite(d["tm"]) & (d["tm"] > 0)
            if ok.any():
                vs.append(d["dist"][ok].sum() / 1000.0 / (d["tm"][ok].sum() / 3600.0))
        t_h, t_v = med(hs, np.nan), med(vs, np.nan)
        ch = 1.3 * sum(sn.haversine(ll[st[k - 1]], ll[st[k]]) for k in range(1, len(st)))
        lens[i] = lens[i] or sn.straight_length(ll[st])
        length = lens[i] if 0 < lens[i] <= 3 * ch + 2000 else ch
        lo, hi, usual = V_OK[r["mode"]] if r["mode"] < 3 else V_OK[0]
        if length > 0 and np.isfinite(t_h):
            out.append({"idx": i, "id": r["id"], "mode": r["mode"], "length": float(length), "v": float(min(t_v, hi) if t_v >= lo else usual), "h": float(t_h)})
    return out
