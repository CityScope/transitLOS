"""From level of service to transit share: one straight line per place, and controls that move the predictions of single areas without moving the line.

    r = Relation(unit, pop, units, group)                # the cells' areas and people, the areas' places
    mu, state = r(q, s, X, y, w, base)                   # fitted on the areas with a weight; ``state``: the numbers of the line, to predict others with (``state=state``)

* The level of service ``s`` of a cell is its own plus ``surroundings`` times that around it (:mod:`.evidence`).
* The line: no level of service, the ``base`` of the place (none unless :func:`.evidence.base_test` asks for one), and the mean level of service has the mean share. The share ends at 1.
* The controls ``X`` (density, census) multiply the odds. Only what the area's level of service does not tell is used (mean 0 and no trend with it), and the result is corrected so that the mean share and the
  steepness are exactly those of the line.
"""
from __future__ import annotations

from typing import Optional, Union

import torch

from ..scoring.share_link import limited

BIG, EXTRA = 0.06, 5.0          # errors over 6 points count more


def loss(e: torch.Tensor) -> torch.Tensor:
    """Squared errors, with a further weight on what is over ``BIG``."""
    return e ** 2 + EXTRA * (e.abs() - BIG).clamp(min=0) ** 2


class Relation:
    def __init__(self, unit: torch.Tensor, pop: torch.Tensor, units: int, group: torch.Tensor) -> None:
        self.unit, self.pop, self.nu, self.g, self.ng = unit, pop.double(), units, group, int(group.max()) + 1
        self.people = self._sum(self.pop).clamp(min=1e-9)

    def _sum(self, x: torch.Tensor) -> torch.Tensor:
        return torch.zeros(self.nu, dtype=torch.float64, device=x.device).index_add(0, self.unit, x.double())

    def mean(self, x: torch.Tensor) -> torch.Tensor:
        """The people's mean of every area."""
        return self._sum(self.pop * x) / self.people

    def by(self, v: torch.Tensor) -> torch.Tensor:
        """Sum of ``v`` in every place."""
        return torch.zeros((self.ng,) + v.shape[1:], dtype=torch.float64, device=v.device).index_add(0, self.g, v)

    def line(self, us: torch.Tensor, y: torch.Tensor, w: torch.Tensor, base: object) -> dict:
        """The line of every place: mean level of service ``m``, mean share ``y0``, slope ``k``, ``base``."""
        ow = self.by(w).clamp(min=1e-9)
        m, y0 = self.by(w * us) / ow, self.by(w * y) / ow
        return {"m": m, "y0": y0, "var": self.by(w * (us - m[self.g]) ** 2) / ow, "k": y0 / m.clamp(min=1e-9) * (1 - base), "base": y0 * base}

    def __call__(self, q: dict, s: torch.Tensor, X: Optional[torch.Tensor] = None, y: Optional[torch.Tensor] = None, w: Optional[torch.Tensor] = None, base: Union[float, torch.Tensor] = 0.0, state: dict | None = None) -> tuple:
        us, fitted = self.mean(s), state is None
        st = self.line(us, y, w, base) if fitted else state
        g, dx = self.g, us - st["m"][self.g]
        ow = self.by(w).clamp(min=1e-9) if fitted else None
        p = (st["base"][g][self.unit] + st["k"][g][self.unit] * s.double().clamp(min=0)).float().clamp(1e-6, 1)
        if X is not None:
            if fitted:          # level and slope of the controls on the level of service
                slope = self.by((w * dx)[:, None] * X) / ow[:, None] / (st["var"][:, None] + 1e-6)
                st["X"] = self.by(w[:, None] * X) / ow[:, None] - slope * st["m"][:, None], slope
            a, b = st["X"]
            o = torch.exp(limited((X - a[g] - b[g] * us[:, None]).float() @ q["b"], us, st["m"][g].clamp(min=1e-9)).float())[self.unit]
            p = p * o / (1 - p + p * o)
        mu = self.mean(p)
        if fitted:                  # mu (1 + level + tilt dx): the two numbers that give back the mean and the steepness; nothing stays nothing
            a = [self.by(w * mu * dx ** j) / ow for j in range(3)]
            r0, r1 = st["y0"] - a[0], st["k"] * st["var"] - a[1]
            det = a[0] * a[2] - a[1] ** 2 + 1e-9
            st["level"], st["tilt"] = (r0 * a[2] - r1 * a[1]) / det, (a[0] * r1 - a[1] * r0) / det
        return (mu * (1 + st["level"][g] + st["tilt"][g] * dx).clamp(min=0)).clamp(max=1), st


def fit(rel: Relation, s: torch.Tensor, X: torch.Tensor, y: torch.Tensor, w_line: torch.Tensor, w_fit: torch.Tensor, base: object = 0.0, steps: int = 150, ridge: float = 1e-3) -> tuple:
    """The controls' strengths for a given level of service; returns ``(q, state)``. ``w_line``: weights of the line (people), ``w_fit``: of the errors."""
    q = {}
    if X is not None:
        w_fit = w_fit / w_fit.sum()
        b = torch.zeros(X.shape[1], device=s.device, requires_grad=True)
        v0 = (w_fit * (y - (w_fit * y).sum()) ** 2).sum()
        opt = torch.optim.Adam([b], lr=0.08)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, 0.005)
        for _ in range(steps):
            opt.zero_grad()
            mu, _ = rel({"b": b}, s, X, y, w_line, base)
            ((w_fit * loss(mu - y)).sum() / v0 + ridge * (b ** 2).sum()).backward()
            opt.step()
            sched.step()
        q["b"] = b.detach()
    with torch.no_grad():
        return q, rel(q, s, X, y, w_line, base)[1]


def controls_only(X: torch.Tensor, y: torch.Tensor, w_fit: torch.Tensor, group: torch.Tensor, steps: int = 400, ridge: float = 1e-3) -> torch.Tensor:
    """What the controls predict without any level of service: a level per place and shared strengths; returns the shares of all areas."""
    w = w_fit / w_fit.sum()
    ng = int(group.max()) + 1
    zero = torch.zeros(ng, dtype=torch.float64, device=y.device)
    y0 = zero.index_add(0, group, w * y) / zero.index_add(0, group, w).clamp(min=1e-12)
    level, b = torch.logit(y0.clamp(0.02, 0.98)).requires_grad_(True), torch.zeros(X.shape[1], dtype=torch.float64, device=y.device, requires_grad=True)
    v0 = (w * (y - y0[group]) ** 2).sum()
    opt = torch.optim.Adam([level, b], lr=0.08)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, 0.005)
    for _ in range(steps):
        opt.zero_grad()
        ((w * loss(torch.sigmoid(level[group] + X.double() @ b) - y)).sum() / v0 + ridge * (b ** 2).sum()).backward()
        opt.step()
        sched.step()
    return torch.sigmoid(level[group] + X.double() @ b).detach()
