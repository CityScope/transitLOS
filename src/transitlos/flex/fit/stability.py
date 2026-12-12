"""How stable the fitted curves are: fits from random starts with similar loss should have similar shapes.

    from transitlos.flex import fit as tf
    out = tf.stability(d, spec, starts=8, tolerance=0.002)
    out["loss"]                 # final loss of every start
    out["max_distance"]         # largest distance between the curves of the starts whose loss is within ``tolerance`` (relative) of the best
    out["distance"]             # the pairwise distance matrix (all starts)

The distance between two fits is the root-mean-square difference of the log curves (headway, speed, walking distance) on a common grid, each
curve normalised at a reference point (10 min, 20 km/h, 400 m) so that only the shape counts, as in the US stability study. A small distance among
equally good fits means the data identify the shape; a large one means a flat loss (many shapes fit equally well) and the curve is not identified.
"""
from __future__ import annotations

import numpy as np
import torch

from .fit import fit_sequence, group_weights
from .model import ModelSpec

GRIDS = {"headway": (np.array([3.0, 5, 8, 12, 20, 30, 45, 60, 90]), 10.0), "speed": (np.array([6.0, 8, 12, 16, 20, 30, 45, 70]), 20.0),
         "walk": (np.array([120.0, 200, 300, 400, 600, 800, 1200, 1600, 2000]), 400.0)}


def curve_vector(model) -> np.ndarray:
    """The three log curves of ``model`` on the common grids, each normalised at its reference point."""
    parts = []
    with torch.no_grad():
        for name, fn in (("headway", model.logH), ("speed", model.logS), ("walk", model.logW)):
            xs, ref = GRIDS[name]
            f = lambda v: fn(torch.tensor(np.asarray(v, float), dtype=torch.float32)).numpy()  # noqa: E731
            parts.append(f(xs) - f([ref])[0])
    return np.concatenate(parts)


def stability(d, spec: ModelSpec | None = None, X: np.ndarray | None = None, starts: int = 6, steps: int = 800, tolerance: float = 0.002, dev: str = "cpu", seed: int = 0) -> dict:
    """Fit ``starts`` times from different random starts and compare the curves.

    Args:
        d: ``FitData``.
        spec: Model spec.
        X: Control columns (None = none).
        starts: Number of independent fits (each one a one-start ``fit_sequence`` with its own seed).
        steps: Adam steps per fit.
        tolerance: Relative loss margin within which fits count as equally good.
        dev: Torch device.
        seed: First seed.

    Returns:
        ``{"loss", "vectors", "distance", "max_distance", "n_equal"}``.
    """
    spec = spec or ModelSpec()
    t = d.tensors(dev)
    w = group_weights(t, d.fit_weight)
    Xt = None if X is None or X.shape[1] == 0 else torch.as_tensor(X, dtype=torch.float64, device=dev)
    losses, vecs = [], []
    for k in range(starts):
        m, ls = fit_sequence(t, w, Xt, 0 if Xt is None else Xt.shape[1], spec, starts=1, steps=steps, seed=seed + k + 1)
        losses.append(ls["stage2"])
        vecs.append(curve_vector(m.cpu()))
    V = np.array(vecs)
    D = np.sqrt(((V[:, None, :] - V[None, :, :]) ** 2).mean(-1))
    best = min(losses)
    eq = [i for i, l in enumerate(losses) if l <= best * (1 + tolerance) + 1e-12]
    return {"loss": losses, "vectors": V, "distance": D, "n_equal": len(eq), "max_distance": float(D[np.ix_(eq, eq)].max()) if len(eq) > 1 else 0.0}
