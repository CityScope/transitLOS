"""The transit shares of a place's survey areas as a line of the level of service plus errors that neighbours share: how likely every candidate level of service makes them.

    g = Group(share, distance_matrix(lon, lat), asked, base=True)
    g.fit(x)                        # the errors' parameters (restricted maximum likelihood) with the level of service ``x`` of every area
    g.log_likelihood(X)             # of every row of ``X`` (candidates x areas), up to a constant

Neighbouring areas miss the line together (workplaces, parking, incomes, the network). Counted as independent, each of them would confirm the same accident again, and the curves would follow it. The error of an area is
its own part (the noise of its survey, by the number of people asked, and what is special to it) plus two parts that fall with distance, one of a short and one of a long reach. The spread grows with the size of
the share and may differ between ``region``. The size is that seen in the areas around, never the predicted one: a noise that depends on the curve would favour curves by the noise they bring.
The slope is never negative, nor is the ``base`` (the share without service), where there is one.
"""
from __future__ import annotations

import copy

import numpy as np
import torch

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional

DEV = "cuda" if torch.cuda.is_available() else "cpu"
SMOOTH_KM = 2.0         # reach of the share seen around an area
FEWEST = 25.0           # an area with few answers has at most so many times the noise of an average one
STEPS, MORE, OWN = 120, 40, 8     # MORE: from an earlier estimate; OWN: parameters before those of the regions


def T(a: object) -> torch.Tensor:
    """``a`` as a float64 tensor on the device."""
    if torch.is_tensor(a):
        return a.to(DEV, torch.float64)
    return torch.as_tensor(np.asarray(a), dtype=torch.float64, device=DEV)


def distance_matrix(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Kilometres between all areas."""
    x, y = lon * np.cos(np.radians(np.mean(lat))) * 111.3, lat * 111.3
    return np.hypot(x[:, None] - x, y[:, None] - y)


class Group:
    """The areas of one place (a country, a city).

    Args:
        share: Observed transit share of every area.
        distance: :func:`distance_matrix`.
        asked: How much every area's survey tells (people, or a precision).
        base: Whether some share may remain without any service.
        region: Region of every area: regions differ in the size of their errors.
        shared: Whether neighbours share errors (False: independent ones, only to show what that does to a fit, :mod:`.invented`).
    """

    def __init__(self, share: np.ndarray, distance: np.ndarray, asked: np.ndarray, base: bool, region: Optional[np.ndarray] = None, shared: bool = True) -> None:
        self.y, self.distance, self.base, self.shared = np.asarray(share, float), np.asarray(distance, float), base, shared
        self.noise = np.minimum(np.mean(asked) / np.asarray(asked, float), FEWEST)
        self.region = np.zeros(len(self.y), int) if region is None else np.unique(region, return_inverse=True)[1]
        k = np.exp(-self.distance / SMOOTH_KM) / self.noise
        np.fill_diagonal(k, 0)
        around = np.clip((k @ self.y + np.average(self.y, weights=1 / self.noise)) / (k.sum(1) + 1), 0.02, 0.95)
        self.size, self.t = T(np.log(around / around.mean())), None
        self._d, self._n, self._r = T(self.distance), T(self.noise), torch.as_tensor(self.region, device=DEV)

    def covariance(self, t: torch.Tensor) -> torch.Tensor:
        """Covariance of the area errors at the parameters ``t``."""
        n, r = int(self.region.max()), self._r
        own_r, shared_r = (torch.cat([t.new_zeros(1), t[a:a + n]])[r] for a in (OWN, OWN + n))
        part = torch.sigmoid(t[1])
        own = ((1 - part) + part * self._n) * torch.exp(t[0] + t[2] * self.size + own_r)
        if not self.shared:
            return torch.diag(own + 1e-7)
        a, d, near = torch.exp((t[3] * self.size + shared_r) / 2), self._d, torch.exp(t[4])
        far = near + torch.exp(t[5])
        return torch.diag(own + 1e-7) + a[:, None] * a * (torch.exp(t[6] - d / near) + torch.exp(t[7] - d / far))

    def fit(self, x: torch.Tensor) -> "Group":
        """Estimates the errors with the level of service ``x`` of the areas (from the last estimate, if there is one)."""
        x, y, v = T(x).cpu().numpy(), T(self.y), np.log(np.var(self.y))
        X = T(np.column_stack([x / x.mean(), np.ones(len(x))][:1 + self.base]))
        start = T([v - 1.5, 0, 1, 1, 0, 1.5, v - 2, v - 2] + [0] * (2 * int(self.region.max())))
        hold = torch.full_like(start, 0.02)      # weak: what the data do not tell stays where it starts
        hold[1], hold[2:4] = 0.1, 1.0

        def loss(t: torch.Tensor) -> torch.Tensor:            # minus the restricted log-likelihood
            c = torch.linalg.cholesky(self.covariance(t))
            A = torch.linalg.solve_triangular(c, torch.cat([X, y[:, None]], 1), upper=False)
            X_, y_ = A[:, :-1], A[:, -1]
            q = X_.T @ X_
            e = y_ - X_ @ torch.linalg.solve(q, X_.T @ y_)
            return (e ** 2).sum() / 2 + torch.log(torch.diag(c)).sum() + torch.logdet(q) / 2 + (hold * (t - start) ** 2).sum()

        with torch.enable_grad():
            t = (start if self.t is None else self.t).clone().requires_grad_(True)
            steps = STEPS if self.t is None else MORE
            opt = torch.optim.Adam([t], lr=0.08)
            sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, 0.005)
            for _ in range(steps):
                opt.zero_grad()
                loss(t).backward()
                opt.step()
                sched.step()
        self.t = t.detach()
        c = torch.linalg.cholesky(self.covariance(self.t))
        self.white = torch.linalg.solve_triangular(c, torch.eye(len(x), dtype=torch.float64, device=DEV), upper=False)       # makes the errors independent and of size 1
        return self

    def with_share(self, y: torch.Tensor) -> "Group":
        """The same areas, with the same errors, and other shares."""
        g = copy.copy(self)
        g.y = np.asarray(y, float)
        return g

    def draw(self, mean: np.ndarray, rng: np.random.Generator, n: int = 1) -> np.ndarray:
        """``n`` invented sets of shares around ``mean`` with the errors of the group (columns)."""
        c = torch.linalg.cholesky(self.covariance(self.t)).cpu().numpy()
        return np.asarray(mean, float)[:, None] + c @ rng.normal(size=(len(self.y), n))

    def line(self, x: torch.Tensor) -> tuple:
        """``(slope, base)`` of the likeliest line for the level of service ``x``."""
        a, o, y = self.white @ T(x), self.white.sum(1), self.white @ T(self.y)
        slope, base = float((a @ y).clamp(min=0) / (a @ a)), 0.0
        if self.base:
            both = torch.linalg.lstsq(torch.stack([a, o], 1), y[:, None]).solution[:, 0]
            if both[1] > 0:
                slope, base = (float(both[0]), float(both[1])) if both[0] > 0 else (0.0, float(o @ y / (o @ o)))
        return slope, base

    def bases(self, X: torch.Tensor, fractions: torch.Tensor) -> torch.Tensor:
        """The log-likelihood of every candidate (row) with a base of each of the ``fractions`` of the mean share (columns)."""
        w, y = self.white, self.white @ T(self.y)
        A, o, f = T(X) @ w.T, w.sum(1), T(fractions)
        A = A / (T(X) @ T(1 / self.noise) / float((1 / self.noise).sum())).clamp(min=1e-12)[:, None]          # of mean 1
        aa, ao, ay = (A ** 2).sum(1)[:, None], (A @ o)[:, None], (A @ y)[:, None]
        q = f ** 2 * (o @ o) + 2 * f * (1 - f) * ao + (1 - f) ** 2 * aa
        return ((f * (o @ y) + (1 - f) * ay).clamp(min=0) ** 2 / q.clamp(min=1e-12) - y @ y) / 2

    def log_likelihood(self, X: torch.Tensor, Y: Optional[torch.Tensor] = None) -> torch.Tensor:
        """Of every candidate (row), each with its own best slope and base; with sets of shares ``Y`` (columns), a column for each."""
        w = self.white
        y = w @ (T(self.y)[:, None] if Y is None else T(Y))
        A, yy = T(X) @ w.T, (y ** 2).sum(0)
        aa, ay = (A ** 2).sum(1)[:, None].clamp(min=1e-12), A @ y
        line = ay.clamp(min=0) ** 2 / aa            # through nothing
        if self.base:
            o = w.sum(1)
            oo, ao, oy = o @ o, (A @ o)[:, None], (o @ y)[None]
            det = (aa * oo - ao ** 2).clamp(min=1e-9 * oo)
            slope, base = (ay * oo - ao * oy) / det, (aa * oy - ao * ay) / det
            line = torch.where((slope > 0) & (base > 0), slope * ay + base * oy, torch.maximum(line, oy.clamp(min=0) ** 2 / oo))
        out = (line - yy) / 2
        return out[:, 0] if Y is None else out
