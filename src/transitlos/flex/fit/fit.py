"""Fitting a score model: the likelihood, the weights, the stages (speed first, then mode) and the fit of a group to curves it did not fit.

The rule of the study: the speed curve is fitted FIRST, with every mode factor equal to 1, so that speed captures as much of the effect as it can;
it is then frozen and the mode factors are fitted on what is left (`fit_sequence`). No literature value enters a fit.
"""
from __future__ import annotations

import copy
import math

import numpy as np
import torch

from .data import FitData, Tensors
from .model import ModelSpec, ScoreModel


def bb_loglik(y, n, mu, kappa):
    """Beta-binomial log-likelihood of y of n with mean mu and concentration kappa (non-integer counts allowed)."""
    a = kappa * mu
    b = kappa * (1 - mu)
    return (torch.lgamma(y + a) + torch.lgamma(n - y + b) - torch.lgamma(n + kappa) - torch.lgamma(a) - torch.lgamma(b) + torch.lgamma(kappa)
            + torch.lgamma(n + 1) - torch.lgamma(y + 1) - torch.lgamma(n - y + 1))


def group_weights(t: Tensors, people: np.ndarray, mask: np.ndarray | None = None, lam: float = 0.5) -> torch.Tensor:
    """Unit weights: its people, each group's total tempered to total ** (1 - lam) (lam 1 = every group equal, 0 = plain people), masked units 0;
    sums to 1. A group with its own ``lam`` in ``t.group_lam`` (not NaN) uses that one."""
    mask = np.ones(len(people), bool) if mask is None else mask
    w = np.where(mask, np.maximum(np.nan_to_num(people), 0.0), 0.0)
    g = t.group.cpu().numpy()
    tot = np.bincount(g, weights=w, minlength=t.n_group)
    lam_g = np.full(t.n_group, float(lam))
    if getattr(t, "group_lam", None) is not None:
        own = t.group_lam.cpu().numpy()
        lam_g = np.where(np.isfinite(own), own, lam_g)
    f = np.where(tot > 0, tot ** (1 - lam_g) / np.where(tot > 0, tot, 1.0), 0.0)
    w = w * f[g]
    return torch.as_tensor(w / max(w.sum(), 1e-300), dtype=torch.float64, device=t.dev)


def unit_ll(m: ScoreModel, t: Tensors, X=None, S=None):
    """Per unit the log-likelihood per counted person."""
    mu = torch.sigmoid(m.eta(t, X, S)).clamp(1e-7, 1 - 1e-7)
    return bb_loglik(t.y, t.n, mu, torch.exp(m.lkappa)[t.group]) / t.n


@torch.enable_grad()
def null_ll(t: Tensors, w: torch.Tensor, steps: int = 300):
    """Per unit the log-likelihood (per person) of each group's own constant share and dispersion, fitted with weights w."""
    a = torch.full((t.n_group,), -2.0, dtype=torch.float64, device=t.dev, requires_grad=True)
    lk = torch.full((t.n_group,), math.log(5.0), dtype=torch.float64, device=t.dev, requires_grad=True)
    f = lambda: -(w * bb_loglik(t.y, t.n, torch.sigmoid(a[t.group]).clamp(1e-7, 1 - 1e-7), torch.exp(lk)[t.group]) / t.n).sum()  # noqa: E731
    opt = torch.optim.Adam([a, lk], lr=0.05)
    for _ in range(steps):
        opt.zero_grad()
        L = f()
        L.backward()
        opt.step()
    o2 = torch.optim.LBFGS([a, lk], lr=0.5, max_iter=100, line_search_fn="strong_wolfe")

    def cl():
        o2.zero_grad()
        L = f()
        L.backward()
        return L

    o2.step(cl)
    with torch.no_grad():
        return bb_loglik(t.y, t.n, torch.sigmoid(a[t.group]).clamp(1e-7, 1 - 1e-7), torch.exp(lk)[t.group]) / t.n


def _weighted_median(x: torch.Tensor, w: torch.Tensor) -> float:
    """Weighted median of ``x`` (weights ``w``)."""
    o = torch.argsort(x)
    c = torch.cumsum(w[o], 0)
    return float(x[o][torch.searchsorted(c, 0.5 * c[-1]).clamp(max=len(x) - 1)])


CHECK_EVERY, PLATEAU_CHECKS, PLATEAU_TOL, PARAM_LIMIT = 50, 4, 2e-4, 1e4


#: optional callback ``(model, step, loss)`` every 4 checks of the Adam phase (for monitoring a run)
PROGRESS = None


class FitDiverged(RuntimeError):
    """The loss became NaN or infinite."""


class FitPruned(RuntimeError):
    """A start that cannot catch up with the best one."""


@torch.enable_grad()
def fit(m: ScoreModel, t: Tensors, w, X=None, S=None, steps: int = 1500, lr: float = 0.03, polish: int = 60, prune_above: float | None = None) -> float:
    """Adam (learning rate dropped at 2/3) then L-BFGS on the trainable parameters; returns the final weighted loss (plus the curves' smoothness
    penalty). Watchdog every CHECK_EVERY steps: raises FitDiverged on a non-finite loss, FitPruned when past a third of the steps the loss is still above `prune_above` (the best start so far), and ends a phase early when the loss gained less than PLATEAU_TOL (relative) over PLATEAU_CHECKS checks. `S`: the units' service term when it is fixed (only levels, slopes and controls are being fitted)."""
    ps = [p for p in m.parameters() if p.requires_grad]
    def loss():
        ll = unit_ll(m, t, X, S)
        ww = w
        if m.spec.bad_focus > 0:   # precision where service is bad: the units below the median service term (among those with service) weigh more
            with torch.no_grad():
                s_u = m.unit_service(t, m.unit_access(t) if S is None else S)
                has = s_u > 0
                med = _weighted_median(s_u[has], w[has]) if bool(has.any()) else 0.0
                ww = w * (1.0 + m.spec.bad_focus * (s_u <= med).to(w.dtype))
                ww = ww / ww.sum()
        return -(ww * ll).sum() + (m.penalty() + m.level_penalty() if S is None else m.level_penalty())
    opt = torch.optim.Adam(ps, lr=lr)
    drop, hist, s, dropped = (2 * steps) // 3, [], 0, False
    while s < steps:
        if s == drop and not dropped:
            dropped = True
            for gr in opt.param_groups:
                gr["lr"] = lr / 5
        opt.zero_grad()
        L = loss()
        L.backward()
        opt.step()
        s += 1
        if s % CHECK_EVERY == 0:   # watchdog: stop what diverged, jump over a plateau, drop what cannot reach the best start so far
            v = float(L)
            big = max((float(p.detach().abs().max()) for p in ps if p.numel()), default=0.0)
            if not math.isfinite(v) or big > PARAM_LIMIT:
                raise FitDiverged(f"loss {v}, largest parameter {big:.3g} at step {s}")
            hist.append(v)
            if PROGRESS is not None and (s // CHECK_EVERY) % 4 == 0:
                PROGRESS(m, s, v)
            if prune_above is not None and s >= steps // 3 and v > prune_above:
                raise FitPruned(f"loss {v:.6f} at step {s} above {prune_above:.6f}")
            if len(hist) > PLATEAU_CHECKS and hist[-PLATEAU_CHECKS - 1] - v < PLATEAU_TOL * abs(v):   # no relative gain over the last checks
                if not dropped:
                    s, dropped, hist = max(s, drop), True, []
                    for gr in opt.param_groups:
                        gr["lr"] = lr / 5
                else:
                    break
    if polish:
        before, L_before = copy.deepcopy(m.state_dict()), float(loss())
        o2 = torch.optim.LBFGS(ps, lr=0.5, max_iter=polish, line_search_fn="strong_wolfe")

        def cl():
            o2.zero_grad()
            L = loss()
            L.backward()
            return L

        try:
            o2.step(cl)
        except RuntimeError:
            pass
        with torch.no_grad():   # L-BFGS can run away: keep the Adam result then
            L_after = float(loss())
            if not math.isfinite(L_after) or L_after > L_before or max((float(p.abs().max()) for p in ps if p.numel()), default=0.0) > PARAM_LIMIT:
                m.load_state_dict(before)
    with torch.no_grad():
        return float(loss())


def randomize(m: ScoreModel, rng: np.random.Generator) -> None:
    """A random start of the curve parameters (wide ranges, no literature values)."""
    with torch.no_grad():
        for name, fam, rng_x in (("th_h", m.H, (4, 40)), ("th_v", m.S, (10, 50)), ("th_w", m.W, (200, 1500))):
            v = fam.randomize(rng, rng_x)
            if v:
                getattr(m, name).copy_(torch.tensor(v, dtype=torch.float32))
        m.leps.fill_(math.log(rng.uniform(0.01, 0.3)))


def fit_sequence(t: Tensors, w, X=None, n_ctrl: int = 0, spec: ModelSpec | None = None, starts: int = 3, steps: int = 1500, seed: int = 0,
                 fixed: dict | None = None, slope_norm: bool | None = None, log=None) -> tuple[ScoreModel, dict]:
    """Speed first, then mode. Stage 1: every mode factor 1, all the curves and the rest free, from `starts` starts (the best kept). Stage 2: from
    it, the speed curve frozen, the mode factors free. `fixed`: parameters held at given values in both stages (`{"th_h": tensor}`, a curve taken
    from another fit). `slope_norm` (default: when the spec has a slope per group): the groups' slopes have geometric mean 1 while fitting, so the
    curves carry the size of the effect of the average group. Returns (model, {"stage1": loss, "stage2": loss})."""
    spec = spec or ModelSpec()
    slope_norm = spec.slope_per_group if slope_norm is None else slope_norm
    rng = np.random.default_rng(seed)

    def hold(m) -> None:
        with torch.no_grad():
            for n, v in (fixed or {}).items():
                getattr(m, n).copy_(torch.as_tensor(v, dtype=torch.float32))
        m.freeze(tuple(fixed or ()))
        m.slope_norm = bool(slope_norm and spec.slope_per_group)

    best = None
    for s in range(starts):
        m = ScoreModel(spec, t.n_group, n_ctrl, no_mode=True).to(t.dev)
        if s:
            randomize(m, rng)
        hold(m)
        try:
            L = fit(m, t, w, X, steps=steps, prune_above=None if best is None else best[0] * 1.05 + 0.002)
        except (FitDiverged, FitPruned) as e:
            if best is None and isinstance(e, FitDiverged):
                raise
            if log:
                log(f"  stage 1 start {s}: dropped ({e})")
            continue
        if log:
            log(f"  stage 1 start {s}: loss {L:.6f}")
        if best is None or L < best[0]:
            best = (L, m)
    L1, m1 = best
    m2 = ScoreModel(spec, t.n_group, n_ctrl, no_mode=False).to(t.dev)
    m2.load_state_dict({k: v for k, v in m1.state_dict().items() if k != "th_m"}, strict=False)
    m2.freeze(("th_v",))
    hold(m2)
    L2 = L1
    if spec.modes != "none":
        try:
            L2 = fit(m2, t, w, X, steps=steps)
        except FitDiverged as e:   # the mode factors stay 1: the speed-first model is the result
            if log:
                log(f"  stage 2 diverged ({e}): mode factors left at 1")
            m2 = ScoreModel(spec, t.n_group, n_ctrl, no_mode=False).to(t.dev)
            m2.load_state_dict({k: v for k, v in m1.state_dict().items() if k != "th_m"}, strict=False)
            hold(m2)
    if log:
        log(f"  stage 2 (speed frozen, mode free): loss {L2:.6f}")
    with torch.no_grad():
        if spec.ceiling == "average":   # the solved ceilings become the stored ones: the model is used from here on like any other
            m2.lceil.copy_(m2.average_ceiling(t, m2.unit_access(t)).to(m2.lceil.dtype))
            m2.spec = spec.replace(ceiling="free")
        m2.lslope.copy_(m2.log_slopes())
    m2.slope_norm = False
    return m2, {"stage1": L1, "stage2": L2}


def fit_targets(mc: ScoreModel, d: FitData, X: np.ndarray, service: bool = True, steps: int = 400, dev: str="cpu") -> ScoreModel:
    """The curves of `mc` on other groups: only their level, dispersion, slope of the score and control coefficients fitted on `d` (service=False:
    the service term switched off, the controls-only reference)."""
    m = ScoreModel(mc.spec.replace(slope_per_group=service), d.n_group, X.shape[1], no_mode=mc.no_mode)
    m.load_curves(mc.curve_params())
    with torch.no_grad():
        m.lceil.fill_(float(mc.lceil.mean()))     # the ceiling and the captive-users factor of a place without data of its own: those of the groups of the shared fit
        m.lcaptive.fill_(float(mc.lcaptive.mean()))
        m.lhalf.fill_(float(mc.lhalf.mean()))
        m.lcap.fill_(float(mc.lcap.mean()))
        if not service:
            m.lslope.fill_(-30.0)
    for n, p in m.named_parameters():
        p.requires_grad_(n in ("alpha", "lceil", "lkappa", "delta") or (service and n == ("lhalf" if mc.spec.response == "hill" else "lslope")))
    m.to(dev)
    t = d.tensors(dev)
    w = group_weights(t, d.weight)
    with torch.no_grad():
        S = m.unit_access(t)
    Xt = None if X.shape[1] == 0 else torch.as_tensor(X, dtype=torch.float64, device=dev)
    fit(m, t, w, Xt, S=S, steps=steps, lr=0.05, polish=60)
    return m.cpu()
