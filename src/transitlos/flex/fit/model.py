"""The score model: a spec (the shapes and choices) and the model it builds.

    item     value = M(mode) * H(headway) * S(speed) * W(walking distance)       (curves of `curves.py`)
    cell     A_c   = the cell's items combined: their maximum (`max`), the chance at least one serves (`noisy_or`: 1 - prod(1 - v)) or their sum (`sum`)
    score    s_c   = log(1 + A_c / eps)  (`log1p`), A_c (`linear`) or A_c ** g (`power`)
    unit     s_u   = the population-weighted MEAN of the scores of the cells inside the unit (`mean_score`), or the score of their mean access (`log_mean`)
    link     logit p_u = alpha_g + b_g * s_u + X delta      (group g: level, slope of the score; controls with coefficients delta)
    noise    the counted y_u of n_u people: beta-binomial with mean p_u and a concentration kappa_g

`ModelSpec` says which shapes and options; `ScoreModel(spec, n_group, n_ctrl)` is the torch module. The score of a place for a ranking is
`100 * s / P95(s)` with the shared curves and eps and none of a group's own terms (level, slope, controls).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

import torch
import torch.nn.functional as Fn

from .curves import Family, bounded

MODES = ("bus", "tram", "rail")


@dataclass(frozen=True)
class ModelSpec:
    """The choices of a score model (all of them can be compared by held-out fit: `select.compare_specs`)."""

    headway: str = "loglogistic"        # loglogistic | power | exp | mono
    speed: str = "loglogistic"          # loglogistic | power | mono | none
    walk: str = "loglogistic"           # loglogistic | power | exp | mono
    modes: str = "ordered"              # ordered (rail >= tram >= bus) | free (each factor <= 1) | none (all equal)
    cell_agg: str = "max"               # max | noisy_or | sum
    unit_agg: str = "mean_score"        # mean_score | log_mean
    transform: str = "log1p"            # log1p | linear | power
    kh_max: float = 3.0                 # headway steepness at most (loglogistic): lower = a gentler decline
    kv_max: float = 3.0
    kw_max: float = 4.0
    h_floor: float = 3.0                # headway (min) at and below which the headway curve is 1
    walk_floor_m: float = 114.8         # walking distance (m) at and below which the walk curve is 1 (2 cell diameters: 4 x edge of the cell resolution)
    v_top: float = 100.0                # speed (km/h) at and above which the speed curve is 1
    smooth: float = 0.0                 # weight of the smoothness penalty of free-form (`mono`) curves
    slope_per_group: bool = True        # a slope of the score per group (geometric mean 1): the shared curves then carry the size of the average effect

    def replace(self, **kw) -> "ModelSpec":
        return replace(self, **kw)

    def label(self) -> str:
        base = ModelSpec()
        return ",".join(f"{k}={v}" for k, v in asdict(self).items() if v != getattr(base, k)) or "default"


class ScoreModel(torch.nn.Module):
    """The model of the module docstring for `n_group` groups and `n_ctrl` control columns."""

    def __init__(self, spec: ModelSpec | None = None, n_group: int = 1, n_ctrl: int = 0, no_mode: bool = False):
        super().__init__()
        self.spec = spec or ModelSpec()
        s = self.spec
        self.no_mode = bool(no_mode) or s.modes == "none"
        self.slope_norm = False
        self.H = Family("headway", s.headway, s.h_floor, s.kh_max)
        self.S = Family("speed", s.speed, s.v_top, s.kv_max)
        self.W = Family("walk", s.walk, s.walk_floor_m, s.kw_max)
        P = lambda v: torch.nn.Parameter(torch.tensor(v, dtype=torch.float32))  # noqa: E731
        self.th_h, self.th_v, self.th_w = P(self.H.init(10.0)), P(self.S.init(15.0)), P(self.W.init(500.0))
        self.th_m = P([0.5, 1.0])                 # ordered: bus = tram * sigmoid(th_m[0]), tram = sigmoid(th_m[1]) (rail = 1); free: bus, tram each sigmoid
        self.th_m.requires_grad_(not self.no_mode)
        self.leps, self.xg = P([math.log(0.05)]), P([0.0])
        self.alpha = torch.nn.Parameter(torch.full((n_group,), -2.0, dtype=torch.float64))
        self.lkappa = torch.nn.Parameter(torch.full((n_group,), math.log(5.0), dtype=torch.float64))
        self.lslope = torch.nn.Parameter(torch.zeros(n_group))
        self.lslope.requires_grad_(s.slope_per_group)
        self.delta = torch.nn.Parameter(torch.zeros(n_ctrl, dtype=torch.float64))
        for p in (self.th_h, self.th_v, self.th_w):
            if p.numel() == 0:
                p.requires_grad_(False)

    # ---- curves --------------------------------------------------------------------------------------------------------------------------
    def logH(self, h):
        return self.H.log(h, self.th_h)

    def logS(self, v):
        return self.S.log(v, self.th_v)

    def logW(self, d):
        return self.W.log(d, self.th_w)

    def lm(self):
        z = torch.zeros(1, device=self.th_m.device)
        if self.no_mode:
            return torch.zeros(3, device=self.th_m.device)
        if self.spec.modes == "free":
            return torch.cat([Fn.logsigmoid(self.th_m[:1]), Fn.logsigmoid(self.th_m[1:2]), z])
        tram = Fn.logsigmoid(self.th_m[1:2])
        return torch.cat([tram + Fn.logsigmoid(self.th_m[:1]), tram, z])   # bus = tram * a factor, tram = rail * a factor

    # ---- the score -----------------------------------------------------------------------------------------------------------------------
    def item_logvalue(self, t, ix=None):
        sl = slice(None) if ix is None else ix
        return self.lm()[t.it_mode[sl]] + self.logH(t.it_h[sl]) + self.logS(t.it_v[sl]) + self.logW(t.it_d[sl])

    def cell_access(self, t):
        """A_c per cell: the best item value (max), the chance one serves (noisy_or) or the sum of the values."""
        if t.it_cell.numel() == 0:
            return torch.zeros(t.n_cell, device=t.dev)
        agg = self.spec.cell_agg
        if agg == "max":
            with torch.no_grad():   # the winners without gradients, then only they with
                la = self.item_logvalue(t)
                mx = torch.full((t.n_cell,), -float("inf"), device=t.dev).scatter_reduce(0, t.it_cell, la, reduce="amax", include_self=True)
                hit = la >= mx[t.it_cell]
                ix = torch.arange(la.numel(), device=t.dev)
                win = torch.full((t.n_cell,), -1, dtype=torch.long, device=t.dev).scatter_reduce(0, t.it_cell[hit], ix[hit], reduce="amax", include_self=True)
                ok = torch.nonzero(win >= 0).squeeze(1)
            return torch.zeros(t.n_cell, device=t.dev).scatter(0, ok, torch.exp(self.item_logvalue(t, win[ok])))
        v = torch.exp(self.item_logvalue(t))
        if agg == "sum":
            return torch.zeros(t.n_cell, device=t.dev).index_add(0, t.it_cell, v)
        if agg == "noisy_or":
            lg = torch.log1p(-v.clamp(max=1 - 1e-6))
            return 1.0 - torch.exp(torch.zeros(t.n_cell, device=t.dev).index_add(0, t.it_cell, lg))
        raise ValueError(f"cell_agg must be max, noisy_or or sum, not {agg!r}")

    def _transform(self, A):
        tr = self.spec.transform
        if tr == "log1p":
            return torch.log1p(A / torch.exp(self.leps))
        if tr == "linear":
            return A
        if tr == "power":
            return A.clamp(min=1e-12) ** bounded(self.xg, (0.1, 1.0))
        raise ValueError(f"transform must be log1p, linear or power, not {tr!r}")

    def cell_score(self, t):
        return self._transform(self.cell_access(t))

    def unit_access(self, t):
        """The unit's service term s_u (before its group's slope): the mean of its cells' scores, population-weighted (cells without service score 0)."""
        if self.spec.unit_agg == "log_mean":
            A = torch.zeros(t.n_unit, device=t.dev).index_add(0, t.cell_unit, t.cell_pop * self.cell_access(t)) / t.unit_pop
            return self._transform(A)
        return torch.zeros(t.n_unit, device=t.dev).index_add(0, t.cell_unit, t.cell_pop * self.cell_score(t)) / t.unit_pop

    def log_slopes(self):
        return self.lslope - self.lslope.mean() if self.slope_norm else self.lslope

    def service_term(self, S, group):
        return (torch.exp(self.log_slopes())[group] * S).double()

    def eta(self, t, X=None, S=None):
        S = self.unit_access(t) if S is None else S
        e = self.alpha[t.group] + self.service_term(S, t.group)
        if X is not None and X.shape[1]:
            e = e + X @ self.delta
        return e

    def forward(self, t, X=None):
        """The linear predictor of every unit (what `torch.func.functional_call` evaluates to get derivatives with respect to the parameters)."""
        return self.eta(t, X)

    def penalty(self):
        s = self.spec.smooth
        if s <= 0:
            return torch.zeros((), device=self.th_h.device)
        return s * (self.H.penalty(self.th_h) + self.S.penalty(self.th_v) + self.W.penalty(self.th_w))

    def freeze(self, names):
        for n in names:
            getattr(self, n).requires_grad_(False)

    # ---- reporting -----------------------------------------------------------------------------------------------------------------------
    def tables(self) -> dict:
        """The curves sampled at standard points (for tables, plots and the map's presets)."""
        with torch.no_grad():
            f = lambda fn, xs: {float(x): float(torch.exp(fn(torch.tensor([float(x)])))) for x in xs}  # noqa: E731
            return {"headway": f(self.logH, (3, 5, 8, 10, 15, 20, 30, 45, 60, 120)), "speed": f(self.logS, (5, 8, 10, 15, 20, 30, 40, 50, 80, 100)),
                    "walk": f(self.logW, (self.spec.walk_floor_m, 200, 300, 400, 600, 800, 1000, 1200, 1600, 2000))}

    def params(self) -> dict:
        g = lambda p: p.detach().cpu().double().numpy().round(5).tolist()  # noqa: E731
        return {"spec": asdict(self.spec), "headway": self.H.describe(self.th_h), "speed": self.S.describe(self.th_v), "walk": self.W.describe(self.th_w),
                "mode": dict(zip(MODES, [math.exp(x) for x in g(self.lm())])), "eps": math.exp(self.leps.item()),
                "alpha": g(self.alpha), "kappa": [math.exp(x) for x in g(self.lkappa)], "slope": [math.exp(x) for x in g(self.log_slopes())],
                "delta": g(self.delta), "curves": self.tables()}

    def curve_params(self) -> dict:
        """The tensors that define the curves, mode factors and eps (what a shared fit hands to other groups)."""
        return {n: getattr(self, n).detach().clone() for n in ("th_h", "th_v", "th_w", "th_m", "leps", "xg")}

    def load_curves(self, cp: dict):
        with torch.no_grad():
            for n, v in cp.items():
                getattr(self, n).copy_(v)
        return self
