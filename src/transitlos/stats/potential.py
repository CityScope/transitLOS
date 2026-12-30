"""Development potential from the relationship between density and transit level of service.

Two smooth curves are fitted on the cells of a study area (the cells with a service and a density): the level of service a cell typically has at its
density, ``E[LOS | log density]``, and the density a cell typically has at its level of service, ``E[log density | LOS]``. From them:

* **transit potential**: how many points of level of service the cell lacks for its density (``typical LOS at its density - its LOS``). Large = a dense
  place with less transit than places of that density have: more transit.
* **housing potential**: how much denser the cell would be at the typical density of places with its level of service (``typical density at its LOS / its
  density``). Large = a well-served place that is less dense than places with that service: more housing.

Transit needs people around the stop, so its density is that of the surroundings (a buffer); housing is built on the cell itself, so its density is the cell's own (``own_density``).

A cell is marked when it is among the worst of its peers: of the people at about its density, only ``WORST`` have less service (more transit), or of those with about its service, only ``WORST`` live less densely
(more housing); and it is at least ``MIN_GAP`` below the typical value. The limit is a quantile that changes with the density, so a wide spread among the dense places or a few outliers do not move it as they
would a standard deviation. The curves are logistic and never decrease; the two directions avoid the flattening of a one-way regression. Everything is plain numpy / scipy; the fit is a small dict that can be
applied tile by tile. :func:`equity_flag` marks the cells of a map (this potential, or the residual from the straight line ``LOS ~ log density``).

    fit = fit_potential(density, los)
    pot = potentials(density, los, fit)       # transit_points, housing_factor, transit_rank, housing_rank
    flags = potential_flags(density, los, fit)  # "more_transit" / "more_housing" / None
"""
from __future__ import annotations

import os
from typing import Optional

import numpy as np
from scipy.interpolate import BSpline, PchipInterpolator, make_interp_spline

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable

MIN_ROWS = 24
#: level of service from which a cell counts as served (the reference level of service is the average of the cells above it, and never below it)
MIN_REF_LOS = 5.0
UNBUILDABLE_MIN = 0.5   # a cell with this share of its area in parks, water, protected land or forest has no housing potential and is left out of the curves
REF_QUANTILE = 0.75   # the level of service a cell must reach (as predicted or real) to count as more transit / more housing
#: level of service a cell needs at least to be marked "more housing"
MIN_HOUSING_LOS = 15.0


#: a cell is flagged below this quantile of its peers, and at least this part below their typical value; also in map/js/stats_potential.js
WORST, MIN_GAP = 0.15, 0.25
PEERS = 8       # groups of equal people along the curve, for the quantile


def peer_limit(x: np.ndarray, residual: np.ndarray, w: Optional[np.ndarray]) -> tuple[list, list]:
    """The :data:`WORST` quantile of the residuals of a curve in :data:`PEERS` groups of equal weight along ``x``: ``(middle of each group, quantile, never above 0)``; read linearly in between."""
    ww = np.ones(len(x)) if w is None else np.asarray(w, float)
    o = np.argsort(x, kind="stable")
    x, r, ww = x[o], residual[o], ww[o]
    group = np.minimum((np.cumsum(ww) - 0.5 * ww) / ww.sum() * PEERS, PEERS - 1).astype(int)
    at, limit = [], []
    for k in np.unique(group):
        i = group == k
        s = np.argsort(r[i], kind="stable")
        c = np.cumsum(ww[i][s])
        at.append(float(np.average(x[i], weights=ww[i])))
        limit.append(min(0.0, float(r[i][s][np.searchsorted(c, WORST * c[-1])])))
    return at, limit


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


def _logistic(x: np.ndarray, c: float, a: float, x0: float, sc: float) -> np.ndarray:
    return c + a / (1.0 + np.exp(-(x - x0) / sc))


def _store(g: np.ndarray, v: np.ndarray, x: np.ndarray, y: np.ndarray, w: Optional[np.ndarray]) -> Optional[dict]:
    spl = make_interp_spline(g, v, k=1)   # a fine piecewise-linear spline of the smooth curve (monotone exactly)
    res = y - spl(np.clip(x, g[0], g[-1]))
    ww = np.ones_like(res) if w is None else np.asarray(w, float)
    sd = float(np.sqrt(np.average(res ** 2, weights=ww)))   # the weighted residual sd: about 68 % of the weight lies inside +-1 sd and 95 % inside +-2 sd (checked on the report cities)
    if not np.isfinite(sd) or sd <= 0:
        return None
    at, limit = peer_limit(x, res, w)
    return {"t": spl.t.tolist(), "c": spl.c.tolist(), "k": 1, "lo": float(g[0]), "hi": float(g[-1]), "sd": sd, "peer_at": at, "peer_limit": limit}


def _fit_curve(x: np.ndarray, y: np.ndarray, w: Optional[np.ndarray], bins: int = 40, knots: Optional[int] = None) -> Optional[dict]:
    """Smooth non-decreasing curve of y on x with four parameters: a logistic ``c + a / (1 + exp(-(x - x0) / s))`` (floor, rise, midpoint, width) fitted by weighted least squares
    over all rows; stored as a fine linear spline, with the residual standard deviation over all rows."""
    from scipy.optimize import least_squares

    if len(x) < MIN_ROWS or np.ptp(x) <= 0:
        return None
    ww = np.ones_like(x) if w is None else w
    sw = np.sqrt(ww / ww.mean())
    lo, hi = float(np.quantile(x, 0.01)), float(np.quantile(x, 0.99))
    y0, y1 = float(np.quantile(y, 0.05)), float(np.quantile(y, 0.95))
    span = max(hi - lo, 1e-6)
    p0 = [y0, max(y1 - y0, 1e-3), 0.5 * (lo + hi), span / 6]
    try:
        r = least_squares(lambda p: sw * (_logistic(x, *p) - y), p0, bounds=([-np.inf, 0, lo - span, span / 50], [np.inf, np.inf, hi + span, span * 5]))
        g = np.linspace(float(x.min()), float(x.max()), 120)
        return _store(g, _logistic(g, *r.x), x, y, w)
    except (ValueError, np.linalg.LinAlgError):
        return None


def _inverse(fwd: dict, x: np.ndarray, y: np.ndarray, w: Optional[np.ndarray]) -> Optional[dict]:
    """The curve of x on y: the inverse of the forward curve (it is increasing), over the levels of service it covers."""
    g = np.linspace(0, 1, 120)
    xs = np.linspace(fwd["lo"], fwd["hi"], 400)
    ys = BSpline(np.asarray(fwd["t"]), np.asarray(fwd["c"]), fwd["k"], extrapolate=False)(xs)
    ys = np.maximum.accumulate(ys + 1e-9 * np.arange(len(ys)))
    gy = ys[0] + g * (ys[-1] - ys[0])
    try:
        return _store(gy, np.interp(gy, ys, xs), y, x, w)
    except (ValueError, np.linalg.LinAlgError):
        return None


def _eval(curve: dict, x: np.ndarray) -> np.ndarray:
    """The curve at x (flat outside the range it was fitted on)."""
    spl = BSpline(np.asarray(curve["t"]), np.asarray(curve["c"]), curve["k"], extrapolate=False)
    return spl(np.clip(x, curve["lo"], curve["hi"]))


def fit_potential(density: np.ndarray, los: np.ndarray, weights: Optional[np.ndarray] = None, bins: int = 40, share_of_los: Optional[Callable] = None, unbuildable: Optional[np.ndarray] = None,
                  own_density: Optional[np.ndarray] = None) -> Optional[dict]:
    """Fit the two curves between density and level of service.

    Args:
        density: People (or people and workplaces) per km2 of each cell.
        los: Level of service of each cell.
        weights: Optional weight of each cell (default: equal).
        bins: Quantile bins the spline is fitted through.
        unbuildable: Optional share (0 to 1) of each cell's area that cannot take housing (``pygeofeatures.landuse``): cells at ``UNBUILDABLE_MIN`` or more are left out of the
            fit, the others count in proportion to their buildable area.
        own_density: Optional density of the cell itself, when ``density`` is that of its surroundings: the one the housing curve is fitted on.
        share_of_los: Optional transit-share model of the place, a function of level of service (the scale of ``los``) to share. With it the reference level of
            service is the one that model gives the average transit share of the cells above ``MIN_REF_LOS``; without it, the average level of service of those cells.

    Returns:
        ``{"forward": curve of LOS on log density, "backward": curve of the log of the own density on LOS, "around": the same of ``density``, "min_density": least density for more transit, "n": rows}``, or None when there are too few cells with a
        service and a density or no spread to fit.
    """
    d = np.asarray(density, float)
    s = np.asarray(los, float)
    w = None if weights is None else np.asarray(weights, float)
    if unbuildable is not None:
        u = np.nan_to_num(np.asarray(unbuildable, float), nan=0.0)
        w = (np.ones(len(d)) if w is None else w) * np.where(u >= UNBUILDABLE_MIN, 0.0, 1.0 - u)
    ok = np.isfinite(d) & np.isfinite(s) & (d > 0) & (s > 0)
    if w is not None:
        ok &= np.isfinite(w) & (w > 0)
    if ok.sum() < MIN_ROWS:
        return None
    x, y = np.log(d[ok]), s[ok]
    ww = None if w is None else w[ok]
    fwd = _fit_curve(x, y, ww, bins)
    around = _fit_curve(y, x, ww, bins) if fwd is not None else None   # ln density given LOS: its own monotone logistic (R2 clearly above the inverse of the forward curve) with its own sd
    if fwd is None or around is None:
        return None
    bwd = around
    if own_density is not None:
        own = np.asarray(own_density, float)[ok]
        has = np.isfinite(own) & (own > 0)
        bwd = _fit_curve(y[has], np.log(own[has]), None if ww is None else ww[has], bins)
        if bwd is None:
            return None
    hi = y > MIN_REF_LOS   # the cells with a real service; the limit for "more transit" / "more housing" is the 75th percentile of their level of service
    ref = ref_t = float(MIN_REF_LOS)
    if hi.any():
        yh = y[hi]; o = np.argsort(yh); cw = np.cumsum(np.ones(len(yh)) if ww is None else ww[hi][o])
        ref = float(yh[o][min(len(yh) - 1, int(np.searchsorted(cw, REF_QUANTILE * cw[-1])))])
        ex = _eval(fwd, x[hi]); o = np.argsort(ex); cw = np.cumsum(np.ones(len(ex)) if ww is None else ww[hi][o])   # the same percentile of the level their density predicts: the curve can top out below the highest real levels, and no cell could then be "more transit"
        ref_t = float(ex[o][min(len(ex) - 1, int(np.searchsorted(cw, REF_QUANTILE * cw[-1])))])
        mid = float(yh[np.argsort(yh)][min(len(yh) - 1, int(np.searchsorted(np.cumsum(np.ones(len(yh)) if ww is None else ww[hi][np.argsort(yh)]), 0.5 * (len(yh) if ww is None else ww[hi].sum()))))])
        min_density = float(np.exp(_eval(around, np.array([mid]))[0]))   # "more transit" asks for at least the density typical for the median level of service of the served people
    else:
        min_density = np.inf
    out = {"method": "potential", "forward": fwd, "backward": bwd, "around": around, "n": int(ok.sum()), "min_density": min_density, "ref": max(ref, MIN_REF_LOS), "ref_transit": max(min(ref, ref_t), MIN_REF_LOS)}
    if share_of_los is not None:
        out["share"] = [round(float(v), 5) for v in np.asarray(share_of_los(np.arange(101, dtype=float)), float)]   # the place's transit share at a level of service of 0 ... 100
    return out


def curve_points(fit: Optional[dict], n: int = 60) -> Optional[dict]:
    """Both curves as points to draw and to apply in a browser.

    Returns:
        ``{"x", "y", "qx", "qy"}``: the level of service typical for a log density and how far below it the worst peers are (:func:`peer_limit`); ``{"bx", "by", "bqx", "bqy"}``: the same of the log density
        typical for a level of service; ``{"ax", "ay"}``: the log density around the cell typical for it, when that is another one.
    """
    if fit is None:
        return None
    f, b, a = fit["forward"], fit["backward"], fit["around"]
    ax = np.linspace(a["lo"], a["hi"], n)
    x = np.linspace(f["lo"], f["hi"], n)
    bx = np.linspace(b["lo"], b["hi"], n)
    r = lambda a, k: [round(float(v), k) for v in a]  # noqa: E731
    return {"x": r(x, 4), "y": r(_eval(f, x), 3), "qx": r(f["peer_at"], 3), "qy": r(f["peer_limit"], 3), "bx": r(bx, 3), "by": r(_eval(b, bx), 4), "bqx": r(b["peer_at"], 3), "bqy": r(b["peer_limit"], 4), "ref": round(float(fit.get("ref", MIN_REF_LOS)), 3), **({} if a is b else {"ax": r(ax, 3), "ay": r(_eval(a, ax), 4)}), **({"sh": fit["share"]} if fit.get("share") else {})}


def potentials(density: np.ndarray, los: np.ndarray, fit: Optional[dict], own_density: Optional[np.ndarray] = None) -> dict[str, np.ndarray]:
    """The development potential of every cell; the housing part on ``own_density`` when given, as in :func:`fit_potential`.

    Returns:
        ``transit_points`` (LOS points below the typical LOS of its density; negative = above), ``transit_rank`` (those points over the ones of the worst peers: above 1 = among them),
        ``housing_factor`` (typical density at its LOS divided by its density; above 1 = less dense than usual), ``housing_rank`` (the log of that factor, over that of
        the worst peers). NaN where a cell has no density or no service value.
    """
    d = np.asarray(density, float)
    s = np.asarray(los, float)
    n = d.shape
    out = {k: np.full(n, np.nan) for k in ("transit_points", "transit_rank", "housing_factor", "housing_rank")}
    if fit is None:
        return out
    ok = np.isfinite(d) & np.isfinite(s) & (d > 0)
    ld = np.log(d[ok])
    tp = _eval(fit["forward"], ld) - s[ok]
    with np.errstate(divide="ignore", invalid="ignore"):
        lo = ld if own_density is None else np.log(np.asarray(own_density, float)[ok])
    hp = _eval(fit["backward"], np.where(s[ok] > 0, s[ok], np.nan)) - np.where(np.isfinite(lo), lo, np.nan)
    out["transit_points"][ok] = tp
    worst = lambda c, x: np.maximum(-np.interp(x, c["peer_at"], c["peer_limit"]), 1e-6)   # noqa: E731
    out["transit_rank"][ok] = tp / worst(fit["forward"], ld)
    out["housing_factor"][ok] = np.exp(hp)
    out["housing_rank"][ok] = hp / worst(fit["backward"], s[ok])
    return out


def potential_flags(density: np.ndarray, los: np.ndarray, fit: Optional[dict], min_transit_density: Optional[float] = None, unbuildable: Optional[np.ndarray] = None, own_density: Optional[np.ndarray] = None) -> np.ndarray:
    """``"more_transit"`` where the cell is among the worst served of its density (and dense enough), ``"more_housing"`` where it is among the least dense of its level of service, else None.
    ``own_density``: people per km2 of the cell itself, when ``density`` is that of its surroundings: for more transit the lower of both counts, so an empty hexagon beside a dense quarter does not; for more housing the own density alone. A cell with a service value of 0 has no housing potential (its density says nothing about the service it lacks), nor has one that is mostly
    parks, water, protected land or forest (``unbuildable`` share of ``UNBUILDABLE_MIN`` or more)."""
    d = np.asarray(density, float)
    flags = np.full(d.shape, None, dtype=object)
    if fit is None:
        return flags
    if min_transit_density is None:   # the density typical for the median level of service (fit_potential)
        min_transit_density = fit.get("min_density", np.inf)
    dt = d if own_density is None else np.fmin(d, np.asarray(own_density, float))
    p = potentials(d, los, fit, own_density)
    pt = p if own_density is None else potentials(dt, los, fit)
    tz = np.nan_to_num(pt["transit_rank"], nan=-np.inf)
    hz = np.where(np.asarray(los, float) > 0, np.nan_to_num(p["housing_rank"], nan=-np.inf), -np.inf)
    ref = fit.get("ref", MIN_REF_LOS)
    ls = np.asarray(los, float)
    typical = _eval(fit["forward"], np.log(np.where(dt > 0, dt, np.nan)))
    more_t = (tz > 1) & (ls <= (1 - MIN_GAP) * typical) & (dt > min_transit_density) & (typical >= fit.get("ref_transit", ref))   # only where the density predicts a level among the highest quarter of what it predicts for the served cells
    more_h = (hz > 1) & (np.nan_to_num(p["housing_factor"]) * (1 - MIN_GAP) >= 1) & (ls >= max(ref, MIN_HOUSING_LOS))
    if unbuildable is not None:
        more_h &= ~(np.nan_to_num(np.asarray(unbuildable, float), nan=0.0) >= UNBUILDABLE_MIN)   # only in cells whose level of service predicts at least the average transit share of the served cells
    flags[more_h & ~(more_t & (tz >= hz))] = "more_housing"
    flags[more_t & ~(more_h & (hz > tz))] = "more_transit"
    return flags


# ---- a sample of cells for the plot, and a comparison of candidate curves ---------------------------------------------------------------------------------------------------------


def sample_dots(lnd: np.ndarray, los: np.ndarray, pop: np.ndarray, flag: np.ndarray, groups: np.ndarray, idx: np.ndarray, rng: np.random.Generator, max_dots: int = 8000,
                bins: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """At most ``max_dots`` cells covering the density x level-of-service plane and the study area.

    The cells fall in strata (``bins`` x ``bins`` quantile bins of log density by bins of level of service). Every stratum keeps a quota proportional to the square root of its
    cells (small, rare strata are not lost, as they would be in a random sample), taken round-robin over the spatial ``groups`` so one neighbourhood does not fill it, with the
    flagged cells (``flag`` > 0) first. Returns the kept indices of ``idx`` and the people each stands for (``pop`` / inclusion rate of its stratum), so the dots can be weighted back.
    """
    import pandas as pd

    if len(idx) <= max_dots:
        return idx, pop[idx]
    x, y = lnd[idx], los[idx]
    q = np.linspace(0, 1, bins + 1)[1:-1]
    st = np.clip(np.searchsorted(np.quantile(x, q), x), 0, bins - 1) * bins + np.clip(np.searchsorted(np.quantile(y, q), y), 0, bins - 1)
    cnt = np.bincount(st, minlength=bins * bins)
    share = np.sqrt(cnt) / np.sqrt(cnt).sum()
    quota = np.minimum(cnt, np.maximum(3, np.round(share * max_dots).astype(int)))
    while quota.sum() > max_dots:   # the minimum of 3 per stratum can overshoot: take from the biggest quotas
        quota[np.argmax(quota)] -= 1
    keep, inc = [], np.ones(len(idx))
    for k in np.flatnonzero(cnt):
        rows = np.flatnonzero(st == k)
        fl = rows[flag[idx[rows]] > 0]
        rest = rng.permutation(rows[flag[idx[rows]] == 0])
        take = list(rng.permutation(fl)[: max(1, quota[k] // 3)]) if len(fl) else []
        g = groups[idx[rest]]
        order = np.lexsort((np.arange(len(rest)), pd.Series(g).groupby(g).cumcount().to_numpy()))   # first of every group, then the second of every group ...
        take += list(rest[order][: quota[k] - len(take)])
        take = np.array(take, int)
        keep.append(take)
        inc[rows] = len(take) / len(rows)
    sel = np.sort(np.concatenate(keep))
    return idx[sel], pop[idx[sel]] / inc[sel]


def _wr2(y: np.ndarray, p: np.ndarray, w: np.ndarray) -> float:
    m = np.average(y, weights=w)
    return float(1 - np.sum(w * (y - p) ** 2) / np.sum(w * (y - m) ** 2))


def _poly(x: np.ndarray, y: np.ndarray, w: np.ndarray, deg: int) -> Callable:
    A = np.vander(x, deg + 1)
    b = np.linalg.lstsq(A * np.sqrt(w)[:, None], y * np.sqrt(w), rcond=None)[0]
    return lambda t: np.vander(t, deg + 1) @ b


FORWARD_CURVES = ("log", "log2", "power", "satexp", "logistic")
INVERSE_CURVES = ("lin", "quad", "logistic")


def fit_candidate(name: str, x: np.ndarray, y: np.ndarray, w: np.ndarray) -> Callable:
    """A candidate curve ``y(x)`` fitted by weighted least squares, returned as a function.

    ``x`` is log density for the forward direction (``FORWARD_CURVES``: log, log + square, power / constant elasticity, saturating exponential, logistic) and level of service for the
    inverse (``INVERSE_CURVES``: linear, quadratic, logistic); ``logistic`` is ``c + a / (1 + exp(-(x - x0) / s))``.
    """
    from scipy.optimize import curve_fit

    if name in ("log", "lin"):
        return _poly(x, y, w, 1)
    if name in ("log2", "quad"):
        return _poly(x, y, w, 2)
    if name == "power":   # constant elasticity: LOS = A d^b
        ok = y > 0.5
        g = _poly(x[ok], np.log(y[ok]), w[ok], 1)
        return lambda t: np.exp(g(t))
    if name == "satexp":   # LOS = L (1 - exp(-d / s))
        p, _ = curve_fit(lambda t, L, s: L * (1 - np.exp(-np.exp(t) / s)), x, y, p0=[y.max(), np.exp(np.median(x))], sigma=1 / np.sqrt(w), maxfev=20000)
        return lambda t: p[0] * (1 - np.exp(-np.exp(t) / p[1]))
    if name == "logistic":
        p, _ = curve_fit(lambda t, c, a, x0, s: c + a / (1 + np.exp(-(t - x0) / s)), x, y, p0=[y.min(), y.max() - y.min(), np.median(x), 1.0], sigma=1 / np.sqrt(w), maxfev=20000)
        return lambda t: p[0] + p[1] / (1 + np.exp(-(t - p[2]) / p[3]))
    raise ValueError(name)


def compare_curves(lnd: np.ndarray, los: np.ndarray, weights: np.ndarray, groups: Optional[np.ndarray] = None, direction: str = "forward", folds: int = 5) -> dict:
    """Out-of-sample comparison of candidate curves for the potential plot.

    ``direction`` ``forward`` fits LOS on log density, ``inverse`` log density on LOS. Folds hold out whole spatial ``groups`` (random folds when there are fewer than 10).
    Returns ``{curve: {"r2", "sd", "cover1_const", "cover2_const", "cover1_hetero", "cover2_hetero"}}``: weighted held-out R2, residual sd, and the share of people within 1 and 2 sd
    (68 % and 95 % are the targets) for a constant sd and for an sd that follows the fitted level (five quantile bins of the prediction).
    """
    ok = np.isfinite(lnd) & np.isfinite(los)
    lnd, los, w = np.asarray(lnd, float)[ok], np.asarray(los, float)[ok], np.maximum(np.asarray(weights, float)[ok], 1.0)
    w = w / w.mean()
    grp = np.asarray(groups)[ok] if groups is not None else np.zeros(len(lnd), int)
    x, y = (lnd, los) if direction == "forward" else (los, lnd)
    ug = np.unique(grp)
    fold = np.searchsorted(ug, grp) % folds if len(ug) >= 10 else np.random.default_rng(1).integers(0, folds, len(x))
    out = {}
    for nm in (FORWARD_CURVES if direction == "forward" else INVERSE_CURVES):
        pred = np.full(len(x), np.nan)
        for k in range(folds):
            tr, te = fold != k, fold == k
            try:
                pred[te] = fit_candidate(nm, x[tr], y[tr], w[tr])(x[te])
            except (RuntimeError, ValueError, np.linalg.LinAlgError):
                pass
        m = np.isfinite(pred)
        if m.sum() < 20:
            continue
        r = y[m] - pred[m]
        sd = np.sqrt(np.average(r ** 2, weights=w[m]))
        qs = np.quantile(pred[m], np.linspace(0, 1, 6))
        idx = np.clip(np.searchsorted(qs, pred[m], side="right") - 1, 0, 4)
        sdb = np.array([np.sqrt(np.average(r[idx == i] ** 2, weights=w[m][idx == i])) if (idx == i).any() else sd for i in range(5)])
        cov = lambda s, f: float(np.average(np.abs(r) <= f * s, weights=w[m]))  # noqa: E731
        out[nm] = {"r2": round(_wr2(y[m], pred[m], w[m]), 3), "sd": round(float(sd), 2), "cover1_const": round(cov(sd, 1), 2), "cover2_const": round(cov(sd, 2), 2),
                   "cover1_hetero": round(cov(sdb[idx], 1), 2), "cover2_hetero": round(cov(sdb[idx], 2), 2)}
    return out


def equity_flag(
    pop_density: np.ndarray,
    level_of_service: np.ndarray,
    population: Optional[np.ndarray] = None,
    method: str = "potential",
) -> np.ndarray:
    """Flag cells "more_housing" or "more_transit" from density and level of service.

    Args:
        pop_density: Density per cell (/km2).
        level_of_service: Score per cell (0-100).
        population: Not used.
        method: "potential" (`transitlos.stats.potential`: more than one std below the typical service or
            density) or "linear" (residual beyond one std of the fit `LOS ~ log(density)`).
        cells: H3 ids, to leave out unbuildable land.

    Returns:
        Object array of "more_housing", "more_transit" or None.
    """
    thresholds = equity_flag_thresholds(pop_density, level_of_service, population, method=method)
    return equity_flag_from_thresholds(pop_density, level_of_service, population, thresholds)


def equity_flag_thresholds(
    pop_density: np.ndarray, level_of_service: np.ndarray, population: Optional[np.ndarray] = None, method: str = "potential", cells: np.ndarray | list | None = None
) -> Optional[dict]:
    """The thresholds of `equity_flag`, fitted once so that tiles can be flagged one at a time.

    Args:
        pop_density: Density per cell (/km2).
        level_of_service: Score per cell (0-100).
        population: Not used.
        method: As in `equity_flag`.
        cells: As in `equity_flag`.

    Returns:
        Thresholds, or None with fewer than 4 finite positive-density rows or zero residual spread.
    """
    if method == "potential":
        return fit_potential(pop_density, level_of_service, unbuildable=None if cells is None else unbuildable_for_cells(cells))
    density = np.asarray(pop_density, dtype=float)
    los = np.asarray(level_of_service, dtype=float)
    # fit on cells with service only (no access would skew the line); applied to all cells
    finite = np.isfinite(density) & np.isfinite(los) & (density > 0) & (los > 0)
    if finite.sum() < 4:
        return None

    x = np.log(density[finite])
    y = los[finite]
    slope, intercept = np.polyfit(x, y, 1)
    residuals = y - (slope * x + intercept)
    std_residual = float(np.std(residuals))
    if not np.isfinite(std_residual) or std_residual == 0:
        return None

    return {"slope": float(slope), "intercept": float(intercept), "std_residual": std_residual}


_UB_CACHE: dict = {}


def unbuildable_for_cells(cells: np.ndarray | list, path: Optional[str] = None) -> Optional[np.ndarray]:
    """Unbuildable share (0-1: parks, water, protected, forest) per cell.

    Args:
        cells: H3 ids, text or integers.
        path: Parquet with ``h3_cell`` and ``unbuildable_share``; default the ``PTLOS_LANDUSE_CELLS`` variable.

    Returns:
        Shares, or None without a file.
    """
    path = path or os.environ.get("PTLOS_LANDUSE_CELLS")
    if not path or not os.path.isfile(path):
        return None
    import h3
    import pandas as pd

    if path not in _UB_CACHE:
        d = pd.read_parquet(path)
        m = dict(zip(d["h3_cell"], d["unbuildable_share"].astype(float)))
        _UB_CACHE[path] = (m, h3.get_resolution(next(iter(m))) if m else 0)
    m, r0 = _UB_CACHE[path]
    out = np.zeros(len(cells))
    for i, c in enumerate(cells):
        c = c if isinstance(c, str) else format(int(c), "x")
        r = h3.get_resolution(c)
        if r == r0:
            out[i] = m.get(c, 0.0)
        elif r > r0:
            out[i] = m.get(h3.cell_to_parent(c, r0), 0.0)
        else:
            ch = h3.cell_to_children(c, r0)
            out[i] = np.mean([m.get(x, 0.0) for x in ch])
    return out


def equity_flag_from_thresholds(
    pop_density: np.ndarray,
    level_of_service: np.ndarray,
    population: Optional[np.ndarray],
    thresholds: Optional[dict],
    cells: np.ndarray | list | None = None,
) -> np.ndarray:
    """Flag rows with the thresholds of `equity_flag_thresholds`.

    Args:
        pop_density: Density per cell (/km2).
        level_of_service: Score per cell (0-100).
        population: Not used.
        thresholds: Fitted thresholds; None flags nothing.
        cells: As in `equity_flag`.

    Returns:
        Object array of "more_housing", "more_transit" or None.
    """
    density = np.asarray(pop_density, dtype=float)
    los = np.asarray(level_of_service, dtype=float)
    flags = np.full(density.shape, None, dtype=object)
    if thresholds is None:
        return flags
    if thresholds.get("method") == "potential":
        return potential_flags(density, los, thresholds, unbuildable=None if cells is None else unbuildable_for_cells(cells))

    finite = np.isfinite(density) & np.isfinite(los) & (density > 0)
    if not finite.any():
        return flags

    predicted = np.full(density.shape, np.nan)
    predicted[finite] = thresholds["slope"] * np.log(density[finite]) + thresholds["intercept"]
    residual = los - predicted
    std = thresholds["std_residual"]

    flags[finite & (residual > std)] = "more_housing"
    # "more_transit" also needs over 1000 /km2; "more_housing" has no density condition
    flags[finite & (residual < -std) & (density > 1000)] = "more_transit"
    return flags
