"""Curve families of the score: how much of a service's value is kept as its headway grows, its speed falls or its walking distance grows.

Every curve is 1 at its reference point and flat beyond it (the headway curve is 1 at the minimum headway and below, the walking curve at the
walking floor and below, the speed curve at the top speed and above), monotone, and smooth: a few parameters, or free-form knots with a
smoothness penalty. Steepness is bounded so that no curve can become a step. `Family.log(x, raw)` is the log of the curve; `raw` is the family's
parameter vector (unconstrained: the model learns it).

Families (`kind`):
    loglogistic   1 / (1 + (x / x50)^k)  (a half value and a steepness; the shape of the US fit)
    power         (x / ref)^-b           (a heavy tail: no cliff, a service far worse than the best still counts)
    tail          f + (1 - f) * loglogistic  (a floor f in (0, ``TAIL_MAX``): even a very bad service keeps at least f of its value; the floor is fitted)
    exp           exp(-(x - ref) / s)    (a constant rate of loss)
    mono          free-form monotone curve between knots, linear in log x, with a second-difference penalty (`ModelSpec.smooth`)
    none          the curve is 1 everywhere (the speed curve switched off)
"""
from __future__ import annotations

import math

import torch
import torch.nn.functional as Fn

#: bounds of the steepness / exponent of a curve (loglogistic k, power b)
K_RANGE = {"headway": (0.5, 3.0), "speed": (0.5, 3.0), "walk": (0.8, 4.0)}
#: largest floor of the ``tail`` family: the share of a service's value kept however bad its headway, speed or walking distance
TAIL_MAX = 0.5
B_RANGE = {"headway": (0.05, 2.5), "speed": (0.0, 2.0), "walk": (0.05, 2.0)}
KNOTS = {"headway": [3.0, 5.0, 8.0, 12.0, 20.0, 30.0, 60.0, 120.0], "speed": [3.0, 5.0, 8.0, 12.0, 18.0, 27.0, 40.0, 60.0, 100.0],
         "walk": [1.0, 1.5, 2.2, 3.2, 4.5, 6.5, 9.0, 14.0]}   # knots of the walk curve are multiples of the floor
KINDS = {"headway": ("loglogistic", "tail", "power", "exp", "mono"), "speed": ("loglogistic", "tail", "power", "mono", "none"),
         "walk": ("loglogistic", "tail", "power", "exp", "mono")}


def _ll(x):
    return -Fn.softplus(x)


def bounded(x, lo_hi):
    """Map an unbounded value to ``lo_hi`` with a sigmoid."""
    return lo_hi[0] + (lo_hi[1] - lo_hi[0]) * torch.sigmoid(x)


def _inv(k, lo_hi):
    q = min(max((k - lo_hi[0]) / (lo_hi[1] - lo_hi[0]), 1e-4), 1 - 1e-4)
    return math.log(q / (1 - q))


class Family:
    """One curve: `name` ('headway', 'speed' or 'walk'), its `kind`, its reference point `ref` (value 1 there and beyond) and its direction."""

    def __init__(self, name: str, kind: str, ref: float, k_max: float | None = None) -> None:
        """Create the curve ``name`` of shape ``kind`` anchored at ``ref`` (the value where it equals 1)."""
        if kind not in KINDS[name]:
            raise ValueError(f"{name} curve: kind must be one of {KINDS[name]}, not {kind!r}")
        self.name, self.kind, self.ref = name, kind, float(ref)
        self.up = name == "speed"                 # the speed curve rises with x, the others fall
        lo, hi = K_RANGE[name]
        self.k_range = (lo, float(k_max) if k_max else hi)
        self.b_range = B_RANGE[name]
        self.knots = [self.ref * k for k in KNOTS[name]] if name == "walk" else [float(k) for k in KNOTS[name]]
        if name == "speed":
            self.knots = [k for k in self.knots if k < self.ref] + [self.ref]
        if name == "headway":
            self.knots = [self.ref] + [k for k in self.knots if k > self.ref]

    @property
    def n(self) -> int:
        """Number of free parameters of the curve."""
        return {"loglogistic": 2, "tail": 3, "power": 1, "exp": 1, "mono": len(self.knots) - 1, "none": 0}[self.kind]

    def init(self, scale: float) -> list:
        """A neutral start of the raw parameters (`scale`: a typical value of x: the half value or the exp scale)."""
        if self.kind == "loglogistic":
            return [math.log(scale), _inv(min(1.5, self.k_range[1] * 0.9), self.k_range)]
        if self.kind == "tail":
            return [math.log(scale), _inv(min(1.5, self.k_range[1] * 0.9), self.k_range), _inv(0.1, (0.0, TAIL_MAX))]
        if self.kind == "power":
            return [_inv(0.8 if self.name != "speed" else 0.5, self.b_range)]
        if self.kind == "exp":
            return [math.log(scale)]
        if self.kind == "mono":
            return [math.log(math.expm1(0.25))] * (len(self.knots) - 1)
        return []

    def randomize(self, rng, scale_range) -> list:
        """Draw random starting parameters within ``scale_range`` using ``rng``."""
        import numpy as np

        if self.kind == "loglogistic":
            return [math.log(rng.uniform(*scale_range)), float(rng.normal(0, 1.5))]
        if self.kind == "tail":
            return [math.log(rng.uniform(*scale_range)), float(rng.normal(0, 1.5)), float(rng.normal(-1.0, 1.0))]
        if self.kind == "power":
            return [float(rng.normal(0, 1.5))]
        if self.kind == "exp":
            return [math.log(rng.uniform(*scale_range))]
        if self.kind == "mono":
            return [float(math.log(np.expm1(rng.uniform(0.05, 0.8)))) for _ in range(len(self.knots) - 1)]
        return []

    def log(self, x, raw):
        """Log of the curve at `x` (any shape), 0 at and beyond the reference."""
        if self.kind == "none":
            return torch.zeros_like(x)
        x = x.clamp(max=self.ref) if self.up else x.clamp(min=self.ref)
        x = x.clamp(min=1e-3)
        if self.kind == "loglogistic":
            k = bounded(raw[1], self.k_range)
            sgn = -1.0 if self.up else 1.0
            f = lambda z: _ll(sgn * k * (torch.log(z) - raw[0]))  # noqa: E731
            return f(x) - f(torch.tensor(self.ref, device=x.device))
        if self.kind == "tail":   # f + (1 - f) * loglogistic, relative to its value at the reference (so the curve is 1 there)
            k = bounded(raw[1], self.k_range)
            f = bounded(raw[2], (0.0, TAIL_MAX))
            sgn = -1.0 if self.up else 1.0
            ll = lambda z: torch.exp(_ll(sgn * k * (torch.log(z) - raw[0])))  # noqa: E731
            top = ll(torch.tensor(self.ref, device=x.device))
            return torch.log(f + (1 - f) * ll(x) / top)
        if self.kind == "power":
            b = bounded(raw[0], self.b_range)
            r = torch.log(x / self.ref)
            return b * r if self.up else -b * r
        if self.kind == "exp":
            s = torch.exp(raw[0])
            return (x - self.ref) / s if self.up else -(x - self.ref) / s
        # mono: log values at the knots, linear in log x between them
        inc = Fn.softplus(raw)
        kn = torch.tensor([math.log(k) for k in self.knots], device=x.device, dtype=x.dtype)
        if self.up:   # knots ascending to the reference; value 0 at the reference, falling towards slow
            lv = -torch.flip(torch.cumsum(torch.flip(inc, [0]), 0), [0])
            lv = torch.cat([lv, torch.zeros(1, device=x.device)])
        else:         # knots ascending from the reference; value 0 at the reference, falling towards long
            lv = torch.cat([torch.zeros(1, device=x.device), -torch.cumsum(inc, 0)])
        return _interp(torch.log(x), kn, lv.to(x.dtype))

    def penalty(self, raw):
        """Second-difference penalty of a free-form curve (0 for the parametric ones)."""
        if self.kind != "mono" or len(self.knots) < 3:
            return raw.new_zeros(())
        inc = Fn.softplus(raw)
        kn = [math.log(k) for k in self.knots]
        gap = torch.tensor([kn[i + 1] - kn[i] for i in range(len(kn) - 1)], device=raw.device)
        slope = inc / gap                      # the curve's slope on each knot interval (up to sign)
        return ((slope[1:] - slope[:-1]) ** 2).sum()

    def describe(self, raw) -> dict:
        """The curve's parameters in words (half value / steepness / exponent / scale)."""
        r = raw.detach().cpu()
        if self.kind == "loglogistic":
            return {"x50": float(torch.exp(r[0])), "k": float(bounded(r[1], self.k_range))}
        if self.kind == "tail":
            return {"x50": float(torch.exp(r[0])), "k": float(bounded(r[1], self.k_range)), "floor": float(bounded(r[2], (0.0, TAIL_MAX)))}
        if self.kind == "power":
            return {"b": float(bounded(r[0], self.b_range))}
        if self.kind == "exp":
            return {"scale": float(torch.exp(r[0]))}
        return {}


def _interp(x, xp, fp):
    """Linear interpolation of fp at xp, clamped to the end values (torch, differentiable in fp)."""
    i = torch.searchsorted(xp, x.contiguous()).clamp(1, len(xp) - 1)
    x0, x1, f0, f1 = xp[i - 1], xp[i], fp[i - 1], fp[i]
    t = ((x - x0) / (x1 - x0)).clamp(0.0, 1.0)
    return f0 + t * (f1 - f0)
