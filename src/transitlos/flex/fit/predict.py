"""Predicting the transit share with an error bound, and scenarios.

`Predictor(model, data, X)` takes a fitted model and the data it was fitted on and computes the covariance of the fitted parameters (the Laplace
approximation: the inverse Hessian of the negative beta-binomial log-likelihood). `predict` then draws parameters from it and propagates every draw
through the model: the predicted share of each unit with its standard deviation and an interval that holds the uncertainty of the fit and,
optionally, the beta-binomial noise of a survey of n people. Directions of the parameters the data do not identify (the curves' scale against the
slope and eps) get a bounded variance and do not move the predictions.

A scenario is the same units and cells with other service items: `scale_service` (faster, more frequent, one mode, some cells) and `add_service` (a
new line reaching cells) return new fit data; predict on it and compare with the prediction on the original. For a unit of a group the model has not
fitted, first `fit.fit_targets` its level and controls.
"""
from __future__ import annotations

import numpy as np
import torch
from torch.func import functional_call

from .data import FitData
from .fit import bb_loglik
from .model import ScoreModel


class Predictor:
    """Predicts held-out units of a fitted model, with a Laplace approximation of the parameter uncertainty (Hessian of the beta-binomial likelihood)."""
    def __init__(self, model: ScoreModel, data: FitData, X: np.ndarray, dev: str = "cpu", ridge: float = 1e-4, sd_max: float = 1.0) -> None:
        """Copy ``model`` to ``dev`` and compute the Hessian-based covariance (``ridge`` and ``sd_max`` bound the weakly identified directions)."""
        import copy

        self.model = copy.deepcopy(model).to(dev).eval()
        self.dev, self.sd_max = dev, sd_max
        self.names = [n for n, p in self.model.named_parameters() if p.requires_grad]
        self.shapes = [self.model.get_parameter(n).shape for n in self.names]
        self.theta = torch.cat([self.model.get_parameter(n).detach().double().flatten() for n in self.names])
        t = data.tensors(dev)
        Xt = None if X.shape[1] == 0 else torch.as_tensor(X, dtype=torch.float64, device=dev)

        def nll(theta: float):
            pd = self._unflat(theta)
            eta = functional_call(self.model, {**dict(self.model.named_parameters()), **pd}, (t, Xt))
            kappa = torch.exp(pd["lkappa"] if "lkappa" in pd else self.model.lkappa)[t.group]
            mu = torch.sigmoid(eta).clamp(1e-7, 1 - 1e-7)
            return -bb_loglik(t.y, t.n, mu, kappa).sum()

        self.nll = nll
        H = torch.autograd.functional.hessian(nll, self.theta.clone().requires_grad_(True)).double()
        H = 0.5 * (H + H.T)
        ev, V = torch.linalg.eigh(H)
        floor = max(float(ev.max()) * ridge, 1.0 / self.sd_max ** 2)   # weakly identified directions: sd at most sd_max (in raw units)
        self.eigvals = ev
        self.cov_sqrt = V @ torch.diag(1.0 / torch.sqrt(ev.clamp(min=floor)))
        self.cov = self.cov_sqrt @ self.cov_sqrt.T

    def _unflat(self, theta: float):
        out, i = {}, 0
        for n, sh in zip(self.names, self.shapes):
            k = int(np.prod(sh)) if len(sh) else 1
            out[n] = theta[i:i + k].reshape(sh).to(torch.float32 if self.model.get_parameter(n).dtype == torch.float32 else torch.float64)
            i += k
        return out

    def parameter_sd(self) -> dict:
        """The standard deviation of every trainable parameter (raw units)."""
        sd = torch.sqrt(torch.diag(self.cov)).numpy()
        out, i = {}, 0
        for n, sh in zip(self.names, self.shapes):
            k = int(np.prod(sh)) if len(sh) else 1
            out[n] = sd[i:i + k].tolist()
            i += k
        return out

    def draws(self, n: int, seed: int = 0) -> torch.Tensor:
        """`n` draws of the parameter vector (the first row is the fitted values)."""
        g = torch.Generator().manual_seed(seed)
        z = torch.randn(n, len(self.theta), generator=g, dtype=torch.float64).clamp(-3.0, 3.0)
        th = self.theta[None] + z @ self.cov_sqrt.T
        th[0] = self.theta
        return th

    def predict(self, d: FitData, X: np.ndarray, n_draws: int = 200, level: float = 0.9, observation: bool = True, seed: int = 0, group: np.ndarray | None = None) -> dict:
        """The predicted share of every unit of `d` with its uncertainty.

        Returns arrays over the units: `mean` and `std` of the share, `lo` / `hi` its central interval at `level`; `mu_mean`, `mu_std` the
        probability of choosing transit without the survey noise (parameter uncertainty only). With `observation` the interval is for the share
        that a survey of the unit's `n` people would count (beta-binomial around the probability); without it, for the probability.
        """
        t = d.tensors(self.dev)
        if group is not None:
            t.group = torch.as_tensor(group, dtype=torch.long, device=self.dev)
        Xt = None if X.shape[1] == 0 else torch.as_tensor(X, dtype=torch.float64, device=self.dev)
        th = self.draws(n_draws, seed)
        rng = np.random.default_rng(seed)
        mus, shares = [], []
        n = np.maximum(d.n, 1.0)
        for r in range(n_draws):
            pd = self._unflat(th[r])
            with torch.no_grad():
                eta = functional_call(self.model, {**dict(self.model.named_parameters()), **pd}, (t, Xt))
                kappa = torch.exp(pd["lkappa"] if "lkappa" in pd else self.model.lkappa)[t.group].cpu().numpy()
            mu = torch.sigmoid(eta).cpu().numpy()
            mus.append(mu)
            if observation:
                p = rng.beta(np.maximum(kappa * mu, 1e-6), np.maximum(kappa * (1 - mu), 1e-6))
                shares.append(rng.binomial(np.round(n).astype(int), p) / np.round(n))
            else:
                shares.append(mu)
        mus, shares = np.array(mus), np.array(shares)
        a = (1 - level) / 2
        return {"mean": shares.mean(0), "std": shares.std(0), "lo": np.quantile(shares, a, axis=0), "hi": np.quantile(shares, 1 - a, axis=0),
                "mu_mean": mus.mean(0), "mu_std": mus.std(0), "draws": mus}


# ---------------------------------------------------------------------------------------------------------------------------------- scenarios
def scale_service(d: FitData, headway: float = 1.0, speed: float = 1.0, mode: int | None = None, cells: np.ndarray | None = None) -> FitData:
    """The same units and cells with the headway of the selected items multiplied by `headway` (0.5 = twice as frequent) and the speed by `speed`.
    `mode`: only the items of this mode (0 bus, 1 tram, 2 rail); `cells`: only the items of these cells (indices or a boolean mask)."""
    sel = np.ones(len(d.it_cell), bool)
    if mode is not None:
        sel &= d.it_mode == mode
    if cells is not None:
        cells = np.asarray(cells)
        m = np.zeros(d.n_cell, bool)
        m[cells if cells.dtype != bool else np.nonzero(cells)[0]] = True
        sel &= m[d.it_cell]
    h = np.where(sel, d.it_h * headway, d.it_h).astype(np.float32)
    v = np.where(sel, d.it_v * speed, d.it_v).astype(np.float32)
    return d.with_items(d.it_cell, d.it_mode, h, v, d.it_d)


def add_service(d: FitData, cells: np.ndarray, mode: int, headway: float, speed: float, dist: float | np.ndarray) -> FitData:
    """The same data with one more service option (mode, headway, speed) reaching each of `cells` at walking distance `dist` (m): a new line or
    station. The model takes the best of each cell's items, so it only matters where it is better than what the cell already has."""
    cells = np.asarray(cells, np.int64)
    dist = np.broadcast_to(np.asarray(dist, np.float32), cells.shape)
    return d.with_items(np.concatenate([d.it_cell, cells]), np.concatenate([d.it_mode, np.full(len(cells), mode, d.it_mode.dtype)]),
                        np.concatenate([d.it_h, np.full(len(cells), headway, np.float32)]), np.concatenate([d.it_v, np.full(len(cells), speed, np.float32)]),
                        np.concatenate([d.it_d, dist.astype(np.float32)]))
