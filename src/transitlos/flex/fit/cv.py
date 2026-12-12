"""Held-out evaluation: spatial k-fold cross-validation within groups, groups left out, and paired tests between models.

Per fold the donor groups' curves are refitted without the fold's units; a group that is not a donor only has its level, slope and control
coefficients fitted on its own training folds (`fit.fit_targets`). The scores are R² (the people-weighted share of the variance of the units'
transit share explained) and skill (1 - loss / loss of the group's own constant share, beta-binomial per person), per group.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import torch

from .data import FitData, control_columns
from .fit import fit_sequence, fit_targets, group_weights, null_ll, unit_ll
from .model import ModelSpec, ScoreModel


@dataclass
class CVResult:
    """Held-out scores. `r2` and `skill` per group; the per-unit arrays (in the order of the data) are for paired tests and for plots."""

    groups: list
    r2: dict
    skill: dict
    r2_controls_only: dict = field(default_factory=dict)
    r2_vs_train_mean: dict = field(default_factory=dict)   # 1 - squared error / that of the group's average share of the training folds (what the model knows of the group; ``r2`` uses the test fold's own mean)
    mu: np.ndarray | None = None          # held-out predicted share
    nll: np.ndarray | None = None         # held-out loss per person
    w: np.ndarray | None = None           # the unit's weight in its fold (sums to 1 per fold)
    cluster: np.ndarray | None = None     # group x fold id, the unit of the paired bootstrap
    coverage: dict = field(default_factory=dict)
    losses: list = field(default_factory=list)

    @property
    def r2_mean(self) -> float:
        """Mean held-out R2 over the groups."""
        return float(np.mean([v for v in self.r2.values() if v is not None]))

    @property
    def skill_mean(self) -> float:
        """Mean held-out deviance skill over the groups."""
        return float(np.mean([v for v in self.skill.values() if v is not None]))

    def to_dict(self) -> dict:
        """The results as a plain dict."""
        return {"r2": self.r2, "skill": self.skill, "r2_mean": self.r2_mean, "skill_mean": self.skill_mean, "r2_controls_only": self.r2_controls_only,
                "r2_vs_train_mean": self.r2_vs_train_mean, "coverage": self.coverage}


def _views(d: FitData, donors, controls, per_group: bool=True):
    """The donor groups' data and the others' (each with its own control columns), and the index of each view's units in `d`."""
    names = list(d.group_names)
    out = []
    for keep in ([c for c in names if donors is None or c in donors], [c for c in names if donors is not None and c not in donors]):
        if not keep:
            out.append(None)
            continue
        dv = d.select_groups(keep)
        Xv = control_columns(dv, controls or [], per_group)[0]
        out.append((dv, Xv, np.nonzero(np.isin(d.group, [names.index(k) for k in keep]))[0]))
    return out


def evaluate(m: ScoreModel, d: FitData, X: np.ndarray, lam: float = 0.5) -> dict:
    """Held-out pieces on `d` (CPU): per unit the loss per person, the null loss, the predicted share and the weight, and per group the sums of
    squared error and of the variance of the observed share."""
    t = d.tensors("cpu")
    w = group_weights(t, d.weight, None, lam)
    Xt = None if X.shape[1] == 0 else torch.as_tensor(X, dtype=torch.float64)
    with torch.no_grad():
        ll = unit_ll(m, t, Xt)
        mu = torch.sigmoid(m.eta(t, Xt))
        ll0 = null_ll(t, w)
    p = (t.y / t.n).clamp(0, 1)
    G = d.n_group
    sw = torch.zeros(G, dtype=torch.float64).index_add(0, t.group, w)
    mean = torch.zeros(G, dtype=torch.float64).index_add(0, t.group, w * p) / sw.clamp(min=1e-300)
    sse = torch.zeros(G, dtype=torch.float64).index_add(0, t.group, w * (p - mu) ** 2).numpy()
    sst = torch.zeros(G, dtype=torch.float64).index_add(0, t.group, w * (p - mean[t.group]) ** 2).numpy()
    num = torch.zeros(G, dtype=torch.float64).index_add(0, t.group, -w * ll).numpy()
    den = torch.zeros(G, dtype=torch.float64).index_add(0, t.group, -w * ll0).numpy()
    return {"nll": (-ll).numpy(), "mu": mu.numpy(), "w": w.numpy(), "sse": sse, "sst": sst, "num": num, "den": den}


def cv(d: FitData, spec: ModelSpec | None = None, controls: list | None = None, donors: list | None = None, folds: int = 5, steps: int = 1000,
       starts: int = 2, dev: str = "cpu", reference: bool = True, fixed: dict | None = None, lam: float = 0.5, per_group_controls: bool = True,
       coverage: float | None = None, log=None) -> CVResult:
    """Within-group k-fold held-out scores of a model spec. `donors`: the groups whose units fit the curves (None = all); the others are predicted
    with those curves. `controls`: names of the control columns of `d` (standardised within each group; own coefficients per group). `fixed`: curve
    parameters held (see `fit.fit_sequence`). `reference`: also the controls-only R² (no service term). `coverage`: a level (0.9) for the share of
    held-out observed shares inside the model's predictive interval (Laplace, with beta-binomial noise)."""
    spec = spec or ModelSpec()
    vd, tgt = _views(d, donors, controls, per_group_controls)
    dd, Xd, ixd = vd
    names = list(d.group_names)
    acc = {c: {"sse": 0.0, "sst": 0.0, "stm": 0.0, "num": 0.0, "den": 0.0, "r0": 0.0} for c in names}
    mu = np.full(d.n_unit, np.nan)
    nll = np.full(d.n_unit, np.nan)
    wv = np.zeros(d.n_unit)
    cluster = np.zeros(d.n_unit, np.int64)
    inside, width, count = {c: 0.0 for c in names}, {c: 0.0 for c in names}, {c: 0 for c in names}
    losses = []

    def add(view, model, tr, te, k) -> None:
        dv, Xv, ix = view
        ev = evaluate(model, dv.select_units(te), Xv[te], lam)
        sel = ix[te]
        mu[sel], nll[sel], wv[sel] = ev["mu"], ev["nll"], ev["w"]
        cluster[sel] = dv.group[te] * folds + k
        for i, c in enumerate(dv.group_names):
            a = acc[c]
            a["sse"] += ev["sse"][i]
            a["sst"] += ev["sst"][i]
            gt, ge = tr & (dv.group == i), te & (dv.group == i)   # the group's average share of the training folds, the baseline of a model that knows only the level
            if gt.any() and ge.any():
                pt = np.clip(dv.y[gt] / np.maximum(dv.n[gt], 1e-9), 0, 1)
                base = float(np.average(pt, weights=np.maximum(dv.weight[gt], 1e-12)))
                pe = np.clip(dv.y[te] / np.maximum(dv.n[te], 1e-9), 0, 1)
                a["stm"] += float((ev["w"][dv.group[te] == i] * (pe[dv.group[te] == i] - base) ** 2).sum())
            a["num"] += ev["num"][i]
            a["den"] += ev["den"][i]
        if reference:
            m0 = fit_targets(model, dv.select_units(tr), Xv[tr], service=False, dev=dev)
            e0 = evaluate(m0, dv.select_units(te), Xv[te], lam)
            for i, c in enumerate(dv.group_names):
                acc[c]["r0"] += e0["sse"][i]
        if coverage:
            from .predict import Predictor

            pr = Predictor(model, dv.select_units(tr), Xv[tr], dev="cpu")
            out = pr.predict(dv.select_units(te), Xv[te], n_draws=200, level=coverage)
            obs = dv.y[te] / np.maximum(dv.n[te], 1e-9)
            g = dv.group[te]
            for i, c in enumerate(dv.group_names):
                m_ = g == i
                if m_.any():
                    inside[c] += float(((obs[m_] >= out["lo"][m_]) & (obs[m_] <= out["hi"][m_])).sum())
                    width[c] += float((out["hi"][m_] - out["lo"][m_]).sum())
                    count[c] += int(m_.sum())

    for k in range(folds):
        trd, ted = dd.fold != k, dd.fold == k
        dtr = dd.select_units(trd)
        ttr = dtr.tensors(dev)
        m, loss = fit_sequence(ttr, group_weights(ttr, dtr.fit_weight, None, lam), None if Xd.shape[1] == 0 else torch.as_tensor(Xd[trd], dtype=torch.float64, device=dev),
                               Xd.shape[1], spec, starts, steps, seed=k, fixed=fixed, log=None)
        m = m.cpu()
        losses.append(loss)
        if ted.any():
            add((dd, Xd, ixd), m, trd, ted, k)
        if tgt is not None:
            dt, Xt_, ixt = tgt
            trt, tet = dt.fold != k, dt.fold == k
            mt = fit_targets(m, dt.select_units(trt), Xt_[trt], dev=dev)
            if tet.any():
                add((dt, Xt_, ixt), mt, trt, tet, k)
        if log:
            log(f"  fold {k}: " + ", ".join(f"{c} R2 {1 - a['sse'] / a['sst']:.3f}" for c, a in acc.items() if a["sst"] > 0))
    r2 = {c: float(1 - a["sse"] / a["sst"]) for c, a in acc.items() if a["sst"] > 0}
    skill = {c: float(1 - a["num"] / a["den"]) for c, a in acc.items() if a["den"] > 0}
    r2tm = {c: float(1 - a["sse"] / a["stm"]) for c, a in acc.items() if a["stm"] > 0}
    ref = {c: float(1 - a["r0"] / a["sst"]) for c, a in acc.items() if a["sst"] > 0 and reference}
    cov = {c: {"coverage": inside[c] / count[c], "mean_width": width[c] / count[c]} for c in names if count[c]} if coverage else {}
    return CVResult(names, r2, skill, ref, r2tm, mu, nll, wv, cluster, cov, losses)


def paired_bootstrap(a: CVResult, b: CVResult, n_boot: int = 2000, seed: int = 0) -> dict:
    """Paired test of two models on the same units and folds (per-unit held-out loss, resampling the group x fold blocks): the mean loss difference
    b - a (positive: a is better) and the one-sided p that a is not better than b."""
    d = (b.nll - a.nll) * a.w
    ok = np.isfinite(d)
    cl, w = a.cluster[ok], a.w[ok]
    ids, inv = np.unique(cl, return_inverse=True)
    num = np.bincount(inv, weights=d[ok])
    den = np.bincount(inv, weights=w)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(ids), size=(n_boot, len(ids)))
    stat = num[idx].sum(1) / np.maximum(den[idx].sum(1), 1e-300)
    obs = num.sum() / den.sum()
    return {"diff": float(obs), "p": float((stat <= 0).mean()), "n_blocks": int(len(ids))}
