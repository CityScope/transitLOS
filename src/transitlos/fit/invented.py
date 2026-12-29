"""Which way of fitting finds the truth: invented curves on the real services.

    from transitlos.fit import invented
    table = invented.compare(grid, groups, truths=24)          # rows: way of fitting x quantity; print(invented.text(table))

The truth of a fit is never known, so a way of fitting is judged where it is. :func:`truths` draws curves of very different forms, not only those the fit tries: steep and gentle, with and without a shoulder, with a
short and a long tail, any speed and mode factor, with and without service around that counts, with and without a base. The shares of the real areas are then invented with them (:func:`shares`): the real services,
the real people, the number of people asked and the errors that the real shares show, those that neighbours share included. Every way of fitting (:data:`WAYS`) gets the same invented shares; :func:`compare` says
how far its curves are from the truth on average (``bias``), how far in a single fit (``error``), how much its band tells (``covered``: how often it holds the truth, 90 % if it is right; :func:`widened` corrects it) and how often it is right
on the base (``base_right``). A new kind of data, or a new way of fitting, is tried here first.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, Sequence

import numpy as np

from ..scoring import curve_specs
from .evidence import FLAT, FLATTER, H_MIN, SHOWN, Grid, estimate, with_around
from .spatial import Group

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

RANGES = {"half_headway": (3.0, 60.0), "half_walk": (120.0, 2500.0), "steepness": (0.7, 3.0), "speed": (0.0, 1.2), "bus": (0.15, 1.0), "surroundings": (0.2, 2.0), "base": (0.1, 0.5)}
Z90 = 1.645         # standard errors on each side that hold 90 %
NONE = 0.5          # how often nothing around counts, and how often there is no base


def _headway(rng: np.random.Generator) -> dict:
    half, b = np.exp(rng.uniform(*np.log(RANGES["half_headway"]))), np.exp(rng.uniform(*np.log(RANGES["steepness"])))
    if rng.random() < 0.5:
        return {"kind": "hill", "ref": H_MIN, "h0": float(half), "b": float(b)}
    e = np.log(2) / np.log1p(half / H_MIN)         # an elasticity that changes at some headway
    return {"kind": "pieces", "ref": H_MIN, "edges": [float(rng.uniform(8, 30))], "e": [float(e), float(e * rng.uniform(0.5, 2))]}


def _walk(rng: np.random.Generator) -> dict:
    half, b, ref = np.exp(rng.uniform(*np.log(RANGES["half_walk"]))), np.exp(rng.uniform(*np.log(RANGES["steepness"]))), float(rng.choice([FLAT, FLATTER]))
    kind = rng.choice(["exp", "gauss", "weibull", "lomax"])
    if kind == "lomax":
        return {"kind": "lomax", "ref": ref, "scale": float(half / (2 ** (1 / b) - 1)), "b": float(b)}
    scale = {"exp": half / np.log(2), "gauss": half / np.log(2) ** 0.5, "weibull": half / np.log(2) ** (1 / b)}[kind]
    return {"kind": str(kind), "ref": ref, "scale": float(scale), **({"b": float(b)} if kind == "weibull" else {})}


def truths(n: int, parts: int = 1, names: Sequence[str] = ("",), base: bool = True, seed: int = 0) -> list:
    """``n`` invented sets of curves, as ``curves`` of :func:`.evidence.estimate` gives them, with a ``base`` for each of the places ``names`` (a part of its mean share).

    Args:
        parts: How many parts the grid has (:class:`.evidence.Grid`): the surroundings lie within one of its distances.
        base: Whether places may have one.
    """
    rng, out = np.random.default_rng(seed), []
    for _ in range(n):
        around = parts > 1 and rng.random() > NONE
        out.append({"headway": _headway(rng), "walk": _walk(rng), "speed": float(rng.uniform(*RANGES["speed"])), "bus": float(rng.uniform(*RANGES["bus"])),
                    "part": int(rng.integers(1, parts)) if around else 0, "surroundings": float(rng.uniform(*RANGES["surroundings"])) if around else 0.0,
                    "base": {n_: float(rng.uniform(*RANGES["base"])) if base and rng.random() > NONE else 0.0 for n_ in names}})
    return out


def shares(truth: dict, grid: Grid, groups: dict, seed: int = 0) -> dict:
    """The groups with invented shares: a line of the true level of service with the errors of the real shares (the groups must have been fitted once, :func:`.evidence.estimate`)."""
    rng, t, out = np.random.default_rng(seed), grid.reduce(grid.options.score(truth)).cpu().numpy(), {}
    for n, (g, i) in groups.items():
        x, y0, b = with_around(t, (truth["part"], truth["surroundings"]), i), float(np.average(g.y, weights=1 / g.noise)), truth["base"][n]
        out[n] = g.with_share(g.draw(y0 * (b + (1 - b) * x / max(np.average(x, weights=1 / g.noise), 1e-9)), rng)[:, 0]), i
    return out


def _independent(groups: dict) -> dict:
    out = {}
    for n, (g, i) in groups.items():
        g = g.with_share(g.y)
        g.shared, g.t = False, None
        out[n] = g, i
    return out


def _likeliest(found: dict) -> dict:
    return {**found, "points": found["likeliest"], "band": None}


#: ways of fitting: what is done to the groups first, and to the result of :func:`.evidence.estimate` afterwards
WAYS: Dict[str, tuple] = {"average of all curves": (None, None), "likeliest curve only": (None, _likeliest), "errors not shared": (_independent, None)}


def _both(speed: float, bus: float) -> float:
    """A bus at 18 km/h next to a train at 35 km/h. The speed is fitted first and takes what it can of the mode, so neither has to be the true one; what they say together has."""
    return bus * (18 / 35) ** speed


def _values(curves: dict) -> dict:
    out = {f"{n} {x}": float(curve_specs.values(n, curves[n], float(x))) for n in ("headway", "walk") for x in SHOWN[n]}
    return {**out, "speed": curves["speed"], "bus": curves["bus"], "speed and mode": _both(curves["speed"], curves["bus"]), "surroundings": curves["surroundings"]}


def _found(result: dict) -> dict:
    """``{quantity: (value, low, high)}``"""
    p = result["points"]
    out = {f"{n} {x}": p[n][str(x)] for n in ("headway", "walk") for x in SHOWN[n]}
    first = lambda v: v[0] if isinstance(v, (list, tuple)) else v   # noqa: E731
    out["speed and mode"] = _both(first(p["speed"]), first(p["bus"]))
    return {k: tuple(v) if isinstance(v, (list, tuple)) else (v, np.nan, np.nan) for k, v in {**out, "speed": p["speed"], "bus": p["bus"], "surroundings": p["surroundings"]}.items()}


def compare(grid: Grid, groups: dict, truths: int = 24, ways: Dict[str, tuple] | None = None, base: str = "test", seed: int = 0, log: Callable | None = None) -> list:
    """How well every way of fitting finds the invented curves again.

    Args:
        grid, groups: As in :func:`.evidence.estimate`, already fitted to the real shares (their errors are used).
        truths: Number of invented sets of curves.
        ways: ``{name: (before, after)}``, by default :data:`WAYS`.
        base: ``test`` or ``never``, as in :func:`.evidence.estimate`.
        log: Called after every set with their number and the rows so far.

    Returns:
        Rows ``{way, quantity, bias, error, covered, n}`` and, for the base, ``{way, quantity: "base", right, missed, imagined, n}`` over all places.
    """
    ways, parts = ways or WAYS, grid.reduce(grid.options.best(grid.options.rest(0.0, 1.0))).shape[0]
    drawn, rows, bases = globals()["truths"](truths, parts, list(groups), base == "test", seed), {}, {}
    for k, truth in enumerate(drawn):
        invented, want = shares(truth, grid, groups, seed + 1 + k), _values(truth)
        done = {}
        for name, (before, after) in ways.items():
            if before not in done:
                done[before] = estimate(grid, (before or dict)({n: (g.with_share(g.y), i) for n, (g, i) in invented.items()}), base=base)
            r = after(done[before]) if after else done[before]
            for q, (v, lo, hi) in _found(r).items():
                rows.setdefault((name, q), []).append((v - want[q], np.nan if np.isnan(lo) or r["band"] is None else float(lo - 1e-6 <= want[q] <= hi + 1e-6)))
            for n in groups:
                bases.setdefault(name, []).append((truth["base"][n] > 0, r["tests"]["base"][n]["needed"]))
        if log:
            log(k + 1, _table(rows, bases if base == "test" else {}))
    return _table(rows, bases if base == "test" else {})


def errors_of(table: str, way: str = "average of all curves") -> dict:
    """``{quantity: error}`` of one way of fitting, from the text of :func:`check`."""
    lines = table.splitlines()
    at = lines[1].index("error") + 5         # the columns end where their names do
    return {row[24:40].strip(): float(row[at - 10:at]) for row in lines[2:] if row[:24].strip() == way and row[at - 10:at].strip()}


def widened(fit: dict, table: str) -> dict:
    """The result of a fit with bands that also hold the error its method makes with invented curves, 90 % of the time (:data:`Z90` x ``error``). The bands of the evidence alone stay in ``band_evidence``.

    The band of the speed stays: its exponent also takes what it can of the mode, so it has no true value of its own."""
    error, raw = errors_of(table), fit.get("band_evidence", fit["band"])
    ends = lambda v, e, low, high: [np.round(np.clip(f, 0, 1), 3).tolist() for f in (np.minimum(low, v - Z90 * e), np.maximum(high, v + Z90 * e))]   # noqa: E731
    band = dict(raw)
    for name in ("headway", "walk"):
        x, low, high = (np.array(v, float) for v in raw[name])
        ref = fit["curves"][name].get("ref", 0.0)
        at, e = np.array([ref, *SHOWN[name]], float), [0.0, *(error[f"{name} {s}"] for s in SHOWN[name])]           # 1 up to its first point by definition
        band[name] = [raw[name][0], *ends(curve_specs.values(name, fit["curves"][name], x), np.interp(x, at, e), low, high)]
    value, low, high = raw["bus"]
    band["bus"] = [value, *ends(value, error["bus"], low, high)]
    return {**fit, "band": band, "band_evidence": raw}


def _table(rows: dict, bases: dict) -> list:
    out = []
    for (name, q), e in rows.items():
        d, c = np.array(e).T
        out.append({"way": name, "quantity": q, "bias": float(d.mean()), "error": float(np.sqrt((d ** 2).mean())), "covered": float(c.mean()), "n": len(d)})
    for name, b in bases.items():
        true, said = np.array(b).T
        out.append({"way": name, "quantity": "base", "right": float((true == said).mean()), "missed": float((true & ~said).sum() / max(true.sum(), 1)), "imagined": float((~true & said).sum() / max((~true).sum(), 1)), "n": len(b)})
    return out


def text(rows: list) -> str:
    """The table as text."""
    f = lambda v: "" if v is None else f"{v:+.2f}" if v < 0 else f"{v:.2f}"   # noqa: E731
    head = ("bias", "error", "covered", "right", "missed", "imagined")
    return "\n".join([f"{'way':24s}{'quantity':16s}" + "".join(f"{h:>10s}" for h in head), *(f"{r['way']:24s}{r['quantity']:16s}" + "".join(f"{f(r.get(h)):>10s}" for h in head) for r in rows)])


def check(grid: Grid, groups: dict, out: Union[str, Path], truths: int = 24, base: str = "test") -> list:
    """Fits the real shares once (for their errors), compares the ways of fitting and writes the table to ``out``."""
    estimate(grid, groups, base=base)
    return compare(grid, groups, truths, base=base, log=lambda n, rows: Path(out).write_text(f"{n} invented sets of curves\n{text(rows)}\n"))
