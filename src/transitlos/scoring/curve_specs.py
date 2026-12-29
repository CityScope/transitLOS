"""The curves of a score as a few named parameters, in numpy: the fitted families (and the literature's) that the map's Custom score lets the user change.

A curve spec is ``{"kind": ..., "ref": r, ...parameters}``; ``table(name, spec)`` turns it into the table `Curve` that `scoring.py` and `score.js` evaluate.
Each curve is 1 at its reference ``ref`` (headway: the start, speed: the reference speed, walk: the walking floor in metres) and flat on the near side.
`score.js` has the same formulas (``ScoreCurves``), so a change of a parameter in the browser gives the same table.

Kinds:
    walk      exp ``scale``  exp(-(d - ref) / scale);  lomax ``scale`` ``b``  (1 + (d - ref) / scale)^-b;  gauss ``scale``  exp(-((d - ref) / scale)^2);
              weibull ``scale`` ``b``  exp(-((d - ref) / scale)^b)
    speed     power ``b``  (v / ref)^b from 5 km/h (slower ones score as that) up to ``top``, times an optional ``tail`` ``{"x": [km/h], "y": [factor]}`` (1 before its first speed, log-log between);  linear ``floor``  floor + (1 - floor) v / ref;  none
    headway pieces ``edges`` ``e`` a constant elasticity in each range from ``ref`` up to the first edge, between the edges, and beyond the last;
              hill ``h0`` ``b``  1 / (1 + ((h - ref) / h0)^b)

A speed spec with ``hi`` has a table up to that speed (default 120 km/h).
"""
from __future__ import annotations

from typing import Any

import math
from typing import Dict

import numpy as np

from transitlos.scoring.params import V_LOW, Curve

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from transitlos.scoring.params import ScoreParams
    from typing import Sequence

GRID = {"headway": (1.0, 1440.0, "log", 256), "speed": (0.0, 120.0, "lin", 241), "walk": (0.0, 6.0, "lin", 241)}
#: the walk table is over u = metres / METRES_PER_U (the score takes u = walking time / t0, with t0 = 10 min and 1.3 m/s)
METRES_PER_U = 780.0


def values(name: str, spec: dict, x: object) -> np.ndarray:
    """The curve ``spec`` of curve ``name`` ('headway', 'speed' or 'walk') at ``x``; 0 beyond the spec's ``max``, if it has one."""
    y = _values(name, spec, x)
    return np.where(np.asarray(x, dtype=np.float64) > spec["max"], 0.0, y) if spec.get("max") else y


def _values(name: str, spec: dict, x: Any) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    k, r = spec["kind"], float(spec["ref"])
    if name == "walk":
        z = np.maximum(x - r, 0.0) / spec["scale"]
        return np.exp(-z) if k == "exp" else (1.0 + z) ** -spec["b"] if k == "lomax" else np.exp(-(z ** spec["b"])) if k == "weibull" else np.exp(-z * z)
    if name == "speed":
        if k == "none":
            return np.ones_like(x)
        v = np.clip(x, V_LOW, spec.get("top", 100.0))
        out = (v / r) ** spec["b"] if k == "power" else spec["floor"] + (1 - spec["floor"]) * v / r
        tail = spec.get("tail")
        return out * np.exp(np.interp(np.log(np.maximum(x, V_LOW)), np.log(tail["x"]), np.log(tail["y"]))) if tail else out
    if k == "hill":
        return 1.0 / (1.0 + (np.maximum(x - r, 0.0) / spec["h0"]) ** spec["b"])
    lo, out = r, np.ones_like(x)
    edges = list(spec["edges"])
    for i, hi in enumerate(edges + [None]):
        top = x if hi is None else np.minimum(x, max(hi, lo))
        out = out * (np.maximum(top, lo) / lo) ** -spec["e"][i]
        if hi is not None:
            lo = max(hi, lo)
    return out


def table(name: str, spec: dict) -> Curve:
    """The table curve of ``spec`` (the x range and size of ``GRID``)."""
    lo, hi, scale, n = GRID[name]
    if name == "speed" and spec.get("hi"):
        n, hi = int(round((n - 1) * spec["hi"] / hi)) + 1, float(spec["hi"])
    x = np.exp(np.linspace(math.log(lo), math.log(hi), n)) if scale == "log" else np.linspace(lo, hi, n)
    return Curve("table", lo, hi, scale, tuple(round(float(v), 6) for v in values(name, spec, x * METRES_PER_U if name == "walk" else x)))


def with_specs(p: ScoreParams, specs: Dict[str, dict]) -> ScoreParams:
    """``ScoreParams`` ``p`` with the curves of ``specs`` (any of headway, speed, walk) as tables and the specs kept in ``curve_specs``."""
    cs = dict(p.curve_specs or {}, **specs)
    return p.with_(curve_specs=cs, **{f"{n}_curve": table(n, sp) for n, sp in cs.items()})


def from_fit(fit: dict, edges: Sequence[float] = (15.0, 40.0)) -> Dict[str, dict]:
    """The curve specs of a fit's parameter file (``headway``/``speed``/``walk`` as the model describes them, plus ``h_start_min``, ``v_ref_kmh``,
    ``spec.walk_floor_m``, ``spec.v_top``): the pieces headway, the power speed and the exponential walk of the final fit."""
    sp = fit["spec"]
    return {"headway": {"kind": "pieces", "ref": fit["h_start_min"], "edges": list(edges), "e": [fit["headway"][f"e{i + 1}"] for i in range(len(edges) + 1)]},
            "speed": {"kind": "power", "ref": fit["v_ref_kmh"], "b": fit["speed"]["b"], "top": sp["v_top"]},
            "walk": {"kind": "exp", "ref": sp["walk_floor_m"], "scale": fit["walk"]["scale"]}}


LITERATURE_WALK = {"exp": {"kind": "exp", "scale": 400.0}, "lomax": {"kind": "lomax", "scale": 400.0, "b": 2.0}, "gauss": {"kind": "gauss", "scale": 600.0}}
