"""The scenarios of a country with other settings than the default ones, ready for its page: a headway factor or goals the reader chooses, in every area of the ranking.

A search over a whole country takes too long for a browser, so its answers are kept for a grid of settings and the page works out the rest between them:

* headway: the change with every line at each of :data:`HEADWAYS` times its headway;
* goals: the cheapest network that brings one settlement class alone to each of :data:`GOALS` (``goal``: level of service, ``share``: transit share in %), with what it adds to the people of every class.

Goals of several classes are put together from those of one (``web/frontend/national_grid.js``, :func:`combined`): the people of a class get the most that any of the goals gives them, and a line the vehicles of the goal that
asks most of its area. The page applies the difference with the default settings to the default scenario, which is solved exactly.

    solve(n, work)              # data/scenarios/grid.npz, by census section
    write(spec, out, key, ids)  # stats_chunks/scenario_grid/<level>.bin.gz, by area of the ranking
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
from typing import Dict, Sequence

import numpy as np
import pandas as pd
import polars as pl
import scipy.sparse as sps

from ..scenarios import goals as G

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from transitlos.country.scenarios import Network
    from typing import Union

log = logging.getLogger(__name__)
HEADWAYS = (0.1, 0.25, 0.5, 0.75, 1.25, 1.5, 2.0)      # 1 = no change
GOALS = {"goal": (20, 40, 55, 70, 85), "share": (3, 6, 10, 15, 25, 50)}
MODES = 3
LOS_UNIT, SHARE_UNIT, FLEET_UNIT = 0.01, 0.002, 0.001        # what one step of the page's whole numbers is: points, points, parts of the vehicles running today


def settings() -> list:
    """``(kind, class, value)`` of every goal of the grid, in the order of its columns."""
    return [(kind, c, v) for kind, values in GOALS.items() for c in range(len(G.CLASSES)) for v in values]


def solve(n: Network, work: Path) -> None:
    """Solves the grid for the country ``n`` (``scenarios.Network``) and writes it by census section to ``work/grid.npz``: ``section, cls, pop`` of every pair of a section and a settlement class (the last class has no goal),
    ``goals`` (setting, pair, [level of service, transit share]) and ``headways`` (the same) as sums over people, and the vehicles that every goal adds by section and mode (``sections``, ``fleet``)."""
    known = pd.notna(n.section)
    at = np.flatnonzero(n.lived)[known]
    names, s = np.unique(n.section[known].astype(str), return_inverse=True)
    k = len(G.CLASSES) + 1
    pairs, p = np.unique(s * k + n.cls[at], return_inverse=True)
    pop = n.pop[at]
    total = lambda x: np.bincount(p, x[at] * pop, len(pairs)).astype(np.float32)      # noqa: E731
    changes = lambda level: np.stack([total(x) for x in n.change(level)], 1)      # noqa: E731

    parts = pl.read_parquet(work / "line_sections.parquet").filter(pl.col("section").is_in(names.tolist()))
    row = np.searchsorted(names, parts["section"].to_numpy().astype(str)) * MODES + parts["mode"].to_numpy()
    serve = sps.csr_matrix((parts["part"].to_numpy(), (row, parts["line"].to_numpy())), shape=(len(names) * MODES, len(n.vehicles)))

    headways = np.stack([changes(n.level(n.faster(x))) for x in HEADWAYS])
    goals, fleet = [], []
    for kind, c, value in settings():
        wanted = np.zeros(len(G.CLASSES))
        wanted[c] = value
        factors, level, steps = n.net.search(n.goal(kind, wanted), n.price)
        goals.append(changes(level))
        fleet.append((serve @ (n.vehicles * (1 / factors - 1))).reshape(-1, MODES).astype(np.float32))
        log.info(f"grid: {kind} {value} for {G.CLASSES[c][0]}: {steps} steps")
    np.savez_compressed(work / "grid.npz", section=names[pairs // k], cls=pairs % k, pop=np.bincount(p, pop, len(pairs)), headways=headways, goals=np.stack(goals), sections=names, fleet=np.stack(fleet))


def between(values: Sequence[float], x: float) -> list:
    """``[(place, weight), ...]`` of the grid's ``values`` around ``x``; no goal (0) weighs nothing, and beyond the last value counts as the last."""
    x = min(x, values[-1])
    j = int(np.searchsorted(values, x))
    lo, hi = (values[j - 1] if j else 0.0), values[j]
    t = (x - lo) / (hi - lo)
    return [(i, w) for i, w in ((j - 1, 1 - t), (j, t)) if i >= 0 and w > 0]


def combined(table: np.ndarray, kind: str, wanted: Sequence[float]) -> np.ndarray:
    """What goals of several classes give, from ``table`` (setting first): the most of the goals of each class alone. The page's copy is ``combined`` in ``national_grid.js``."""
    first = 0 if kind == "goal" else len(GOALS["goal"]) * len(G.CLASSES)
    values, best = GOALS[kind], np.zeros(table.shape[1:])
    for c, x in enumerate(wanted):
        if x > 0:
            best = np.maximum(best, sum(w * table[first + c * len(values) + i] for i, w in between(values, x)))
    return best


def _whole(x: np.ndarray, unit: float, kind: type) -> np.ndarray:
    limits = np.iinfo(kind)
    return np.clip(np.rint(np.nan_to_num(x) / unit), limits.min, limits.max).astype(kind)


def write(work: Path, out: Union[str, Path], key: pd.DataFrame, today: np.ndarray, ids: Dict[str, list]) -> None:
    """Writes the grid by area of every level of the ranking, in the order of its rows.

    Args:
        work: Folder of ``grid.npz``.
        out: Folder of the map.
        key: The area of every census section at each level (``ranking.area_keys``), its index the section.
        today: ``(section, mode)`` vehicles running today, in the order of ``key``.
        ids: The areas of each level.
    """
    g, folder = np.load(work / "grid.npz", allow_pickle=False), Path(out) / "stats_chunks" / "scenario_grid"
    folder.mkdir(parents=True, exist_ok=True)
    k = len(G.CLASSES) + 1
    goals, headways, fleet = g["goals"], g["headways"], g["fleet"]
    for level, areas in ids.items():
        place = {a: i for i, a in enumerate(areas)}
        of = key[level].map(place)
        a, b = of.reindex(g["section"]).to_numpy(), of.reindex(g["sections"]).to_numpy()
        on, own = ~np.isnan(a), ~np.isnan(b)
        if not on.any():
            raise ValueError(f"no census section of the grid lies in an area of level {level}")
        pairs, p = np.unique(a[on].astype(np.int64) * k + g["cls"][on], return_inverse=True)
        people = np.bincount(a[on].astype(np.int64), g["pop"][on], len(areas))[pairs // k]
        mean = lambda t: np.stack([np.stack([np.bincount(p, t[i][on, j], len(pairs)) / people for j in range(2)]) for i in range(len(t))])      # noqa: E731   setting, [level of service, share], pair
        there = of.notna().to_numpy()
        runs = np.zeros((len(areas), MODES))
        np.add.at(runs, of[there].astype(int), today[there])
        ratio = []
        for f in fleet:
            v = np.zeros((len(areas), MODES))
            np.add.at(v, b[own].astype(int), f[own])
            ratio.append(np.divide(v, runs, out=np.zeros_like(v), where=runs > 0).T)
        x, y = mean(goals), mean(headways)
        blocks = [pairs.astype(np.uint32), *(_whole(m[:, 0], LOS_UNIT, np.int16) for m in (x, y)), *(_whole(m[:, 1], SHARE_UNIT, np.int16) for m in (x, y)), _whole(np.stack(ratio), FLEET_UNIT, np.uint16)]
        head = json.dumps({"areas": len(areas), "pairs": len(pairs), "classes": k, "headways": HEADWAYS, "goals": GOALS, "units": [LOS_UNIT, SHARE_UNIT, FLEET_UNIT]}).encode()
        raw = np.uint32(len(head)).tobytes() + head + b"".join(x.tobytes() for x in blocks)
        (folder / f"{level}.bin.gz").write_bytes(gzip.compress(raw, 6, mtime=0))
    log.info(f"scenario grid: {sum(f.stat().st_size for f in folder.iterdir()) / 1e6:.1f} MB in {len(ids)} levels")
