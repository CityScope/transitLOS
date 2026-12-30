"""The curves of the score, read from the shares themselves: every candidate curve counts as much as the data support it.

    grid = Grid(options, cells, reduce)                      # the services of every cell, and how cells become areas
    found = estimate(grid, {name: (group, areas), ...})      # -> {"curves": {...}, "band": {...}, "tests": {...}, ...}

The order: the speed first, with all modes equal, so that it takes everything it can; then, with the speed as it is, the mode factor together with waiting and walk. (Density and census come last, on what the
finished level of service leaves: :mod:`.relation`.) Waiting and walk are families with one free number each, the wait or the distance at which half the score is left; all pairs of them, all mode factors and all
weights of the service around, within several distances, are compared by the likelihood of the shares with neighbours that miss the line together (:mod:`.spatial`). The result is the average curve, each candidate
weighted by its evidence; nothing about its form is asked for. Several places (cities) have waiting, walk and mode of their own around the common ones (:func:`common`), so no place has to agree with the
others exactly; the common ones are the result, except the mode factor, which is the one that serves all places best (:func:`shared`).

Two questions are settled by the data in every fit: the distance within which the service around counts, and whether it counts at all (``tests.surroundings``), and which places have a share that no service
explains (``tests.base``, :func:`base_test`).

``curves``: ``headway`` and ``walk`` as specs of :mod:`transitlos.scoring.curve_specs`, ``speed`` (the exponent), ``bus`` (rail is 1, tram half-way), ``surroundings`` (what the people's mean service around counts
next to a place's own) and ``part`` (which of the distances). ``band``: the range that holds 90 % of the evidence, for the maps.
"""
from __future__ import annotations

import copy
from typing import Callable, Sequence

import numpy as np
import torch
from scipy.optimize import least_squares

from ..scoring import curve_specs
from .spatial import DEV, Group, T

H_MIN, FLAT, FLATTER = 3.0, 114.8, 300.0            # minutes; metres: the walk curves start to fall at the one or the other
V_LOW, V_UNIT, V_TOP = 5.0, 30.0, 150.0                         # km/h: the slowest that counts, a speed score of 1, the fastest
HALF_H, HALF_W = np.geomspace(1.5, 120, 10), np.geomspace(60, 5000, 12)       # minutes and metres beyond the start at which half is left
SPEEDS = (0.0, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0, 1.4)
BUSES = (0.1, 0.2, 0.3, 0.45, 0.6, 0.75, 0.9)
BUS_FINE = np.round(np.arange(0.1, 1.001, 0.02), 2)
AROUND = (0.0, 0.3, 0.6, 1.0, 1.5, 2.5)             # weights of the service around
BAND = (0.05, 0.95)
BASES = 0.9                                         # the largest part of the mean share a base may be
WITHIN = np.linspace(-0.5, 0.5, 9)
FRACTIONS = np.linspace(0, BASES, 19)
SPREADS = np.array([0.1, 0.2, 0.35, 0.6, 1.0])      # of the places around the common curve (logarithm of the half value), and how likely each is before the data
MINUTES, METRES = np.geomspace(1, 960, 2000), np.arange(0.0, 3001.0)        # the curves are read from tables
SHOWN = {"headway": (5, 10, 15, 30, 60), "walk": (300, 500, 1000, 2000)}


def _fall(kind: str, x: np.ndarray, start: float, half: float) -> np.ndarray:
    x = np.maximum(x, start)
    if kind == "power":
        return (x / start) ** (-np.log(2) / np.log1p(half / start))
    return 0.5 ** ((x - start) / half) if kind == "exponential" else 1 / (1 + ((x - start) / half) ** 2)


HEADWAYS = {k: (k, H_MIN) for k in ("power", "exponential", "logistic")}
WALKS = {f"{k} from {s:.0f} m": (k, s) for k in ("power", "exponential") for s in (FLAT, FLATTER)}


def _family(families: dict, halves: Sequence[float], x: np.ndarray) -> np.ndarray:
    """Families x half values x ``x``."""
    return np.array([[_fall(k, x, s, h) for h in halves] for k, s in families.values()])


def modes(bus: float) -> tuple:
    """Mode factors of bus, tram and rail for a bus factor."""
    return bus, (1 + bus) / 2, 1.0          # too few trams in the surveys to fit theirs


STOP_TOP = 1.0          # the most a stop is worth in the fits: a train at V_UNIT without waiting


class Options:
    """The services of the cells: headway (min), speed (km/h), walk (m), mode (0 bus, 1 tram, 2 rail) and cell of every one. ``cap``: the most a stop is worth, headway x speed x mode, where a train at
    :data:`V_UNIT` without waiting is worth 1; none by default."""

    def __init__(self, h: torch.Tensor, v: torch.Tensor, d: torch.Tensor, m: torch.Tensor, cell: torch.Tensor, cells: int, cap: float = float("inf")) -> None:
        self.h, self.v, self.d, self.m, self.cell, self.cells, self.cap = h, v, d, m, cell, cells, cap
        self.ih = torch.searchsorted(torch.as_tensor(MINUTES, dtype=torch.float32, device=DEV), h.contiguous()).clamp(max=len(MINUTES) - 1)
        self.id = d.round().long().clamp(0, len(METRES) - 1)

    def best(self, value: torch.Tensor) -> torch.Tensor:
        """The best service of every cell."""
        return torch.zeros(self.cells, device=DEV).scatter_reduce(0, self.cell, value.float(), "amax", include_self=True)

    def rest(self, speed: float, bus: float) -> torch.Tensor:
        """Speed x mode."""
        return ((self.v.clamp(V_LOW, V_TOP) / V_UNIT) ** speed * torch.tensor(modes(bus), device=DEV)[self.m]).float()

    def score(self, curves: dict) -> torch.Tensor:
        """The level of service of every cell under ``curves``."""
        table = lambda name, x, i: torch.as_tensor(curve_specs.values(name, curves[name], x), dtype=torch.float32, device=DEV)[i]   # noqa: E731
        return self.best((table("headway", MINUTES, self.ih) * self.rest(curves["speed"], curves["bus"])).clamp(max=self.cap) * table("walk", METRES, self.id))


class Grid:
    """The level of service of every area under all candidate curves.

    Args:
        options: The services.
        reduce: Cells' score -> what the areas have of it, ``(parts, areas)``: their own level of service and, as a second part, that of the surroundings.
    """

    def __init__(self, options: Options, reduce: Callable) -> None:
        self.options, self.reduce, self.kept = options, reduce, {}

    def table(self, speed: float, buses: Sequence[float]) -> torch.Tensor:
        """(headway family, half value, walk family, half value, mode factor, part, area)"""
        key = (round(float(speed), 6), tuple(buses))
        if key not in self.kept:
            o = self.options
            H, W = (torch.as_tensor(_family(*x), dtype=torch.float32, device=DEV) for x in ((HEADWAYS, HALF_H, MINUTES), (WALKS, HALF_W, METRES)))
            rest = [o.rest(speed, b) for b in buses]
            out = []
            for f in H.flatten(0, 1):
                fh = f[o.ih]
                stops = [(fh * r).clamp(max=o.cap) for r in rest]
                for w in W.flatten(0, 1):
                    fw = w[o.id]
                    out += [self.reduce(o.best(fw * s)).float() for s in stops]
            t = torch.stack(out).reshape(*H.shape[:2], *W.shape[:2], len(buses), *out[0].shape)
            if tuple(buses) != (1.0,):
                return t
            self.kept[key] = t
        return self.kept[key]


def choices(parts: int) -> list:
    """The surroundings to try: ``(part, weight)``; part 0 is a place's own service (nothing around counts)."""
    return [(0, 0.0)] + [(p, a) for p in range(1, parts) for a in AROUND[1:]]


def with_two(t: torch.Tensor, pair: tuple, areas: object) -> torch.Tensor:
    """The service of the areas with that around within two distances, ``((part, weight), (part, weight))``."""
    (p, a), (q, b) = pair
    return t[..., 0, areas] + a * t[..., p, areas] + b * t[..., q, areas]


def with_around(t: torch.Tensor, choice: tuple, areas: object) -> torch.Tensor:
    """The service of the areas with that around, from ``(..., part, area)``."""
    p, a = choice
    return t[..., 0, areas] + a * t[..., p, areas] if a else t[..., 0, areas]


def likelihoods(t: torch.Tensor, group: Group, areas: object, around: list) -> torch.Tensor:
    """Of every candidate of a table: (headway family, walk family, surroundings, mode factor, headway half, walk half)."""
    out = []
    for c in around:
        x = with_around(t, c, areas)
        out.append(group.log_likelihood(x.reshape(-1, len(areas))).reshape(x.shape[:-1]))
    return torch.stack(out).permute(1, 3, 0, 5, 2, 4)


def best_of(t: torch.Tensor, group: Group, areas: object, around: list) -> torch.Tensor:
    """The service of the areas under the likeliest candidate."""
    L = likelihoods(t, group, areas, around)
    fh, fw, c, kb, hh, hw = np.unravel_index(int(L.argmax()), tuple(L.shape))
    return with_around(t[fh, hh, fw, hw, kb], around[c], areas)


def errors(t: torch.Tensor, groups: list, around: list) -> None:
    """Estimates the errors of every group with a middle candidate and again with the best one."""
    middle = (0, len(HALF_H) // 2, 0, len(HALF_W) // 2, t.shape[4] // 2)
    for g, i in groups:
        g.fit(with_around(t[middle], around[len(around) // 2], i))
        g.fit(best_of(t, g, i, around))


def common(L: Sequence, halves: Sequence) -> tuple:
    """The common mode factor and half values of several places, each with its own around them.

    Args:
        L: Likelihood of every place (candidates x mode factor x headway half x walk half).
        halves: The values of the three.

    Returns:
        Of every candidate the weights of the common ones, those expected in one more place, and the evidence.
    """
    p = np.exp(-(SPREADS / 0.5) ** 2 / 2)
    p = T(p / p.sum())

    def kernels(v: np.ndarray) -> torch.Tensor:
        x = np.log(v)
        k = np.exp(-((x[:, None] - x) / SPREADS[:, None, None]) ** 2 / 2)
        return T(k / k.sum(2, keepdims=True))

    B, H, W = (kernels(np.asarray(v, float)) for v in halves)
    if len(halves[0]) == 1:
        B, pb = B[:1], p[:1] / p[0]
    else:
        pb = p
    m = torch.einsum("a,b,c->abc", pb, p, p)[..., None, None, None, None]
    for x in L:
        m = m * torch.einsum("aij,bkl,cmn,xjln->abcxikm", B, H, W, x)
    total, another = m.sum((0, 1, 2)), torch.einsum("aij,bkl,cmn,abcxikm->xjln", B, H, W, m)
    return total, another, total.sum((1, 2, 3))


def weights(places: Sequence, buses: Sequence[float], top: Sequence[float] | None = None, another: bool = False) -> tuple:
    """The weight of every candidate (as :func:`likelihoods`, sums to 1) and the logarithm of the evidence of all.

    Args:
        places: The log-likelihoods of every place.
        buses: The mode factors in them.
        top: What they are measured from, to compare several calls.
        another: The weights to expect in one more place instead of the common ones.
    """
    top, shape = [float(L.max()) for L in places] if top is None else top, places[0].shape
    L = [torch.exp((x - m).clamp(min=-700)).reshape(-1, *shape[3:]) for x, m in zip(places, top)]
    if len(L) == 1 and not another:
        w, total = L[0], L[0].sum()
    else:
        one, more, total = common(L, (buses, HALF_H, HALF_W))
        w, total = (more if another else one), total.sum()
    e = float(torch.log(total.clamp(min=1e-300))) - np.log(np.prod(shape))
    return (w / w.sum().clamp(min=1e-300)).reshape(shape).cpu().numpy(), e


def elsewhere(places: Sequence, around: list, buses: Sequence[float]) -> np.ndarray:
    """The weights of all candidates to expect in a place from the log-likelihoods of the others: its curves and mode factor may differ from theirs, and the surroundings may count differently too."""
    w, part = weights(places, buses, another=True)[0], np.array([c[0] for c in around])
    any_ = (1 / np.bincount(part)[part]) / len(np.unique(part))          # every distance and none the same
    return w / 2 + w.sum(2, keepdims=True) * any_[None, None, :, None, None, None] / 2


def as_spec(name: str, x: np.ndarray, y: np.ndarray) -> dict:
    """The simplest curve of :mod:`transitlos.scoring.curve_specs` that stays within 0.02 of the average one (``y`` at ``x``), else the closest."""
    if name == "headway":
        forms = [(lambda p: {"kind": "pieces", "ref": H_MIN, "edges": [], "e": [p[0]]}, [0.6]), (lambda p: {"kind": "hill", "ref": H_MIN, "h0": p[0], "b": p[1]}, [8.0, 1.0])]
    else:
        forms = [(lambda p, r=r: {"kind": "exp", "ref": r, "scale": p[0]}, [600.0]) for r in (FLAT, FLATTER)]
        forms += [(lambda p, r=r: {"kind": "lomax", "ref": r, "scale": p[0], "b": p[1]}, [400.0, 2.0]) for r in (FLAT, FLATTER)]
    found = []
    for make, start in forms:
        r = least_squares(lambda q: curve_specs.values(name, make(np.exp(q)), x) - y, np.log(start), bounds=(np.log(1e-2), np.log(2e4)))      # noqa: B023
        found.append((abs(r.fun).max(), make([round(float(v), 4) for v in np.exp(r.x)])))
        if found[-1][0] <= 0.02:
            return found[-1][1]
    return min(found, key=lambda f: f[0])[1]


def _quantiles(p: np.ndarray, values: np.ndarray) -> np.ndarray:
    """The ends of :data:`BAND` of ``values`` (candidates x points) with the weights ``p``."""
    o = np.argsort(values, axis=0)
    c = np.cumsum(p[o], 0)
    k = np.array([np.minimum((c < q).sum(0), len(p) - 1) for q in BAND])
    return np.take_along_axis(np.take_along_axis(values, o, 0), k, 0)


def _summary(w: np.ndarray, around: list, buses: Sequence[float]) -> dict:
    """The average curves of the weights ``w``, their bands and what the surroundings say."""
    pa = w.sum((0, 1, 3, 4, 5))
    part = np.array([c[0] for c in around])
    by_part = np.bincount(part, pa)
    use = int(by_part[1:].argmax()) + 1 if len(by_part) > 1 and by_part[0] < 0.5 else 0
    k = (part == use) | (part == 0) if use else part == 0
    a = float(pa[k] @ np.array([c[1] for c in around])[k] / pa[k].sum())
    w = w[:, :, k] / pa[k].sum()        # one distance for the whole place: the likeliest

    curves, band, points, shapes = {}, {}, {}, {}
    for name, families, half, x, end, p in (("headway", HEADWAYS, HALF_H, MINUTES, 240, w.sum((1, 2, 3, 5))), ("walk", WALKS, HALF_W, METRES, 2500, w.sum((0, 2, 3, 4)))):
        fine = (half[:, None] * (half[1] / half[0]) ** WITHIN).ravel()          # a candidate stands for all values up to half-way to the next
        C, q = _family(families, fine, x).reshape(-1, len(x)), np.repeat(p.ravel() / len(WITHIN), len(WITHIN))
        mean, ends = q @ C, _quantiles(q, C)
        curves[name] = as_spec(name, x[x <= end], mean[x <= end])
        i = np.searchsorted(x, SHOWN[name])
        points[name] = {str(s): [round(float(v), 3) for v in (mean[j], ends[0][j], ends[1][j])] for s, j in zip(SHOWN[name], i)}
        i = np.searchsorted(x, np.geomspace(3, 120, 40) if name == "headway" else np.linspace(0, 2000, 41))
        band[name] = [x[i].round(2).tolist(), ends[0][i].round(3).tolist(), ends[1][i].round(3).tolist()]
        shapes[name] = dict(zip(families, p.sum(1).round(3).tolist()))
    pb = w.sum((0, 1, 2, 4, 5))
    b = float(pb @ buses)
    ends = _quantiles(np.repeat(pb / len(WITHIN), len(WITHIN)), (np.array(buses)[:, None] + WITHIN * (buses[-1] - buses[-2])).clip(max=1).reshape(-1, 1))[:, 0].round(3)
    points.update(bus=[round(b, 3), *ends.tolist()], surroundings=round(a, 3))
    band["bus"] = [round(b, 3), *ends.tolist()]
    fh, fw, c, m, hh, hw = np.unravel_index(w.argmax(), w.shape)
    one = {name: dict(zip(map(str, SHOWN[name]), _fall(kind, np.array(SHOWN[name], float), start, half).round(3).tolist()))
           for name, (kind, start), half in (("headway", list(HEADWAYS.values())[fh], HALF_H[hh]), ("walk", list(WALKS.values())[fw], HALF_W[hw]))}
    one.update(bus=buses[m], surroundings=float(np.array([x[1] for x in around])[k][c]))
    return {"curves": {**curves, "bus": round(b, 4), "surroundings": round(a, 4), "part": use}, "band": band, "points": points, "likeliest": one, "shapes": shapes,
            "tests": {"surroundings": by_part.round(4).tolist()}}


def speed_first(grid: Grid, groups: list, around: list) -> tuple:
    """The exponent of the speed with all modes equal, and the ends of its band."""
    first = [grid.table(s, (1.0,)) for s in SPEEDS]
    errors(first[2], groups, around)
    L = [[likelihoods(t, g, i, around) for g, i in groups] for t in first]
    top = [max(float(x[k].max()) for x in L) for k in range(len(groups))]
    e = np.array([weights(x, (1.0,), top)[1] for x in L])
    fine = np.linspace(0, SPEEDS[-1], 141)
    p = np.exp(np.interp(fine, SPEEDS, e) - e.max())
    p /= p.sum()
    return float(p @ fine), *_quantiles(p, fine[:, None])[:, 0].tolist()


def base_test(t: torch.Tensor, group: Group, areas: object, around: list, expected: np.ndarray | None = None) -> dict:
    """Whether a place has a share that no service explains: the evidence of a base of any size (every part of the mean share from 0 to :data:`BASES` equally likely before the data) against that of none.

    A very flat curve does the same as a base, so a place alone says little: the curves are those to expect from the other places (``expected``: :func:`elsewhere`), if there are any. ``gain``: how much more
    evidence there is for a base (logarithm), ``probability``: of a base, both being as likely before; ``needed`` above one half; ``base``: its part of the mean share, averaged over the evidence. How often the answer is right is
    measured with invented shares (:mod:`.invented`)."""
    n, e = t[..., 0, 0].numel(), []
    for k, c in enumerate(around):          # one at a time: all together do not fit in the memory
        x = with_around(t, c, areas).permute(0, 2, 4, 1, 3, 5).reshape(-1, len(areas)).double()
        prior = torch.full((n,), 1 / (n * len(around)), dtype=torch.float64, device=DEV) if expected is None else T(expected[:, :, k].ravel())
        e.append(torch.logsumexp(group.bases(x, FRACTIONS) + torch.log(prior + 1e-300)[:, None], 0))
    e = torch.logsumexp(torch.stack(e), 0)
    some, gain = torch.softmax(e, 0) @ T(FRACTIONS), float(torch.logsumexp(e[1:], 0) - np.log(len(FRACTIONS) - 1) - e[0])
    return {"gain": round(gain, 2), "probability": round(1 / (1 + float(np.exp(np.clip(-gain, -700, 700)))), 4), "base": round(float(some), 3), "needed": gain > 0}


def estimate(grid: Grid, groups: dict, parts: Sequence[int] | None = None, base: str = "test") -> dict:
    """The curves of the groups ``{name: (Group, its areas in the tables)}``.

    Args:
        grid: The candidate curves on the places' services.
        groups: The places.
        parts: The distances of the surroundings to try (their number in ``reduce``), all by default; ``()`` for none.
        base: ``test``: the places that need one (:func:`base_test`) have a base; ``never``: none (the test is done all the same); ``given``: as the groups are.
    """
    names, pairs = list(groups), list(groups.values())
    around = choices(grid.table(SPEEDS[0], (1.0,)).shape[-2])
    around = around if parts is None else [c for c in around if c[0] in (0, *parts)]
    tests = {}

    def fit() -> tuple:
        speed = speed_first(grid, pairs, around)
        t = grid.table(speed[0], BUSES)
        errors(t, pairs, around)
        return speed, t, [likelihoods(t, g, i, around) for g, i in pairs]

    if base != "given":
        for g, _ in pairs:
            g.base = base == "test"
    speed, t, L = fit()
    if base != "given":
        for k, (n, (g, i)) in enumerate(groups.items()):
            tests[n] = base_test(t, g, i, around, elsewhere(L[:k] + L[k + 1:], around, BUSES) if len(L) > 1 else None)
        before = [g.base for g, _ in pairs]
        for n, (g, _) in groups.items():
            g.base = base == "test" and tests[n]["needed"]
        if [g.base for g, _ in pairs] != before:
            speed, t, L = fit()
    speed, *ends = speed
    w, _ = weights(L, BUSES)
    out = _summary(w, around, BUSES)
    out["curves"]["speed"] = round(speed, 4)
    if np.isfinite(grid.options.cap):
        out["curves"]["top"] = grid.options.cap
    if len(pairs) > 1:
        out["curves"]["bus"] = shared(grid, out["curves"], pairs)
        for k in ("band", "points"):
            low, high = out[k]["bus"][1:]
            out[k]["bus"] = [out["curves"]["bus"], min(low, out["curves"]["bus"]), max(high, out["curves"]["bus"])]
    out["points"]["speed"] = out["band"]["speed"] = [round(v, 3) for v in (speed, *ends)]
    out["likeliest"]["speed"] = round(speed, 3)
    out["tests"].update(base=tests, with_base=[n for n in names if groups[n][0].base])
    return out


def surroundings(parts: np.ndarray, groups: dict) -> tuple:
    """``(part, weight)`` of the service around that suits a finished score. ``parts``: as ``reduce`` of :class:`Grid` gives them."""
    around, total = choices(len(parts)), 0
    for g, i in groups.values():
        g.fit(with_around(parts, around[len(around) // 2], i))
        total = total + g.log_likelihood(np.array([with_around(parts, c, i) for c in around])).cpu().numpy()
    return around[int(np.argmax(total))]


def misfit(x: np.ndarray, group: Group) -> float:
    """The part of the differences in share between the areas of a place that its line does not explain, for the level of service ``x`` of the areas. The line goes through the mean and, where the group has no base, through nothing."""
    p = 1 / group.noise
    x, y0 = x / max(np.average(x, weights=p), 1e-9), np.average(group.y, weights=p)
    b = 0.0
    if group.base:          # y / y0 = b + (1 - b) x
        b = float(np.clip((p * (group.y / y0 - x) * (1 - x)).sum() / max((p * (1 - x) ** 2).sum(), 1e-9), 0, BASES))
    return float((p * (group.y - np.clip(y0 * (b + (1 - b) * x), 0, 1)) ** 2).sum() / (p * (group.y - y0) ** 2).sum())


def shared(grid: Grid, curves: dict, groups: list) -> float:
    """The one mode factor for all places, the curves being those of the evidence: the one that explains the shares best on average over the places, every place counting the same.

    The places differ most in what a bus is worth to them, and the middle of their values may suit none; what is used everywhere has to work in every one.
    """
    around, loss = (curves["part"], curves["surroundings"]), []
    for bus in BUS_FINE:
        x = grid.reduce(grid.options.score({**curves, "bus": float(bus)})).cpu().numpy()
        loss.append(np.mean([misfit(with_around(x, around, i), g) for g, i in groups]))
    return float(BUS_FINE[int(np.argmin(loss))])


def base_shares(x: np.ndarray, groups: dict) -> dict:
    """The base of every place as a part of its mean share, for the finished level of service ``x`` (with that around) of the areas."""
    out = {}
    for n, (g, i) in groups.items():
        g.fit(x[i])
        out[n] = g.line(x[i])[1] / float(np.average(g.y, weights=1 / g.noise)) if g.base else 0.0
    return out
