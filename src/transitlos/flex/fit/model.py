"""The score model: a spec (the shapes and choices) and the model it builds.

    item     value = M(mode) * H(headway) * S(speed) * W(walking distance)       (curves of `curves.py`)
    cell     A_c   = the cell's items combined: their maximum (`max`), the chance at least one serves (`noisy_or`: 1 - prod(1 - v)) or their sum (`sum`)
    score    s_c   = log(1 + A_c / eps)  (`log1p`), A_c (`linear`) or A_c ** g (`power`)
    link     use_c  = ceil_g * (logistic(a0 + b_g * s_c) - logistic(a0)) / (1 - logistic(a0))     the use the service brings: 0 at a score of 0, the ceiling at a perfect one
             captive = 1 + k_g * (1 - u_c)         u_c = s_c over the score of the reference service, at most 1: poor service brings more use than the score predicts, none extra at 1
             p_c    = 1 - (1 - base_g) * (1 - min(use_c * captive, 0.999))       base_g: the transit use that does not depend on the formal service (informal transit
                                                                                such as minibuses and colectivos, trips by car to a far station), fitted from the cells with no or very bad service
             (a0 and the curves are shared; per group: ceil_g, the steepness b_g, the captive-users factor k_g, the base base_g; controls: X delta added to the logit)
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
from typing import Sequence

MODES = ("bus", "tram", "rail")


@dataclass(frozen=True)
class ModelSpec:
    """The choices of a score model (all of them can be compared by held-out fit: `select.compare_specs`)."""

    headway: str = "loglogistic"        # loglogistic | power | exp | mono
    speed: str = "loglogistic"          # loglogistic | power | mono | none
    walk: str = "loglogistic"           # loglogistic | power | exp | mono
    modes: str = "ordered"              # ordered (rail >= tram >= bus) | free (each factor <= 1) | none (all equal)
    cell_agg: str = "max"               # max | noisy_or | sum
    transform: str = "log1p"            # log1p | linear | power
    kh_max: float = 3.0                 # headway steepness at most (loglogistic): lower = a gentler decline
    kv_max: float = 3.0
    kw_max: float = 4.0
    h_floor: float = 2.0                # headway (min) at and below which the headway curve is 1
    walk_floor_m: float = 114.8         # walking distance (m) at and below which the walk curve is 1 (2 cell diameters: 4 x edge of the cell resolution)
    v_top: float = 100.0                # speed (km/h) at and above which the speed curve stops rising
    v_ref: float = 30.0                 # speed (km/h) at which the speed curve is 1 (the only factor above 1: faster services get credit, a subway can still reach a score of 1)
    h_max: float = 4.0                  # largest shape h of the hill response (higher = closer to a step)
    drop_cap: float = 0.0               # weight of the penalty on a headway curve that falls faster than a factor drop_ratio between 8 and 20 min
    drop_ratio: float = 2.0
    tail_pull: float = 0.0              # weight of a soft pull towards zero of the headway curve at 120 min and the walk curve at 2 km (the effect of very poor service should be minimal)
    response: str = "logistic"          # how the use rises with the score: logistic (ceiling, steepness, captive users) | hill (ceiling, half level, one shape shared by all groups)
    captive: str = "none"               # captive users of the hill response: none | level (a share kappa of the people, flat through bad and medium service) | slope (kappa * s^c, c shared)
    base_form: str = "union"            # "cells": the base is the use of the cells with no usable service (a score of 0) and of no other cell; "floor": the base is the use at a score of 0 and the response rises from it to the ceiling, so the use never falls when the service improves; "union": base and response as independent chances
    base_fade: float = 0.0              # >0: the base acts only where service is bad: its weight is 1 at a score of 0 and falls linearly to 0 at this score (0 = the base acts in every cell)
    level_max: float = 0.0              # largest transit share a group may have with no service at all (0 = no limit): no service means almost no transit use
    smooth: float = 0.0                 # weight of the smoothness penalty of free-form (`mono`) curves
    ceiling: str = "free"               # "average": the groups' ceilings are not parameters but the values that make each group's predicted average share equal its observed one (base_form "cells", no captive users)
    base_tau: float = 0.0               # >0: the base's penalty is concave (log(1 + (base/tau)^2), like a horseshoe prior): small bases go to 0, a large one that the data demand is hardly penalised
    base_l1: float = 0.0                # sparsity of the base: a penalty on the groups' mean base share, so the base explains only what the service cannot (the cells with good service carry the use)
    ceiling_ridge: float = 0.01         # pooling of the groups' ceilings (their logits shrink towards the mean of the groups)
    slope_ridge: float = 0.0            # pooling of the groups' slopes (their logs shrink towards the mean of the groups): a place with few units stays close to the others
    level_ridge: float = 0.0            # partial pooling of the group levels: penalty level_ridge * mean((alpha_g - mean alpha)^2); 0 = every group's level free, large = one level
    bad_focus: float = 0.0              # extra weight (1 + bad_focus) of the units whose service term is below the weighted median of the units with service: precision where service is bad
    density_scale: bool = False         # the curves see the density of the place: headway, speed and walking distance are rescaled by exp(a * z), z = standardised log density (3 shared a's)
    slope_per_group: bool = True        # a slope of the score per group (geometric mean 1): the shared curves then carry the size of the average effect

    def replace(self, **kw) -> "ModelSpec":
        """A copy of the spec with some fields changed."""
        return replace(self, **kw)

    def label(self) -> str:
        """Short label listing the fields that differ from the default."""
        base = ModelSpec()
        return ",".join(f"{k}={v}" for k, v in asdict(self).items() if v != getattr(base, k)) or "default"


class ScoreModel(torch.nn.Module):
    """The model of the module docstring for `n_group` groups and `n_ctrl` control columns."""

    def __init__(self, spec: ModelSpec | None = None, n_group: int = 1, n_ctrl: int = 0, no_mode: bool = False) -> None:
        """Create the score model: curves, group intercepts (``n_group``), controls (``n_ctrl``), optional mode factors."""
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
        self.a0 = P([-2.0])                       # shared: the logit that sets how the use rises with the score (the group's steepness scales the score)
        self.ads = P([0.0, 0.0, 0.0])             # density scaling of headway, speed, walking distance (spec.density_scale)
        self.ads.requires_grad_(s.density_scale)
        self.alpha = torch.nn.Parameter(torch.full((n_group,), -3.0, dtype=torch.float64))   # logit of the group's base share: the transit use that does not depend on the formal service
        self.lcaptive = torch.nn.Parameter(torch.full((n_group,), math.log(0.3), dtype=torch.float64))   # log of the captive-users factor k_g: the extra use in cells with poor service (people who depend on transit and use it even when the service is poor)
        self.lceil = torch.nn.Parameter(torch.full((n_group,), math.log(4.0), dtype=torch.float64))   # logit of the group's ceiling: the largest transit share maximum service gives (init 80 %)
        self.lkappa = torch.nn.Parameter(torch.full((n_group,), math.log(5.0), dtype=torch.float64))
        self.lslope = torch.nn.Parameter(torch.zeros(n_group))
        self.lslope.requires_grad_(s.slope_per_group and s.response == "logistic")
        self.lhalf = torch.nn.Parameter(torch.full((n_group,), math.log(0.5), dtype=torch.float64))   # log of the group's half level L50: the level of service at which the use is half the ceiling (high = people need much service: resistant)
        self.lh = P([0.0])                        # log of the shape h of the response, shared: below 1 the use rises fast at poor service and slowly at good service
        self.lhalf.requires_grad_(s.response == "hill")
        self.lcap = torch.nn.Parameter(torch.full((n_group,), -2.0, dtype=torch.float64))   # logit of the group's captive share kappa: people who depend on transit and use it with bad or medium service
        self.lhc = P([math.log(0.3)])             # log of the exponent c of the captive use (captive = slope), shared
        self.lcap.requires_grad_(s.response == "hill" and s.captive != "none")
        self.lhc.requires_grad_(s.response == "hill" and s.captive == "slope")
        self.lh.requires_grad_(s.response == "hill")
        if s.response == "hill":
            self.a0.requires_grad_(False)
            self.lcaptive.requires_grad_(False)
        self.delta = torch.nn.Parameter(torch.zeros(n_ctrl, dtype=torch.float64))
        for p in (self.th_h, self.th_v, self.th_w):
            if p.numel() == 0:
                p.requires_grad_(False)

    # ---- curves --------------------------------------------------------------------------------------------------------------------------
    def logH(self, h):
        """Log of the headway curve at headway ``h``."""
        return self.H.log(h, self.th_h)

    def logS(self, v):
        """Log of the speed curve at speed ``v``: 0 at ``spec.v_ref``, positive above it (the curve of the family, rescaled to be 1 at the reference speed)."""
        return self.S.log(v, self.th_v) - self.S.log(torch.full_like(v[:1], self.spec.v_ref), self.th_v)

    def logW(self, d):
        """Log of the walking curve at distance ``d``."""
        return self.W.log(d, self.th_w)

    def lm(self):
        """Log mode factors (zero when the model has no mode factor)."""
        z = torch.zeros(1, device=self.th_m.device)
        if self.no_mode:
            return torch.zeros(3, device=self.th_m.device)
        if self.spec.modes == "free":
            return torch.cat([Fn.logsigmoid(self.th_m[:1]), Fn.logsigmoid(self.th_m[1:2]), z])
        tram = Fn.logsigmoid(self.th_m[1:2])
        return torch.cat([tram + Fn.logsigmoid(self.th_m[:1]), tram, z])   # bus = tram * a factor, tram = rail * a factor

    # ---- the score -----------------------------------------------------------------------------------------------------------------------
    def item_logvalue(self, t, ix=None):
        """Log value of the items ``ix`` of the tensors ``t``: mode, headway, speed and walk terms."""
        sl = slice(None) if ix is None else ix
        h, v, d = t.it_h[sl], t.it_v[sl], t.it_d[sl]
        if self.spec.density_scale and t.cell_z is not None:   # denser places: the same service counts as better (a > 0 = headways and walks judged shorter)
            z = t.cell_z[t.it_cell[sl]]
            h, v, d = h * torch.exp(-self.ads[0] * z), v * torch.exp(self.ads[1] * z), d * torch.exp(-self.ads[2] * z)
        return self.lm()[t.it_mode[sl]] + self.logH(h) + self.logS(v) + self.logW(d)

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

    def score_ref(self):
        """The transformed score of the reference service (access 1: rail, the shortest headway and walk, the reference speed)."""
        return self._transform(torch.ones(1, device=self.th_h.device))

    def cell_score(self, t):
        """Score of every cell, scaled so that the reference service scores exactly 1 whatever the transform (only a faster service scores above 1)."""
        return self._transform(self.cell_access(t)) / self.score_ref()

    def unit_access(self, t):
        """The service term of every cell (before its group's slope; cells without service score 0); `eta` turns it into the cells' shares and averages them over the unit."""
        return self.cell_score(t)

    def log_slopes(self):
        """Log slopes of the service term, normalised over groups when ``slope_norm`` is set."""
        return self.lslope - self.lslope.mean() if self.slope_norm else self.lslope

    def service_term(self, S, group):
        """Service term of the linear predictor for the groups."""
        return (torch.exp(self.log_slopes())[group] * S).double()

    def unit_service(self, t, S):
        """The mean of the cells' scores of every unit, population-weighted (a summary of the service of the unit, not what the fit predicts from)."""
        return torch.zeros(t.n_unit, device=t.dev).index_add(0, t.cell_unit, t.cell_pop * S) / t.unit_pop

    def share_of_score(self, S, group, off=0.0, shift=0.0, lceil=None):
        """The transit share of cells with score ``S`` (the reference service is 1) in the groups ``group`` (one index per cell), at the controls' term ``off`` of their unit:
        the group's base (informal transit, car to a far station; ``shift`` is added to its logit) combined with the use the service brings (ceiling, steepness and the
        captive-users factor). This is the one definition of the link: the fit, the held-out tests and the map's share goal use it."""
        S = S.double()
        off = torch.as_tensor(off, dtype=torch.float64, device=S.device)
        if self.spec.response == "hill":   # use = ceiling * s^h / (s^h + L50^h): 0 at a score of 0, the ceiling at a very high one; the controls shift the ceiling's logit
            h = torch.exp(self.lh).clamp(0.2, self.spec.h_max).double()
            sh = (S.clamp(min=0.0) + 1e-9) ** h
            ceil = torch.sigmoid((self.lceil if lceil is None else lceil)[group] + off)
            frac = sh / (sh + torch.exp(self.lhalf)[group].double() ** h)
            base = torch.sigmoid(self.alpha[group] + shift + off)
            if self.spec.base_form == "cells":   # the base is the use of the cells with no usable service (a score of 0) and of no other cell
                served = torch.where(S > 0, (ceil * frac).clamp(0.0, 0.999), base)
                base = torch.zeros_like(base)
            elif self.spec.base_form == "floor":
                served, base = (base + (ceil - base).clamp(min=0.0) * frac).clamp(0.0, 0.999), torch.zeros_like(base)
            else:
                served = (ceil * frac).clamp(0.0, 0.999)
            if self.spec.base_fade > 0:
                base = base * (1.0 - S / self.spec.base_fade).clamp(0.0, 1.0)
            cap = torch.zeros_like(S)
            if self.spec.captive != "none":   # people who depend on transit: from very bad service (0 with none: nothing to use) through medium, fading out where the normal response takes over (0.5 -> 0.8)
                fade = ((0.8 - S) / 0.3).clamp(0.0, 1.0)
                lvl = (S / 0.1).clamp(0.0, 1.0) if self.spec.captive == "level" else ((S.clamp(min=0.0) + 1e-9) ** torch.exp(self.lhc).clamp(0.02, 2.0).double()).clamp(max=1.0)
                cap = torch.sigmoid(self.lcap[group] + off) * lvl * fade
            return 1.0 - (1.0 - base) * (1.0 - cap) * (1.0 - served)
        a0 = self.a0.double()
        z = a0 + off + torch.exp(self.log_slopes())[group].double() * S
        grow = (torch.sigmoid(z) - torch.sigmoid(a0 + off)) / (1.0 - torch.sigmoid(a0 + off))   # 0 at a score of 0
        captive = 1.0 + torch.exp(self.lcaptive)[group] * (1.0 - S.clamp(0.0, 1.0))
        served = (torch.sigmoid(self.lceil)[group] * grow * captive).clamp(0.0, 0.999)   # a score of 1 is the maximum potential: even then part of the people never use transit
        base = torch.sigmoid(self.alpha[group] + shift + off)   # the controls shift the base too: with the service switched off they still act
        if self.spec.base_fade > 0:   # the base is found in the cells with no or bad service and cannot make up for the use of the well served ones
            base = base * (1.0 - S / self.spec.base_fade).clamp(0.0, 1.0)
        return 1.0 - (1.0 - base) * (1.0 - served)

    def cell_share(self, t, X=None, S=None, shift=0.0):
        """The transit share of every cell of ``t`` (`share_of_score` at its score, group and unit's controls); ``shift``: a scalar or one value per unit."""
        S = self.unit_access(t) if S is None else S
        off = torch.zeros(t.n_unit, dtype=torch.float64, device=t.dev) if X is None or not X.shape[1] else X @ self.delta
        shift = torch.as_tensor(shift, dtype=torch.float64, device=t.dev)
        sh = shift[t.cell_unit] if shift.dim() else shift
        lc = self.average_ceiling(t, S) if self.spec.ceiling == "average" else None
        return self.share_of_score(S, t.group[t.cell_unit], off[t.cell_unit], sh, lc)

    def average_ceiling(self, t, S):
        """The logit of every group's ceiling that makes its predicted average share (people-weighted over its cells, controls aside) equal the observed one: the base cells
        bring ``base`` each, the other cells ``ceiling * h(s)``, so the ceiling follows in closed form from the base, L50 and shape."""
        g, S = t.group[t.cell_unit], S.double()
        h = torch.exp(self.lh).clamp(0.2, self.spec.h_max).double()
        sh = (S.clamp(min=0.0) + 1e-9) ** h
        frac = torch.where(S > 0, sh / (sh + torch.exp(self.lhalf)[g].double() ** h), torch.zeros_like(S))
        z = lambda v: torch.zeros(t.n_group, dtype=torch.float64, device=t.dev).index_add(0, g, v.double())   # noqa: E731
        pop, f = t.cell_pop.double(), z(t.cell_pop.double() * frac)
        base_pop = z(pop * (S <= 0))
        zg = lambda v: torch.zeros(t.n_group, dtype=torch.float64, device=t.dev).index_add(0, t.group, v)   # noqa: E731
        obs = zg(t.y) / zg(t.n).clamp(min=1e-9)
        b = torch.sigmoid(self.alpha)
        if self.spec.base_form == "floor":   # use = base + (ceiling - base) * h(s) in every cell
            ceil = b + (obs - b) * z(pop) / f.clamp(min=1e-9)
        else:
            ceil = (obs * z(pop) - b * base_pop) / f.clamp(min=1e-9)
        ceil = ceil.clamp(1e-3, 0.999)
        lc = torch.log(ceil / (1.0 - ceil))
        self.solved_lceil = lc   # the penalty pulls the solved ceilings towards each other
        return lc

    def eta(self, t, X=None, S=None, shift=0.0):
        """Logit of the mean share of every unit: the people-weighted mean of the shares of its cells (`cell_share`)."""
        pc = self.cell_share(t, X, S, shift)
        share = torch.zeros(t.n_unit, dtype=torch.float64, device=t.dev).index_add(0, t.cell_unit, t.cell_pop.double() * pc) / t.unit_pop.double()
        share = share.clamp(1e-9, 1 - 1e-9)
        return torch.log(share) - torch.log1p(-share)

    def forward(self, t, X=None):
        """The linear predictor of every unit (what `torch.func.functional_call` evaluates to get derivatives with respect to the parameters)."""
        return self.eta(t, X)

    def penalty(self):
        """Smoothness penalty of the curves and the pull of the tails (the effect of very poor service) towards zero."""
        s, tp = self.spec.smooth, self.spec.tail_pull
        out = torch.zeros((), device=self.th_h.device)
        if s > 0:
            out = out + s * (self.H.penalty(self.th_h) + self.S.penalty(self.th_v) + self.W.penalty(self.th_w))
        if tp > 0:
            out = out + tp * (torch.exp(self.logH(torch.tensor([120.0], device=out.device))) ** 2 + torch.exp(self.logW(torch.tensor([2000.0], device=out.device))) ** 2).sum()
        if self.spec.drop_cap > 0:
            hh = torch.tensor([8.0, 20.0], device=out.device)
            lg = self.logH(hh)
            out = out + self.spec.drop_cap * torch.relu(lg[0] - lg[1] - math.log(self.spec.drop_ratio)) ** 2
        return out

    def level_penalty(self):
        """Penalty of the group levels: partial pooling (``spec.level_ridge``, shrinks them towards the mean of the groups) and the limit ``spec.level_max`` of the share without service."""
        r, top = self.spec.level_ridge, self.spec.level_max
        out = torch.zeros((), device=self.th_h.device)
        if r > 0 and self.alpha.numel() > 1:
            out = out + r * ((self.alpha - self.alpha.mean()) ** 2).mean().to(self.th_h.dtype)
        if self.spec.base_l1 > 0:
            b = torch.sigmoid(self.alpha)
            pen = torch.log1p((b / self.spec.base_tau) ** 2) if self.spec.base_tau > 0 else b
            out = out + self.spec.base_l1 * pen.mean().to(self.th_h.dtype)
        sl = self.lhalf if self.spec.response == "hill" else self.lslope   # the group's resistance: steepness (logistic) or half level (hill)
        if self.spec.slope_ridge > 0 and sl.numel() > 1 and sl.requires_grad:
            out = out + self.spec.slope_ridge * ((sl - sl.mean()) ** 2).mean().to(self.th_h.dtype)
        if self.spec.ceiling == "average" and self.spec.ceiling_ridge > 0 and getattr(self, "solved_lceil", None) is not None and self.solved_lceil.numel() > 1:
            out = out + self.spec.ceiling_ridge * ((self.solved_lceil - self.solved_lceil.mean()) ** 2).mean().to(self.th_h.dtype)
        elif self.spec.ceiling_ridge > 0 and self.lceil.numel() > 1:
            out = out + self.spec.ceiling_ridge * (((self.lceil - self.lceil.mean()) ** 2).mean() + ((self.lcaptive - self.lcaptive.mean()) ** 2).mean() + ((self.lcap - self.lcap.mean()) ** 2).mean()).to(self.th_h.dtype)
        if top > 0:   # a hinge: a level above the share allowed without service is punished hard
            out = out + 1e3 * (torch.relu(self.alpha - math.log(top / (1 - top))) ** 2).mean().to(self.th_h.dtype)
        return out

    def new_group_level(self) -> float:
        """Level (logit of the transit share at zero service) given to a group that has no data of its own: the mean level of the fitted groups."""
        return float(self.alpha.detach().mean())

    def freeze(self, names: Sequence[str]) -> None:
        """Stop training the parameters called ``names``."""
        for n in names:
            getattr(self, n).requires_grad_(False)

    # ---- reporting -----------------------------------------------------------------------------------------------------------------------
    def tables(self) -> dict:
        """The curves sampled at standard points (for tables, plots and the map's presets)."""
        with torch.no_grad():
            f = lambda fn, xs: {float(x): float(torch.exp(fn(torch.tensor([float(x)])))) for x in xs}  # noqa: E731
            return {"headway": f(self.logH, (2, 3, 5, 8, 10, 15, 20, 30, 45, 60, 120)), "speed": f(self.logS, (5, 8, 10, 15, 20, 30, 40, 50, 80, 100)),
                    "walk": f(self.logW, (self.spec.walk_floor_m, 200, 300, 400, 600, 800, 1000, 1200, 1600, 2000))}

    def params(self) -> dict:
        """The fitted parameters and curves as a plain dict."""
        g = lambda p: p.detach().cpu().double().numpy().round(5).tolist()  # noqa: E731
        return {"spec": asdict(self.spec), "headway": self.H.describe(self.th_h), "speed": self.S.describe(self.th_v), "walk": self.W.describe(self.th_w),
                "mode": dict(zip(MODES, [math.exp(x) for x in g(self.lm())])), "eps": math.exp(self.leps.item()),
                "alpha": g(self.alpha), "base_share": [round(float(x), 4) for x in torch.sigmoid(self.alpha).detach()], "a0": g(self.a0), "half": [round(float(x), 4) for x in torch.exp(self.lhalf).detach()], "shape": round(float(torch.exp(self.lh).clamp(0.2, self.spec.h_max).detach()), 4), "captive_share": [round(float(x), 4) for x in torch.sigmoid(self.lcap).detach()], "captive_exponent": round(float(torch.exp(self.lhc).clamp(0.02, 2.0).detach()), 4), "captive": [round(float(x), 4) for x in torch.exp(self.lcaptive).detach()], "ceiling": [round(float(x), 4) for x in torch.sigmoid(self.lceil).detach()], "kappa": [math.exp(x) for x in g(self.lkappa)], "slope": [math.exp(x) for x in g(self.log_slopes())],
                "delta": g(self.delta), "density_scale": [round(float(x), 5) for x in self.ads.detach()], "curves": self.tables()}

    def curve_params(self) -> dict:
        """The tensors that define the curves, mode factors and eps (what a shared fit hands to other groups)."""
        return {n: getattr(self, n).detach().clone() for n in ("th_h", "th_v", "th_w", "th_m", "leps", "xg", "ads", "a0", "lh", "lhc")}

    def load_curves(self, cp: dict):
        """Load fitted curve parameters ``cp`` into the model."""
        with torch.no_grad():
            for n, v in cp.items():
                getattr(self, n).copy_(v)
        return self
