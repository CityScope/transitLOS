"""Which census variables go with the level of service of a place, once density is taken into account.

Density does most of the work (a dense place has more transit), so every variable is read *after* density: how much the held-out fit improves when the variable is
added to a smooth curve of density, and how strongly it moves the level of service for the same density, compared with density itself. Held out means whole
spatial groups of cells (areas of the same neighbourhood are never split between the fit and its test).

    out = correlation(los, density, weight, {"poverty_share": x1, "university_share": x2}, groups)
    out["r2_density"], out["variables"][0]      # {"name", "gain", "influence", "slope"}
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from geohierarchy.resolution import MEDIUM

MIN_ROWS = 300
MAX_ROWS = 60_000
MIN_GROUPS = 8


def spatial_groups(h3_cells, min_groups: int = MIN_GROUPS) -> Optional[np.ndarray]:
    """Group label of each H3 cell: its parent at the coarsest resolution (from 4 to 8) that still gives at least ``min_groups`` groups; None if there are fewer."""
    import h3

    cells = [str(c) for c in h3_cells]
    if not cells:
        return None
    base = h3.get_resolution(cells[0])
    for res in range(min(4, base), base):
        parents = np.array([h3.cell_to_parent(c, res) for c in cells])
        if len(np.unique(parents)) >= min_groups:
            return parents
    return None


def correlation(los: np.ndarray, density: np.ndarray, weight: np.ndarray, variables: dict[str, np.ndarray], groups: np.ndarray, top: int = 12, seed: int = 0,
            resolution: Optional[dict[str, np.ndarray]] = None, min_resolution: int = MEDIUM, lon: Optional[np.ndarray] = None, lat: Optional[np.ndarray] = None,
            local_top: int = 12, anchors: int = 60) -> Optional[dict]:
    """Held-out gain and influence of each census variable beyond density.

    Args:
        los: Level of service of each cell.
        density: People (or people and jobs) per km2.
        weight: Weight of each cell (population).
        variables: ``{name: values}`` of the census variables (shares, rates, medians); cells with a missing value take the average.
        groups: Spatial group of each cell (``spatial_groups``).
        top: How many variables are kept, the ones with the largest gain.
        seed: Seed of the subsample taken when there are more than ``MAX_ROWS`` cells.
        resolution: ``{name: label}`` per variable (``geohierarchy.resolution`` label of the polygon each cell's value came from, ``<source>_resolution``). A variable is only read on
            the cells whose label is at least ``min_resolution`` (medium by default): a value spread down from a coarse polygon says nothing about the cells inside it.
            ``None`` = every cell counts (no labels available).
        min_resolution: Lowest label accepted (``geohierarchy.resolution.MEDIUM``).
        lon, lat: Locations of the cells. With them the ``local_top`` variables with the largest gain are also read with a geographically weighted regression (``pycensus.stats.varying``):
            ``local_gain`` is what a coefficient that changes from place to place adds, in held-out R2 (spatial blocks), to the same model with one coefficient, and ``local_positive``
            the share of the people where the local coefficient is positive and ``local_influence`` its 10th, 50th and 90th percentile over the people, as a factor of density's own effect
            (like ``influence``) (near 0 or 1: the same sign everywhere; between: the effect changes sign across the area).
        local_top: How many of the top variables get the local reading. anchors: Number of local models (also the points of ``local_map``).

    Returns:
        ``{"n", "r2_density", "r2_top", "reference_slope", "variables": [{"name", "gain", "influence", "slope", "n", "cover", "cover_ok", "res_known"}], "min_resolution"}``
        (``cover``: share of the people with a value; ``cover_ok``: share with a value of at least ``min_resolution``, equal to ``cover`` when the variable has no resolution label) or None when there are too few cells or groups.
        ``gain``: held-out R2 of density plus the variable minus that of density alone. ``slope``: points of level of service per standard deviation of the variable
        at the same density. ``influence``: that slope divided by the points per standard deviation of density alone (1 = as strong as density, negative = opposite).
    """
    from pycensus.stats import design, partial

    y = np.asarray(los, float)
    d = np.asarray(density, float)
    w = np.asarray(weight, float)
    g = np.asarray(groups)
    ok = np.isfinite(y) & np.isfinite(d) & (d > 0) & np.isfinite(w) & (w > 0)
    if ok.sum() < MIN_ROWS or len(np.unique(g[ok])) < MIN_GROUPS:
        return None
    idx = np.flatnonzero(ok)
    if len(idx) > MAX_ROWS:
        idx = np.sort(np.random.default_rng(seed).choice(idx, MAX_ROWS, replace=False))
    y, d, w, g = y[idx], d[idx], w[idx], g[idx]
    ld = np.log(d)
    base = design.spline_basis(ld, 6, True)
    r2_base = partial.heldout_ridge_r2(base, y, w, g, False)
    ref = float(partial.partial_slopes(y, design.standardise(ld, w)[:, None], None, w)[0])
    rows = []
    cols = {}
    w_all, total = np.asarray(weight, float), float(np.asarray(weight, float)[ok].sum())
    for name, v in variables.items():
        x = np.asarray(v, float)[idx]
        keep = np.ones(len(idx), bool)
        has = ok & np.isfinite(np.asarray(v, float))   # the people with a value at all, and those whose value comes from a polygon of at least `min_resolution`: what a GWR may use
        known = resolution is not None and name in resolution
        good = has & (np.asarray(resolution[name]) >= min_resolution) if known else has
        cover, cover_ok = float(w_all[has].sum() / total), float(w_all[good].sum() / total)
        if resolution is not None and name in resolution:
            keep = np.asarray(resolution[name])[idx] >= min_resolution
            if keep.sum() < MIN_ROWS or len(np.unique(g[keep])) < MIN_GROUPS:
                continue
        fin = np.isfinite(x) & keep
        if fin.sum() / keep.sum() < 0.7 or np.nanstd(x[keep]) == 0:
            continue
        xk = np.where(fin, x, np.average(x[fin], weights=w[fin]))[keep]
        z = design.standardise(xk, w[keep])
        cols[name] = (xk, keep)
        b0 = base[keep]
        r2_b = r2_base if keep.all() else partial.heldout_ridge_r2(b0, y[keep], w[keep], g[keep], False)
        gain = partial.heldout_ridge_r2(np.hstack([b0, design.spline_basis(xk, 4, True)]), y[keep], w[keep], g[keep], False) - r2_b
        slope = float(partial.partial_slopes(y[keep], z[:, None], b0, w[keep])[0])
        rows.append({"name": name, "gain": float(gain), "slope": slope, "influence": slope / ref if ref else float("nan"), "n": int(keep.sum()),
                     "cover": round(cover, 3), "cover_ok": round(cover_ok, 3), "res_known": bool(known)})
    if not rows:
        return None
    rows.sort(key=lambda r: -r["gain"])
    keep = rows[:top]
    if lon is not None and lat is not None:
        from pycensus.stats import varying

        lo, la = np.asarray(lon, float)[idx], np.asarray(lat, float)[idx]
        for r in keep[:local_top]:
            xk, kp = cols[r["name"]]
            X = np.column_stack([ld[kp] - ld[kp].mean(), xk])
            try:
                out = varying.gwr_heldout_r2(X, y[kp], w[kp], lo[kp], la[kp], g[kp], anchors=anchors, neighbours=min(1200, int(kp.sum())))
                m = varying.gwr_fit(X, y[kp], w[kp], lo[kp], la[kp], anchors=anchors, neighbours=min(1200, int(kp.sum())))
                b = m.local_coef(lo[kp], la[kp])[:, 2]
                sd = float(np.sqrt(np.average((xk - np.average(xk, weights=w[kp])) ** 2, weights=w[kp])))
                infl = b * sd / ref if ref else np.full(len(b), np.nan)   # the local effect of one standard deviation of the variable, in units of density's own effect (as ``influence``)
                order = np.argsort(infl)
                cw = np.cumsum(w[kp][order]) / w[kp].sum()
                q = [float(infl[order][min(np.searchsorted(cw, p), len(b) - 1)]) for p in (0.1, 0.5, 0.9)]
                r["local_gain"], r["local_positive"], r["local_influence"] = float(out["gain"]), float(np.average(b > 0, weights=w[kp])), q
                alon, alat = m.anchors_lonlat()
                r["local_map"] = {"lon": np.round(alon, 4).tolist(), "lat": np.round(alat, 4).tolist(), "influence": np.round(m.coef[:, 2] * sd / ref if ref else np.zeros(len(alon)), 2).tolist()}
            except (ValueError, np.linalg.LinAlgError):
                continue
    full = [r["name"] for r in keep[:5] if cols[r["name"]][1].all()]   # the extra variables are combined only where each was read on every cell
    r2_top = partial.heldout_ridge_r2(np.hstack([base] + [design.spline_basis(cols[n][0], 4, True) for n in full]), y, w, g, False) if full else r2_base
    r2_top = max(float(r2_top), float(r2_base))
    r2_local = None
    if lon is not None and lat is not None and full:   # density and the top variables together, one coefficient each against a coefficient that changes from place to place
        from pycensus.stats import varying

        X5 = np.column_stack([ld - ld.mean()] + [cols[n][0] for n in full])
        try:
            r2_local = varying.gwr_heldout_r2(X5, y, w, np.asarray(lon, float)[idx], np.asarray(lat, float)[idx], g, anchors=anchors, neighbours=min(1500, len(y)))["gwr"]
        except (ValueError, np.linalg.LinAlgError):
            r2_local = None   # a few extra variables that only overfit add nothing: never below density alone
    return {"n": int(len(idx)), "r2_density": float(r2_base), "r2_top": r2_top, "r2_top_local": r2_local, "reference_slope": ref, "variables": keep, "min_resolution": int(min_resolution) if resolution is not None else None}
