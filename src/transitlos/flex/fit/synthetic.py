"""Synthetic transit-use data for examples and tests of the fit library (needs torch)."""
from __future__ import annotations

import numpy as np

from .data import FitData
from .model import ModelSpec, ScoreModel


def make_synthetic(n_unit: int = 300, cells: int = 6, seed: int = 0, groups: int = 2) -> FitData:
    """Units with cells, service items and a transit share generated from a known score (half value of the headway curve 8 min, level -2.5).

    Args:
        n_unit: Units per group.
        cells: Cells per unit.
        seed: Random seed.
        groups: Number of groups (cities).

    Returns:
        FitData of all groups, with the observed shares ``y`` / ``n`` drawn from the known model.
    """
    import torch

    rng = np.random.default_rng(seed)
    parts = []
    for g in range(groups):
        nc = n_unit * cells
        cu = np.repeat(np.arange(n_unit), cells)
        pop = rng.uniform(20, 200, nc)
        has = rng.random(nc) < 0.7
        ic = np.nonzero(has)[0]
        mode = rng.integers(0, 3, len(ic))
        h = rng.uniform(3, 40, len(ic))
        v = rng.uniform(8, 40, len(ic))
        dd = rng.uniform(115, 1200, len(ic))
        d = FitData(ic, mode, h, v, dd, cu, pop, np.zeros(n_unit), np.ones(n_unit), np.ones(n_unit), np.zeros(n_unit, int), rng.integers(0, 5, n_unit),
                    np.zeros((n_unit, 0)), [f"g{g}"], [])
        m = ScoreModel(ModelSpec(), 1, 0)
        with torch.no_grad():
            m.th_h.copy_(torch.tensor([np.log(8.0), 0.5]))
            m.alpha.fill_(-2.5)
            mu = torch.sigmoid(m.eta(d.tensors("cpu"))).numpy()
        n = rng.integers(200, 800, n_unit)
        d.n = n.astype(float)
        d.y = rng.binomial(n, mu).astype(float)
        d.weight = n.astype(float)
        parts.append(d)
    return FitData.concat(parts)
