"""Scoring a place that is not in the fit, from the little that is known of it beforehand.

A new place has no transit-use data below its municipality, so its own level, slope and dispersion cannot be fitted. What it does have is cheap:
its average transit share (one published number), and averages of density and census variables. This module evaluates a fit under that condition.
The curves, the mode factors, the control coefficients, the slope and the dispersion come from the other places; only the *level* (the constant of
the link, the logit of the transit share at zero service) is set for the new place, in one of three ways:

``pooled``      the mean level of the other places (no information about the place);
``mean_share``  the level for which the place's people-weighted mean predicted share equals its published average share;
``covariates``  a ridge regression of the other places' levels on their covariate averages (needs no transit figure at all).

    res = holdout_places(d, spec, controls=["log_density_1km"], covariates=["log_density_1km", "poverty_share"], steps=800, dev="cuda")
    res["mean_share"]["r2"]["boston"]           # held-out R2 of the units of Boston, whose level came from its average share
"""
from __future__ import annotations

import numpy as np
import torch

from .data import FitData, control_columns
from .cv import evaluate
from .fit import fit_sequence, group_weights
from .model import ModelSpec, ScoreModel

LEVELS = ("pooled", "mean_share", "covariates")


def place_covariates(d: FitData, names: list[str]) -> np.ndarray:
    """People-weighted averages of the columns ``names`` of ``d.X`` for every group: array (groups x names); NaN where a place lacks the variable."""
    out = np.full((d.n_group, len(names)), np.nan)
    for j, n in enumerate(names):
        if n not in d.control_names:
            continue
        x = d.X[:, d.control_names.index(n)]
        for g in range(d.n_group):
            m = (d.group == g) & np.isfinite(x) & (d.weight > 0)
            if m.sum():
                out[g, j] = np.average(x[m], weights=d.weight[m])
    return out


def level_from_mean_share(m: ScoreModel, d: FitData, X: np.ndarray, iters: int = 60) -> float:
    """Level of a one-place model ``m`` for which the people-weighted mean of the predicted share equals the observed total share of ``d`` (bisection)."""
    t = d.tensors("cpu")
    target = float(d.y.sum() / d.n.sum())
    w = torch.as_tensor(d.n, dtype=torch.float64)
    Xt = None if X.shape[1] == 0 else torch.as_tensor(X, dtype=torch.float64)
    with torch.no_grad():
        S = m.unit_access(t)
        lo, hi = -25.0, 10.0
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            mean = float((w * torch.sigmoid(m.eta(t, Xt, S, shift=mid - m.alpha[t.group]))).sum() / w.sum())
            lo, hi = (mid, hi) if mean < target else (lo, mid)
    return 0.5 * (lo + hi)


def ridge_level(cov_donors: np.ndarray, levels: np.ndarray, cov_new: np.ndarray, ridge: float = 1.0) -> float:
    """Level of a new place from its covariates: ridge regression of the donors' levels on their (standardised) covariates; covariates the new place or
    any donor lacks are dropped. With few places the ridge keeps the coefficients small; with no usable covariate it is the mean level."""
    ok = np.isfinite(cov_donors).all(0) & np.isfinite(cov_new)
    if not ok.any():
        return float(levels.mean())
    mu, sd = cov_donors[:, ok].mean(0), cov_donors[:, ok].std(0) + 1e-9
    Z, z = (cov_donors[:, ok] - mu) / sd, (cov_new[ok] - mu) / sd
    A = Z.T @ Z + ridge * np.eye(Z.shape[1])
    b = np.linalg.solve(A, Z.T @ (levels - levels.mean()))
    return float(levels.mean() + z @ b)


def holdout_places(d: FitData, spec: ModelSpec | None = None, controls: list | None = None, covariates: list | None = None, places: list | None = None,
                   steps: int = 800, starts: int = 2, dev: str = "cpu", ridge: float = 1.0, lam: float = 0.5, classes: dict | None = None, log=None) -> dict:
    """Held-out R2 and skill of every place left out of the fit, with its level set from cheap information (module docstring).

    For each place: the curves, levels, slopes and one shared coefficient per control are fitted on the other places (all their units); the place gets the mean
    log slope and mean dispersion of the others (of its own region when ``classes`` is given and the region has other places: the steepness of the response and the base transit use differ by region) and a level by each of ``LEVELS``; all its units are then scored. Returns
    ``{level_kind: {"r2": {place: R2}, "skill": {place: skill}, "level": {place: level}}}``. ``classes`` ({place: class, e.g. the world region}): the controls then have
    one coefficient per class; the held-out place uses the coefficients of its class (none, if no other place of its class is in the fit)."""
    spec = spec or ModelSpec()   # a new place gets the mean slope of the others (or none if the spec has one slope for all)
    controls = controls or []
    covariates = covariates if covariates is not None else controls
    names = list(d.group_names)
    cov_all = place_covariates(d, covariates)
    out = {k: {"r2": {}, "skill": {}, "level": {}} for k in LEVELS}
    for c in (places or names):
        gi = names.index(c)
        donors = [n for n in names if n != c and np.bincount(d.group, weights=d.fit_weight, minlength=d.n_group)[names.index(n)] > 0]   # only groups with fit weight (high-resolution units) shape the curves
        dd, dt = d.select_groups(donors), d.select_groups([c])
        cls_d = None if classes is None else [classes[n] for n in donors]
        Xd, names_d = control_columns(dd, controls, False, classes=cls_d)
        Xt_, names_t = control_columns(dt, controls, False, classes=None if classes is None else [classes[c]])
        Xt = np.zeros((dt.n_unit, Xd.shape[1]))   # the held-out place's columns in the order of the donors' coefficients (zero where its class has none)
        for j, nm in enumerate(names_t):
            if nm in names_d:
                Xt[:, names_d.index(nm)] = Xt_[:, j]
        ttr = dd.tensors(dev)
        m, _ = fit_sequence(ttr, group_weights(ttr, dd.fit_weight, None, lam), None if Xd.shape[1] == 0 else torch.as_tensor(Xd, dtype=torch.float64, device=dev),
                            Xd.shape[1], spec, starts, steps, seed=0, log=None)
        m = m.cpu()
        mt = ScoreModel(spec, 1, Xd.shape[1], no_mode=m.no_mode)
        mt.load_curves(m.curve_params())
        same = [i for i, n in enumerate(donors) if classes is not None and classes[n] == classes[c]]   # the donors of the place's own region: the steepness and the base level of its region
        pick = same or list(range(len(donors)))
        with torch.no_grad():
            mt.delta.copy_(m.delta)
            mt.lslope.fill_(float(m.log_slopes()[pick].mean()))
            mt.lkappa.fill_(float(m.lkappa[pick].mean()))
            mt.lceil.fill_(float(m.lceil[pick].mean()))
            mt.lcaptive.fill_(float(m.lcaptive[pick].mean()))
            mt.lhalf.fill_(float(m.lhalf[pick].mean()))
            mt.lcap.fill_(float(m.lcap[pick].mean()))
        don = [names.index(n) for n in donors]
        levels = {"pooled": float(m.alpha.detach()[pick].mean()), "mean_share": level_from_mean_share(mt, dt, Xt),
                  "covariates": ridge_level(cov_all[don], m.alpha.detach().numpy(), cov_all[gi], ridge)}
        for k, a in levels.items():
            with torch.no_grad():
                mt.alpha.fill_(a)
            ev = evaluate(mt, dt, Xt, lam)
            out[k]["r2"][c] = float(1 - ev["sse"][0] / ev["sst"][0]) if ev["sst"][0] > 0 else None
            out[k]["skill"][c] = float(1 - ev["num"][0] / ev["den"][0]) if ev["den"][0] > 0 else None
            out[k]["level"][c] = a
        if log:
            log(f"held-out place {c}: " + ", ".join(f"{k} R2 {out[k]['r2'][c]:.3f}" for k in LEVELS))
    return out
