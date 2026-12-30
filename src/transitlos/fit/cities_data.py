"""The neighbourhoods of several cities as one table for their fit (:mod:`transitlos.fit.cities`): transit shares, controls, and the services of their cells.

    from transitlos.fit import cities_data
    parts = [cities_data.part(units, items, areas), ...]           # one per city
    cities_data.write({"boston": parts[0], ...}, folder)          # areas.parquet (a row per neighbourhood), areas.npz (cells and their services)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Mapping
    from typing import Union

CONTROLS = ("log_density_1km", "log_income", "median_wage", "schooling_years", "university_share", "basic_education_share", "unemployment_rate", "under18_share", "over65_share", "single_person_share", "renter_share",
            "foreign_born_share", "poverty_share", "old_housing_share")
SOCIAL = ("log_income", "median_wage", "schooling_years", "university_share", "basic_education_share", "poverty_share", "unemployment_rate")
FEW = (("log_income", "median_wage"), ("university_share", "schooling_years", "basic_education_share"), ("poverty_share",), ("under18_share",), ("over65_share",))      # the short list: of each the first a city has
GROUP = "social_group"      # column: cities of one group share the effects of SOCIAL (what wealth and education do to transit use differs between them)
BLOCK = 0.05          # degrees: neighbourhoods of one block are left out of a fit together
MAX_CELLS = 200       # of a neighbourhood: more are drawn by their people


def part(units: pd.DataFrame, items: Mapping, areas: pd.Series | None = None) -> tuple:
    """The neighbourhoods of one city.

    Args:
        units: One row per survey unit: ``share`` (transit among transit and car), ``n`` (persons or trips asked), ``w`` (its weight inside a neighbourhood), ``lon``, ``lat``, ``use`` (False: left out) and
            those of :data:`CONTROLS` the city has (all of them count; never cars) and :data:`GROUP`.
        items: ``cell_unit, cell_pop`` (the cells) and ``it_cell, it_mode, it_h, it_v, it_d`` (their services), as ``items.npz`` of the fit data.
        areas: The neighbourhood of every unit (units of one are joined); the units themselves by default.
    """
    keep = units["use"].to_numpy(bool)
    key = pd.Series(np.arange(len(units))) if areas is None else pd.Series(np.asarray(areas, object))
    code, names = pd.factorize(key.where(pd.Series(keep) & key.notna()))
    keep = code >= 0
    u, c, n = units[keep], code[keep], len(names)

    def mean(v: np.ndarray, w: np.ndarray) -> np.ndarray:
        v, w = np.asarray(v, float), np.asarray(w, float)
        with np.errstate(invalid="ignore"):
            return np.bincount(c, v * w, n) / np.bincount(c, w, n)

    t = pd.DataFrame({"id": np.asarray(names).astype(str), "share": mean(u["share"], u["n"]), "n": np.bincount(c, u["n"], n), "lon": mean(u["lon"], u["w"]), "lat": mean(u["lat"], u["w"])})
    for x in CONTROLS:
        v = u[x].to_numpy(float) if x in u else np.full(len(u), np.nan)
        t[x] = mean(np.nan_to_num(v), np.where(np.isfinite(v), u["w"], 0.0))      # of the units that have it
    t[GROUP] = units[GROUP].iloc[0] if GROUP in units else 0
    cu = code[items["cell_unit"]]
    ok = cu >= 0
    at, i = np.cumsum(ok) - 1, ok[items["it_cell"]]
    return t, cu[ok], items["cell_pop"][ok], (at[items["it_cell"][i]], *(items[k][i] for k in ("it_mode", "it_h", "it_v", "it_d")))


def write(parts: dict, folder: Union[str, Path]) -> None:
    """Writes the neighbourhoods of all cities; a cell of a neighbourhood with more than :data:`MAX_CELLS` is drawn with the probability of its people."""
    from ..access.core import ptlos_array       # not in the fits' interpreter
    from ..scoring.params import DEFAULT

    rng, units, C, I, nu, nc = np.random.default_rng(0), [], [], [], 0, 0
    for name, (t, cu, cp, it) in parts.items():
        o = np.argsort(cu, kind="stable")
        inv = np.empty(len(o), np.int64)
        inv[o] = np.arange(len(o))
        block = [f"{name}{int((a + 360) / BLOCK)}_{int((b + 90) / BLOCK)}" for a, b in zip(t["lon"], t["lat"])]
        units.append(t.assign(city=name, block=block))
        C.append(np.c_[cu[o] + nu, cp[o]])
        I.append((inv[it[0]] + nc, *it[1:]))
        nu, nc = nu + len(t), nc + len(cu)
    c = np.concatenate(C)
    cu, cp = c[:, 0].astype(np.int64), c[:, 1]
    keep, people = [], []
    first = np.r_[0, np.cumsum(np.bincount(cu, minlength=nu))]
    for a, b in zip(first, first[1:]):
        r, p = np.arange(a, b), cp[a:b]
        if len(r) > MAX_CELLS:
            s = np.cumsum(p)
            k, times = np.unique(np.minimum(np.searchsorted(s, (np.arange(MAX_CELLS) + rng.random()) * s[-1] / MAX_CELLS), len(r) - 1), return_counts=True)
            r, p = r[k], times * s[-1] / MAX_CELLS
        keep.append(r)
        people.append(p)
    keep, people = np.concatenate(keep), np.concatenate(people).astype(np.float32)
    at = np.full(len(cu), -1)
    at[keep] = np.arange(len(keep))
    cell, m, h, v, d = (np.concatenate([x[k] for x in I]) for k in range(5))
    k = at[cell.astype(np.int64)] >= 0
    o = np.argsort(at[cell[k].astype(np.int64)], kind="stable")
    cell, m, h, v, d = (x[k][o] for x in (at[cell.astype(np.int64)], m, h, v, d))
    lit = np.zeros(len(keep), np.float32)       # the literature score of the cells, to compare
    np.maximum.at(lit, cell, np.minimum(ptlos_array(d, m, h, v, DEFAULT), 1).astype(np.float32))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pd.concat(units, ignore_index=True).to_parquet(folder / "areas.parquet")
    np.savez(folder / "areas.npz", unit=cu[keep], pop=people, lit=lit, cell=cell, m=m.astype(np.int8), h=h.astype(np.float32), v=v.astype(np.float32), d=d.astype(np.float32))
