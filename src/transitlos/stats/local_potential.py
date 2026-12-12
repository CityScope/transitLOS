"""Development potential with a curve that follows the place: the single monotone density - level-of-service curve, shifted and made steeper or flatter by a smooth trend over the map.

The development view (``transitlos.stats.potential``) compares a cell with the level of service typical for its density, and the density typical for its level of service,
over the whole study area. In a large area the norm differs from place to place. The curve stays one monotone curve; only six numbers describe how it moves: its level and its
steepness (1 + b) are each a plane in the position (the longitude and latitude of the cell), ``y = f + a(u, v) + b(u, v) (f - mean f)``. The trend is only used where it predicts
cells of whole spatial blocks left out better than the plain curve (``heldout_gain``).

    t = fit_trend(pred, y, lon, lat, weights)                         # {"lon0", "lat0", "scale", "gbar", "c": [a0, a1, a2, b0, b1, b2]}
    adjusted = apply_trend(t, pred, lon, lat)
    gain = heldout_gain(pred, y, lon, lat, weights, blocks)          # held-out R2 of the trend minus that of the plain curve
"""
from __future__ import annotations

from typing import Optional

import numpy as np

MIN_GAIN = 0.02    # held-out R2 the trend must add before it is used
MIN_ROWS = 200
RIDGE = 1e-3       # keeps the planes small where the cells cannot tell them apart


def _uv(lon, lat, lon0: float, lat0: float, scale: float):
    return (np.asarray(lon, float) - lon0) * np.cos(np.radians(lat0)) * 111.32 / scale, (np.asarray(lat, float) - lat0) * 110.57 / scale


def _design(pred, u, v, gbar: float) -> np.ndarray:
    g = np.asarray(pred, float) - gbar
    return np.column_stack([np.ones_like(g), u, v, g, g * u, g * v])


def frame(lon, lat, weights=None) -> dict:
    """Centre and spread of the cells (the planes of the trend are per spread of the cells, not per km): ``{"lon0", "lat0", "scale"}``."""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    w = np.ones(len(lon)) if weights is None else np.asarray(weights, float)
    ok = np.isfinite(lon) & np.isfinite(lat) & np.isfinite(w) & (w > 0)
    lon0, lat0 = float(np.average(lon[ok], weights=w[ok])), float(np.average(lat[ok], weights=w[ok]))
    u, v = _uv(lon[ok], lat[ok], lon0, lat0, 1.0)
    return {"lon0": lon0, "lat0": lat0, "scale": float(max(np.sqrt(np.average(u ** 2 + v ** 2, weights=w[ok])), 1e-6))}


def position(fr: dict, lon, lat):
    """``(u, v)`` of each cell in the planes of the trend."""
    u, v = _uv(lon, lat, fr["lon0"], fr["lat0"], 1.0)
    return u / fr["scale"], v / fr["scale"]


def fit_trend(pred, y, lon, lat, weights=None, fr: Optional[dict] = None) -> Optional[dict]:
    """The six numbers of the trend for the curve values ``pred`` that should have been ``y`` (in the frame ``fr``, default that of these cells); None with too few cells."""
    pred, y = np.asarray(pred, float), np.asarray(y, float)
    w = np.ones(len(y)) if weights is None else np.asarray(weights, float)
    ok = np.isfinite(pred) & np.isfinite(y) & np.isfinite(w) & (w > 0) & np.isfinite(lon) & np.isfinite(lat)
    if ok.sum() < MIN_ROWS:
        return None
    pred, y, w, lon, lat = pred[ok], y[ok], w[ok] / w[ok].mean(), np.asarray(lon, float)[ok], np.asarray(lat, float)[ok]
    fr = fr or frame(lon, lat, w)
    u, v = position(fr, lon, lat)
    gbar = float(np.average(pred, weights=w))
    A = _design(pred, u, v, gbar)
    sw = np.sqrt(w)[:, None]
    pen = RIDGE * np.diag([0, 1, 1, 0, 1, 1])
    c = np.linalg.solve((A * sw).T @ (A * sw) + pen * w.sum(), (A * sw).T @ (np.sqrt(w) * (y - pred)))
    return {**fr, "gbar": gbar, "c": [float(x) for x in c]}


def apply_trend(t: dict, pred, lon, lat) -> np.ndarray:
    """The curve values moved by the trend."""
    u, v = position(t, lon, lat)
    pred = np.asarray(pred, float)
    return pred + _design(pred, u, v, t["gbar"]) @ np.asarray(t["c"])


def _r2(y, p, w) -> float:
    m = np.average(y, weights=w)
    return float(1 - (w * (y - p) ** 2).sum() / max((w * (y - m) ** 2).sum(), 1e-12))


def heldout_gain(pred, y, lon, lat, weights, blocks, min_blocks: int = 4) -> Optional[dict]:
    """``{"gain", "single", "trend"}``: R2 on cells of whole blocks left out of the trend fit (leave-one-block-out), for the trend and for the plain curve."""
    pred, y, lon, lat = (np.asarray(a, float) for a in (pred, y, lon, lat))
    w = np.ones(len(y)) if weights is None else np.asarray(weights, float)
    blocks = np.asarray(blocks)
    ok = np.isfinite(pred) & np.isfinite(y) & np.isfinite(w) & (w > 0) & np.isfinite(lon) & np.isfinite(lat)
    ids = [b for b in np.unique(blocks[ok])]
    if len(ids) < min_blocks:
        return None
    adj = pred.copy()
    for b in ids:
        te = ok & (blocks == b)
        t = fit_trend(pred[ok & ~te], y[ok & ~te], lon[ok & ~te], lat[ok & ~te], w[ok & ~te], frame(lon[ok], lat[ok], w[ok]))
        if t is not None:
            adj[te] = apply_trend(t, pred[te], lon[te], lat[te])
    s, tr = _r2(y[ok], pred[ok], w[ok]), _r2(y[ok], adj[ok], w[ok])
    return {"gain": tr - s, "single": s, "trend": tr}
