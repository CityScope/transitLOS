"""One relation between level of service and transit share for a whole country, fitted to every survey unit at once (GPU, a few minutes), with the curves of the score.

    from transitlos.fit import national
    national.run(folder, out, name)        # run with TORCH_PYTHON -> out/national.json (the model), out/national_units.npz (held-out predictions, the R2 table of the map)

``folder`` holds what the study prepares: ``cells.parquet`` (the populated res-11 cells: ``id, place, own, unit, pop, lit``, census columns, and of their survey unit ``share, real, people, weight, block``),
``options.parquet`` (their services: ``cell, m, h, v, d``) and the disks of :func:`transitlos.country.share_model.write_disks`.

The country has its own curves (:mod:`.evidence`: the speed first, then waiting, walk and mode) and one relation (:mod:`.relation`), the same everywhere: no place has a parameter, and without service there is
no transit use (``base``). A place has the service of its own and ``surroundings`` times the people's mean service around, since a trip also needs service at its other end; the share is proportional to both
together. How far the surroundings reach is one of the things the fit finds (:data:`REACH`). The density within 1 km and the census come last and only move single places around that line.
:mod:`transitlos.country.share_model` applies it. A unit's share is the people-weighted mean over its cells, and every figure is on units left out: five folds of whole blocks, each with curves fitted without
it. The literature score goes through the same relation, folds and weights.
"""
from __future__ import annotations

from typing import Any

import json
from pathlib import Path

import numpy as np
import polars as pl
import torch
from scipy.sparse import coo_matrix, csr_matrix, diags, vstack

from .evidence import STOP_TOP, Grid, Options, estimate, surroundings
from .invented import check
from .relation import Relation, controls_only
from .relation import fit as fit_relation
from .spatial import Group, distance_matrix
from .variants import Place

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional
    from typing import Sequence
    from typing import Union

DEV = "cuda" if torch.cuda.is_available() else "cpu"
CENSUS = pl.selectors.float() - pl.selectors.by_name("pop", "lit", "share", "people", "weight")     # of the cells' columns
FEW = ("incomePerCapitaMean", "poverty_share", "education_basic_or_less_share", "under18_share", "over65_share")      # the short list of census columns
AREA8 = 0.7373                      # km2 of a res-8 cell
NEAR = 1                            # res-8 disk of the density (about 1 km): one distance explains areas left out better than two
REACH = tuple(range(17))            # res-8 disks tried for the surroundings: about 0.5 km (the cell itself), then every 0.92 km up to 15
FOLDS = 5
REGION = 100                        # survey units: a place with so many has errors of a size of its own
ROUNDS = 6                          # refits until the limit of a stop and the scale agree
TOP = 0.9                           # the transit share that a level of service of 100 stands for: sets the scale of the score


def T(a: object, t: torch.dtype = torch.float32) -> torch.Tensor:
    """``a`` as a tensor on the device."""
    return torch.as_tensor(np.asarray(a), dtype=t, device=DEV)


def take(x: torch.Tensor, i: torch.Tensor) -> torch.Tensor:
    """``x[i]`` with a fast gradient (that of plain indexing takes twenty times as long)."""
    return torch.index_select(x, 0, i.reshape(-1)).reshape(i.shape)


def parent(ids: np.ndarray, res: int) -> np.ndarray:
    """The parents at resolution ``res`` of H3 cell numbers."""
    r = np.uint64(res)
    return (ids & ~(np.uint64(0xF) << np.uint64(52))) | (r << np.uint64(52)) | ((np.uint64(1) << np.uint64((15 - res) * 3)) - np.uint64(1))


class Data:
    """The cells of the places that have a survey, each with its unit's number, observed share and weight (``cells.parquet``), and their service options."""

    def __init__(self, folder: Path, columns: Optional[Sequence[str]] = None) -> None:
        """``columns``: census columns that count; None: all."""
        self.folder = Path(folder)
        a = pl.read_parquet(self.folder / "cells.parquet").with_row_index("row").filter((pl.col("unit") >= 0).any().over("place"))
        at = np.full(int(a["row"].max()) + 1, -1)
        at[a["row"].to_numpy()] = np.arange(len(a))
        it = pl.read_parquet(self.folder / "options.parquet")
        c = np.full(int(it["cell"].max()) + 1, -1)
        c[:len(at)] = at[:len(c)]
        c = c[it["cell"].to_numpy()]
        it = it.filter(pl.Series(c >= 0))
        self.own = a["own"].to_numpy()
        own = pl.col("own")     # the cells of the margin are another place's people, without their services here
        a = a.with_columns(pl.when(own).then("pop").otherwise(0).alias("pop"), pl.when(own).then("unit").otherwise(-1).alias("unit"))
        self.units = a.filter(pl.col("unit") >= 0).group_by("unit").agg(pl.col("place", "share", "real", "people", "weight", "block").first()).sort("unit")
        self.unit = T(np.where(a["unit"].to_numpy() >= 0, np.searchsorted(self.units["unit"].to_numpy(), a["unit"].to_numpy()), -1), torch.int64)
        self.census = a.select(CENSUS)
        self.census = self.census if columns is None else self.census.select(c for c in columns if c in self.census.columns)
        self.nc, self.nu, ids = len(a), len(self.units), a["id"].to_numpy()
        self.pop, self.lit = T(a["pop"]), T(a["lit"])
        self.c, self.m, self.h, self.v, self.d = T(c[c >= 0], torch.int64), T(it["m"], torch.int64), T(it["h"]), T(it["v"]), T(it["d"])
        self.inn = torch.nonzero(self.unit >= 0).squeeze(1)
        self.upop = torch.zeros(self.nu, dtype=torch.float64, device=DEV).index_add(0, self.unit[self.inn], self.pop[self.inn].double())
        self.c8, inv = np.unique(parent(ids, 8), return_inverse=True)
        self.inv = T(inv, torch.int64)
        self.cells_unit = T(np.maximum(self.unit.cpu().numpy(), 0), torch.int64)
        self.disks: dict = {}
        self.pop8 = self.to8(self.pop)
        u = self.units
        self.y, self.w, self.people, self.real = (u[k].to_numpy() for k in ("share", "weight", "people", "real"))
        self.group = u.select(pl.struct("place", "real").rank("dense"))["place"].to_numpy().astype(int) - 1   # a place's own surveys and its converted ones are judged apart
        block = u["block"].to_numpy()
        self.fold = np.random.default_rng(1).integers(0, FOLDS, block.max() + 1)[block]
        self.scales: list = []           # of the controls, as [name, mean, sd, lowest, highest] of the units
        place, cens = self.controls()
        self.X = {"density": T(np.column_stack(place)), "census": T(np.column_stack([*place, *cens]))}

    def to8(self, x: torch.Tensor) -> torch.Tensor:
        """Sum of a cell value in every res-8 cell."""
        return torch.zeros(len(self.c8), device=DEV).index_add(0, self.inv, x)

    def disk(self, x8: torch.Tensor, k: int) -> torch.Tensor:
        """Sums over the disk ``k`` of every res-8 cell."""
        if k not in self.disks:
            n = len(self.c8)
            self.order = T(np.load(self.folder / f"order_{n}.npy"), torch.int64)
            self.disks[k] = T(np.load(self.folder / f"disk_{k}_{n}.npy"), torch.int64)   # share_model.write_disks
        first, last = self.disks[k]
        run = torch.cat([torch.zeros(1, dtype=torch.float64, device=DEV), torch.cumsum(take(x8, self.order).double(), 0)])
        return (take(run, last) - take(run, first)).sum(1).clamp(min=0).to(x8.dtype)

    def near(self, s: torch.Tensor, k: int) -> torch.Tensor:
        """People-weighted mean of ``s`` over the disk ``k`` around every cell."""
        return take(self.disk(self.to8(self.pop * s), k) / self.disk(self.pop8, k).clamp(min=1e-6), self.inv)

    def unit_mean(self, x: torch.Tensor) -> torch.Tensor:
        """People-weighted sum of ``x`` over every unit's cells."""
        return torch.zeros(self.nu, dtype=torch.float64, device=DEV).index_add(0, self.unit[self.inn], self.pop[self.inn].double() * take(x, self.inn).double()) / self.upop.clamp(min=1e-9)

    def density(self, k: int) -> np.ndarray:
        """Log of the people per km2 within the disk ``k``, mean of every unit."""
        return self.unit_mean(torch.log1p(self.disk(self.pop8, k) / ((3 * k * (k + 1) + 1) * AREA8))[self.inv]).cpu().numpy()

    def controls(self) -> tuple:
        """Standardised unit values: the density (log of the people per km2 within 1 km, and its square), and the census columns with the streets."""
        def z(name: str, v: np.ndarray) -> np.ndarray:
            k = (self.w > 0) & np.isfinite(v)
            m = np.average(v[k], weights=self.w[k])
            s = max(np.sqrt(np.average((v[k] - m) ** 2, weights=self.w[k])), 1e-9)
            self.scales.append([name, float(m), float(s), float(v[k].min()), float(v[k].max())])
            return np.where(np.isfinite(v), (v - m) / s, 0)

        place, out = [], []
        x = z(f"density_{NEAR}", self.density(NEAR))
        place += [x, x ** 2]
        for c in self.census.columns:
            v = self.census[c].fill_null(np.nan).to_numpy()
            if c.startswith("street_"):
                v = self.unit_mean(torch.log1p(self.disk(self.to8(T(np.where(self.own, np.nan_to_num(v), 0))), 1) / (7 * AREA8))[self.inv]).cpu().numpy()
            else:
                ok = np.isfinite(v)
                a, b = self.unit_mean(T(np.where(ok, v, 0))).cpu().numpy(), self.unit_mean(T(ok.astype(np.float32))).cpu().numpy()
                v = np.where(b > 0.3, a / np.maximum(b, 1e-9), np.nan)
                v = np.log(v) if c == "incomePerCapitaMean" else v
            out.append(z(c, v))
        return place, out


class Model:
    """The score of the cells and the country's relation."""

    def __init__(self, d: Data, cap: float = float("inf")) -> None:
        self.d = d
        self.rel = Relation(d.unit[d.inn], d.pop[d.inn], d.nu, torch.zeros(d.nu, dtype=torch.int64, device=DEV))
        self.y, self.w = T(d.y, torch.float64), T(d.w, torch.float64)
        self.people = T(np.where(d.real, d.people, 0), torch.float64)       # the converted shares do not set the line
        self.reach = None
        self.options = Options(d.h, d.v, d.d, d.m, d.c, d.nc, cap)
        self.distance = distance_matrix(*(d.unit_mean(take(T(x), d.inv)).cpu().numpy() for x in np.load(d.folder / f"centres_{len(d.c8)}.npy")))

    def _reach(self, k: int) -> Any:
        """``(units, res-8 cells)``: what the people-weighted scores of the res-8 cells give the units' mean of the service around their people, within the disk ``k``."""
        d = self.d
        people = d.disk(d.pop8, k).clamp(min=1e-6).cpu().numpy()        # reads the disk
        unit, at = d.unit[d.inn].cpu().numpy(), d.inv[d.inn].cpu().numpy()
        of = coo_matrix((d.pop[d.inn].cpu().numpy().astype(float) / d.upop.cpu().numpy()[unit], (unit, at)), (d.nu, len(d.c8))).tocsr()
        rows = np.unique(of.indices)
        first, last = (x[rows].cpu().numpy() for x in d.disks[k])
        n = (last - first).ravel()
        cell = np.repeat(first.ravel() - np.r_[0, np.cumsum(n)[:-1]], n) + np.arange(n.sum())
        disk = csr_matrix((np.ones(len(cell)), d.order.cpu().numpy()[cell], np.r_[0, np.cumsum(n.reshape(first.shape).sum(1))]), (len(rows), len(d.c8)))
        return of[:, rows] @ diags(1 / people[rows]) @ disk

    def parts(self, s: torch.Tensor) -> torch.Tensor:
        """The units' mean level of service and that of what is around them, within every one of :data:`REACH`."""
        d = self.d
        if self.reach is None:
            m = vstack([self._reach(k) for k in REACH]).tocsr()
            self.reach = torch.sparse_csr_tensor(torch.as_tensor(m.indptr, dtype=torch.int64), torch.as_tensor(m.indices, dtype=torch.int64), T(m.data).cpu(), m.shape, device=DEV)
        return torch.cat([d.unit_mean(s).float()[None], (self.reach @ d.to8(d.pop * s)).reshape(len(REACH), d.nu)])

    def cells(self, s: torch.Tensor, part: int, a: float) -> torch.Tensor:
        """The level of service of the units' cells with ``a`` times the people's mean around them (``part``: which of :data:`REACH`, from 1)."""
        return take(s + a * self.d.near(s, REACH[part - 1]) if part else s, self.d.inn)

    def group(self, kept: np.ndarray) -> dict:
        """The units with a share of their own among ``kept`` (boolean), as :func:`.evidence.estimate` takes them."""
        d, i = self.d, np.flatnonzero(kept & (np.where(self.d.real, self.d.people, 0) > 0))
        place = d.units["place"].to_numpy().astype(str)[i]
        names, count = np.unique(place, return_counts=True)
        return {"country": (Group(d.y[i], self.distance[np.ix_(i, i)], d.people[i], False, np.where(np.isin(place, names[count >= REGION]), place, "")), i)}

    def held_out(self, scores: Sequence, controls: Optional[torch.Tensor] = None) -> np.ndarray:
        """Every unit's share predicted without its fold. ``scores``: the units' cells' level of service (:meth:`cells`) of every fold, None: the controls alone."""
        d, X, mu = self.d, None if controls is None else self.d.X[controls], np.zeros(self.d.nu)
        for k in range(FOLDS):
            kept = T(d.fold != k, torch.float64)
            if scores is None:
                p = controls_only(X, self.y, self.w * kept, self.rel.g)
            else:
                q, state = fit_relation(self.rel, scores[k], X, self.y, self.people * kept, self.w * kept)
                with torch.no_grad():
                    p, _ = self.rel(q, scores[k], X, state=state)
            mu[d.fold == k] = p.cpu().numpy()[d.fold == k]
        return mu


class Country(Place):
    """A country for :mod:`.variants`."""

    def __init__(self, d: Data, cap: float = float("inf")) -> None:
        self.m = Model(d, cap)
        self.options, self.parts, self.cells = self.m.options, self.m.parts, self.m.cells
        self.names, self.folds, self.near, self.wide = [f"{0.92 * k or 0.5:.1f} km" for k in REACH], [d.fold != k for k in range(FOLDS)], REACH.index(NEAR), REACH.index(NEAR)

    def group(self, kept: np.ndarray) -> dict:
        """The units as :func:`.evidence.estimate` takes them."""
        return self.m.group(kept)

    def density(self, i: int) -> torch.Tensor:
        """The density within a distance and its square, standardised."""
        d, x = self.m.d, self.m.d.density(REACH[i])
        x = (x - np.average(x, weights=d.w)) / max(np.sqrt(np.cov(x, aweights=d.w)), 1e-9)
        return T(np.column_stack([x, x ** 2]))

    def census(self, few: bool) -> torch.Tensor:
        """The controls of :class:`Data`."""
        X, columns = self.m.d.X["census"], self.m.d.census.columns
        n = X.shape[1] - len(columns)
        return X[:, [*range(n), *(n + i for i, c in enumerate(columns) if not few or c in FEW)]]

    def r2(self, scores: Sequence, X: Optional[torch.Tensor] = None) -> float:
        """R2 of the units left out."""
        d = self.m.d
        d.X["variant"] = X
        mu, w = self.m.held_out(scores, None if X is None else "variant"), np.where(d.real, d.people, 0)
        return 1 - float((w * (mu - d.y) ** 2).sum() / (w * (d.y - np.average(d.y, weights=w)) ** 2).sum())


def report(d: Data, name: str, mu: np.ndarray) -> None:
    """Print the errors of the predicted shares."""
    w = np.where(d.real, d.people, 0)     # the converted shares are no observation
    k = w > 0
    m = np.average(d.y[k], weights=w[k])
    e = mu - d.y
    t = pl.DataFrame({"p": d.units["place"].to_numpy()[k], "w": w[k], "e": 100 * w[k] * e[k]}).group_by("p").sum()
    b = (t["e"] / t["w"]).abs().to_numpy()
    print(f"{name:20s} R2 {1 - (w * e * e).sum() / (w[k] * (d.y[k] - m) ** 2).sum():.3f}  rmse {100 * np.sqrt(np.average(e[k] ** 2, weights=w[k])):.2f}  "
          f"people in units over 6 points {w[np.abs(e) > 0.06].sum() / w.sum():.0%}, places {(b > 6).sum()}/{len(b)}", flush=True)


def plain(q: dict, state: dict, a: float) -> dict:
    """The relation of a country (one group) as numbers, of the level of service with ``near`` times that around: slope ``k``, mean ``m`` and mean share ``y0``, the two that keep them (``level``, ``tilt``),
    strengths of the controls (``b``) and the line that is taken off them (``moved_line``)."""
    b = q["b"].double()
    return {**{k: float(state[k][0]) for k in ("k", "m", "y0", "level", "tilt")}, "near": a, "b": b.tolist(), "moved_line": [float(v[0] @ b) for v in state["X"]]}


def rescaled(m: dict, k: float) -> dict:
    """The relation (:func:`plain`) for a level of service ``k`` times as large: the same shares."""
    c, d = m["moved_line"]
    return {**m, "k": m["k"] / k, "m": m["m"] * k, "tilt": m["tilt"] / k, "moved_line": [c, d / k]}


def scale(model: Model, score: torch.Tensor, curves: dict) -> float:
    """What the score is multiplied by for the mean level of service to be the mean share / :data:`TOP`."""
    with torch.enable_grad():
        _, state = fit_relation(model.rel, model.cells(score, curves["part"], curves["surroundings"]), model.d.X["census"], model.y, model.people, model.w)
    return float(state["y0"][0]) / TOP / float((model.people * model.d.unit_mean(score)).sum() / model.people.sum())


def run(folder: Union[str, Path], out: Union[str, Path], name: str, base: str = "never") -> dict:
    """Fits the country's curves and relation and writes ``national.json`` and ``national_units.npz`` into ``out``; returns the model.

    Args:
        folder: The prepared data (see the module).
        out: Folder of the results.
        name: Name of the scoring on the map.
        base: As in :func:`.evidence.estimate`; a country has no base (the test is in the results all the same).
    """
    d, out = Data(folder), Path(out)
    every, cap = np.ones(d.nu, bool), STOP_TOP
    with torch.no_grad():
        for _ in range(ROUNDS):      # the most a stop is worth is 1 on the scale of the score, which the fit sets
            model = Model(d, cap)
            grid = Grid(model.options, model.parts)
            found = estimate(grid, model.group(every), base=base)
            curves = found["curves"]
            full = model.options.score(curves)
            k = scale(model, full, curves)
            print(f"stop limit {cap:.3f}, scale {k:.3f}", flush=True)
            if abs(cap * k - 1) < 0.02:
                break
            cap = 1 / k
        print(json.dumps({k: v for k, v in found.items() if k != "band"}), flush=True)
        folds = [estimate(grid, model.group(d.fold != k), (curves["part"],), "given")["curves"] for k in range(FOLDS)]
        lit = model.parts(d.lit).cpu().numpy()
        near = [surroundings(lit, model.group(kept)) for kept in [every, *(d.fold != k for k in range(FOLDS))]]
        scores = {"Fit": [model.cells(model.options.score(c), c["part"], c["surroundings"]) for c in folds], "Literature": [model.cells(d.lit, *a) for a in near[1:]]}
    pred = {f"none_{c}": model.held_out(None, c) for c in d.X}
    for n, s in scores.items():
        for c in ("los", *d.X):
            pred[f"{n}_{c}"] = model.held_out(s, None if c == "los" else c)
    for n, mu in pred.items():
        report(d, n, mu)
    link = {}
    for n, s, (part, a) in (("Fit", full, (curves["part"], curves["surroundings"])), ("Literature", d.lit, near[0])):
        q, state = fit_relation(model.rel, model.cells(s, part, a), d.X["census"], model.y, model.people, model.w)
        link[n] = {**plain(q, state, a), "disk": REACH[max(part, 1) - 1]}
    res = {"name": name, "curves": {**curves, "scale": k}, **{x: found[x] for x in ("band", "points", "shapes", "tests")}, "folds": folds, "scales": d.scales, "fit": rescaled(link["Fit"], k),
           "literature": link["Literature"]}
    (out / "national.json").write_text(json.dumps(res, indent=1))
    np.savez(out / "national_units.npz", place=d.units["place"].to_numpy().astype(str), y=d.y, w=np.where(d.real, d.people, 0), **pred)
    return res


def invented(folder: Union[str, Path], out: Union[str, Path], truths: int = 24, cap: Optional[float] = None) -> list:
    """Writes how well the ways of fitting find invented curves on this country (:func:`.invented.compare`) as text; returns the rows. ``cap``: the most a stop is worth (``top`` of the fit)."""
    d = Data(folder)
    model = Model(d, STOP_TOP if cap is None else cap)
    with torch.no_grad():
        return check(Grid(model.options, model.parts), model.group(np.ones(d.nu, bool)), out, truths, "never")
