"""The relation between a cell's level of service and its transit share, as the page applies it (``web/frontend/share.js``): a straight line ``{slope, base}`` (share per 1 of level of service on a scale of
0 to 1, share without service) that ends at a share of 1, and a shift of the log-odds by the density and census of the cell (:mod:`transitlos.fit.relation`)."""
from __future__ import annotations

import numpy as np

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional


def share_of(S: np.ndarray, link: dict | None, off: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    """Transit share of cells at levels of service ``S`` (0-100) with the line ``link`` and, when given, the shift ``off`` of each cell (the same steps as share.js)."""
    if not link:
        return None
    p = np.minimum(link["base"] + link["slope"] * np.maximum(np.asarray(S, float), 0) / 100.0, 1.0)
    if off is None:
        return p
    o = p * np.exp(off)
    return o / (1 - p + o)


UP, DOWN = 0.7, 1.0      # the most density and census raise and lower the log-odds of a place's share: twice and 1 / 2.7 times the odds
FULL = 0.5               # ``UP`` counts in full from this part of the mean level of service and not at all without service


def limited(moved: object, level: object, mean: object) -> object:
    """The shift of the log-odds by density and census (``moved``, without what the level of service tells) within its limits: a place with hardly any service has hardly any transit use, whatever its density.
    ``level``: level of service of the place, ``mean``: that of all of them. numpy arrays or torch tensors; ``national_share.js`` has the same."""
    up = UP * (level / (FULL * mean)).clip(0, 1)
    return (up - (up - moved).clip(0, 99)).clip(-DOWN, 99)


def score_for_share(t: float, link: dict, off: Optional[np.ndarray] = None) -> np.ndarray:
    """Level of service (0-100) a cell needs for the transit share ``t`` (0-1) with the line and the cell's shift ``off`` (100 where even a perfect service falls short: the goal is then the cap)."""
    t = np.clip(np.asarray(t, float), 0, 1 - 1e-9)
    if off is not None:
        o = t * np.exp(-np.asarray(off, float))
        t = o / (1 - t + o)
    return np.clip(100.0 * (t - link["base"]) / max(link["slope"], 1e-9), 0, 100)


def match_mean(S: np.ndarray, people: np.ndarray, link: dict, target: float, off: Optional[np.ndarray] = None, digits: int = 5) -> dict:
    """``link`` with the slope that gives the people of these cells the mean share ``target``.

    Args:
        S: Levels of service of the cells (0-100).
        people: People of the cells.
        link: The line.
        target: Mean share (0-1).
        off: Shift of each cell.
        digits: Decimals of the slope.
    """
    lo, hi = 0.0, 20.0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if np.average(share_of(S, {**link, "slope": mid}, off), weights=people) < target else (lo, mid)
    return {**link, "slope": round((lo + hi) / 2, digits)}


def match_mean_base(S: np.ndarray, people: np.ndarray, link: dict, target: float, off: Optional[np.ndarray] = None, digits: int = 5) -> dict:
    """``link`` with its own slope and the base (share without service) that gives the people of these cells the mean share ``target``: for a place whose slope is taken from another one.

    A slope that alone gives more than ``target`` cannot be kept (a base is never negative): then the base is 0 and the slope is lowered (:func:`match_mean`). Arguments as there.
    """
    mean = lambda b: np.average(share_of(S, {**link, "base": b}, off), weights=people)  # noqa: E731
    if mean(0.0) > target:
        return match_mean(S, people, {**link, "base": 0.0}, target, off, digits)
    lo, hi = 0.0, 1.0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if mean(mid) < target else (lo, mid)
    return {**link, "base": round((lo + hi) / 2, digits)}
