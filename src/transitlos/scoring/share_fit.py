"""The relation of a city between level of service and transit share under any curves, with what the fit found (:mod:`transitlos.fit.cities`): nothing is searched.

A place needs its mean level of service and its mean share: the ``base`` without service (none, unless the fit's test asked for one), the mean share at the mean level of service, and a straight line through both.
The level of service of an area is its own and ``around`` times that of the areas around it. Its density and its census move its own share and leave the mean and the steepness of the line as they are
(:mod:`transitlos.fit.relation`, which has the same steps). ``web/frontend/share.js`` does the same for the map's Custom score.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .share_link import limited, share_of

MODELS = ("los", "density", "census")


@dataclass(frozen=True)
class CityData:
    """What the relation needs of one city."""
    unit: np.ndarray        # area of every cell
    pop: np.ndarray         # people of every cell
    obs: np.ndarray         # observed transit share of every area
    weight: np.ndarray      # weight of every area (people)
    near: tuple             # (area, area around it): the pairs of :func:`neighbours`
    around: float = 0.0     # what the level of service around counts next to the own one
    base: float = 0.0       # the share without service, as a part of the mean share
    moved: dict = field(default_factory=dict)         # {model: log-odds of every area by its density and census}


def neighbours(lon: np.ndarray, lat: np.ndarray, km: float) -> tuple:
    """``(i, j)``: the areas ``j`` within ``km`` of every area ``i``, itself included."""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    x, y = lon * np.cos(np.radians(lat.mean())) * 111.3, lat * 111.3
    return np.nonzero(np.hypot(x[:, None] - x, y[:, None] - y) <= km)


def _mean(c: CityData, v: np.ndarray) -> np.ndarray:
    n = len(c.obs)
    return np.bincount(c.unit, c.pop * v, n) / np.maximum(np.bincount(c.unit, c.pop, n), 1e-12)


def relate(S: np.ndarray, c: CityData, model: str = "census") -> dict:
    """The relation at the cells' levels of service ``S`` (0-1): ``slope`` (where the service around is the same as the own one) and ``base`` of the line, ``pred`` (share of every area) and ``r2``. ``model``:
    ``los``, ``density`` or ``census`` (both)."""
    S, w = np.maximum(np.asarray(S, float), 0), c.weight / c.weight.sum()
    us, people = _mean(c, S), np.bincount(c.unit, c.pop, len(c.obs))
    i, j = c.near
    add = c.around * np.bincount(i, (people * us)[j], len(us)) / np.maximum(np.bincount(i, people[j], len(us)), 1e-12)
    us = us + add
    m, y0 = max(w @ us, 1e-9), w @ c.obs
    dx = us - m
    var, k, base = w @ dx ** 2, y0 / m * (1 - c.base), y0 * c.base
    p = np.clip(base + k * (S + add[c.unit]), 1e-6, 1)
    if model in c.moved:
        u = np.asarray(c.moved[model], float)
        rest = u - w @ u - (w * dx) @ u / (var + 1e-6) * dx          # what the level of service does not tell of it
        o = p * np.exp(limited(rest, us, m))[c.unit]
        p = o / (1 - p + o)
    mu = _mean(c, p)
    a = [w @ (mu * dx ** q) for q in range(3)]
    r0, r1, det = y0 - a[0], k * var - a[1], a[0] * a[2] - a[1] ** 2 + 1e-9
    mu = np.clip(mu * np.maximum(1 + (r0 * a[2] - r1 * a[1]) / det + (a[0] * r1 - a[1] * r0) / det * dx, 0), 0, 1)
    return {"slope": float(k * (1 + c.around)), "base": float(base), "pred": mu, "r2": r2(mu, c.obs, c.weight)}


def shifts(S: np.ndarray, c: CityData, line: dict, limit: float = 6.0) -> np.ndarray:
    """The shift of the log-odds of every area that takes the plain line (``scoring.share_link.share_of``) of its cells to its predicted share ``line["pred"]``."""
    p = share_of(100 * np.asarray(S, float), line)
    lo, hi = np.full(len(c.obs), -limit), np.full(len(c.obs), limit)
    for _ in range(30):
        mid = (lo + hi) / 2
        o = p * np.exp(mid)[c.unit]
        low = _mean(c, o / (1 - p + o)) < line["pred"]
        lo, hi = np.where(low, mid, lo), np.where(low, hi, mid)
    return np.where(_mean(c, p) > 1e-6, (lo + hi) / 2, 0.0)


def r2(pred: np.ndarray, obs: np.ndarray, w: np.ndarray) -> float:
    """People-weighted R² of the predicted shares."""
    m = np.average(obs, weights=w)
    return float(1.0 - (w * (obs - pred) ** 2).sum() / max((w * (obs - m) ** 2).sum(), 1e-300))
