"""The curves of the score for several cities at once, from the shares of their neighbourhoods (GPU, some minutes).

    from transitlos.fit import cities
    cities.run(folder, out, models)       # run with TORCH_PYTHON -> out: {"curves": {...}, "band": {...}, "tests": {...}, "folds": [...], ...}; models: what the cities' pages need (:func:`city_models`)

``folder`` is one of :mod:`transitlos.fit.cities_data`. The curves come from :mod:`.evidence`: the speed first, then waiting, walk and mode; a city has its own waiting and walk curves around the common ones, which
are the result. The relation from level of service to share is :mod:`.relation`: a line per city through its mean level of service and its mean share, with a base only in the cities where the test asks for one
(:func:`.evidence.base_test`), and the density and the census, which come last and do not move it (one strength for all cities). A new city goes through the same fit: its base, and how far the service around
reaches, are tested, not set.
"""
from __future__ import annotations

from typing import Any

import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .cities_data import CONTROLS, GROUP, SOCIAL
from .cities_data import FEW as FEW_CONTROLS
from .evidence import STOP_TOP, Grid, Options, base_shares, estimate, surroundings
from .invented import check
from .national import DEV, FOLDS, T
from .relation import Relation, controls_only
from .relation import fit as fit_relation
from .spatial import Group, distance_matrix
from .variants import Place

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional
    from typing import Sequence
    from typing import Union

WIDE_KM = 4.0                 # of the density around: one distance explains left-out neighbourhoods better than two
REACH_KM = (0.5, *map(float, range(1, 16)))          # distances tried for the surroundings
RIDGE = 2e-3                  # of the controls
FEW = 15                      # neighbourhoods: with fewer a city says nothing on the curves and its R2 left out is chance
SPEED = (5.0, 150.0)          # km/h, of the services


class Areas:
    """The neighbourhoods: shares ``y``, weights, controls ``X``, their cells and the cells' services."""

    def __init__(self, folder: Union[str, Path], cap: float = float("inf"), few: bool = False) -> None:
        """``cap``: the most a stop is worth; ``few``: only the short list of census columns."""
        u, z = pd.read_parquet(Path(folder) / "areas.parquet"), np.load(Path(folder) / "areas.npz")
        city = u["city"].to_numpy().astype(str)
        self.names, c = np.unique(city, return_inverse=True)
        self.city, self.c, self.nu, self.nc = c, T(c, torch.int64), len(u), len(z["unit"])
        self.ids, self.lon, self.lat, self.lit = u["id"].astype(str).to_numpy(), u["lon"].to_numpy(), u["lat"].to_numpy(), T(z["lit"])
        self.unit, self.pop, self.cell = T(z["unit"], torch.int64), T(z["pop"]), T(z["cell"], torch.int64)
        self.m, self.h, self.v, self.d = T(z["m"], torch.int64), T(z["h"]), T(z["v"]).clamp(*SPEED), T(z["d"])
        self.y, n = u["share"].to_numpy(float), u["n"].to_numpy(float)
        self.mean = np.clip([np.average(self.y[c == k], weights=n[c == k]) for k in range(len(self.names))], 0.03, 0.97)
        m = self.mean[c]
        self.precision = 1 / (m * (1 - m) / n + 0.06 ** 2)      # the noise of the survey and what no model explains
        w = self.precision.copy()
        for k in range(len(self.names)):                         # a city counts by the root of its number of neighbourhoods
            w[c == k] *= np.sqrt((c == k).sum()) / w[c == k].sum()
        self.w = w / w.sum()
        block = np.unique(u["block"].to_numpy().astype(str), return_inverse=True)[1]
        self.fold = np.random.default_rng(5).integers(0, FOLDS, block.max() + 1)[block]
        self.rel = Relation(self.unit, self.pop, self.nu, self.c)
        self.people = self.rel.people
        self.around = {km: self._around(self.lon, self.lat, km) for km in (WIDE_KM, *REACH_KM)}
        self.options = Options(self.h, self.v, self.d, self.m, self.cell, self.nc, cap)
        self.table = u
        self.X = T(self.controls(u, few))

    def controls(self, u: pd.DataFrame, few: bool = False) -> np.ndarray:
        """The density within :data:`WIDE_KM` (standardised in the city, and in the same units everywhere; with their squares) and the census (standardised in the city; a column a city lacks is 0; wealth and education (SOCIAL) have one effect per group of cities)."""
        own = u[CONTROLS[0]].to_numpy(float)
        self.own_density = np.where(np.isfinite(own), own, pd.Series(own).groupby(self.city).transform("median").to_numpy())
        out = self.density(WIDE_KM)
        self.densities = len(out)
        group = u[GROUP].to_numpy() if GROUP in u else np.zeros(self.nu, int)
        first = {(self.names[k], next((c for c in columns if np.isfinite(u[c].to_numpy(float)[self.city == k]).any()), None)) for k in range(len(self.names)) for columns in FEW_CONTROLS}
        for k in CONTROLS[1:]:
            v = u[k].to_numpy(float)
            if few:
                v = np.where([(self.names[c], k) in first for c in self.city], v, np.nan)
                if not np.isfinite(v).any():
                    continue
            v = self.z(v)
            out += [v * (group == g) for g in np.unique(group)] if k in SOCIAL else [v]
        return np.column_stack(out)

    def z(self, x: np.ndarray) -> np.ndarray:
        """``x`` standardised in every city, 0 where unknown."""
        out = np.zeros(self.nu)
        for k in range(len(self.names)):
            i = (self.city == k) & np.isfinite(x)
            if i.sum() > 3 and x[i].std() > 1e-9:
                out[i] = (x[i] - x[i].mean()) / x[i].std()
        return out

    def density(self, km: Optional[float] = None) -> list:
        """The density around a neighbourhood (None: its own, within 1 km), standardised in the city and in the same units everywhere, with their squares."""
        x = self.own_density if km is None else np.log(torch.sparse.mm(self.around[km], T(np.exp(np.nan_to_num(self.own_density)))[:, None])[:, 0].cpu().numpy())
        d, raw = self.z(x), np.nan_to_num(x - pd.Series(x).groupby(self.city).transform("mean").to_numpy()) / 1.2
        return [d, d ** 2, raw, raw ** 2]

    def _around(self, lon: np.ndarray, lat: np.ndarray, km: float) -> torch.Tensor:
        """Sparse weights of the neighbourhoods within ``km`` of each one: their people."""
        people, I, J, W = self.people.cpu().numpy(), [], [], []
        for k in range(len(self.names)):
            r = np.flatnonzero(self.city == k)
            x, y = lon[r] * np.cos(np.radians(lat[r].mean())) * 111.3, lat[r] * 111.3
            w = (np.hypot(x[:, None] - x, y[:, None] - y) <= km) * people[r]
            w /= w.sum(1, keepdims=True)
            a, b = np.nonzero(w)
            I.append(r[a])
            J.append(r[b])
            W.append(w[a, b])
        return torch.sparse_coo_tensor(np.stack([np.concatenate(I), np.concatenate(J)]), T(np.concatenate(W)), (self.nu, self.nu)).coalesce().to(DEV)

    def parts(self, s: torch.Tensor) -> torch.Tensor:
        """The neighbourhoods' mean level of service and that of what is around them, within every one of :data:`REACH_KM`."""
        own = self.rel.mean(s).float()
        return torch.stack([own, *(torch.sparse.mm(self.around[km], own[:, None])[:, 0] for km in REACH_KM)])

    def cells(self, s: torch.Tensor, part: int, a: float) -> torch.Tensor:
        """The cells' level of service with ``a`` times the people's mean around their neighbourhood (``part``: which of :data:`REACH_KM`, from 1)."""
        return s + a * self.parts(s)[part][self.unit] if part else s

    def groups(self, kept: np.ndarray) -> dict:
        """The cities with :data:`FEW` neighbourhoods or more, those of ``kept`` (boolean), as :func:`.evidence.estimate` takes them."""
        out = {}
        for k, name in enumerate(self.names):
            i = np.flatnonzero(kept & (self.city == k))
            if (self.city == k).sum() >= FEW:
                out[str(name)] = Group(self.y[i], distance_matrix(self.lon[i], self.lat[i]), self.precision[i], True), i
        return out

    def bases(self, found: dict) -> torch.Tensor:
        """A value per city from ``{city: base}``, 0 for the others."""
        return T([found.get(str(n), 0.0) for n in self.names], torch.float64)

    def held_out(self, scores: Sequence, X: Optional[torch.Tensor] = None, bases: Optional[Sequence] = None) -> np.ndarray:
        """Every neighbourhood's share predicted without its fold. ``scores``: the cells' level of service (:meth:`cells`) of every fold, None: the controls alone; ``bases``: the cities' bases of every fold."""
        y, w, mu = T(self.y, torch.float64), T(self.w, torch.float64), np.zeros(self.nu)
        for k in range(FOLDS):
            kept = T(self.fold != k, torch.float64)
            if scores is None:
                p = controls_only(X, y, w * kept, self.c, ridge=RIDGE)
            else:
                q, state = fit_relation(self.rel, scores[k], X, y, self.people * kept, w * kept, bases[k], ridge=RIDGE)
                with torch.no_grad():
                    p, _ = self.rel(q, scores[k], X, state=state)
            mu[self.fold == k] = p.cpu().numpy()[self.fold == k]
        return mu


def r2(y: np.ndarray, mu: np.ndarray, w: np.ndarray) -> float:
    """R2 of ``mu`` over the rows with positive weight."""
    k = w > 0
    return 1 - float((w * (y - mu) ** 2)[k].sum() / (w * (y - np.average(y[k], weights=w[k])) ** 2)[k].sum())


class Cities(Place):
    """Several cities for :mod:`.variants`. ``based``: those with a base."""

    def __init__(self, a: Areas, based: Sequence[str] = ()) -> None:
        self.a, self.based = a, set(based)
        self.options, self.parts, self.cells = a.options, a.parts, a.cells
        self.names, self.folds, self.near, self.wide = [f"{km:g} km" for km in REACH_KM], [a.fold != k for k in range(FOLDS)], REACH_KM.index(1.0), REACH_KM.index(WIDE_KM)

    def group(self, kept: np.ndarray) -> dict:
        """The cities as :func:`.evidence.estimate` takes them."""
        g = self.a.groups(kept)
        for n in g:
            g[n][0].base = n in self.based
        return g

    def density(self, i: int) -> torch.Tensor:
        """The density within a distance: its columns."""
        return T(np.column_stack(self.a.density(REACH_KM[i])))

    def census(self, few: bool) -> torch.Tensor:
        """The controls of :class:`Areas`."""
        return T(self.a.controls(self.a.table, few))

    def r2(self, scores: Sequence, X: Optional[torch.Tensor] = None) -> float:
        """R2 of the neighbourhoods left out, mean of the cities."""
        a = self.a
        bases = [a.bases(base_shares(a.rel.mean(s).cpu().numpy(), self.group(k))) for s, k in zip(scores, self.folds)]
        mu = a.held_out(scores, X, bases)
        return float(np.mean([r2(a.y[i], mu[i], a.precision[i]) for i in (a.city == k for k in range(len(a.names))) if i.sum() >= FEW]))


def city_models(a: Areas, scores: dict, around: dict, bases: dict, left: dict) -> dict:
    """What a city's page needs to apply the relation under any curves (:mod:`transitlos.scoring.share_fit`).

    Args:
        a: The neighbourhoods.
        scores: ``{scoring: score of the cells}``.
        around: ``{scoring: (part, weight)}`` of the surroundings.
        bases: ``{scoring: {city: base as a part of its mean share}}``.
        left: Predictions left out, ``{"<scoring>_<model>": shares}``.

    Returns:
        Per city ``ids``, ``lon``, ``lat`` of its neighbourhoods, ``around`` (km and weight) and ``base`` per scoring, ``moved`` (log-odds of every neighbourhood by its density and census) per scoring and model,
        and ``r2`` of all models left out (none for a city with fewer than :data:`FEW` neighbourhoods).
    """
    y, w, moved = T(a.y, torch.float64), T(a.w, torch.float64), {}
    for name, s in scores.items():
        e = a.cells(s, *around[name])
        for model, X in (("density", a.X[:, :a.densities]), ("census", a.X)):
            q, _ = fit_relation(a.rel, e, X, y, a.people, w, a.bases(bases[name]), ridge=RIDGE)
            moved[name, model] = (X @ q["b"]).cpu().numpy()
    out = {}
    for k, city in enumerate(a.names):
        i, few = a.city == k, (a.city == k).sum() < FEW
        r = {n: None if few else round(r2(a.y[i], p[i], a.precision[i]), 4) for n, p in left.items()}
        out[str(city)] = {"ids": a.ids[i].tolist(), "lon": a.lon[i].round(4).tolist(), "lat": a.lat[i].round(4).tolist(),
                          "around": {n: [REACH_KM[max(around[n][0], 1) - 1], round(around[n][1], 4)] for n in scores}, "base": {n: round(bases[n].get(str(city), 0.0), 4) for n in scores},
                          "moved": {n: {m: moved[n, m][i].round(4).tolist() for m in ("density", "census")} for n in scores},
                          "r2": {s: {n.split("_")[1]: v for n, v in r.items() if n.startswith(s + "_")} for s in ("none", *scores)}}
    return out


def run(folder: Union[str, Path], out: Union[str, Path], models: Optional[Union[str, Path]] = None) -> dict:
    """Fits the curves on everything and once without each fold, prints what they explain left out and writes ``out`` (JSON) and, with a path ``models``, :func:`city_models`."""
    a = Areas(folder, STOP_TOP)
    every = np.ones(a.nu, bool)

    def given(kept: Any) -> Any:            # the cities, with a base where the test on all of them asked for one
        g = a.groups(kept)
        for n in g:
            g[n][0].base = n in found["tests"]["with_base"]
        return g

    with torch.no_grad():
        grid = Grid(a.options, a.parts)
        found = estimate(grid, a.groups(every))
        curves = found["curves"]
        print(json.dumps({k: v for k, v in found.items() if k != "band"}), flush=True)
        folds = [estimate(grid, given(a.fold != k), (curves["part"],), "given")["curves"] for k in range(FOLDS)]
        score = {"Fit": [a.options.score(c) for c in (curves, *folds)], "Literature": [a.lit] * (FOLDS + 1)}      # the first of each: with everything
        around, bases = {"Fit": [(c["part"], c["surroundings"]) for c in (curves, *folds)], "Literature": []}, {n: [] for n in score}
        for j, kept in enumerate([every, *(a.fold != k for k in range(FOLDS))]):
            around["Literature"].append(surroundings(a.parts(a.lit).cpu().numpy(), given(kept)))
            for n, s in score.items():
                bases[n].append(base_shares(a.rel.mean(a.cells(s[j], *around[n][j])).cpu().numpy(), given(kept)))
    controls = {"los": None, "density": a.X[:, :a.densities], "census": a.X}
    pred = {f"none_{c}": a.held_out(None, X) for c, X in controls.items() if X is not None}
    for n, s in score.items():
        e = [a.cells(x, *r) for x, r in zip(s[1:], around[n][1:])]
        pred.update({f"{n}_{c}": a.held_out(e, X, [a.bases(b) for b in bases[n][1:]]) for c, X in controls.items()})
    left = {n: {str(c): round(r2(a.y[a.city == k], p[a.city == k], a.precision[a.city == k]), 3) for k, c in enumerate(a.names) if (a.city == k).sum() >= FEW} for n, p in pred.items()}
    for n, v in left.items():
        print("R2 left out", n, "mean %.3f" % np.mean(list(v.values())), v, flush=True)
    res = {**{k: found[k] for k in ("curves", "band", "points", "shapes", "tests")}, "base": {n: b[0] for n, b in bases.items()}, "folds": folds, "r2_left_out": left}
    Path(out).write_text(json.dumps(res, indent=1))
    if models:
        Path(models).write_text(json.dumps(city_models(a, {n: s[0] for n, s in score.items()}, {n: r[0] for n, r in around.items()}, {n: b[0] for n, b in bases.items()}, pred), separators=(",", ":")))
    return res


def invented(folder: Union[str, Path], out: Union[str, Path], truths: int = 24) -> list:
    """Writes how well the ways of fitting find invented curves on these cities (:func:`.invented.compare`) as text; returns the rows."""
    a = Areas(folder, STOP_TOP)
    with torch.no_grad():
        grid, groups = Grid(a.options, a.parts), a.groups(np.ones(a.nu, bool))
        return check(grid, groups, out, truths)
