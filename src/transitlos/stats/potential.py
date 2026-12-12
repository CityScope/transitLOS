"""Development potential from the relationship between density and transit level of service.

Two smooth curves are fitted on the cells of a study area (the cells with a service and a density): the level of service a cell typically has at its
density, ``E[LOS | log density]``, and the density a cell typically has at its level of service, ``E[log density | LOS]``. From them:

* **transit potential**: how many points of level of service the cell lacks for its density (``typical LOS at its density - its LOS``). Large = a dense
  place with less transit than places of that density have: more transit.
* **housing potential**: how much denser the cell would be at the typical density of places with its level of service (``typical density at its LOS / its
  density``). Large = a well-served place that is less dense than places with that service: more housing.

A cell is marked when its potential is more than ``z`` residual standard deviations of the curve it comes from (default 1). The curves are splines of the
means of quantile bins, so they follow the data where a straight line in log density does not, and the two directions avoid the flattening of a one-way
regression. Everything is plain numpy / scipy; the fit is a small dict that can be applied tile by tile (``apply_fit``).

    fit = fit_potential(density, los)
    pot = potentials(density, los, fit)       # transit_points, housing_factor, transit_z, housing_z
    flags = potential_flags(density, los, fit)  # "more_transit" / "more_housing" / None
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from scipy.interpolate import BSpline, PchipInterpolator, make_interp_spline

MIN_ROWS = 24
#: density a cell must exceed to be marked "more transit" (people per km2)
MIN_TRANSIT_DENSITY = 1000.0


def _bin_means(x: np.ndarray, y: np.ndarray, w: Optional[np.ndarray], bins: int) -> tuple[np.ndarray, np.ndarray]:
    """Weighted means of x and y in quantile bins of x."""
    edges = np.unique(np.quantile(x, np.linspace(0, 1, bins + 1)))
    if len(edges) < 6:
        return np.array([]), np.array([])
    idx = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, len(edges) - 2)
    ww = np.ones_like(x) if w is None else w
    sw = np.bincount(idx, ww, len(edges) - 1)
    keep = sw > 0
    mx = np.bincount(idx, ww * x, len(edges) - 1)[keep] / sw[keep]
    my = np.bincount(idx, ww * y, len(edges) - 1)[keep] / sw[keep]
    return mx, my


def _bin_weights(x: np.ndarray, w: Optional[np.ndarray], bins: int, n_keep: int) -> np.ndarray:
    """Weight of each kept quantile bin (people or rows), for the isotonic step."""
    edges = np.unique(np.quantile(x, np.linspace(0, 1, bins + 1)))
    idx = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, len(edges) - 2)
    sw = np.bincount(idx, np.ones_like(x) if w is None else w, len(edges) - 1)
    return sw[sw > 0][:n_keep]


def _isotonic(y: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Non-decreasing weighted least-squares fit of ``y`` (pool adjacent violators)."""
    vals, wts, cnt = [], [], []
    for yi, wi in zip(y, w):
        vals.append(float(yi)); wts.append(float(wi)); cnt.append(1)
        while len(vals) > 1 and vals[-2] > vals[-1]:
            tw = wts[-2] + wts[-1]
            vals[-2] = (vals[-2] * wts[-2] + vals[-1] * wts[-1]) / tw
            wts[-2], cnt[-2] = tw, cnt[-2] + cnt[-1]
            vals.pop(); wts.pop(); cnt.pop()
    return np.repeat(vals, cnt)


def _fit_curve(x: np.ndarray, y: np.ndarray, w: Optional[np.ndarray], bins: int = 40, knots: Optional[int] = None) -> Optional[dict]:
    """Non-decreasing curve of y on x: the bin means made monotone (pool adjacent violators) and joined smoothly (monotone cubic), stored as a fine linear spline; with the residual standard deviation over all rows (fewer bins for a small group)."""
    bins = int(np.clip(len(x) // 8, 6, bins))
    knots = knots if knots is not None else (1 if bins < 12 else 2 if bins < 20 else 4)
    mx, my = _bin_means(x, y, w, bins)
    if len(mx) < knots + 5:
        return None
    my = _isotonic(my, _bin_weights(x, w, bins, len(mx)))   # more density never means less service (and the other way round): a non-decreasing curve
    try:
        g = np.linspace(mx[0], mx[-1], 120)
        spl = make_interp_spline(g, PchipInterpolator(mx, my)(g), k=1)   # a monotone smooth curve stored as a fine piecewise-linear spline: monotone exactly
    except (ValueError, np.linalg.LinAlgError):
        return None
    t = spl.t
    pred = spl(np.clip(x, mx[0], mx[-1]))
    res = y - pred
    sd = float(np.sqrt(np.average(res ** 2, weights=w))) if w is not None else float(np.std(res))
    if not np.isfinite(sd) or sd <= 0:
        return None
    return {"t": t.tolist(), "c": spl.c.tolist(), "k": 1, "lo": float(mx[0]), "hi": float(mx[-1]), "sd": sd}


def _eval(curve: dict, x: np.ndarray) -> np.ndarray:
    """The curve at x (flat outside the range it was fitted on)."""
    spl = BSpline(np.asarray(curve["t"]), np.asarray(curve["c"]), curve["k"], extrapolate=False)
    return spl(np.clip(x, curve["lo"], curve["hi"]))


def fit_potential(density: np.ndarray, los: np.ndarray, weights: Optional[np.ndarray] = None, bins: int = 40) -> Optional[dict]:
    """Fit the two curves between density and level of service.

    Args:
        density: People (or people and jobs) per km2 of each cell.
        los: Level of service of each cell.
        weights: Optional weight of each cell (default: equal).
        bins: Quantile bins the spline is fitted through.

    Returns:
        ``{"forward": curve of LOS on log density, "backward": curve of log density on LOS, "n": rows}``, or None when there are too few cells with a
        service and a density or no spread to fit.
    """
    d = np.asarray(density, float)
    s = np.asarray(los, float)
    w = None if weights is None else np.asarray(weights, float)
    ok = np.isfinite(d) & np.isfinite(s) & (d > 0) & (s > 0)
    if w is not None:
        ok &= np.isfinite(w) & (w > 0)
    if ok.sum() < MIN_ROWS:
        return None
    x, y = np.log(d[ok]), s[ok]
    ww = None if w is None else w[ok]
    fwd, bwd = _fit_curve(x, y, ww, bins), _fit_curve(y, x, ww, bins)
    if fwd is None or bwd is None:
        return None
    return {"method": "potential", "forward": fwd, "backward": bwd, "n": int(ok.sum())}


def curve_points(fit: Optional[dict], n: int = 60) -> Optional[dict]:
    """Both curves as points to draw and to apply in a browser.

    Returns:
        ``{"x", "y", "sd"}``: the level of service typical for a log density and its residual sd; ``{"bx", "by", "bsd"}``: the log density typical for a level
        of service and its residual sd.
    """
    if fit is None:
        return None
    f, b = fit["forward"], fit["backward"]
    x = np.linspace(f["lo"], f["hi"], n)
    bx = np.linspace(b["lo"], b["hi"], n)
    r = lambda a, k: [round(float(v), k) for v in a]  # noqa: E731
    return {"x": r(x, 4), "y": r(_eval(f, x), 3), "sd": round(f["sd"], 3), "bx": r(bx, 3), "by": r(_eval(b, bx), 4), "bsd": round(b["sd"], 4)}


def potentials(density: np.ndarray, los: np.ndarray, fit: Optional[dict]) -> dict[str, np.ndarray]:
    """The development potential of every cell.

    Returns:
        ``transit_points`` (LOS points below the typical LOS of its density; negative = above), ``transit_z`` (those points in residual standard deviations),
        ``housing_factor`` (typical density at its LOS divided by its density; above 1 = less dense than usual), ``housing_z`` (log of that factor in residual
        standard deviations). NaN where a cell has no density or no service value.
    """
    d = np.asarray(density, float)
    s = np.asarray(los, float)
    n = d.shape
    out = {k: np.full(n, np.nan) for k in ("transit_points", "transit_z", "housing_factor", "housing_z")}
    if fit is None:
        return out
    ok = np.isfinite(d) & np.isfinite(s) & (d > 0)
    ld = np.log(d[ok])
    tp = _eval(fit["forward"], ld) - s[ok]
    hp = _eval(fit["backward"], np.where(s[ok] > 0, s[ok], np.nan)) - ld
    out["transit_points"][ok] = tp
    out["transit_z"][ok] = tp / fit["forward"]["sd"]
    out["housing_factor"][ok] = np.exp(hp)
    out["housing_z"][ok] = hp / fit["backward"]["sd"]
    return out


def potential_flags(density: np.ndarray, los: np.ndarray, fit: Optional[dict], z: float = 1.0, min_transit_density: float = MIN_TRANSIT_DENSITY) -> np.ndarray:
    """``"more_transit"`` where the transit potential exceeds ``z`` standard deviations (and the cell is dense enough), ``"more_housing"`` where the housing
    potential does, else None. A cell with a service value of 0 has no housing potential (its density says nothing about the service it lacks)."""
    d = np.asarray(density, float)
    flags = np.full(d.shape, None, dtype=object)
    if fit is None:
        return flags
    p = potentials(d, los, fit)
    tz = np.nan_to_num(p["transit_z"], nan=-np.inf)
    hz = np.where(np.asarray(los, float) > 0, np.nan_to_num(p["housing_z"], nan=-np.inf), -np.inf)
    more_t = (tz > z) & (d > min_transit_density)
    more_h = hz > z
    flags[more_h & ~(more_t & (tz >= hz))] = "more_housing"
    flags[more_t & ~(more_h & (hz > tz))] = "more_transit"
    return flags
